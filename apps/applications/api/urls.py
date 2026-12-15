from django.urls import path

from apps.applications.api.views import (
    ApplicationAssessmentView,
    ApplicationDashboardView,
    ApplicationDocumentActionView,
    ApplicationDocumentDetailView,
    ApplicationDocumentListCreateView,
    ApplicationEmailSubmissionView,
    ApplicationFollowUpsView,
    ApplicationManualSubmissionView,
    ApplicationSubmissionListView,
    ApplicationStatsView,
    JobApplicationDetailAPIView,
    JobApplicationListCreateAPIView,
)

urlpatterns = [
    path("", JobApplicationListCreateAPIView.as_view(), name="application-list"),
    path("stats/", ApplicationStatsView.as_view(), name="application-stats"),
    path("dashboard/", ApplicationDashboardView.as_view(), name="application-dashboard"),
    path(
        "follow-ups/",
        ApplicationFollowUpsView.as_view(),
        name="application-follow-ups",
    ),
    path(
        "<int:pk>/assessment/",
        ApplicationAssessmentView.as_view(),
        name="application-assessment",
    ),
    path(
        "<int:pk>/documents/",
        ApplicationDocumentListCreateView.as_view(),
        name="application-documents",
    ),
    path(
        "documents/<int:pk>/",
        ApplicationDocumentDetailView.as_view(),
        name="application-document-detail",
    ),
    path(
        "documents/<int:pk>/<str:action>/",
        ApplicationDocumentActionView.as_view(),
        name="application-document-action",
    ),
    path(
        "<int:pk>/submit-email/",
        ApplicationEmailSubmissionView.as_view(),
        name="application-submit-email",
    ),
    path(
        "<int:pk>/submit-manual/",
        ApplicationManualSubmissionView.as_view(),
        name="application-submit-manual",
    ),
    path(
        "submissions/",
        ApplicationSubmissionListView.as_view(),
        name="application-submissions",
    ),
    path(
        "<int:pk>/",
        JobApplicationDetailAPIView.as_view(),
        name="application-detail",
    ),
]
