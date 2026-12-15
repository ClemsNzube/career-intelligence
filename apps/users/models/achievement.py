from django.db import models

from .profile import CareerProfile


class Achievement(models.Model):
    career_profile = models.ForeignKey(
        CareerProfile,
        on_delete=models.CASCADE,
        related_name="achievements",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    outcome = models.TextField(blank=True)
    metric = models.CharField(max_length=255, blank=True)
    achieved_on = models.DateField(null=True, blank=True)
    experience = models.ForeignKey(
        "users.Experience",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="achievements",
    )
    project = models.ForeignKey(
        "users.Project",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="achievements",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-achieved_on", "title"]

    def __str__(self):
        return self.title
