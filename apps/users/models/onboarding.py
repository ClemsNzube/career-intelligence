from django.conf import settings
from django.db import models

from .cv_document import CVDocument


class OnboardingSession(models.Model):
    class Mode(models.TextChoices):
        RESUME = "resume", "Use an existing CV"
        GUIDED = "guided", "Build a CV with the assistant"

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        INTERVIEW = "interview", "Career interview"
        INTERVIEW_READY = "interview_ready", "Ready to draft CV"
        DRAFT_REVIEW = "draft_review", "CV draft review"
        RESUME_REVIEW = "resume_review", "Uploaded CV review"
        COMPLETED = "completed", "Completed"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="onboarding_session",
    )
    mode = models.CharField(max_length=20, choices=Mode.choices)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )
    candidate_name = models.CharField(max_length=255, blank=True)
    target_roles = models.JSONField(default=list, blank=True)
    preferred_locations = models.JSONField(default=list, blank=True)
    preferred_work_type = models.CharField(max_length=20, blank=True)
    messages = models.JSONField(default=list, blank=True)
    intake_data = models.JSONField(default=dict, blank=True)
    cv_draft = models.JSONField(default=dict, blank=True)
    draft_reviewed = models.BooleanField(default=False)
    cv_document = models.ForeignKey(
        CVDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarding_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} onboarding ({self.status})"
