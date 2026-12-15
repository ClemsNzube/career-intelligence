from django.contrib import admin

from .models import (
    ApplicationAssessment,
    ApplicationDocument,
    ApplicationSubmission,
    JobApplication,
)


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "job",
        "status",
        "preparation_status",
        "submission_status",
        "updated_at",
    )
    list_filter = ("status", "preparation_status", "submission_status")


@admin.register(ApplicationAssessment)
class ApplicationAssessmentAdmin(admin.ModelAdmin):
    list_display = (
        "application",
        "overall_suitability_score",
        "recommendation",
        "provider",
        "assessed_at",
    )
    list_filter = ("recommendation", "provider")


@admin.register(ApplicationDocument)
class ApplicationDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "application",
        "document_type",
        "status",
        "version",
        "provider",
        "updated_at",
    )
    list_filter = ("document_type", "status", "provider")


@admin.register(ApplicationSubmission)
class ApplicationSubmissionAdmin(admin.ModelAdmin):
    list_display = (
        "application",
        "method",
        "status",
        "recipient",
        "submitted_at",
    )
    list_filter = ("method", "status")
