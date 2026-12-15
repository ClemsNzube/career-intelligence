from __future__ import annotations

from datetime import date, datetime
from typing import Any


def _unique(values: list[Any]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        name = str(getattr(value, "name", value)).strip()
        key = " ".join(name.casefold().split())
        if key and key not in seen:
            result.append(name)
            seen.add(key)
    return result


def _record_data(record: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    values = {}
    for field in fields:
        value = getattr(record, field)
        if isinstance(value, (date, datetime)):
            value = value.isoformat()
        values[field] = value
    return values


def get_candidate_experience_years(profile: Any) -> int:
    if profile.year_of_experience:
        return int(profile.year_of_experience)

    intervals = []
    today = date.today()
    for experience in profile.work_experiences.all():
        start = experience.start_date
        end = experience.end_date or (today if experience.currently_working else start)
        if start and end and end >= start:
            intervals.append((start, end))
    if not intervals:
        return 0

    intervals.sort()
    merged = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    total_days = sum((end - start).days + 1 for start, end in merged)
    return int(total_days / 365.25)


def build_candidate_intelligence(profile: Any) -> dict[str, Any]:
    """Consolidate profile fields and approved career records for downstream use."""
    experiences = list(profile.work_experiences.prefetch_related("skills_used").all())
    education = list(profile.education_records.all())
    projects = list(profile.projects.prefetch_related("skills_used").all())
    certifications = list(profile.certifications.all())
    achievements = list(profile.achievements.all())

    technical_skills = list(profile.skills.all())
    technical_skills.extend(profile.additional_skills or [])
    for record in [*experiences, *projects]:
        technical_skills.extend(record.skills_used.all())
        technical_skills.extend(record.technologies or [])

    return {
        "summary": profile.bio,
        "career_level": profile.career_level,
        "years_of_experience": get_candidate_experience_years(profile),
        "skills": _unique(technical_skills),
        "transferable_skills": _unique(profile.transferable_skills or []),
        "experience": [
            {
                **_record_data(
                    item,
                    (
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
                    ),
                ),
                "skills": _unique(
                    [*item.skills_used.all(), *(item.technologies or [])]
                ),
            }
            for item in experiences
        ],
        "career_progression": [
            {
                "title": item.job_title,
                "organization": item.company,
                "start_date": item.start_date.isoformat() if item.start_date else None,
                "end_date": item.end_date.isoformat() if item.end_date else None,
                "currently_working": item.currently_working,
            }
            for item in sorted(
                experiences,
                key=lambda record: (record.start_date is None, record.start_date),
            )
        ],
        "education": [
            _record_data(
                item,
                (
                    "institution",
                    "degree",
                    "qualification",
                    "field_of_study",
                    "start_date",
                    "end_date",
                    "currently_studying",
                    "description",
                ),
            )
            for item in education
        ],
        "projects": [
            {
                **_record_data(
                    item,
                    (
                        "name",
                        "description",
                        "role",
                        "project_url",
                        "repository_url",
                        "start_date",
                        "end_date",
                        "technologies",
                        "outcomes",
                    ),
                ),
                "skills": _unique(
                    [*item.skills_used.all(), *(item.technologies or [])]
                ),
            }
            for item in projects
        ],
        "certifications": [
            _record_data(
                item,
                (
                    "name",
                    "issuing_organization",
                    "issue_date",
                    "expiration_date",
                    "credential_id",
                    "credential_url",
                ),
            )
            for item in certifications
        ],
        "achievements": [
            _record_data(
                item,
                ("title", "description", "outcome", "metric", "achieved_on"),
            )
            for item in achievements
        ],
    }
