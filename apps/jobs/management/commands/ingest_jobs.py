import json

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.jobs.models import JobSource
from apps.jobs.services.adapters import (
    JOB_SOURCE_ADAPTERS,
    JobSourceAdapterError,
)
from apps.jobs.services.ingestion import JobIngestionService
from apps.jobs.services.scheduling import JobSourceIngestionRunner


class Command(BaseCommand):
    help = (
        "Ingest configured Greenhouse/Lever sources, run due scheduled sources, "
        "or persist explicitly supplied job JSON."
    )

    def add_arguments(self, parser):
        parser.add_argument("--source", dest="source", default=None)
        parser.add_argument("--jobs", nargs="*", default=None)
        parser.add_argument(
            "--enrich",
            action="store_true",
            help="Extract evidence-backed job requirements using the configured AI provider.",
        )

    def handle(self, *args, **options):
        JobIngestionService.archive_expired_listings()
        source_slug = options["source"]
        jobs = options["jobs"]
        if jobs is not None:
            if not source_slug:
                raise CommandError("--source is required when using --jobs.")
            payloads = self._parse_jobs(jobs)
            source, _ = JobSource.objects.get_or_create(
                slug=source_slug,
                defaults={"name": source_slug.title()},
            )
            result = JobIngestionService(source=source).ingest(payloads)
            self._write_result(source.slug, result)
            return

        if source_slug:
            try:
                source = JobSource.objects.get(slug=source_slug)
            except JobSource.DoesNotExist as exc:
                raise CommandError(
                    f"Job source '{source_slug}' is not configured. "
                    "Register it with register_job_source."
                ) from exc
            sources = [source]
            force = True
        else:
            sources = list(
                JobSource.objects.filter(
                    enabled=True,
                    connector__in=JOB_SOURCE_ADAPTERS.keys(),
                )
                .filter(next_fetch_at__isnull=True)
                .order_by("pk")
            )
            sources.extend(
                JobSource.objects.filter(
                    enabled=True,
                    connector__in=JOB_SOURCE_ADAPTERS.keys(),
                    next_fetch_at__lte=timezone.now(),
                ).order_by("pk")
            )
            sources = list({source.pk: source for source in sources}.values())
            force = False

        if not sources:
            self.stdout.write("No enabled job sources are due.")
            return

        runner = JobSourceIngestionRunner()
        failures = []
        for source in sources:
            try:
                result = runner.run_source(
                    source,
                    force=force,
                    enrich_requirements=options["enrich"],
                )
            except JobSourceAdapterError as exc:
                raise CommandError(str(exc)) from exc
            if result is None:
                self.stdout.write(f"Skipped={source.slug} (disabled or not due)")
                continue
            self._write_result(source.slug, result)
            if result["status"] == "failed":
                failures.append(
                    f"{source.slug} failed after {result['attempt_count']} "
                    f"attempt(s): {result.get('error', '')}"
                )
        if failures:
            raise CommandError("; ".join(failures))

    @staticmethod
    def _parse_jobs(values):
        payloads = []
        for value in values:
            if isinstance(value, dict):
                payloads.append(value)
                continue
            if not isinstance(value, str):
                raise CommandError("Each --jobs value must be a JSON object.")
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError as exc:
                raise CommandError("--jobs values must be valid JSON.") from exc
            if isinstance(parsed, dict):
                payloads.append(parsed)
            elif isinstance(parsed, list) and all(
                isinstance(item, dict) for item in parsed
            ):
                payloads.extend(parsed)
            else:
                raise CommandError("--jobs values must contain job objects.")
        return payloads

    def _write_result(self, source_slug, result):
        self.stdout.write(
            self.style.SUCCESS(
                f"Source={source_slug}, Status={result.get('status', 'manual')}, "
                f"Created={result['created_count']}, "
                f"Updated={result['updated_count']}, "
                f"Failed={result['failed_count']}, "
                f"EnrichmentFailed={result.get('enrichment_failed_count', 0)}"
            )
        )
