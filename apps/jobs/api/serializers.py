from django.utils.text import slugify
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.jobs.models import Job, JobSourceListing
from apps.skills.models import Skill


@extend_schema_field({"type": "array", "items": {"type": "string"}})
class SkillNamesField(serializers.Field):
    def to_representation(self, value):
        if value is None:
            return []
        if hasattr(value, "all"):
            return [skill.name for skill in value.all()]
        if isinstance(value, (list, tuple)):
            return [str(item) for item in value]
        return [str(value)]

    def to_internal_value(self, data):
        if data is None:
            return []
        if isinstance(data, str):
            data = [data]
        if not isinstance(data, (list, tuple)):
            raise serializers.ValidationError("Skills must be a list of skill names.")

        cleaned = []
        for item in data:
            name = str(item).strip()
            if name:
                cleaned.append(name)
        return cleaned


class JobSourceListingSerializer(serializers.ModelSerializer):
    source = serializers.SlugRelatedField(read_only=True, slug_field="slug")

    class Meta:
        model = JobSourceListing
        fields = [
            "source",
            "source_listing_id",
            "source_url",
            "posted_at",
            "expires_at",
            "application_url",
            "is_active",
            "first_seen_at",
            "last_seen_at",
        ]
        read_only_fields = fields


class JobSerializer(serializers.ModelSerializer):
    skills = SkillNamesField(required=False, allow_null=True)
    required_skills = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    preferred_skills = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    eligible_regions = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    experience_requirements = serializers.DictField(required=False)
    education_requirements = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    responsibilities = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )
    source_listings = JobSourceListingSerializer(many=True, read_only=True)

    class Meta:
        model = Job
        extra_kwargs = {
            "source": {"required": False, "allow_blank": True},
            "required_skills": {"required": False},
            "preferred_skills": {"required": False},
            "eligible_regions": {"required": False},
            "experience_requirements": {"required": False},
            "education_requirements": {"required": False},
            "responsibilities": {"required": False},
        }
        fields = [
            "id",
            "title",
            "company_name",
            "description",
            "location",
            "work_type",
            "employment_type",
            "industry",
            "country",
            "region",
            "min_years_experience",
            "application_url",
            "source",
            "external_id",
            "posted_at",
            "expires_at",
            "salary_min",
            "salary_max",
            "salary_currency",
            "salary_period",
            "required_skills",
            "preferred_skills",
            "eligible_regions",
            "experience_requirements",
            "education_requirements",
            "responsibilities",
            "requirements_evidence",
            "intelligence_provider",
            "intelligence_updated_at",
            "is_active",
            "skills",
            "source_listings",
            "created_at",
            "updated_at",
            "is_expired",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "is_expired",
            "is_active",
            "requirements_evidence",
            "intelligence_provider",
            "intelligence_updated_at",
        ]

    def validate(self, attrs):
        for field_name in [
            "title",
            "company_name",
            "description",
            "location",
            "work_type",
            "employment_type",
            "application_url",
        ]:
            value = attrs.get(field_name)
            if isinstance(value, str) and not value.strip():
                raise serializers.ValidationError({field_name: "This field may not be blank."})

        for field_name in ["title", "company_name", "location", "source", "external_id", "application_url", "industry"]:
            value = attrs.get(field_name)
            if isinstance(value, str):
                attrs[field_name] = value.strip()

        if attrs.get("title"):
            attrs["title"] = Job.normalize_title(attrs["title"])

        if attrs.get("description"):
            attrs["description"] = Job.clean_description(attrs["description"])

        work_type_choices = dict(Job.WORK_TYPE_CHOICES)
        employment_type_choices = dict(Job.EMPLOYMENT_TYPE_CHOICES)

        if attrs.get("work_type") and attrs["work_type"] not in work_type_choices:
            raise serializers.ValidationError({"work_type": "Invalid work type."})

        if attrs.get("employment_type") and attrs["employment_type"] not in employment_type_choices:
            raise serializers.ValidationError({"employment_type": "Invalid employment type."})

        salary_min = attrs.get(
            "salary_min",
            self.instance.salary_min if self.instance is not None else None,
        )
        salary_max = attrs.get(
            "salary_max",
            self.instance.salary_max if self.instance is not None else None,
        )
        if salary_min is not None and salary_max is not None and salary_min > salary_max:
            raise serializers.ValidationError(
                {"salary_max": "Salary maximum must be greater than or equal to salary minimum."}
            )

        for field_name in (
            "required_skills",
            "preferred_skills",
            "eligible_regions",
            "education_requirements",
            "responsibilities",
        ):
            value = attrs.get(field_name)
            if value is not None and (
                not isinstance(value, list)
                or any(not isinstance(item, str) or not item.strip() for item in value)
            ):
                raise serializers.ValidationError(
                    {field_name: "Expected a list of non-empty strings."}
                )
        for field_name in ("experience_requirements",):
            value = attrs.get(field_name)
            if value is not None and not isinstance(value, dict):
                raise serializers.ValidationError({field_name: "Expected an object."})

        external_id = (attrs.get("external_id") or "").strip()
        if external_id:
            source = attrs.get(
                "source",
                self.instance.source if self.instance is not None else "",
            )
            queryset = Job.objects.filter(external_id=external_id, source=source)
            if self.instance:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError(
                    {
                        "external_id": (
                            "A job with this external identifier already exists "
                            "for this source."
                        )
                    }
                )

        title = (attrs.get("title") or "").strip()
        company_name = (attrs.get("company_name") or "").strip()
        application_url = (attrs.get("application_url") or "").strip()
        source = (attrs.get("source") or "").strip()

        if title and company_name and application_url:
            duplicate_exists = Job.objects.filter(
                title__iexact=title,
                company_name__iexact=company_name,
                application_url__iexact=application_url,
            )
            if self.instance:
                duplicate_exists = duplicate_exists.exclude(pk=self.instance.pk)
            if duplicate_exists.exists():
                raise serializers.ValidationError({"non_field_errors": ["A duplicate job already exists for this title, company, and application URL."]})

        if attrs.get("external_id") is not None and not str(attrs["external_id"]).strip():
            attrs["external_id"] = None

        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["is_expired"] = instance.is_expired
        return data

    def _sync_skills(self, job, skill_names):
        skill_objects = []

        for raw_name in skill_names or []:
            name = (raw_name or "").strip()
            if not name:
                continue

            skill = Skill.objects.filter(name__iexact=name).first()
            if not skill:
                skill = Skill.objects.create(name=name, slug=slugify(name)[:120])
            skill_objects.append(skill)

        job.skills.set(skill_objects)

    def create(self, validated_data):
        skill_names = validated_data.pop("skills", [])
        job = Job.objects.create(**validated_data)
        self._sync_skills(job, skill_names)
        return job

    def update(self, instance, validated_data):
        skill_names = validated_data.pop("skills", None)
        if (
            "description" in validated_data
            and validated_data["description"] != instance.description
        ):
            instance.requirements_evidence = {}
            instance.intelligence_provider = ""
            instance.intelligence_updated_at = None

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        if skill_names is not None:
            self._sync_skills(instance, skill_names)

        return instance
