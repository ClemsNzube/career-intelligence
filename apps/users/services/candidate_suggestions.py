import hashlib
import json
from datetime import date
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils.dateparse import parse_date
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.skills.models import Skill
from apps.users.models import (
    Achievement,
    CandidateSuggestion,
    CareerProfile,
    Certification,
    Education,
    Experience,
    Project,
)


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    values = [
        item.get("text") if isinstance(item, dict) else item
        for item in value
    ]
    return [item.strip() for item in values if isinstance(item, str) and item.strip()]


def _claim_values(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    if all(isinstance(item, dict) for item in value):
        return [
            {"text": item.get("text", ""), "evidence": item.get("evidence", "")}
            for item in value
        ]
    return _strings(value)


def _identity(entity_type: str, data: dict[str, Any]) -> str:
    identity_fields = {
        "experience": ("job_title", "company", "start_date"),
        "education": ("institution", "degree", "end_date"),
        "project": ("name", "start_date"),
        "certification": ("name", "issuing_organization"),
        "achievement": ("title", "outcome"),
        "skill": ("name",),
        "transferable_skill": ("name",),
        "career_level": ("value",),
    }[entity_type]
    normalized = [
        " ".join(str(data.get(field, "")).casefold().split())
        for field in identity_fields
    ]
    return hashlib.sha256(
        json.dumps([entity_type, *normalized], ensure_ascii=False).encode()
    ).hexdigest()


def _record_data(entity_type: str, item: dict[str, Any]) -> tuple[dict[str, Any], str]:
    evidence = item.get("evidence")
    if not isinstance(evidence, str) and isinstance(item.get("text"), str):
        evidence = item["text"]
    if not isinstance(evidence, str) or not evidence.strip():
        return {}, ""

    if entity_type == "experience":
        data = {
            "job_title": item.get("job_title") or item.get("title") or item.get("text", ""),
            "company": item.get("company", ""),
            "employment_type": item.get("employment_type", ""),
            "location": item.get("location", ""),
            "start_date": item.get("start_date", ""),
            "end_date": item.get("end_date", ""),
            "currently_working": item.get("currently_working", False),
            "description": item.get("description", ""),
            "responsibilities": _claim_values(item.get("responsibilities")),
            "technologies": _claim_values(
                item.get("technologies") or item.get("skills")
            ),
            "outcomes": _claim_values(
                item.get("outcomes") or item.get("achievements")
            ),
        }
    elif entity_type == "education":
        data = {
            "institution": item.get("institution") or item.get("text", ""),
            "degree": item.get("degree", ""),
            "qualification": item.get("qualification", ""),
            "field_of_study": item.get("field_of_study", ""),
            "start_date": item.get("start_date", ""),
            "end_date": item.get("end_date", ""),
            "currently_studying": item.get("currently_studying", False),
            "description": item.get("description", ""),
        }
    elif entity_type == "project":
        data = {
            "name": item.get("name") or item.get("text", ""),
            "role": item.get("role", ""),
            "description": item.get("description", ""),
            "project_url": item.get("project_url", ""),
            "repository_url": item.get("repository_url", ""),
            "start_date": item.get("start_date", ""),
            "end_date": item.get("end_date", ""),
            "technologies": _strings(item.get("technologies") or item.get("skills")),
            "outcomes": _strings(item.get("outcomes") or item.get("achievements")),
        }
    elif entity_type == "certification":
        data = {
            key: item.get(key, "")
            for key in (
                "name",
                "issuing_organization",
                "issue_date",
                "expiration_date",
                "credential_id",
                "credential_url",
            )
        }
    elif entity_type == "achievement":
        data = {
            key: item.get(key, "")
            for key in ("title", "description", "outcome", "metric", "achieved_on")
        }
        if not data["achieved_on"]:
            data["achieved_on"] = item.get("date", "")
    else:
        return {}, ""
    return data, evidence.strip()


def create_candidate_suggestions(
    document: Any,
    extracted_data: dict[str, Any],
) -> None:
    """Create reviewable, evidence-backed suggestion rows from extractor output."""
    for field, entity_type in (
        ("experience", CandidateSuggestion.EntityType.EXPERIENCE),
        ("education", CandidateSuggestion.EntityType.EDUCATION),
        ("projects", CandidateSuggestion.EntityType.PROJECT),
        ("certifications", CandidateSuggestion.EntityType.CERTIFICATION),
        ("achievement_items", CandidateSuggestion.EntityType.ACHIEVEMENT),
    ):
        for item in extracted_data.get(field, []):
            if not isinstance(item, dict):
                continue
            data, evidence = _record_data(entity_type, item)
            if not evidence:
                continue
            fingerprint = _identity(entity_type, data)
            CandidateSuggestion.objects.get_or_create(
                cv_document=document,
                entity_type=entity_type,
                fingerprint=fingerprint,
                defaults={"data": data, "evidence": evidence},
            )

    for field, evidence_field, entity_type in (
        ("skills", "skill_evidence", CandidateSuggestion.EntityType.SKILL),
        (
            "transferable_skills",
            "transferable_skill_evidence",
            CandidateSuggestion.EntityType.TRANSFERABLE_SKILL,
        ),
    ):
        for item in extracted_data.get(evidence_field, []):
            if not isinstance(item, dict):
                continue
            name, evidence = item.get("name"), item.get("evidence")
            if not isinstance(name, str) or not isinstance(evidence, str):
                continue
            data = {"name": name.strip()}
            if not data["name"] or not evidence.strip():
                continue
            CandidateSuggestion.objects.get_or_create(
                cv_document=document,
                entity_type=entity_type,
                fingerprint=_identity(entity_type, data),
                defaults={"data": data, "evidence": evidence.strip()},
            )

    career_level = extracted_data.get("career_level")
    career_level_evidence = extracted_data.get("career_level_evidence")
    if (
        isinstance(career_level, str)
        and career_level.strip()
        and isinstance(career_level_evidence, str)
        and career_level_evidence.strip()
    ):
        data = {"value": career_level.strip()}
        CandidateSuggestion.objects.get_or_create(
            cv_document=document,
            entity_type=CandidateSuggestion.EntityType.CAREER_LEVEL,
            fingerprint=_identity(
                CandidateSuggestion.EntityType.CAREER_LEVEL,
                data,
            ),
            defaults={"data": data, "evidence": career_level_evidence.strip()},
        )


def _date(value: Any, field: str) -> date | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValidationError({field: "Use an ISO date or leave this field empty."})
    parsed = parse_date(value)
    if parsed is None:
        raise ValidationError({field: "Use an ISO date or leave this field empty."})
    return parsed


def _required(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({field: "This field is required before approval."})
    return value.strip()


def _normalized(value: str) -> str:
    return " ".join(value.casefold().split())


def _has_matching_optional_date(queryset, field: str, value: date | None) -> bool:
    if value is None:
        return queryset.exists()
    return queryset.filter(
        Q(**{field: value}) | Q(**{f"{field}__isnull": True})
    ).exists()


def _get_or_create_experience(profile: CareerProfile, data: dict[str, Any]) -> bool:
    title = _required(data, "job_title")
    company = _required(data, "company")
    start_date = _date(data.get("start_date"), "start_date")
    existing = Experience.objects.filter(
        career_profile=profile,
        job_title__iexact=title,
        company__iexact=company,
    )
    if _has_matching_optional_date(existing, "start_date", start_date):
        return True
    experience = Experience.objects.create(
        career_profile=profile,
        job_title=title,
        company=company,
        employment_type=data.get("employment_type", ""),
        location=data.get("location", ""),
        start_date=start_date,
        end_date=_date(data.get("end_date"), "end_date"),
        currently_working=bool(data.get("currently_working")),
        description=data.get("description", ""),
        responsibilities=_strings(data.get("responsibilities")),
        technologies=_strings(data.get("technologies")),
        outcomes=_strings(data.get("outcomes")),
    )
    skill_names = _strings(data.get("technologies"))
    skills = Skill.objects.filter(name__in=skill_names)
    if skills:
        experience.skills_used.add(*skills)
    return False


@transaction.atomic
def apply_candidate_suggestion(suggestion: CandidateSuggestion) -> bool:
    """Apply one explicitly approved suggestion without updating existing records."""
    profile, _ = CareerProfile.objects.get_or_create(
        user=suggestion.cv_document.user
    )
    data = suggestion.data
    entity_type = suggestion.entity_type

    if entity_type == CandidateSuggestion.EntityType.SKILL:
        name = _required(data, "name")
        skills = list(profile.additional_skills or [])
        if any(_normalized(item) == _normalized(name) for item in skills):
            return True
        catalog_skill = Skill.objects.filter(name__iexact=name).first()
        if catalog_skill:
            if profile.skills.filter(pk=catalog_skill.pk).exists():
                return True
            profile.skills.add(catalog_skill)
        else:
            skills.append(name)
            profile.additional_skills = skills
            profile.save(update_fields=["additional_skills", "updated_at"])
        return False

    if entity_type == CandidateSuggestion.EntityType.TRANSFERABLE_SKILL:
        name = _required(data, "name")
        skills = list(profile.transferable_skills or [])
        if any(_normalized(item) == _normalized(name) for item in skills):
            return True
        skills.append(name)
        profile.transferable_skills = skills
        profile.save(update_fields=["transferable_skills", "updated_at"])
        return False

    if entity_type == CandidateSuggestion.EntityType.CAREER_LEVEL:
        value = _required(data, "value")
        if profile.career_level:
            if _normalized(profile.career_level) == _normalized(value):
                return True
            raise ValidationError(
                {"career_level": "A career level already exists; edit it before replacing it."}
            )
        profile.career_level = value
        profile.save(update_fields=["career_level", "updated_at"])
        return False

    if entity_type == CandidateSuggestion.EntityType.EXPERIENCE:
        return _get_or_create_experience(profile, data)

    if entity_type == CandidateSuggestion.EntityType.EDUCATION:
        institution = _required(data, "institution")
        degree = data.get("degree", "")
        end_date = _date(data.get("end_date"), "end_date")
        existing = Education.objects.filter(
            career_profile=profile,
            institution__iexact=institution,
            degree__iexact=degree,
        )
        if _has_matching_optional_date(existing, "end_date", end_date):
            return True
        Education.objects.create(
            career_profile=profile,
            institution=institution,
            degree=degree,
            qualification=data.get("qualification", ""),
            field_of_study=data.get("field_of_study", ""),
            start_date=_date(data.get("start_date"), "start_date"),
            end_date=end_date,
            currently_studying=bool(data.get("currently_studying")),
            description=data.get("description", ""),
        )
        return False

    if entity_type == CandidateSuggestion.EntityType.PROJECT:
        name = _required(data, "name")
        start_date = _date(data.get("start_date"), "start_date")
        existing = Project.objects.filter(
            career_profile=profile,
            name__iexact=name,
        )
        if _has_matching_optional_date(existing, "start_date", start_date):
            return True
        Project.objects.create(
            career_profile=profile,
            name=name,
            role=data.get("role", ""),
            description=data.get("description", ""),
            project_url=data.get("project_url", ""),
            repository_url=data.get("repository_url", ""),
            start_date=start_date,
            end_date=_date(data.get("end_date"), "end_date"),
            technologies=_strings(data.get("technologies")),
            outcomes=_strings(data.get("outcomes")),
        )
        return False

    if entity_type == CandidateSuggestion.EntityType.CERTIFICATION:
        name = _required(data, "name")
        organization = _required(data, "issuing_organization")
        if Certification.objects.filter(
            career_profile=profile,
            name__iexact=name,
            issuing_organization__iexact=organization,
        ).exists():
            return True
        Certification.objects.create(
            career_profile=profile,
            name=name,
            issuing_organization=organization,
            issue_date=_date(data.get("issue_date"), "issue_date"),
            expiration_date=_date(data.get("expiration_date"), "expiration_date"),
            credential_id=data.get("credential_id", ""),
            credential_url=data.get("credential_url", ""),
        )
        return False

    if entity_type == CandidateSuggestion.EntityType.ACHIEVEMENT:
        title = _required(data, "title")
        achieved_on = _date(data.get("achieved_on"), "achieved_on")
        existing = Achievement.objects.filter(
            career_profile=profile,
            title__iexact=title,
        )
        if _has_matching_optional_date(existing, "achieved_on", achieved_on):
            return True
        Achievement.objects.create(
            career_profile=profile,
            title=title,
            description=data.get("description", ""),
            outcome=data.get("outcome", ""),
            metric=data.get("metric", ""),
            achieved_on=achieved_on,
        )
        return False

    raise ValidationError({"entity_type": "Unsupported candidate suggestion type."})


def review_candidate_suggestion(
    suggestion: CandidateSuggestion,
    *,
    approve: bool,
) -> bool:
    if suggestion.status != CandidateSuggestion.Status.PENDING:
        raise ValidationError({"status": "This suggestion has already been reviewed."})
    duplicate = False
    with transaction.atomic():
        if approve:
            duplicate = apply_candidate_suggestion(suggestion)
            suggestion.status = CandidateSuggestion.Status.APPROVED
        else:
            suggestion.status = CandidateSuggestion.Status.REJECTED
        suggestion.reviewed_at = timezone.now()
        suggestion.save(update_fields=["status", "reviewed_at", "updated_at"])
        if not suggestion.cv_document.suggestions.filter(
            status=CandidateSuggestion.Status.PENDING
        ).exists():
            document = suggestion.cv_document
            if document.status == document.Status.REVIEW:
                document.status = document.Status.APPROVED
                document.reviewed_at = suggestion.reviewed_at
                document.save(
                    update_fields=["status", "reviewed_at", "updated_at"]
                )
    return duplicate
