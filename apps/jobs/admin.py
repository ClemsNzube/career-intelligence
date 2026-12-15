from django.contrib import admin

from .models import Job, JobSource, JobSourceRun


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "company_name",
        "work_type",
        "employment_type",
        "posted_at",
    )

    list_filter = (
        "work_type",
        "employment_type",
    )

    search_fields = (
        "title",
        "company_name",
        "description",
    )

    filter_horizontal = ("skills",)


@admin.register(JobSource)
class JobSourceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "slug",
        "connector",
        "enabled",
        "poll_interval_minutes",
        "remote_only",
        "search_keywords",
        "target_countries",
        "target_locations",
        "next_fetch_at",
        "last_successful_sync",
    )
    list_filter = ("connector", "enabled")
    search_fields = ("name", "slug")


@admin.register(JobSourceRun)
class JobSourceRunAdmin(admin.ModelAdmin):
    list_display = (
        "source",
        "status",
        "started_at",
        "completed_at",
        "attempt_count",
        "created_count",
        "updated_count",
        "failed_count",
    )
    list_filter = ("status", "source")
    readonly_fields = (
        "source",
        "status",
        "started_at",
        "completed_at",
        "attempt_count",
        "created_count",
        "updated_count",
        "failed_count",
        "error_message",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False