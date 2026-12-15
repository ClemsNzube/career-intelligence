from django.conf import settings
from django.db import models


class JobApplication(models.Model):
    class Status(models.TextChoices):
        SAVED = "saved", "Saved"
        APPLIED = "applied", "Applied"
        INTERVIEW = "interview", "Interview"
        OFFER = "offer", "Offer"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class PreparationStatus(models.TextChoices):
        SAVED = "saved", "Saved"
        PREPARING = "preparing", "Preparing"
        PREPARED = "prepared", "Prepared"
        APPROVED = "approved", "Approved"

    class SubmissionStatus(models.TextChoices):
        NOT_SUBMITTED = "not_submitted", "Not submitted"
        MANUAL_PENDING = "manual_pending", "Manual submission pending"
        EMAIL_PENDING = "email_pending", "Email submission pending"
        SUBMITTED = "submitted", "Submitted"
        FAILED = "failed", "Submission failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="job_applications",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="applications",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SAVED,
    )
    preparation_status = models.CharField(
        max_length=20,
        choices=PreparationStatus.choices,
        default=PreparationStatus.SAVED,
    )
    submission_status = models.CharField(
        max_length=20,
        choices=SubmissionStatus.choices,
        default=SubmissionStatus.NOT_SUBMITTED,
    )
    submission_method = models.CharField(max_length=20, blank=True)
    submission_approved_at = models.DateTimeField(null=True, blank=True)
    manual_submission_completed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    candidate_feedback = models.TextField(blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    follow_up_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "job"],
                name="unique_user_job_application",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.job} ({self.get_status_display()})"


class ApplicationAssessment(models.Model):
    class Recommendation(models.TextChoices):
        APPLY = "apply", "Apply"
        APPLY_WITH_CAUTION = "apply_with_caution", "Apply with caution"
        DO_NOT_APPLY = "do_not_apply", "Do not apply"
        NEED_MORE_INFORMATION = "need_more_information", "Need more information"

    application = models.OneToOneField(
        JobApplication,
        on_delete=models.CASCADE,
        related_name="assessment",
    )
    overall_suitability_score = models.PositiveSmallIntegerField(default=0)
    essential_requirement_coverage = models.JSONField(default=list, blank=True)
    relevant_experience = models.JSONField(default=list, blank=True)
    missing_qualifications = models.JSONField(default=list, blank=True)
    unavailable_information = models.JSONField(default=list, blank=True)
    potential_disqualifying_conditions = models.JSONField(default=list, blank=True)
    evidence = models.JSONField(default=list, blank=True)
    recommendation = models.CharField(
        max_length=30,
        choices=Recommendation.choices,
        default=Recommendation.NEED_MORE_INFORMATION,
    )
    explanation = models.TextField(blank=True)
    provider = models.CharField(max_length=32, blank=True)
    assessed_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assessed_at", "-pk"]

    def __str__(self):
        return f"{self.application_id}: {self.recommendation}"


class ApplicationDocument(models.Model):
    class Type(models.TextChoices):
        COVER_LETTER = "cover_letter", "Cover letter"
        APPLICATION_EMAIL = "application_email", "Application email"
        SCREENING_RESPONSE = "screening_response", "Screening-question response"
        EMPLOYER_ANSWER = "employer_answer", "Employer-specific application answer"
        CV_TAILORING = "cv_tailoring", "CV tailoring recommendations"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    application = models.ForeignKey(
        JobApplication,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    document_type = models.CharField(max_length=30, choices=Type.choices)
    content = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    version = models.PositiveIntegerField(default=1)
    provider = models.CharField(max_length=32, blank=True)
    evidence = models.JSONField(default=list, blank=True)
    generation_context = models.JSONField(default=dict, blank=True)
    edit_note = models.TextField(blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["document_type", "-version", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["application", "document_type", "version"],
                name="unique_application_document_version",
            )
        ]

    def __str__(self):
        return f"{self.application_id}: {self.document_type} v{self.version}"


class ApplicationSubmission(models.Model):
    class Method(models.TextChoices):
        EMAIL = "email", "Email"
        MANUAL = "manual", "Manual"
        EMPLOYER_PORTAL = "employer_portal", "Employer portal"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        SUBMITTED = "submitted", "Submitted"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    application = models.ForeignKey(
        JobApplication,
        on_delete=models.CASCADE,
        related_name="submissions",
    )
    method = models.CharField(max_length=20, choices=Method.choices)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    recipient = models.EmailField(blank=True)
    subject = models.CharField(max_length=500, blank=True)
    external_url = models.URLField(max_length=1000, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    confirmation_reference = models.CharField(max_length=255, blank=True)
    error_message = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.application_id}: {self.method} ({self.status})"
