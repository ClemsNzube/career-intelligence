from rest_framework import serializers

from apps.skills.models import Skill
from apps.users.models import (
    Achievement,
    CareerPreferences,
    CandidateSuggestion,
    CareerProfile,
    Certification,
    Education,
    Experience,
    Project,
)


class CareerProfileSerializer(serializers.ModelSerializer):
    preferred_locations = serializers.JSONField(required=False, allow_null=True, default=list)
    additional_skills = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    transferable_skills = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )

    class Meta:
        model = CareerProfile
        fields = [
            "id",
            "user",
            "related_name",
            "bio",
            "career_level",
            "year_of_experience",
            "additional_skills",
            "transferable_skills",
            "preferred_locations",
            "preferred_work_type",
            "skills",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user", "created_at", "updated_at"]

    def validate_preferred_locations(self, value):
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return value


class OwnerScopedCareerProfileMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        profile_field = self.fields.get("career_profile")
        if request and profile_field:
            if request.user.is_authenticated:
                profile_field.queryset = CareerProfile.objects.filter(user=request.user)
            else:
                profile_field.queryset = CareerProfile.objects.none()


class CareerPreferencesSerializer(
    OwnerScopedCareerProfileMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = CareerPreferences
        fields = [
            "id",
            "career_profile",
            "target_job_titles",
            "target_industries",
            "preferred_locations",
            "preferred_work_types",
            "min_years_of_experience",
            "max_years_of_experience",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class EducationSerializer(OwnerScopedCareerProfileMixin, serializers.ModelSerializer):
    class Meta:
        model = Education
        fields = [
            "id",
            "career_profile",
            "institution",
            "degree",
            "field_of_study",
            "start_date",
            "end_date",
            "currently_studying",
            "description",
            "qualification",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class ExperienceSerializer(OwnerScopedCareerProfileMixin, serializers.ModelSerializer):
    skills_used = serializers.PrimaryKeyRelatedField(many=True, queryset=Skill.objects.all(), required=False)
    responsibilities = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    technologies = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    outcomes = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )

    class Meta:
        model = Experience
        fields = [
            "id",
            "career_profile",
            "job_title",
            "company",
            "employment_type",
            "location",
            "start_date",
            "end_date",
            "currently_working",
            "description",
            "responsibilities",
            "technologies",
            "outcomes",
            "skills_used",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class CertificationSerializer(
    OwnerScopedCareerProfileMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = Certification
        fields = [
            "id",
            "career_profile",
            "name",
            "issuing_organization",
            "issue_date",
            "expiration_date",
            "credential_id",
            "credential_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class ProjectSerializer(OwnerScopedCareerProfileMixin, serializers.ModelSerializer):
    skills_used = serializers.PrimaryKeyRelatedField(many=True, queryset=Skill.objects.all(), required=False)
    technologies = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    outcomes = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )

    class Meta:
        model = Project
        fields = [
            "id",
            "career_profile",
            "name",
            "description",
            "role",
            "project_url",
            "repository_url",
            "start_date",
            "end_date",
            "technologies",
            "outcomes",
            "skills_used",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class AchievementSerializer(
    OwnerScopedCareerProfileMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = Achievement
        fields = [
            "id",
            "career_profile",
            "title",
            "description",
            "outcome",
            "metric",
            "achieved_on",
            "experience",
            "project",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        profile = attrs.get(
            "career_profile",
            self.instance.career_profile if self.instance else None,
        )
        for field in ("experience", "project"):
            record = attrs.get(field)
            if record and record.career_profile_id != profile.pk:
                raise serializers.ValidationError(
                    {field: "The linked record must belong to this career profile."}
                )
        return attrs


class CandidateSuggestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateSuggestion
        fields = [
            "id",
            "cv_document",
            "entity_type",
            "data",
            "evidence",
            "status",
            "reviewed_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "cv_document",
            "entity_type",
            "status",
            "reviewed_at",
            "created_at",
        ]

    def validate_data(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Suggestion data must be an object.")
        allowed_fields = {
            "experience": {
                "job_title",
                "company",
                "employment_type",
                "location",
                "start_date",
                "end_date",
                "currently_working",
                "description",
                "responsibilities",
                "technologies",
                "outcomes",
            },
            "education": {
                "institution",
                "degree",
                "qualification",
                "field_of_study",
                "start_date",
                "end_date",
                "currently_studying",
                "description",
            },
            "project": {
                "name",
                "role",
                "description",
                "project_url",
                "repository_url",
                "start_date",
                "end_date",
                "technologies",
                "outcomes",
            },
            "certification": {
                "name",
                "issuing_organization",
                "issue_date",
                "expiration_date",
                "credential_id",
                "credential_url",
            },
            "achievement": {
                "title",
                "description",
                "outcome",
                "metric",
                "achieved_on",
            },
            "skill": {"name"},
            "transferable_skill": {"name"},
            "career_level": {"value"},
        }
        entity_type = self.instance.entity_type if self.instance else None
        if entity_type and set(value) - allowed_fields.get(entity_type, set()):
            raise serializers.ValidationError(
                "Suggestion data contains unsupported fields."
            )
        for field in ("responsibilities", "technologies", "outcomes"):
            if field in value and not isinstance(value[field], list):
                raise serializers.ValidationError({field: "Expected a list."})
        return value

    def validate_evidence(self, value):
        if not isinstance(value, str) or not value.strip():
            raise serializers.ValidationError("Evidence must be a non-empty CV quote.")
        document = self.instance.cv_document
        if value.casefold() not in document.extracted_text.casefold():
            raise serializers.ValidationError(
                "Evidence must be copied from the original CV text."
            )
        return value.strip()

    def validate(self, attrs):
        if self.instance and self.instance.status != self.instance.Status.PENDING:
            raise serializers.ValidationError(
                {"status": "Only pending suggestions can be edited."}
            )
        data = attrs.get("data", self.instance.data if self.instance else {})
        evidence = attrs.get(
            "evidence",
            self.instance.evidence if self.instance else "",
        )
        document = self.instance.cv_document if self.instance else None
        if document is None:
            return attrs
        claims = {
            "experience": (
                "job_title",
                "title",
                "company",
                "employment_type",
                "location",
                "description",
                "start_date",
                "end_date",
            ),
            "education": (
                "institution",
                "degree",
                "qualification",
                "field_of_study",
                "description",
                "start_date",
                "end_date",
            ),
            "project": (
                "name",
                "role",
                "description",
                "project_url",
                "repository_url",
                "start_date",
                "end_date",
            ),
            "certification": (
                "name",
                "issuing_organization",
                "credential_id",
                "credential_url",
                "issue_date",
                "expiration_date",
            ),
            "achievement": (
                "title",
                "description",
                "outcome",
                "metric",
                "achieved_on",
            ),
            "skill": ("name",),
            "transferable_skill": ("name",),
            "career_level": ("value",),
        }.get(self.instance.entity_type, ())
        for field in claims:
            value = data.get(field)
            if value and (
                not isinstance(value, str)
                or value.casefold() not in evidence.casefold()
            ):
                raise serializers.ValidationError(
                    {"data": {field: "The claim must be supported by its CV evidence."}}
                )
        for field in ("responsibilities", "technologies", "outcomes"):
            for entry in data.get(field, []):
                if isinstance(entry, dict):
                    text = entry.get("text")
                    quote = entry.get("evidence")
                    if (
                        not isinstance(text, str)
                        or not isinstance(quote, str)
                        or text.casefold() not in quote.casefold()
                        or quote.casefold() not in document.extracted_text.casefold()
                    ):
                        raise serializers.ValidationError(
                            {"data": {field: "Each item needs matching CV evidence."}}
                        )
                elif not isinstance(entry, str) or entry.casefold() not in evidence.casefold():
                    raise serializers.ValidationError(
                        {"data": {field: "Each item needs matching CV evidence."}}
                    )
        return attrs
