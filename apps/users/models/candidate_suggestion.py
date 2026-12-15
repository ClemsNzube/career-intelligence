from django.db import models

from .cv_document import CVDocument


class CandidateSuggestion(models.Model):
    class EntityType(models.TextChoices):
        EXPERIENCE = "experience", "Work experience"
        EDUCATION = "education", "Education"
        PROJECT = "project", "Project"
        CERTIFICATION = "certification", "Certification"
        ACHIEVEMENT = "achievement", "Achievement"
        SKILL = "skill", "Technical skill"
        TRANSFERABLE_SKILL = "transferable_skill", "Transferable skill"
        CAREER_LEVEL = "career_level", "Career level"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    cv_document = models.ForeignKey(
        CVDocument,
        on_delete=models.CASCADE,
        related_name="suggestions",
    )
    entity_type = models.CharField(max_length=30, choices=EntityType.choices)
    data = models.JSONField(default=dict)
    evidence = models.TextField()
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["cv_document", "entity_type", "fingerprint"],
                name="unique_cv_candidate_suggestion",
            )
        ]

    def __str__(self):
        return f"{self.get_entity_type_display()} ({self.get_status_display()})"
