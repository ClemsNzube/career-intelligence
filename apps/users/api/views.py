from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.intelligence.normalization.profile_skills import classify_profile_skills
from apps.users.api.serializers import (
    AchievementSerializer,
    CareerPreferencesSerializer,
    CareerProfileSerializer,
    CertificationSerializer,
    EducationSerializer,
    ExperienceSerializer,
    ProjectSerializer,
)
from apps.users.models import (
    Achievement,
    CareerPreferences,
    CareerProfile,
    Certification,
    Education,
    Experience,
    Project,
)


class OwnerScopedProfileAPIView:
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return self.queryset.none()
        return self.queryset.filter(career_profile__user=self.request.user)


class CareerProfileListCreateAPIView(generics.ListCreateAPIView):
    queryset = CareerProfile.objects.all()
    serializer_class = CareerProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return self.queryset.none()
        return self.queryset.filter(user=self.request.user).order_by(
            "-created_at",
            "-pk",
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class CareerProfileDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = CareerProfile.objects.all()
    serializer_class = CareerProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return self.queryset.none()
        return self.queryset.filter(user=self.request.user).order_by(
            "-created_at",
            "-pk",
        )


class CareerProfileSkillSuggestionsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Suggest skills from profile evidence",
        description="Return uncertain skill mentions for review without linking them automatically.",
        responses=OpenApiTypes.OBJECT,
        tags=["Profiles"],
    )
    def get(self, request, pk, *args, **kwargs):
        if not request.user.is_authenticated:
            return Response({"detail": "Not found."}, status=404)
        profile = get_object_or_404(
            CareerProfile.objects.prefetch_related(
                "skills",
                "work_experiences__skills_used",
                "projects__skills_used",
            ),
            pk=pk,
            user=request.user,
        )
        _, suggestions = classify_profile_skills(profile)
        return Response(
            {
                "profile": profile.pk,
                "suggestions": [
                    {"id": skill.pk, "name": skill.name, "reason": reason}
                    for skill, reason in suggestions
                ],
            }
        )


class CareerPreferencesListCreateAPIView(generics.ListCreateAPIView):
    queryset = CareerPreferences.objects.all()
    serializer_class = CareerPreferencesSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return self.queryset.none()
        return self.queryset.filter(career_profile__user=self.request.user)


class CareerPreferencesDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = CareerPreferences.objects.all()
    serializer_class = CareerPreferencesSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return self.queryset.none()
        return self.queryset.filter(career_profile__user=self.request.user)


class EducationListCreateAPIView(OwnerScopedProfileAPIView, generics.ListCreateAPIView):
    queryset = Education.objects.all()
    serializer_class = EducationSerializer


class EducationDetailAPIView(
    OwnerScopedProfileAPIView,
    generics.RetrieveUpdateDestroyAPIView,
):
    queryset = Education.objects.all()
    serializer_class = EducationSerializer


class ExperienceListCreateAPIView(OwnerScopedProfileAPIView, generics.ListCreateAPIView):
    queryset = Experience.objects.all()
    serializer_class = ExperienceSerializer


class ExperienceDetailAPIView(
    OwnerScopedProfileAPIView,
    generics.RetrieveUpdateDestroyAPIView,
):
    queryset = Experience.objects.all()
    serializer_class = ExperienceSerializer


class CertificationListCreateAPIView(
    OwnerScopedProfileAPIView,
    generics.ListCreateAPIView,
):
    queryset = Certification.objects.all()
    serializer_class = CertificationSerializer


class CertificationDetailAPIView(
    OwnerScopedProfileAPIView,
    generics.RetrieveUpdateDestroyAPIView,
):
    queryset = Certification.objects.all()
    serializer_class = CertificationSerializer


class ProjectListCreateAPIView(OwnerScopedProfileAPIView, generics.ListCreateAPIView):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer


class ProjectDetailAPIView(
    OwnerScopedProfileAPIView,
    generics.RetrieveUpdateDestroyAPIView,
):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer


class AchievementListCreateAPIView(
    OwnerScopedProfileAPIView,
    generics.ListCreateAPIView,
):
    queryset = Achievement.objects.all()
    serializer_class = AchievementSerializer


class AchievementDetailAPIView(
    OwnerScopedProfileAPIView,
    generics.RetrieveUpdateDestroyAPIView,
):
    queryset = Achievement.objects.all()
    serializer_class = AchievementSerializer
