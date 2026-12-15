import re
from html import unescape

from django.db import models
from django.utils import timezone

from apps.skills.models import Skill


class JobSource(models.Model):
    name = models.CharField(max_length=255, unique=True)
    slug = models.SlugField(max_length=120, unique=True)
    base_url = models.URLField(max_length=500, blank=True)
    connector = models.CharField(max_length=40, blank=True)
    configuration = models.JSONField(default=dict, blank=True)
    search_keywords = models.JSONField(default=list, blank=True)
    target_countries = models.JSONField(default=list, blank=True)
    target_locations = models.JSONField(default=list, blank=True)
    remote_only = models.BooleanField(default=False)
    employment_types = models.JSONField(default=list, blank=True)
    poll_interval_minutes = models.PositiveIntegerField(default=240)
    next_fetch_at = models.DateTimeField(null=True, blank=True)
    last_successful_sync = models.DateTimeField(null=True, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class JobSourceRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        PARTIAL = "partial", "Partial"
        FAILED = "failed", "Failed"

    source = models.ForeignKey(
        JobSource,
        on_delete=models.CASCADE,
        related_name="runs",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RUNNING,
    )
    started_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    attempt_count = models.PositiveSmallIntegerField(default=1)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at", "-pk"]

    def __str__(self):
        return f"{self.source.slug}: {self.status}"


class Job(models.Model):
    WORK_TYPE_CHOICES = [
        ("remote", "Remote"),
        ("onsite", "Onsite"),
        ("hybrid", "Hybrid"),
        ("unspecified", "Unspecified"),
    ]
    EMPLOYMENT_TYPE_CHOICES = [
        ("full_time", "Full-time"),
        ("part_time", "Part-time"),
        ("contract", "Contract"),
        ("internship", "Internship"),
        ("freelance", "Freelance"),
        ("temporary", "Temporary"),
        ("unspecified", "Unspecified"),
    ]
    title = models.CharField(max_length=255)
    company_name = models.CharField(max_length=255)
    description = models.TextField()
    location = models.CharField(max_length=255)
    work_type = models.CharField(max_length=20, choices=WORK_TYPE_CHOICES)
    employment_type = models.CharField(max_length=20, choices=EMPLOYMENT_TYPE_CHOICES)
    industry = models.CharField(max_length=255, blank=True, default="")
    country = models.CharField(max_length=2, blank=True)
    region = models.CharField(max_length=255, blank=True)
    min_years_experience = models.PositiveIntegerField(default=0)
    application_url = models.URLField(max_length=500)
    source = models.CharField(max_length=255, blank=True)
    external_id = models.CharField(max_length=255, blank=True, null=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    salary_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_currency = models.CharField(max_length=3, blank=True)
    salary_period = models.CharField(max_length=20, blank=True)
    required_skills = models.JSONField(default=list, blank=True)
    preferred_skills = models.JSONField(default=list, blank=True)
    eligible_regions = models.JSONField(default=list, blank=True)
    experience_requirements = models.JSONField(default=dict, blank=True)
    education_requirements = models.JSONField(default=list, blank=True)
    responsibilities = models.JSONField(default=list, blank=True)
    requirements_evidence = models.JSONField(default=dict, blank=True)
    intelligence_provider = models.CharField(max_length=32, blank=True)
    intelligence_updated_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    skills = models.ManyToManyField(Skill, related_name='jobs', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"],
                condition=models.Q(external_id__isnull=False),
                name="unique_source_job_external_id",
            ),
        ]

    @staticmethod
    def normalize_title(value):
        text = re.sub(r"\s+", " ", (value or "").strip())
        if not text:
            return text

        tokens = text.split()
        normalized_tokens = []
        for token in tokens:
            lowercase = token.lower()
            if lowercase in {"ai", "api", "aws", "ci", "cd", "cto", "devops", "etl", "gcp", "ml", "sql", "ui", "ux"}:
                normalized_tokens.append(token.upper() if lowercase in {"ai", "api", "aws", "ci", "cd", "gcp", "ml", "sql", "ui", "ux"} else token.capitalize())
            else:
                normalized_tokens.append(token.capitalize())
        return " ".join(normalized_tokens)

    @staticmethod
    def clean_description(value):
        text = unescape(value or "")
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @property
    def is_expired(self) -> bool:
        return (
            not self.is_active
            or (self.expires_at is not None and self.expires_at <= timezone.now())
        )

    def save(self, *args, **kwargs):
        if self.title:
            self.title = self.normalize_title(self.title)
        if self.description:
            self.description = self.clean_description(self.description)
        if self.application_url:
            self.application_url = self.application_url.strip()
        if self.source:
            self.source = self.source.strip()
        if self.external_id is not None:
            self.external_id = self.external_id.strip() or None
        if self.location:
            self.location = self.location.strip()
        if self.company_name:
            self.company_name = self.company_name.strip()

        return super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class JobSourceListing(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="source_listings")
    source = models.ForeignKey(
        JobSource,
        on_delete=models.CASCADE,
        related_name="job_listings",
    )
    source_listing_id = models.CharField(max_length=255, blank=True)
    source_url = models.URLField(max_length=1000, blank=True)
    canonical_url = models.URLField(max_length=1000, blank=True, db_index=True)
    application_url = models.URLField(max_length=1000, blank=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_listing_id"],
                condition=~models.Q(source_listing_id=""),
                name="unique_source_listing_id",
            ),
        ]
        ordering = ["-last_seen_at", "-pk"]

    def __str__(self):
        return f"{self.source.slug}: {self.source_listing_id or self.source_url}"


class JobIngestionLog(models.Model):
    STATUS_CHOICES = [
        ("created", "Created"),
        ("updated", "Updated"),
        ("failed", "Failed"),
        ("skipped", "Skipped"),
    ]

    source = models.ForeignKey(JobSource, on_delete=models.SET_NULL, null=True, blank=True, related_name="logs")
    run = models.ForeignKey(
        JobSourceRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logs",
    )
    job = models.ForeignKey(Job, on_delete=models.SET_NULL, null=True, blank=True, related_name="ingestion_logs")
    external_id = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="created")
    payload = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.source} - {self.status} - {self.external_id or 'unknown'}"