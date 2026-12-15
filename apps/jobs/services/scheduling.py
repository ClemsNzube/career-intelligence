import logging
import time
from datetime import timedelta
from typing import Callable

from django.db import transaction
from django.utils import timezone

from apps.jobs.models import JobSource, JobSourceRun
from apps.jobs.services.adapters import (
    BaseJobSourceAdapter,
    JobSourceAdapterError,
    get_job_source_adapter,
)
from apps.jobs.services.ingestion import JobIngestionService

logger = logging.getLogger(__name__)


class JobSourceIngestionRunner:
    def __init__(
        self,
        *,
        max_attempts: int = 3,
        sleep: Callable[[float], None] = time.sleep,
        base_retry_delay_seconds: int = 2,
    ):
        self.max_attempts = max(1, max_attempts)
        self.sleep = sleep
        self.base_retry_delay_seconds = max(0, base_retry_delay_seconds)

    def run_source(
        self,
        source: JobSource,
        *,
        force: bool = False,
        enrich_requirements: bool = False,
        adapter: BaseJobSourceAdapter | None = None,
        intelligence_provider=None,
    ) -> dict | None:
        now = timezone.now()
        with transaction.atomic():
            locked_source = JobSource.objects.select_for_update().get(pk=source.pk)
            if not locked_source.enabled:
                return None
            stale_run_cutoff = now - timedelta(
                minutes=max(30, locked_source.poll_interval_minutes * 2)
            )
            stale_runs = JobSourceRun.objects.filter(
                source=locked_source,
                status=JobSourceRun.Status.RUNNING,
                started_at__lt=stale_run_cutoff,
            )
            stale_run_count = stale_runs.update(
                status=JobSourceRun.Status.FAILED,
                completed_at=now,
                error_message="Run timed out; recovered by the scheduler.",
            )
            if stale_run_count:
                locked_source.consecutive_failures += stale_run_count
                locked_source.next_fetch_at = now
                locked_source.save(
                    update_fields=[
                        "consecutive_failures",
                        "next_fetch_at",
                        "updated_at",
                    ]
                )
            if JobSourceRun.objects.filter(
                source=locked_source,
                status=JobSourceRun.Status.RUNNING,
            ).exists():
                return None
            if (
                not force
                and locked_source.next_fetch_at is not None
                and locked_source.next_fetch_at > now
            ):
                return None
            locked_source.next_fetch_at = now + timedelta(
                minutes=max(1, locked_source.poll_interval_minutes)
            )
            locked_source.save(update_fields=["next_fetch_at", "updated_at"])
            run = JobSourceRun.objects.create(source=locked_source)

        source = JobSource.objects.get(pk=source.pk)
        JobIngestionService.archive_expired_listings()
        enrich = enrich_requirements or bool(
            (source.configuration or {}).get("enrich_requirements")
        )
        attempt_count = 0
        try:
            selected_adapter = adapter or get_job_source_adapter(source)
            manual_linkedin_entry = (
                source.connector == "linkedin"
                and bool((source.configuration or {}).get("manual_listings"))
            )
            if (
                not getattr(selected_adapter, "live_ingestion", True)
                and not manual_linkedin_entry
            ):
                exc = JobSourceAdapterError(
                    "This source connector requires approved access or manual listing entry.",
                    retryable=False,
                )
                self._finish_failed(run, source, exc, 1)
                return {
                    "status": JobSourceRun.Status.FAILED,
                    "attempt_count": 1,
                    "created_count": 0,
                    "updated_count": 0,
                    "failed_count": 0,
                    "enrichment_failed_count": 0,
                    "error": str(exc),
                }
            while True:
                attempt_count += 1
                try:
                    payloads = selected_adapter.fetch_jobs()
                    break
                except JobSourceAdapterError as exc:
                    if not exc.retryable or attempt_count >= self.max_attempts:
                        self._finish_failed(run, source, exc, attempt_count)
                        return {
                            "status": JobSourceRun.Status.FAILED,
                            "attempt_count": attempt_count,
                            "created_count": 0,
                            "updated_count": 0,
                            "failed_count": 0,
                            "enrichment_failed_count": 0,
                            "error": str(exc),
                        }
                    delay = exc.retry_after
                    if delay is None:
                        delay = self.base_retry_delay_seconds * (2 ** (attempt_count - 1))
                    self.sleep(min(max(0, delay), 300))

            if not isinstance(payloads, list):
                raise JobSourceAdapterError(
                    "Job-source connector did not return a list of listings."
                )
            if enrich and intelligence_provider is None:
                from apps.intelligence.ai.providers import get_intelligence_provider

                intelligence_provider = get_intelligence_provider()
            ingestion = JobIngestionService(
                source=source,
                intelligence_provider=intelligence_provider if enrich else None,
                run=run,
            ).ingest(payloads, complete_snapshot=True)
            status = (
                JobSourceRun.Status.PARTIAL
                if ingestion["failed_count"] or ingestion["enrichment_failed_count"]
                else JobSourceRun.Status.SUCCEEDED
            )
            completed_at = timezone.now()
            source.next_fetch_at = completed_at + timedelta(
                minutes=max(1, source.poll_interval_minutes)
            )
            source.last_successful_sync = completed_at
            source.consecutive_failures = 0
            source.save(
                update_fields=[
                    "next_fetch_at",
                    "last_successful_sync",
                    "consecutive_failures",
                    "updated_at",
                ]
            )
            run.status = status
            run.completed_at = completed_at
            run.attempt_count = attempt_count
            run.created_count = ingestion["created_count"]
            run.updated_count = ingestion["updated_count"]
            run.failed_count = (
                ingestion["failed_count"] + ingestion["enrichment_failed_count"]
            )
            run.save(
                update_fields=[
                    "status",
                    "completed_at",
                    "attempt_count",
                    "created_count",
                    "updated_count",
                    "failed_count",
                ]
            )
            return {
                **ingestion,
                "status": status,
                "attempt_count": attempt_count,
            }
        except Exception as exc:
            logger.exception(
                "Job-source run crashed source=%s run=%s",
                source.slug,
                run.pk,
            )
            self._finish_failed(run, source, exc, max(1, attempt_count))
            raise

    def _finish_failed(
        self,
        run: JobSourceRun,
        source: JobSource,
        error: Exception,
        attempt_count: int,
    ):
        source.refresh_from_db()
        source.consecutive_failures += 1
        delay_seconds = min(
            300 * (2 ** (source.consecutive_failures - 1)),
            86_400,
        )
        completed_at = timezone.now()
        source.next_fetch_at = completed_at + timedelta(seconds=delay_seconds)
        source.save(
            update_fields=[
                "consecutive_failures",
                "next_fetch_at",
                "updated_at",
            ]
        )
        run.status = JobSourceRun.Status.FAILED
        run.completed_at = completed_at
        run.attempt_count = attempt_count
        run.error_message = str(error)[:4_000]
        run.save(
            update_fields=[
                "status",
                "completed_at",
                "attempt_count",
                "error_message",
            ]
        )
