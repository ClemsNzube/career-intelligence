from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from docx import Document
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.intelligence.ai.providers import get_intelligence_provider
from apps.intelligence.ai.providers.base import (
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderUnavailableError,
)
from apps.skills.models import Skill
from apps.users.models import (
    CVDocument,
    CareerPreferences,
    CareerProfile,
    Certification,
    Education,
    Experience,
    OnboardingSession,
    Project,
)


class OnboardingStartSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=OnboardingSession.Mode.choices)
    candidate_name = serializers.CharField(max_length=255, allow_blank=True)
    target_roles = serializers.ListField(
        child=serializers.CharField(max_length=100, allow_blank=False),
        allow_empty=False,
        max_length=10,
    )
    preferred_locations = serializers.ListField(
        child=serializers.CharField(max_length=120, allow_blank=False),
        allow_empty=True,
        max_length=10,
    )
    preferred_work_type = serializers.ChoiceField(
        choices=["", "remote", "hybrid", "onsite"],
        allow_blank=True,
    )


class OnboardingMessageSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=2_000, allow_blank=False)


class OnboardingExperienceSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    company = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    start_date = serializers.CharField(max_length=50, allow_blank=True, required=False, default="")
    end_date = serializers.CharField(max_length=50, allow_blank=True, required=False, default="")
    responsibilities = serializers.CharField(max_length=2_000, allow_blank=True, required=False, default="")
    achievements = serializers.CharField(max_length=1_000, allow_blank=True, required=False, default="")

    def validate(self, attrs):
        if not attrs.get("title", "").strip() and not attrs.get("company", "").strip():
            raise serializers.ValidationError(
                "Each experience needs a role title or organization."
            )
        return attrs


class OnboardingEducationSerializer(serializers.Serializer):
    qualification = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    institution = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    field_of_study = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    graduation_year = serializers.CharField(max_length=30, allow_blank=True, required=False, default="")

    def validate(self, attrs):
        if not attrs.get("qualification", "").strip() and not attrs.get("institution", "").strip():
            raise serializers.ValidationError(
                "Each education entry needs a qualification or institution."
            )
        return attrs


class OnboardingProjectSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, allow_blank=False)
    role = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    description = serializers.CharField(max_length=1_500, allow_blank=False)


class OnboardingIntakeSerializer(serializers.Serializer):
    years_experience = serializers.IntegerField(
        min_value=0,
        max_value=60,
        allow_null=True,
        required=False,
        default=None,
    )
    introduction = serializers.CharField(
        max_length=1_500,
        allow_blank=True,
        required=False,
        default="",
    )
    experiences = OnboardingExperienceSerializer(many=True, max_length=10)
    education = OnboardingEducationSerializer(many=True, max_length=10)
    technical_skills = serializers.ListField(
        child=serializers.CharField(max_length=100, allow_blank=False),
        max_length=40,
    )
    soft_skills = serializers.ListField(
        child=serializers.CharField(max_length=100, allow_blank=False),
        max_length=30,
    )
    projects = OnboardingProjectSerializer(many=True, max_length=10)
    certifications = serializers.ListField(
        child=serializers.CharField(max_length=255, allow_blank=False),
        max_length=20,
    )


class OnboardingCVDocumentSerializer(serializers.Serializer):
    cv_document_id = serializers.IntegerField(min_value=1, allow_null=True)


class OnboardingDraftSerializer(serializers.Serializer):
    cv_draft = serializers.JSONField()

    def validate_cv_draft(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("The CV draft must be an object.")

        def check_text(item, field, limit):
            if not isinstance(item, str) or len(item) > limit:
                raise serializers.ValidationError(
                    f"CV draft {field} must be text no longer than {limit} characters."
                )

        def check_items(items, field, keys, limit=20):
            if not isinstance(items, list) or len(items) > limit:
                raise serializers.ValidationError(f"CV draft {field} must be a valid list.")
            for item in items:
                if not isinstance(item, dict):
                    raise serializers.ValidationError(
                        f"CV draft {field} entries must be objects."
                    )
                for key, max_length in keys.items():
                    if key not in item:
                        raise serializers.ValidationError(
                            f"CV draft {field} entries must include {key}."
                        )
                    check_text(item[key], f"{field}.{key}", max_length)

        check_text(value.get("headline", ""), "headline", 200)
        check_text(value.get("summary", ""), "summary", 2_000)
        check_items(
            value.get("skills", []),
            "skills",
            {"name": 100, "evidence": 1_000},
            40,
        )
        if any(not item["name"].strip() for item in value.get("skills", [])):
            raise serializers.ValidationError("CV draft skills must have a name.")
        check_items(
            value.get("experience", []),
            "experience",
            {
                "title": 255,
                "company": 255,
                "date_range": 100,
                "evidence": 1_500,
            },
            15,
        )
        for experience in value.get("experience", []):
            if not experience["title"].strip():
                raise serializers.ValidationError(
                    "CV draft experience must have a title."
                )
            check_items(
                experience.get("bullets", []),
                "experience bullets",
                {"text": 500, "evidence": 1_000},
                12,
            )
            if any(
                not bullet["text"].strip()
                for bullet in experience.get("bullets", [])
            ):
                raise serializers.ValidationError(
                    "CV draft experience details must not be blank."
                )
        check_items(
            value.get("education", []),
            "education",
            {
                "institution": 255,
                "qualification": 255,
                "field_of_study": 255,
                "date_range": 100,
                "evidence": 1_500,
            },
            15,
        )
        if any(
            not item["institution"].strip()
            for item in value.get("education", [])
        ):
            raise serializers.ValidationError(
                "CV draft education must include an institution."
            )
        check_items(
            value.get("projects", []),
            "projects",
            {
                "name": 255,
                "role": 255,
                "description": 1_000,
                "evidence": 1_500,
            },
            15,
        )
        if any(not item["name"].strip() for item in value.get("projects", [])):
            raise serializers.ValidationError("CV draft projects must have a name.")
        for project in value.get("projects", []):
            check_items(
                project.get("bullets", []),
                "project bullets",
                {"text": 500, "evidence": 1_000},
                12,
            )
            if any(
                not bullet["text"].strip()
                for bullet in project.get("bullets", [])
            ):
                raise serializers.ValidationError(
                    "CV draft project details must not be blank."
                )
        check_items(
            value.get("certifications", []),
            "certifications",
            {"name": 255, "issuer": 255, "evidence": 1_500},
            20,
        )
        if any(
            not item["name"].strip()
            for item in value.get("certifications", [])
        ):
            raise serializers.ValidationError(
                "CV draft certifications must have a name."
            )
        return value


def _session_data(session):
    document = session.cv_document
    return {
        "id": session.pk,
        "mode": session.mode,
        "status": session.status,
        "candidate_name": session.candidate_name,
        "target_roles": session.target_roles,
        "preferred_locations": session.preferred_locations,
        "preferred_work_type": session.preferred_work_type,
        "messages": session.messages,
        "intake_data": session.intake_data,
        "cv_draft": session.cv_draft,
        "cv_document": (
            {
                "id": document.pk,
                "status": document.status,
                "original_filename": document.original_filename,
                "extracted_data": document.extracted_data,
                "error_message": document.error_message,
            }
            if document
            else None
        ),
    }


def _ai_error_response(exc):
    code = (
        status.HTTP_503_SERVICE_UNAVAILABLE
        if isinstance(exc, (AIProviderConfigurationError, AIProviderUnavailableError))
        else status.HTTP_502_BAD_GATEWAY
    )
    return Response({"detail": str(exc)}, status=code)


def _add_skill(profile, name):
    skill = Skill.objects.filter(name__iexact=name).first()
    if skill is None:
        base_slug = slugify(name)[:120] or "skill"
        slug = base_slug
        if Skill.objects.filter(slug=slug).exists():
            slug = f"{base_slug[:110]}-{uuid4().hex[:8]}"
        skill = Skill.objects.create(name=name, slug=slug)
    profile.skills.add(skill)


def _create_generated_cv_document(session):
    draft = session.cv_draft
    document = Document()
    document.add_heading(session.candidate_name or "Career profile", 0)
    if draft.get("headline"):
        document.add_paragraph(draft["headline"])
    if session.user.email:
        document.add_paragraph(session.user.email)
    years_experience = session.intake_data.get("years_experience")
    if isinstance(years_experience, int) and not isinstance(years_experience, bool):
        document.add_paragraph(
            f"{years_experience} years of professional experience"
        )
    if draft.get("summary"):
        document.add_heading("Professional summary", level=1)
        document.add_paragraph(draft["summary"])

    sections = (
        ("Experience", draft.get("experience", [])),
        ("Education", draft.get("education", [])),
        ("Projects", draft.get("projects", [])),
        ("Certifications", draft.get("certifications", [])),
    )
    for section_title, entries in sections:
        if not entries:
            continue
        document.add_heading(section_title, level=1)
        for entry in entries:
            if section_title == "Experience":
                heading = " at ".join(
                    part
                    for part in (entry.get("title", ""), entry.get("company", ""))
                    if part
                )
                details = entry.get("date_range", "")
            elif section_title == "Education":
                heading = " - ".join(
                    part
                    for part in (
                        entry.get("qualification", ""),
                        entry.get("field_of_study", ""),
                        entry.get("institution", ""),
                    )
                    if part
                )
                details = entry.get("date_range", "")
            elif section_title == "Projects":
                heading = entry.get("name", "")
                details = entry.get("role", "")
            else:
                heading = entry.get("name", "")
                details = entry.get("issuer", "")
            if heading:
                document.add_heading(heading, level=2)
            if details:
                document.add_paragraph(details)
            if entry.get("description"):
                document.add_paragraph(entry["description"])
            for bullet in entry.get("bullets", []):
                if bullet.get("text"):
                    document.add_paragraph(bullet["text"], style="List Bullet")

    skill_names = [item["name"] for item in draft.get("skills", [])]
    if skill_names:
        document.add_heading("Skills", level=1)
        document.add_paragraph(", ".join(skill_names))

    file_buffer = BytesIO()
    document.save(file_buffer)
    filename = f"career-profile-{session.pk}.docx"
    transcript = "\n".join(
        message["content"]
        for message in session.messages
        if message.get("role") == "user"
    )
    cv_data = {
        "summary": draft.get("summary", ""),
        "skills": skill_names,
        "experience": draft.get("experience", []),
        "education": draft.get("education", []),
        "projects": draft.get("projects", []),
        "certifications": draft.get("certifications", []),
    }
    cv = CVDocument(
        user=session.user,
        original_filename=filename,
        status=CVDocument.Status.APPROVED,
        extracted_text=transcript,
        extracted_data=cv_data,
        reviewed_at=timezone.now(),
    )
    cv.file.save(filename, ContentFile(file_buffer.getvalue()), save=False)
    cv.save()
    return cv


def _complete_session(session):
    user = session.user
    name_parts = session.candidate_name.strip().split(maxsplit=1)
    if name_parts:
        user.first_name = name_parts[0]
        user.last_name = name_parts[1] if len(name_parts) > 1 else ""
        user.save(update_fields=["first_name", "last_name"])

    profile, _ = CareerProfile.objects.get_or_create(user=user)
    profile.related_name = session.target_roles[0]
    if session.mode == OnboardingSession.Mode.GUIDED:
        profile.bio = session.cv_draft.get("summary", "")
        years_experience = session.intake_data.get("years_experience")
        if isinstance(years_experience, int) and not isinstance(years_experience, bool):
            profile.year_of_experience = years_experience
        profile.transferable_skills = session.intake_data.get("soft_skills", [])
        for item in session.cv_draft.get("skills", []):
            _add_skill(profile, item["name"])
        for item in session.cv_draft.get("experience", []):
            responsibilities = [bullet["text"] for bullet in item.get("bullets", [])]
            Experience.objects.create(
                career_profile=profile,
                job_title=item.get("title", ""),
                company=item.get("company", ""),
                description="\n".join(responsibilities),
                responsibilities=responsibilities,
            )
        for item in session.cv_draft.get("education", []):
            Education.objects.create(
                career_profile=profile,
                institution=item.get("institution", ""),
                qualification=item.get("qualification", ""),
                degree=item.get("qualification", ""),
                field_of_study=item.get("field_of_study", ""),
            )
        for item in session.cv_draft.get("projects", []):
            outcomes = [bullet["text"] for bullet in item.get("bullets", [])]
            Project.objects.create(
                career_profile=profile,
                name=item.get("name", ""),
                role=item.get("role", ""),
                description=item.get("description", "\n".join(outcomes)),
                outcomes=outcomes,
            )
        for item in session.cv_draft.get("certifications", []):
            if item.get("issuer"):
                Certification.objects.create(
                    career_profile=profile,
                    name=item.get("name", ""),
                    issuing_organization=item["issuer"],
                )
        session.cv_document = _create_generated_cv_document(session)

    profile.preferred_locations = session.preferred_locations
    profile.preferred_work_type = session.preferred_work_type
    profile.save()
    preferences, _ = CareerPreferences.objects.get_or_create(career_profile=profile)
    preferences.target_job_titles = session.target_roles
    preferences.preferred_locations = session.preferred_locations
    preferences.preferred_work_types = (
        [session.preferred_work_type] if session.preferred_work_type else []
    )
    preferences.save()
    session.status = OnboardingSession.Status.COMPLETED
    session.save()
    return profile


class OnboardingSessionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get current career onboarding session",
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def get(self, request):
        session = OnboardingSession.objects.filter(user=request.user).select_related(
            "cv_document"
        ).first()
        return Response({"session": _session_data(session) if session else None})

    @extend_schema(
        summary="Start or resume career onboarding",
        request=OnboardingStartSerializer,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def post(self, request):
        serializer = OnboardingStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        session, _ = OnboardingSession.objects.get_or_create(
            user=request.user,
            defaults={"mode": values["mode"]},
        )
        if session.status == OnboardingSession.Status.COMPLETED:
            return Response(
                {"detail": "Career onboarding has already been completed."},
                status=status.HTTP_409_CONFLICT,
            )
        session.mode = values["mode"]
        session.status = (
            OnboardingSession.Status.INTERVIEW
            if values["mode"] == OnboardingSession.Mode.GUIDED
            else OnboardingSession.Status.IN_PROGRESS
        )
        session.candidate_name = values["candidate_name"].strip()
        session.target_roles = [value.strip() for value in values["target_roles"]]
        session.preferred_locations = [
            value.strip() for value in values["preferred_locations"]
        ]
        session.preferred_work_type = values["preferred_work_type"]
        session.cv_document = None
        session.intake_data = {}
        session.cv_draft = {}
        session.draft_reviewed = False
        session.messages = (
            [
                {
                    "role": "assistant",
                    "content": (
                        "We’ll build this together, one step at a time. What work have "
                        "you done so far—paid, volunteer, freelance, school, or personal "
                        "projects all count?"
                    ),
                }
            ]
            if values["mode"] == OnboardingSession.Mode.GUIDED
            else []
        )
        session.save()
        return Response({"session": _session_data(session)}, status=status.HTTP_200_OK)


class OnboardingInterviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Continue the guided career interview",
        request=OnboardingMessageSerializer,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def post(self, request):
        serializer = OnboardingMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = get_object_or_404(
            OnboardingSession,
            user=request.user,
            mode=OnboardingSession.Mode.GUIDED,
        )
        if session.status not in (
            OnboardingSession.Status.INTERVIEW,
            OnboardingSession.Status.INTERVIEW_READY,
        ):
            return Response(
                {"detail": "The career interview is not accepting messages."},
                status=status.HTTP_409_CONFLICT,
            )
        messages = [
            *session.messages,
            {
                "role": "user",
                "content": serializer.validated_data["message"].strip(),
            },
        ]
        try:
            result = get_intelligence_provider().conduct_onboarding_interview(
                messages=messages,
                target_roles=session.target_roles,
            )
        except AIProviderError as exc:
            return _ai_error_response(exc)
        messages.append({"role": "assistant", "content": result["reply"]})
        session.messages = messages[-50:]
        session.status = (
            OnboardingSession.Status.INTERVIEW_READY
            if result["ready_for_cv"]
            else OnboardingSession.Status.INTERVIEW
        )
        session.save(update_fields=["messages", "status", "updated_at"])
        return Response(
            {
                "reply": result["reply"],
                "ready_for_cv": result["ready_for_cv"],
                "session": _session_data(session),
            }
        )


class OnboardingCVDraftAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Generate an evidence-backed CV draft",
        request=None,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def post(self, request):
        session = get_object_or_404(
            OnboardingSession,
            user=request.user,
            mode=OnboardingSession.Mode.GUIDED,
        )
        if session.status != OnboardingSession.Status.INTERVIEW_READY and not session.intake_data:
            return Response(
                {"detail": "Complete the guided CV form before generating a draft."},
                status=status.HTTP_409_CONFLICT,
            )
        source_messages = session.messages[-24:]
        if session.intake_data:
            source_messages = _messages_from_intake(session.intake_data)
        try:
            draft = get_intelligence_provider().generate_candidate_cv(
                messages=source_messages,
                target_roles=session.target_roles,
                candidate_name=session.candidate_name,
            )
        except AIProviderError as exc:
            return _ai_error_response(exc)
        session.cv_draft = draft
        session.draft_reviewed = False
        session.status = OnboardingSession.Status.DRAFT_REVIEW
        session.save(
            update_fields=["cv_draft", "draft_reviewed", "status", "updated_at"]
        )
        return Response({"session": _session_data(session)})


def _messages_from_intake(intake):
    messages = []

    def add(label, value):
        value = value.strip() if isinstance(value, str) else value
        if value not in ("", None, []):
            messages.append({"role": "user", "content": f"{label}: {value}"})

    def add_record(section, index, identity, fields):
        identity = " · ".join(value for value in identity if value)
        details = [
            f"{label}: {value.strip()}"
            for label, value in fields
            if isinstance(value, str) and value.strip()
        ]
        content = f"{section} {index}: {identity}"
        if details:
            content += " | " + " | ".join(details)
        messages.append({"role": "user", "content": content})

    add("Years of professional experience", intake.get("years_experience"))
    add("Professional introduction", intake.get("introduction"))
    for index, experience in enumerate(intake.get("experiences", []), start=1):
        title = experience.get("title", "").strip()
        company = experience.get("company", "").strip()
        role = " at ".join(value for value in (title, company) if value)
        start = experience.get("start_date", "").strip()
        end = experience.get("end_date", "").strip()
        date_range = " – ".join(value for value in (start, end) if value)
        if date_range:
            role = f"{role} ({date_range})"
        add_record(
            "Experience",
            index,
            [role],
            [
                ("Responsibilities", experience.get("responsibilities", "")),
                ("Achievements and impact", experience.get("achievements", "")),
            ],
        )
    for index, education in enumerate(intake.get("education", []), start=1):
        qualification = education.get("qualification", "").strip()
        field_of_study = education.get("field_of_study", "").strip()
        institution = education.get("institution", "").strip()
        graduation_year = education.get("graduation_year", "").strip()
        subject = " in ".join(
            value for value in (qualification, field_of_study) if value
        )
        identity = " at ".join(
            value for value in (subject, institution) if value
        )
        if graduation_year:
            identity = f"{identity} ({graduation_year})"
        add_record("Education", index, [identity], [])
    for label, key in (
        ("Technical skill", "technical_skills"),
        ("Transferable or soft skill", "soft_skills"),
        ("Certification", "certifications"),
    ):
        for value in intake.get(key, []):
            add(label, value)
    for index, project in enumerate(intake.get("projects", []), start=1):
        add_record(
            "Project",
            index,
            [project.get("name", "").strip()],
            [
                ("Role", project.get("role", "")),
                ("Description", project.get("description", "")),
            ],
        )
    return messages


class OnboardingIntakeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Save structured career details for CV generation",
        request=OnboardingIntakeSerializer,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def patch(self, request):
        serializer = OnboardingIntakeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = get_object_or_404(
            OnboardingSession,
            user=request.user,
            mode=OnboardingSession.Mode.GUIDED,
        )
        if session.status not in (
            OnboardingSession.Status.INTERVIEW,
            OnboardingSession.Status.INTERVIEW_READY,
        ):
            return Response(
                {"detail": "The CV intake form is no longer accepting answers."},
                status=status.HTTP_409_CONFLICT,
            )
        intake = serializer.validated_data
        if not any(
            intake.get(section)
            for section in ("experiences", "education", "projects")
        ):
            return Response(
                {
                    "detail": (
                        "Add at least one work or volunteer experience, education "
                        "entry, or project to create a CV."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        session.intake_data = intake
        session.status = OnboardingSession.Status.INTERVIEW_READY
        session.cv_draft = {}
        session.draft_reviewed = False
        session.save(
            update_fields=[
                "intake_data",
                "status",
                "cv_draft",
                "draft_reviewed",
                "updated_at",
            ]
        )
        return Response({"session": _session_data(session)})


class OnboardingCVDocumentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Attach a reviewed upload to onboarding",
        request=OnboardingCVDocumentSerializer,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def patch(self, request):
        serializer = OnboardingCVDocumentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = get_object_or_404(
            OnboardingSession,
            user=request.user,
            mode=OnboardingSession.Mode.RESUME,
        )
        if serializer.validated_data["cv_document_id"] is None:
            session.cv_document = None
            session.status = OnboardingSession.Status.IN_PROGRESS
            session.save(update_fields=["cv_document", "status", "updated_at"])
            return Response({"session": _session_data(session)})
        document = get_object_or_404(
            CVDocument,
            pk=serializer.validated_data["cv_document_id"],
            user=request.user,
        )
        if document.status != CVDocument.Status.REVIEW:
            return Response(
                {"detail": "Upload a CV and review its extracted information first."},
                status=status.HTTP_409_CONFLICT,
            )
        session.cv_document = document
        session.status = OnboardingSession.Status.RESUME_REVIEW
        session.save(update_fields=["cv_document", "status", "updated_at"])
        return Response({"session": _session_data(session)})


class OnboardingDraftAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Save edits to a generated CV draft",
        request=OnboardingDraftSerializer,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def patch(self, request):
        serializer = OnboardingDraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = get_object_or_404(
            OnboardingSession,
            user=request.user,
            mode=OnboardingSession.Mode.GUIDED,
            status=OnboardingSession.Status.DRAFT_REVIEW,
        )
        session.cv_draft = serializer.validated_data["cv_draft"]
        session.draft_reviewed = True
        session.save(update_fields=["cv_draft", "draft_reviewed", "updated_at"])
        return Response({"session": _session_data(session)})


class OnboardingCompleteAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Complete career onboarding after review",
        request=None,
        responses=OpenApiTypes.OBJECT,
        tags=["Career onboarding"],
    )
    def post(self, request):
        session = get_object_or_404(
            OnboardingSession.objects.select_related("cv_document"),
            user=request.user,
        )
        if session.status == OnboardingSession.Status.COMPLETED:
            profile = get_object_or_404(CareerProfile, user=request.user)
            return Response(
                {
                    "status": session.status,
                    "profile_id": profile.pk,
                    "cv_document_id": session.cv_document_id,
                }
            )
        if session.mode == OnboardingSession.Mode.RESUME:
            if (
                session.status != OnboardingSession.Status.RESUME_REVIEW
                or session.cv_document is None
                or session.cv_document.status != CVDocument.Status.APPROVED
            ):
                return Response(
                    {"detail": "Approve your uploaded CV before completing setup."},
                    status=status.HTTP_409_CONFLICT,
                )
        elif (
            session.status != OnboardingSession.Status.DRAFT_REVIEW
            or not session.cv_draft
            or not session.draft_reviewed
            or not any(
                session.cv_draft.get(section)
                for section in ("experience", "education", "projects")
            )
        ):
            return Response(
                {"detail": "Review your generated CV before completing setup."},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            profile = _complete_session(session)
        return Response(
            {
                "status": session.status,
                "profile_id": profile.pk,
                "cv_document_id": session.cv_document_id,
            }
        )
