import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone as datetime_timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.text import slugify

from apps.intelligence.ai.providers.base import AIProviderError
from apps.jobs.api.serializers import JobSerializer
from apps.jobs.models import Job, JobIngestionLog, JobSource, JobSourceListing
from apps.skills.models import Skill

logger = logging.getLogger(__name__)
_SALARY_CURRENCY = re.compile(r"\b(USD|EUR|GBP|CAD|AUD|CHF|INR)\b", re.IGNORECASE)


def canonicalize_url(value: str) -> str:
    if not value:
        return ""
    parsed = urlsplit(value.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return ""
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_")
        and key.casefold() not in {"ref", "source", "tracking"}
    ]
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            urlencode(sorted(query)),
            "",
        )
    )


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple, set)):
        return []
    return list(dict.fromkeys(
        str(item).strip() for item in value if str(item).strip()
    ))


def _date(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            timestamp = float(value)
            if timestamp > 10_000_000_000:
                timestamp /= 1000
            return datetime.fromtimestamp(timestamp, tz=datetime_timezone.utc)
        if isinstance(value, datetime):
            return timezone.make_aware(value) if timezone.is_naive(value) else value
        if isinstance(value, str):
            parsed_datetime = parse_datetime(value.strip())
            if parsed_datetime is not None:
                return (
                    timezone.make_aware(parsed_datetime)
                    if timezone.is_naive(parsed_datetime)
                    else parsed_datetime
                )
            parsed_date = parse_date(value.strip())
            if parsed_date is not None:
                return datetime.combine(
                    parsed_date,
                    datetime.min.time(),
                    tzinfo=datetime_timezone.utc,
                )
    except (OverflowError, OSError, TypeError, ValueError):
        return None
    return None


def _salary(raw_job: dict[str, Any]) -> tuple[Decimal | None, Decimal | None, str, str]:
    salary = raw_job.get("salary") or raw_job.get("salary_range")
    if isinstance(salary, list):
        salary = salary[0] if salary else {}
    if not isinstance(salary, dict):
        salary = {}

    currency = str(
        raw_job.get("salary_currency")
        or salary.get("currency")
        or salary.get("currency_type")
        or ""
    ).upper()[:3]
    period = str(
        raw_job.get("salary_period")
        or salary.get("interval")
        or salary.get("period")
        or ""
    ).strip().lower()[:20]
    minimum = raw_job.get("salary_min", salary.get("min", salary.get("min_cents")))
    maximum = raw_job.get("salary_max", salary.get("max", salary.get("max_cents")))

    if minimum is None and isinstance(raw_job.get("salary"), str):
        values = []
        for match in re.findall(r"\d[\d,.]*", str(raw_job["salary"])):
            cleaned = match.replace(",", "")
            try:
                values.append(Decimal(cleaned))
            except InvalidOperation:
                continue
        if values:
            minimum = min(values)
            maximum = max(values)

    if isinstance(minimum, dict):
        minimum = minimum.get("amount")
    if isinstance(maximum, dict):
        maximum = maximum.get("amount")
    try:
        minimum = Decimal(str(minimum)) if minimum is not None else None
        maximum = Decimal(str(maximum)) if maximum is not None else None
        if salary.get("min_cents") is not None and raw_job.get("salary_min") is None:
            minimum = minimum / Decimal(100)
        if salary.get("max_cents") is not None and raw_job.get("salary_max") is None:
            maximum = maximum / Decimal(100)
    except (InvalidOperation, TypeError, ValueError, ZeroDivisionError):
        minimum = maximum = None

    if not currency and (minimum is not None or maximum is not None):
        match = _SALARY_CURRENCY.search(str(raw_job.get("description") or ""))
        currency = match.group(1).upper() if match else ""
    if currency not in {"USD", "EUR", "GBP", "CAD", "AUD", "CHF", "INR"}:
        currency = ""
    if minimum is not None and minimum < 0:
        minimum = None
    if maximum is not None and maximum < 0:
        maximum = None
    if minimum is not None and maximum is not None and minimum > maximum:
        minimum = maximum = None
    return minimum, maximum, currency, period


def _work_type(raw_job: dict[str, Any]) -> str:
    direct_value = raw_job.get("work_type") or raw_job.get("workplace_type")
    if isinstance(direct_value, dict):
        direct_value = direct_value.get("label") or direct_value.get("name")
    value = str(direct_value or "").strip().casefold().replace("_", "-")
    if raw_job.get("remote") is True or raw_job.get("is_remote") is True:
        return "remote"
    if "hybrid" in value:
        return "hybrid"
    if "remote" in value:
        return "remote"
    if "site" in value or "office" in value:
        return "onsite"
    location = str(raw_job.get("location") or "").casefold()
    description = str(raw_job.get("description") or "").casefold()
    if re.search(r"\bremote\b|\bwork from home\b", location):
        return "remote"
    if re.search(r"\bhybrid\b", description):
        return "hybrid"
    if re.search(r"\b(?:not|no|never)\s+(?:fully\s+)?remote\b", description):
        return "onsite"
    if re.search(
        r"\b(?:fully remote|remote-first|remote position|remote role|"
        r"remote opportunity|remote work|work remotely|100% remote)\b",
        description,
    ):
        return "remote"
    return "unspecified"


def _employment_type(raw_job: dict[str, Any]) -> str:
    value = str(raw_job.get("employment_type") or "").strip().casefold()
    normalized = re.sub(r"[\s_-]+", " ", value)
    for label, choice in (
        ("part time", "part_time"),
        ("contract", "contract"),
        ("freelance", "freelance"),
        ("intern", "internship"),
        ("temporary", "temporary"),
        ("temp ", "temporary"),
    ):
        if label in normalized:
            return choice
    if "full time" in normalized or "permanent" in normalized:
        return "full_time"
    return "unspecified"


def _remote_regions(location: str, work_type: str) -> list[str]:
    if work_type != "remote":
        return []
    location = re.sub(r"\s+", " ", location).strip()
    patterns = (
        r"^(?:fully\s+)?remote(?:\s+(?:in|within)|\s*[-:,]|\s*\()\s*(.+?)\s*\)?$",
        r"^(.+?)\s*\(\s*remote\s*\)$",
    )
    for pattern in patterns:
        match = re.match(pattern, location, re.IGNORECASE)
        if match:
            region = match.group(1).strip(" ,:-()")
            return [region] if region else []
    return []


@dataclass
class ParsedJob:
    external_id: str | None
    title: str
    company_name: str
    description: str
    location: str
    work_type: str
    employment_type: str
    industry: str
    country: str
    region: str
    min_years_experience: int
    application_url: str
    source: str
    skills: list[str]
    required_skills: list[str]
    preferred_skills: list[str]
    eligible_regions: list[str]
    experience_requirements: dict[str, Any]
    education_requirements: list[str]
    responsibilities: list[str]
    posted_at: datetime | None = None
    expires_at: datetime | None = None
    source_url: str = ""
    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    salary_currency: str = ""
    salary_period: str = ""
    raw_payload: dict[str, Any] | list[Any] | str | None = None


class JobParser:
    @staticmethod
    def parse(raw_job: dict[str, Any]) -> ParsedJob:
        if not isinstance(raw_job, dict):
            raise ValueError("Each job listing must be a JSON object.")
        raw_skills = _strings(raw_job.get("skills"))
        required_skills = _strings(raw_job.get("required_skills"))
        all_skills = list(dict.fromkeys([*required_skills, *raw_skills]))
        try:
            years = int(raw_job.get("min_years_experience") or 0)
        except (TypeError, ValueError):
            years = 0
        years = max(0, min(years, 80))
        salary_min, salary_max, salary_currency, salary_period = _salary(raw_job)
        source_url = str(
            raw_job.get("source_url") or raw_job.get("application_url") or ""
        ).strip()
        work_type = _work_type(raw_job)
        location = str(raw_job.get("location") or "Not specified").strip()
        eligible_regions = _strings(
            raw_job.get("eligible_regions") or raw_job.get("remote_regions")
        )
        if not eligible_regions:
            eligible_regions = _remote_regions(location, work_type)
        return ParsedJob(
            external_id=str(raw_job.get("external_id") or "").strip() or None,
            title=str(raw_job.get("title") or "").strip(),
            company_name=str(raw_job.get("company_name") or "").strip(),
            description=str(raw_job.get("description") or "").strip(),
            location=location,
            work_type=work_type,
            employment_type=_employment_type(raw_job),
            industry=str(raw_job.get("industry") or "").strip(),
            country=str(raw_job.get("country") or "").strip().upper()[:2],
            region=str(raw_job.get("region") or "").strip(),
            min_years_experience=years,
            application_url=str(raw_job.get("application_url") or "").strip(),
            source=str(raw_job.get("source") or "").strip(),
            skills=all_skills,
            required_skills=list(dict.fromkeys([*required_skills, *raw_skills])),
            preferred_skills=_strings(raw_job.get("preferred_skills")),
            eligible_regions=eligible_regions,
            experience_requirements=(
                raw_job.get("experience_requirements")
                if isinstance(raw_job.get("experience_requirements"), dict)
                else {}
            ),
            education_requirements=_strings(raw_job.get("education_requirements")),
            responsibilities=_strings(raw_job.get("responsibilities")),
            posted_at=_date(raw_job.get("posted_at")),
            expires_at=_date(raw_job.get("expires_at")),
            source_url=source_url,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            salary_period=salary_period,
            raw_payload=raw_job.get("raw_payload", raw_job),
        )


class JobIngestionService:
    def __init__(self, source: JobSource, intelligence_provider=None, run=None):
        self.source = source
        self.intelligence_provider = intelligence_provider
        self.run = run

    def ingest(
        self,
        payloads: list[dict[str, Any]],
        *,
        complete_snapshot: bool = False,
    ) -> dict[str, Any]:
        created_count = 0
        updated_count = 0
        failed_count = 0
        enrichment_failed_count = 0
        seen_listing_ids = set()

        for raw_job in payloads:
            try:
                parsed = JobParser.parse(raw_job)
                self._apply_deterministic_extraction(parsed)
                if not parsed.title or not parsed.company_name or not parsed.application_url:
                    raise ValueError("Title, company_name, and application_url are required.")

                job = self._get_existing_job(parsed)
                same_source = (
                    job is not None
                    and (
                        job.source == self.source.slug
                        or JobSourceListing.objects.filter(
                            source=self.source,
                            job=job,
                        ).exists()
                    )
                )
                payload = self._build_payload(parsed)
                if job is not None and not same_source:
                    payload = self._build_cross_source_payload(job, parsed)
                elif job is not None:
                    payload.update(
                        source=job.source,
                        external_id=job.external_id,
                        application_url=job.application_url,
                    )

                serializer = JobSerializer(
                    instance=job,
                    data=payload,
                    partial=bool(job),
                )
                serializer.is_valid(raise_exception=True)

                with transaction.atomic():
                    saved_job = serializer.save()
                    listing = self._record_source_listing(saved_job, parsed)
                    listing.is_active = (
                        parsed.expires_at is None
                        or parsed.expires_at > timezone.now()
                    )
                    listing.save(update_fields=["is_active"])
                    self._refresh_job_lifecycle(saved_job.pk)
                    seen_listing_ids.add(listing.pk)

                status = "updated" if job is not None else "created"
                if status == "created":
                    created_count += 1
                else:
                    updated_count += 1

                if self.intelligence_provider is not None:
                    try:
                        self._enrich_job_requirements(saved_job)
                    except AIProviderError as exc:
                        enrichment_failed_count += 1
                        logger.warning(
                            "Job requirement enrichment failed source=%s external_id=%s error=%s",
                            self.source.slug,
                            parsed.external_id,
                            exc.__class__.__name__,
                        )
                        JobIngestionLog.objects.create(
                            source=self.source,
                            run=self.run,
                            job=saved_job,
                            external_id=parsed.external_id,
                            status="failed",
                            payload=parsed.raw_payload or {},
                            error_message=str(exc),
                        )
                        continue

                JobIngestionLog.objects.create(
                    source=self.source,
                    run=self.run,
                    job=saved_job,
                    external_id=parsed.external_id,
                    status=status,
                    payload=parsed.raw_payload or {},
                )
            except Exception as exc:
                failed_count += 1
                logger.exception(
                    "Job ingestion failed for source=%s external_id=%s",
                    self.source.slug,
                    (raw_job or {}).get("external_id")
                    if isinstance(raw_job, dict)
                    else None,
                )
                JobIngestionLog.objects.create(
                    source=self.source,
                    run=self.run,
                    external_id=(raw_job or {}).get("external_id")
                    if isinstance(raw_job, dict)
                    else None,
                    status="failed",
                    payload=raw_job if isinstance(raw_job, (dict, list, str)) else {},
                    error_message=str(exc),
                )

        if complete_snapshot and failed_count == 0 and enrichment_failed_count == 0:
            self._deactivate_missing_listings(seen_listing_ids)

        return {
            "created_count": created_count,
            "updated_count": updated_count,
            "failed_count": failed_count,
            "enrichment_failed_count": enrichment_failed_count,
        }

    @staticmethod
    def _apply_deterministic_extraction(parsed: ParsedJob):
        from apps.intelligence.extraction.services import extract_job_data

        extracted = extract_job_data(parsed.description)
        detected_skills = _strings(extracted.get("skills"))
        parsed.skills = list(dict.fromkeys([*parsed.skills, *detected_skills]))
        parsed.required_skills = list(
            dict.fromkeys([*parsed.required_skills, *detected_skills])
        )
        if not parsed.min_years_experience and extracted.get("min_years_experience"):
            parsed.min_years_experience = int(
                extracted["min_years_experience"]
            )
        parsed.education_requirements = list(
            dict.fromkeys([
                *parsed.education_requirements,
                *_strings(extracted.get("education")),
            ])
        )
        parsed.responsibilities = list(
            dict.fromkeys([
                *parsed.responsibilities,
                *_strings(extracted.get("responsibilities")),
            ])
        )
        if parsed.work_type == "unspecified" and extracted.get("work_type"):
            parsed.work_type = extracted["work_type"]

    def _get_existing_job(self, parsed: ParsedJob):
        listing_lookup = JobSourceListing.objects.filter(source=self.source)
        if parsed.external_id:
            listing = listing_lookup.filter(
                source_listing_id=parsed.external_id
            ).select_related("job").first()
            if listing:
                return listing.job
            existing = Job.objects.filter(
                external_id=parsed.external_id,
                source=self.source.slug,
            ).first()
            if existing:
                return existing

        canonical_url = canonicalize_url(parsed.source_url or parsed.application_url)
        if canonical_url:
            existing_listing = JobSourceListing.objects.filter(
                canonical_url=canonical_url,
            ).select_related("job").first()
            if existing_listing:
                return existing_listing.job

        source_url = parsed.source_url or parsed.application_url
        existing_listing = listing_lookup.filter(
            source_url=source_url,
        ).select_related("job").first()
        if existing_listing:
            return existing_listing.job

        exact_duplicate = Job.objects.filter(
            title__iexact=Job.normalize_title(parsed.title),
            company_name__iexact=parsed.company_name.strip(),
            location__iexact=parsed.location.strip(),
            work_type=parsed.work_type,
            employment_type=parsed.employment_type,
            description=Job.clean_description(parsed.description),
        ).first()
        if exact_duplicate:
            return exact_duplicate

        return Job.objects.filter(
            source=self.source.slug,
            application_url__iexact=parsed.application_url,
        ).first()

    def _record_source_listing(self, job: Job, parsed: ParsedJob):
        source_url = parsed.source_url or parsed.application_url
        lookup = {"source": self.source}
        if parsed.external_id:
            lookup["source_listing_id"] = parsed.external_id
        else:
            lookup["canonical_url"] = canonicalize_url(source_url)
        listing, _ = JobSourceListing.objects.update_or_create(
            **lookup,
            defaults={
                "job": job,
                "source_listing_id": parsed.external_id or "",
                "source_url": source_url,
                "canonical_url": canonicalize_url(source_url),
                "application_url": parsed.application_url,
                "posted_at": parsed.posted_at,
                "expires_at": parsed.expires_at,
                "raw_payload": parsed.raw_payload or {},
                "is_active": True,
            },
        )
        return listing

    def _build_payload(self, parsed: ParsedJob) -> dict[str, Any]:
        return {
            "title": parsed.title,
            "company_name": parsed.company_name,
            "description": parsed.description,
            "location": parsed.location,
            "work_type": parsed.work_type,
            "employment_type": parsed.employment_type,
            "industry": parsed.industry,
            "country": parsed.country,
            "region": parsed.region,
            "min_years_experience": parsed.min_years_experience,
            "application_url": parsed.application_url,
            "source": self.source.slug,
            "external_id": parsed.external_id,
            "posted_at": parsed.posted_at,
            "expires_at": parsed.expires_at,
            "salary_min": parsed.salary_min,
            "salary_max": parsed.salary_max,
            "salary_currency": parsed.salary_currency,
            "salary_period": parsed.salary_period,
            "required_skills": parsed.required_skills,
            "preferred_skills": parsed.preferred_skills,
            "eligible_regions": parsed.eligible_regions,
            "experience_requirements": parsed.experience_requirements,
            "education_requirements": parsed.education_requirements,
            "responsibilities": parsed.responsibilities,
            "skills": parsed.skills,
            "is_active": True,
        }

    def _build_cross_source_payload(
        self,
        job: Job,
        parsed: ParsedJob,
    ) -> dict[str, Any]:
        payload = {}
        if not job.industry and parsed.industry:
            payload["industry"] = parsed.industry
        if not job.country and parsed.country:
            payload["country"] = parsed.country
        if not job.region and parsed.region:
            payload["region"] = parsed.region
        if not job.min_years_experience and parsed.min_years_experience:
            payload["min_years_experience"] = parsed.min_years_experience
        if job.salary_min is None and parsed.salary_min is not None:
            payload["salary_min"] = parsed.salary_min
        if job.salary_max is None and parsed.salary_max is not None:
            payload["salary_max"] = parsed.salary_max
        if not job.salary_currency and parsed.salary_currency:
            payload["salary_currency"] = parsed.salary_currency
        if not job.salary_period and parsed.salary_period:
            payload["salary_period"] = parsed.salary_period
        if not job.preferred_skills and parsed.preferred_skills:
            payload["preferred_skills"] = parsed.preferred_skills
        if not job.eligible_regions and parsed.eligible_regions:
            payload["eligible_regions"] = parsed.eligible_regions
        if not job.education_requirements and parsed.education_requirements:
            payload["education_requirements"] = parsed.education_requirements
        if not job.responsibilities and parsed.responsibilities:
            payload["responsibilities"] = parsed.responsibilities
        if not job.experience_requirements and parsed.experience_requirements:
            payload["experience_requirements"] = parsed.experience_requirements
        if parsed.expires_at and (
            job.expires_at is None or parsed.expires_at > job.expires_at
        ):
            payload["expires_at"] = parsed.expires_at
        if parsed.required_skills:
            payload["required_skills"] = list(
                dict.fromkeys([*job.required_skills, *parsed.required_skills])
            )
        payload["skills"] = list(
            dict.fromkeys(
                [*job.skills.values_list("name", flat=True), *parsed.skills]
            )
        )
        return payload

    def _sync_skill_names(
        self,
        job: Job,
        skill_names: list[str],
        *,
        merge: bool = True,
    ):
        existing_names = (
            list(job.skills.values_list("name", flat=True)) if merge else []
        )
        all_names = list(dict.fromkeys([*existing_names, *skill_names]))
        skill_objects = []
        for name in all_names:
            skill = Skill.objects.filter(name__iexact=name).first()
            if skill is None:
                slug = slugify(name)[:120]
                skill = Skill.objects.filter(slug=slug).first()
                if skill is None:
                    skill = Skill.objects.create(name=name, slug=slug)
            skill_objects.append(skill)
        job.skills.set(skill_objects)

    def _enrich_job_requirements(self, job: Job):
        requirements = self.intelligence_provider.extract_job_requirements(
            job.description
        )
        required_skills = [
            item["name"] for item in requirements["required_skills"]
        ]
        preferred_skills = [
            item["name"] for item in requirements["preferred_skills"]
        ]
        minimum_experience = requirements["minimum_experience"]
        if minimum_experience["years"] is not None:
            job.min_years_experience = minimum_experience["years"]
            job.experience_requirements = {
                **job.experience_requirements,
                "minimum_years": minimum_experience["years"],
                "minimum_years_evidence": minimum_experience["evidence"],
            }
        job.required_skills = list(
            dict.fromkeys([*job.required_skills, *required_skills])
        )
        job.preferred_skills = list(
            dict.fromkeys([*job.preferred_skills, *preferred_skills])
        )
        job.education_requirements = list(
            dict.fromkeys([
                *job.education_requirements,
                *[item["text"] for item in requirements["education_requirements"]],
            ])
        )
        job.responsibilities = list(
            dict.fromkeys([
                *job.responsibilities,
                *[item["text"] for item in requirements["responsibilities"]],
            ])
        )
        job.eligible_regions = list(
            dict.fromkeys([
                *job.eligible_regions,
                *[item["text"] for item in requirements["eligible_regions"]],
            ])
        )
        job.requirements_evidence = requirements
        job.intelligence_provider = getattr(
            self.intelligence_provider,
            "provider_name",
            self.intelligence_provider.__class__.__name__,
        )
        job.intelligence_updated_at = timezone.now()
        job.save()
        self._sync_skill_names(job, required_skills)

    def _deactivate_missing_listings(self, seen_listing_ids: set[int]):
        stale = JobSourceListing.objects.filter(
            source=self.source,
            is_active=True,
        )
        if seen_listing_ids:
            stale = stale.exclude(pk__in=seen_listing_ids)
        stale_job_ids = list(stale.values_list("job_id", flat=True).distinct())
        stale.update(is_active=False)
        for job_id in stale_job_ids:
            self._refresh_job_lifecycle(job_id)

    @classmethod
    def archive_expired_listings(cls, now=None) -> int:
        now = now or timezone.now()
        expired_job_ids = list(
            JobSourceListing.objects.filter(
                is_active=True,
                expires_at__lte=now,
            )
            .values_list("job_id", flat=True)
            .distinct()
        )
        expired_count = JobSourceListing.objects.filter(
            is_active=True,
            expires_at__lte=now,
        ).update(is_active=False)
        for job_id in expired_job_ids:
            cls._refresh_job_lifecycle(job_id)
        Job.objects.filter(
            is_active=True,
            source_listings__isnull=True,
            expires_at__lte=now,
        ).update(is_active=False)
        return expired_count

    @staticmethod
    def _refresh_job_lifecycle(job_id: int):
        now = timezone.now()
        listings = JobSourceListing.objects.filter(
            job_id=job_id,
            is_active=True,
        )
        expired = listings.filter(expires_at__lte=now)
        if expired.exists():
            expired.update(is_active=False)
            listings = listings.exclude(expires_at__lte=now)

        has_unbounded_listing = listings.filter(expires_at__isnull=True).exists()
        active_expirations = list(
            listings.exclude(expires_at__isnull=True)
            .values_list("expires_at", flat=True)
        )
        is_active = listings.exists()
        expires_at = (
            None
            if has_unbounded_listing
            else max(active_expirations, default=None)
        )
        Job.objects.filter(pk=job_id).update(
            is_active=is_active,
            expires_at=expires_at,
        )
