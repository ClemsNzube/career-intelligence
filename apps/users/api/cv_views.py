from mimetypes import guess_type

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiRequest, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.skills.models import Skill
from apps.users.api.cv_serializers import CVDocumentSerializer
from apps.users.api.serializers import CandidateSuggestionSerializer
from apps.users.models import CandidateSuggestion, CVDocument, CareerProfile
from apps.users.services.candidate_suggestions import review_candidate_suggestion


@extend_schema_view(
    post=extend_schema(
        request=OpenApiRequest(
            request={
                "type": "object",
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                },
                "required": ["file"],
            }
        ),
        responses={201: CVDocumentSerializer},
        summary="Upload a CV",
        description="Upload a PDF or DOCX file for local text extraction and candidate review.",
        tags=["Candidate CVs"],
    )
)
class CVDocumentListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = CVDocumentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return CVDocument.objects.none()
        return CVDocument.objects.filter(user=self.request.user)


class CVDocumentDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CVDocumentSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return CVDocument.objects.none()
        return CVDocument.objects.filter(user=self.request.user)

    def perform_destroy(self, instance):
        instance.delete()


class CVDocumentDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Download original CV",
        description="Download the original PDF or DOCX uploaded by the authenticated user.",
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
        tags=["Candidate CVs"],
    )
    def get(self, request, pk):
        document = get_object_or_404(CVDocument, pk=pk, user=request.user)
        content_type, _ = guess_type(document.original_filename)
        return FileResponse(
            document.file.open("rb"),
            as_attachment=True,
            filename=document.original_filename,
            content_type=content_type or "application/octet-stream",
        )


class CVDocumentApproveAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Approve reviewed CV extraction",
        description="Apply confirmed CV skills and summary to the user's career profile.",
        request=None,
        responses=CVDocumentSerializer,
        tags=["Candidate CVs"],
    )
    def post(self, request, pk):
        document = get_object_or_404(CVDocument, pk=pk, user=request.user)
        if document.status != CVDocument.Status.REVIEW:
            return Response(
                {"detail": "Only CVs awaiting review can be approved."},
                status=status.HTTP_409_CONFLICT,
            )

        extracted_data = document.extracted_data
        skill_names = extracted_data.get("skills", [])
        if not isinstance(skill_names, list) or not all(
            isinstance(name, str) for name in skill_names
        ):
            return Response(
                {"extracted_data": {"skills": "Skills must be a list of names."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            profile, _ = CareerProfile.objects.get_or_create(user=request.user)
            known_skills = []
            for name in skill_names:
                skill = Skill.objects.filter(name__iexact=name.strip()).first()
                if skill is not None and skill not in known_skills:
                    known_skills.append(skill)
            if known_skills:
                profile.skills.add(*known_skills)
            summary = extracted_data.get("summary", "")
            if (
                isinstance(summary, str)
                and summary.strip()
                and not profile.bio.strip()
            ):
                profile.bio = summary.strip()
                profile.save(update_fields=["bio", "updated_at"])

            document.status = CVDocument.Status.APPROVED
            document.reviewed_at = timezone.now()
            document.save(update_fields=["status", "reviewed_at", "updated_at"])
        return Response(CVDocumentSerializer(document).data)


class CVDocumentSuggestionListAPIView(generics.ListAPIView):
    serializer_class = CandidateSuggestionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return CandidateSuggestion.objects.none()
        get_object_or_404(
            CVDocument,
            pk=self.kwargs["pk"],
            user=self.request.user,
        )
        return CandidateSuggestion.objects.filter(
            cv_document_id=self.kwargs["pk"],
            cv_document__user=self.request.user,
        )


class CandidateSuggestionDetailAPIView(generics.RetrieveUpdateAPIView):
    serializer_class = CandidateSuggestionSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return CandidateSuggestion.objects.none()
        return CandidateSuggestion.objects.filter(
            cv_document__user=self.request.user,
        ).select_related("cv_document")


class CandidateSuggestionReviewAPIView(APIView):
    permission_classes = [IsAuthenticated]
    approve = True

    @extend_schema(
        summary="Approve or reject one candidate suggestion",
        description=(
            "Apply an approved suggestion to the authenticated user's career profile. "
            "Duplicate records are not created and existing records are never overwritten."
        ),
        request=None,
        responses=OpenApiTypes.OBJECT,
        tags=["Candidate CVs"],
    )
    def post(self, request, pk):
        suggestion = get_object_or_404(
            CandidateSuggestion.objects.select_related("cv_document"),
            pk=pk,
            cv_document__user=request.user,
        )
        duplicate = review_candidate_suggestion(
            suggestion,
            approve=self.approve,
        )
        return Response(
            {
                "suggestion": CandidateSuggestionSerializer(suggestion).data,
                "duplicate": duplicate,
            }
        )


class CandidateSuggestionApproveAPIView(CandidateSuggestionReviewAPIView):
    approve = True


class CandidateSuggestionRejectAPIView(CandidateSuggestionReviewAPIView):
    approve = False
