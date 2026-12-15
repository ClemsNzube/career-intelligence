from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework import serializers
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.generics import RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.applications.api.serializers import (
    ApplicationAssessmentSerializer,
    ApplicationDocumentSerializer,
    ApplicationSubmissionSerializer,
    ApplicationDashboardSerializer,
    ApplicationStatsSerializer,
    JobApplicationSerializer,
)
from apps.applications.models import (
    ApplicationAssessment,
    ApplicationDocument,
    ApplicationSubmission,
    JobApplication,
)
from apps.applications.services import (
    generate_application_document,
    prepare_application,
    submit_application_email,
)
from apps.intelligence.ai.providers import get_intelligence_provider
from apps.intelligence.ai.providers.base import (
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderUnavailableError,
)


ACTIVE_FOLLOW_UP_STATUSES = (
    JobApplication.Status.SAVED,
    JobApplication.Status.APPLIED,
    JobApplication.Status.INTERVIEW,
    JobApplication.Status.OFFER,
)


def _application_stats(user):
    return JobApplication.objects.filter(user=user).aggregate(
        total=Count("id"),
        saved=Count("id", filter=Q(status=JobApplication.Status.SAVED)),
        applied=Count("id", filter=Q(status=JobApplication.Status.APPLIED)),
        interview=Count("id", filter=Q(status=JobApplication.Status.INTERVIEW)),
        offer=Count("id", filter=Q(status=JobApplication.Status.OFFER)),
        rejected=Count("id", filter=Q(status=JobApplication.Status.REJECTED)),
        withdrawn=Count("id", filter=Q(status=JobApplication.Status.WITHDRAWN)),
    )


def _user_applications(user):
    return (
        JobApplication.objects.filter(user=user)
        .select_related("job")
        .prefetch_related("job__skills", "job__source_listings__source")
    )


class JobApplicationListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = JobApplicationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            JobApplication.objects.filter(user=self.request.user)
            .select_related("job")
            .prefetch_related("job__skills", "job__source_listings__source")
            .order_by("-updated_at", "-pk")
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class JobApplicationDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = JobApplicationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            JobApplication.objects.filter(user=self.request.user)
            .select_related("job")
            .prefetch_related("job__skills", "job__source_listings__source")
        )


class ApplicationAssessmentView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Assess application suitability",
        description=(
            "Evaluate an owned application against the approved candidate profile "
            "and structured job requirements."
        ),
        responses=ApplicationAssessmentSerializer,
        tags=["Applications"],
    )
    def get(self, request, pk):
        application = JobApplication.objects.filter(
            user=request.user,
            pk=pk,
        ).select_related("job").first()
        if application is None:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)
        assessment = getattr(application, "assessment", None)
        if assessment is None:
            return Response(
                {"detail": "No suitability assessment exists."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(ApplicationAssessmentSerializer(assessment).data)

    @extend_schema(
        summary="Generate application suitability assessment",
        request=None,
        responses=ApplicationAssessmentSerializer,
        tags=["Applications"],
    )
    def post(self, request, pk):
        application = JobApplication.objects.filter(
            user=request.user,
            pk=pk,
        ).select_related("job").first()
        if application is None:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            provider = get_intelligence_provider()
            data = prepare_application(application, provider)
            assessment, _ = ApplicationAssessment.objects.update_or_create(
                application=application,
                defaults={
                    "overall_suitability_score": data["overall_suitability_score"],
                    "essential_requirement_coverage": data["essential_requirement_coverage"],
                    "relevant_experience": data["relevant_experience"],
                    "missing_qualifications": data["missing_qualifications"],
                    "unavailable_information": data["unavailable_information"],
                    "potential_disqualifying_conditions": data[
                        "potential_disqualifying_conditions"
                    ],
                    "evidence": data["evidence"],
                    "recommendation": data["recommendation"],
                    "explanation": data["explanation"],
                    "provider": getattr(provider, "provider_name", provider.__class__.__name__),
                },
            )
            application.preparation_status = (
                JobApplication.PreparationStatus.PREPARED
            )
            application.save(
                update_fields=["preparation_status", "updated_at"]
            )
        except AIProviderConfigurationError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AIProviderUnavailableError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AIProviderError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            ApplicationAssessmentSerializer(assessment).data,
            status=status.HTTP_200_OK,
        )


class ApplicationDocumentListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List application documents",
        responses=ApplicationDocumentSerializer(many=True),
        tags=["Applications"],
    )
    def get(self, request, pk):
        application = JobApplication.objects.filter(
            user=request.user,
            pk=pk,
        ).first()
        if application is None:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)
        documents = application.documents.all()
        return Response(ApplicationDocumentSerializer(documents, many=True).data)

    @extend_schema(
        summary="Generate an application document",
        request=ApplicationDocumentSerializer,
        responses=ApplicationDocumentSerializer,
        tags=["Applications"],
    )
    def post(self, request, pk):
        application = JobApplication.objects.filter(
            user=request.user,
            pk=pk,
        ).select_related("job").first()
        if application is None:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)
        document_type = str(request.data.get("document_type") or "").strip()
        valid_types = {choice[0] for choice in ApplicationDocument.Type.choices}
        if document_type not in valid_types:
            return Response(
                {"detail": "Invalid document_type."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        instructions = str(request.data.get("instructions") or "")[:4_000]
        questions = request.data.get("questions") or []
        if not isinstance(questions, list) or any(
            not isinstance(question, str) for question in questions
        ):
            return Response(
                {"detail": "questions must be a list of strings."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            provider = get_intelligence_provider()
            data = generate_application_document(
                application,
                provider=provider,
                document_type=document_type,
                instructions=instructions,
                questions=questions,
            )
            latest_version = (
                application.documents.filter(document_type=document_type)
                .order_by("-version")
                .values_list("version", flat=True)
                .first()
                or 0
            )
            document = ApplicationDocument.objects.create(
                application=application,
                document_type=document_type,
                content=data["content"],
                status=ApplicationDocument.Status.DRAFT,
                version=latest_version + 1,
                provider=getattr(
                    provider,
                    "provider_name",
                    provider.__class__.__name__,
                ),
                evidence=data["claims"],
                generation_context={
                    "instructions": instructions,
                    "questions": questions,
                    "employer_answers": data["employer_answers"],
                },
            )
            application.preparation_status = (
                JobApplication.PreparationStatus.PREPARED
            )
            application.save(
                update_fields=["preparation_status", "updated_at"]
            )
        except AIProviderConfigurationError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AIProviderUnavailableError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AIProviderError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            ApplicationDocumentSerializer(document).data,
            status=status.HTTP_201_CREATED,
        )


class ApplicationDocumentDetailView(RetrieveUpdateAPIView):
    serializer_class = ApplicationDocumentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ApplicationDocument.objects.filter(
            application__user=self.request.user
        ).select_related("application")

    def perform_update(self, serializer):
        original = self.get_object()
        if original.status == ApplicationDocument.Status.APPROVED:
            raise serializers.ValidationError(
                {"detail": "Approved documents must not be edited in place."}
            )
        data = serializer.validated_data
        latest_version = (
            original.application.documents.filter(
                document_type=original.document_type
            )
            .order_by("-version")
            .values_list("version", flat=True)
            .first()
            or original.version
        )
        with transaction.atomic():
            edited = ApplicationDocument.objects.create(
                application=original.application,
                document_type=original.document_type,
                content=data.get("content", original.content),
                status=ApplicationDocument.Status.DRAFT,
                version=latest_version + 1,
                provider=original.provider,
                evidence=original.evidence,
                generation_context=original.generation_context,
                edit_note=str(data.get("edit_note") or "")[:4_000],
            )
        serializer.instance = edited


class ApplicationDocumentActionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Approve or reject an application document",
        request=OpenApiTypes.OBJECT,
        responses=ApplicationDocumentSerializer,
        tags=["Applications"],
    )
    def post(self, request, pk, action):
        document = ApplicationDocument.objects.filter(
            application__user=request.user,
            pk=pk,
        ).select_related("application").first()
        if document is None:
            return Response({"detail": "Document not found."}, status=status.HTTP_404_NOT_FOUND)
        now = timezone.now()
        if action == "approve":
            document.status = ApplicationDocument.Status.APPROVED
            document.approved_at = now
            document.rejected_at = None
            document.save(
                update_fields=[
                    "status",
                    "approved_at",
                    "rejected_at",
                    "updated_at",
                ]
            )
            document.application.preparation_status = (
                JobApplication.PreparationStatus.APPROVED
            )
            document.application.save(
                update_fields=["preparation_status", "updated_at"]
            )
        elif action == "reject":
            document.status = ApplicationDocument.Status.REJECTED
            document.rejected_at = now
            document.approved_at = None
            document.edit_note = str(request.data.get("reason") or "")[:4_000]
            document.save(
                update_fields=[
                    "status",
                    "rejected_at",
                    "approved_at",
                    "edit_note",
                    "updated_at",
                ]
            )
        else:
            return Response(
                {"detail": "Invalid document action."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(ApplicationDocumentSerializer(document).data)


class ApplicationEmailSubmissionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Submit an approved application document by email",
        request=OpenApiTypes.OBJECT,
        responses=ApplicationSubmissionSerializer,
        tags=["Applications"],
    )
    def post(self, request, pk):
        application = JobApplication.objects.filter(
            user=request.user,
            pk=pk,
        ).first()
        if application is None:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)
        document_id = request.data.get("document_id")
        try:
            document = application.documents.get(pk=document_id)
        except (ApplicationDocument.DoesNotExist, TypeError, ValueError):
            return Response(
                {"detail": "Approved document not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        confirmed = request.data.get("confirmed") is True
        recipient = str(request.data.get("recipient") or "").strip()
        subject = str(request.data.get("subject") or "").strip()[:500]
        try:
            submission = submit_application_email(
                application,
                document=document,
                recipient=recipient,
                subject=subject,
                confirmed=confirmed,
            )
        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            ApplicationSubmissionSerializer(submission).data,
            status=status.HTTP_200_OK,
        )


class ApplicationManualSubmissionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Record completion of a manual application submission",
        request=OpenApiTypes.OBJECT,
        responses=ApplicationSubmissionSerializer,
        tags=["Applications"],
    )
    def post(self, request, pk):
        application = JobApplication.objects.filter(
            user=request.user,
            pk=pk,
        ).first()
        if application is None:
            return Response({"detail": "Application not found."}, status=status.HTTP_404_NOT_FOUND)
        if request.data.get("confirmed") is not True:
            return Response(
                {"detail": "Explicit approval is required before recording submission."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        now = timezone.now()
        submission = ApplicationSubmission.objects.create(
            application=application,
            method=ApplicationSubmission.Method.MANUAL,
            status=ApplicationSubmission.Status.SUBMITTED,
            external_url=application.job.application_url,
            approved_at=now,
            submitted_at=now,
            confirmation_reference=str(
                request.data.get("confirmation_reference") or ""
            ).strip()[:255],
            metadata={
                "candidate_confirmed": True,
                "submission_url": application.job.application_url,
            },
        )
        application.submission_status = (
            JobApplication.SubmissionStatus.SUBMITTED
        )
        application.submission_method = "manual"
        application.submission_approved_at = now
        application.manual_submission_completed_at = now
        application.status = JobApplication.Status.APPLIED
        application.applied_at = now
        application.save(
            update_fields=[
                "submission_status",
                "submission_method",
                "submission_approved_at",
                "manual_submission_completed_at",
                "status",
                "applied_at",
                "updated_at",
            ]
        )
        return Response(
            ApplicationSubmissionSerializer(submission).data,
            status=status.HTTP_201_CREATED,
        )


class ApplicationSubmissionListView(ListAPIView):
    serializer_class = ApplicationSubmissionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ApplicationSubmission.objects.filter(
            application__user=self.request.user
        ).select_related("application")


class ApplicationStatsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get application statistics",
        description="Return status counts for the authenticated user's tracked jobs.",
        responses=ApplicationStatsSerializer,
        tags=["Applications"],
    )
    def get(self, request):
        return Response(_application_stats(request.user))


class ApplicationFollowUpsView(ListAPIView):
    serializer_class = JobApplicationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            JobApplication.objects.filter(
                user=self.request.user,
                follow_up_at__date__lte=timezone.localdate(),
                status__in=ACTIVE_FOLLOW_UP_STATUSES,
            )
            .select_related("job")
            .prefetch_related("job__skills", "job__source_listings__source")
            .order_by("follow_up_at", "pk")
        )


class ApplicationDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get application dashboard",
        description=(
            "Return status counts, up to five soonest scheduled follow-ups, "
            "and the ten most recently updated applications for the authenticated user."
        ),
        responses=ApplicationDashboardSerializer,
        tags=["Applications"],
    )
    def get(self, request):
        applications = _user_applications(request.user)
        follow_ups = applications.filter(
            follow_up_at__isnull=False,
            status__in=ACTIVE_FOLLOW_UP_STATUSES,
        ).order_by("follow_up_at", "pk")[:5]
        recent_applications = applications.order_by("-updated_at", "-pk")[:10]
        serializer_context = {"request": request}

        return Response(
            {
                "stats": _application_stats(request.user),
                "follow_ups": JobApplicationSerializer(
                    follow_ups,
                    many=True,
                    context=serializer_context,
                ).data,
                "applications": JobApplicationSerializer(
                    recent_applications,
                    many=True,
                    context=serializer_context,
                ).data,
            }
        )
