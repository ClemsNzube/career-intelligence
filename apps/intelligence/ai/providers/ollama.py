import json
import logging
from types import SimpleNamespace
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

from apps.intelligence.ai.providers.base import (
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderUnavailableError,
)
from apps.intelligence.ai.providers.structured import StructuredIntelligenceProvider

logger = logging.getLogger(__name__)


class OllamaIntelligenceProvider(StructuredIntelligenceProvider):
    """Local Ollama provider implementing the shared structured-AI contract."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ):
        self.base_url = (
            base_url or getattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
        ).rstrip("/")
        self.model = model or getattr(settings, "OLLAMA_MODEL", "qwen2.5:7b")
        self.timeout = timeout or getattr(settings, "OLLAMA_TIMEOUT", 120)
        if self.timeout <= 0:
            raise AIProviderConfigurationError("OLLAMA_TIMEOUT must be greater than zero.")

    @staticmethod
    def _response_format(payload: dict[str, Any]) -> str | dict[str, Any]:
        if "onboarding_interview" in payload:
            return {
                "type": "object",
                "properties": {
                    "reply": {"type": "string", "maxLength": 1200},
                    "ready_for_cv": {"type": "boolean"},
                },
                "required": ["reply", "ready_for_cv"],
                "additionalProperties": False,
            }
        if "candidate_cv" in payload:
            evidence_item = {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "maxLength": 500},
                    "evidence": {"type": "string", "maxLength": 1000},
                },
                "required": ["text", "evidence"],
                "additionalProperties": False,
            }
            return {
                "type": "object",
                "properties": {
                    "headline": {"type": "string", "maxLength": 200},
                    "headline_evidence": {
                        "type": "array",
                        "items": {"type": "string", "maxLength": 1000},
                        "maxItems": 8,
                    },
                    "summary": {"type": "string", "maxLength": 2000},
                    "summary_evidence": {
                        "type": "array",
                        "items": {"type": "string", "maxLength": 2000},
                        "maxItems": 8,
                    },
                    "skills": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "maxLength": 100},
                                "evidence": {"type": "string", "maxLength": 1000},
                            },
                            "required": ["name", "evidence"],
                            "additionalProperties": False,
                        },
                        "maxItems": 70,
                    },
                    "experience": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string", "maxLength": 255},
                                "company": {"type": "string", "maxLength": 255},
                                "date_range": {"type": "string", "maxLength": 100},
                                "evidence": {"type": "string", "maxLength": 1500},
                                "bullets": {
                                    "type": "array",
                                    "items": evidence_item,
                                    "maxItems": 12,
                                },
                            },
                            "required": [
                                "title",
                                "company",
                                "date_range",
                                "evidence",
                                "bullets",
                            ],
                            "additionalProperties": False,
                        },
                        "maxItems": 15,
                    },
                    "education": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "institution": {"type": "string", "maxLength": 255},
                                "qualification": {"type": "string", "maxLength": 255},
                                "field_of_study": {"type": "string", "maxLength": 255},
                                "date_range": {"type": "string", "maxLength": 100},
                                "evidence": {"type": "string", "maxLength": 1500},
                            },
                            "required": [
                                "institution",
                                "qualification",
                                "field_of_study",
                                "date_range",
                                "evidence",
                            ],
                            "additionalProperties": False,
                        },
                        "maxItems": 15,
                    },
                    "projects": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "maxLength": 255},
                                "role": {"type": "string", "maxLength": 255},
                                "description": {"type": "string", "maxLength": 1000},
                                "evidence": {"type": "string", "maxLength": 1500},
                                "bullets": {
                                    "type": "array",
                                    "items": evidence_item,
                                    "maxItems": 12,
                                },
                            },
                            "required": [
                                "name",
                                "role",
                                "description",
                                "evidence",
                                "bullets",
                            ],
                            "additionalProperties": False,
                        },
                        "maxItems": 15,
                    },
                    "certifications": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "maxLength": 255},
                                "issuer": {"type": "string", "maxLength": 255},
                                "evidence": {"type": "string", "maxLength": 1500},
                            },
                            "required": ["name", "issuer", "evidence"],
                            "additionalProperties": False,
                        },
                        "maxItems": 20,
                    },
                },
                "required": [
                    "headline",
                    "headline_evidence",
                    "summary",
                    "summary_evidence",
                    "skills",
                    "experience",
                    "education",
                    "projects",
                    "certifications",
                ],
                "additionalProperties": False,
            }
        if "application_assessment" in payload:
            evidence_schema = {
                "type": "object",
                "properties": {
                    "candidate_quote": {"type": "string", "maxLength": 300},
                    "job_quote": {"type": "string", "maxLength": 300},
                },
                "required": ["candidate_quote", "job_quote"],
                "additionalProperties": False,
            }
            coverage_schema = {
                "type": "object",
                "properties": {
                    "requirement": {"type": "string", "maxLength": 200},
                    "status": {
                        "type": "string",
                        "enum": ["confirmed", "met", "missing", "unavailable"],
                    },
                    "evidence": {"type": "string", "maxLength": 300},
                },
                "required": ["requirement", "status", "evidence"],
                "additionalProperties": False,
            }
            return {
                "type": "object",
                "properties": {
                    "overall_suitability_score": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "essential_requirement_coverage": {
                        "type": "array",
                        "items": coverage_schema,
                        "maxItems": 20,
                    },
                    "relevant_experience": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "claim": {"type": "string", "maxLength": 300},
                                "evidence": {"type": "string", "maxLength": 300},
                            },
                            "required": ["claim", "evidence"],
                            "additionalProperties": False,
                        },
                        "maxItems": 20,
                    },
                    "missing_qualifications": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "qualification": {"type": "string", "maxLength": 200},
                                "evidence": {"type": "string", "maxLength": 300},
                            },
                            "required": ["qualification", "evidence"],
                            "additionalProperties": False,
                        },
                        "maxItems": 20,
                    },
                    "unavailable_information": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "requirement": {"type": "string", "maxLength": 200},
                                "reason": {"type": "string", "maxLength": 300},
                            },
                            "required": ["requirement", "reason"],
                            "additionalProperties": False,
                        },
                        "maxItems": 20,
                    },
                    "potential_disqualifying_conditions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "condition": {"type": "string", "maxLength": 300},
                                "status": {"type": "string", "maxLength": 100},
                                "evidence": {"type": "string", "maxLength": 300},
                            },
                            "required": ["condition", "status", "evidence"],
                            "additionalProperties": False,
                        },
                        "maxItems": 20,
                    },
                    "evidence": {
                        "type": "array",
                        "items": evidence_schema,
                        "maxItems": 20,
                    },
                    "recommendation": {
                        "type": "string",
                        "enum": [
                            "apply",
                            "apply_with_caution",
                            "do_not_apply",
                            "need_more_information",
                        ],
                    },
                    "explanation": {"type": "string", "maxLength": 6000},
                },
                "required": [
                    "overall_suitability_score",
                    "essential_requirement_coverage",
                    "relevant_experience",
                    "missing_qualifications",
                    "unavailable_information",
                    "potential_disqualifying_conditions",
                    "evidence",
                    "recommendation",
                    "explanation",
                ],
                "additionalProperties": False,
            }
        if "application_document" in payload:
            return {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "maxLength": 30000},
                    "claims": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string", "maxLength": 2000},
                                "evidence": {"type": "string", "maxLength": 2000},
                            },
                            "required": ["text", "evidence"],
                            "additionalProperties": False,
                        },
                        "maxItems": 50,
                    },
                    "employer_answers": {
                        "type": "object",
                        "additionalProperties": {
                            "type": "string",
                            "maxLength": 8000,
                        },
                    },
                },
                "required": ["content", "claims", "employer_answers"],
                "additionalProperties": False,
            }
        jobs = payload.get("jobs")
        if not isinstance(payload.get("candidate"), dict) or not isinstance(jobs, list):
            return "json"

        evidence_schema = {
            "type": "object",
            "properties": {
                "candidate_quote": {"type": "string", "maxLength": 160},
                "job_quote": {"type": "string", "maxLength": 160},
            },
            "required": ["candidate_quote", "job_quote"],
            "additionalProperties": False,
        }
        evaluation_schema = {
            "type": "object",
            "properties": {
                "job_id": {
                    "type": "integer",
                    "enum": [job["id"] for job in jobs],
                },
                "suitability_score": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 100,
                },
                "strengths": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 120},
                    "maxItems": 2,
                },
                "missing_requirements": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 120},
                    "maxItems": 2,
                },
                "concerns": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 120},
                    "maxItems": 2,
                },
                "explanation": {"type": "string", "maxLength": 300},
                "evidence": {
                    "type": "array",
                    "items": evidence_schema,
                    "maxItems": 1,
                },
            },
            "required": [
                "job_id",
                "suitability_score",
                "strengths",
                "missing_requirements",
                "concerns",
                "explanation",
                "evidence",
            ],
            "additionalProperties": False,
        }
        return {
            "type": "object",
            "properties": {
                "evaluations": {
                    "type": "array",
                    "items": evaluation_schema,
                    "minItems": len(jobs),
                    "maxItems": len(jobs),
                }
            },
            "required": ["evaluations"],
            "additionalProperties": False,
        }

    def _complete_json(self, system_prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(
            {
                "model": self.model,
                "stream": False,
                "format": self._response_format(payload),
                "options": {
                    "temperature": 0,
                    "num_ctx": 4096,
                    "num_predict": 1536,
                },
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii=False),
                    },
                ],
            }
        ).encode("utf-8")
        request = Request(
            f"{self.base_url}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                response_data = json.loads(response.read())
        except HTTPError as exc:
            logger.warning("Ollama returned HTTP status %s", exc.code)
            if exc.code in {404, 502, 503, 504}:
                raise AIProviderUnavailableError(
                    "Ollama is unavailable or the configured model is not installed."
                ) from exc
            raise AIProviderError(
                f"Ollama rejected the request with HTTP status {exc.code}."
            ) from exc
        except TimeoutError as exc:
            logger.warning(
                "Ollama inference timed out after %s seconds",
                self.timeout,
            )
            raise AIProviderUnavailableError(
                f"Ollama did not finish its response within {self.timeout:g} seconds. "
                "The local model may be too slow for this evaluation; try again or use fewer jobs."
            ) from exc
        except (URLError, ConnectionError) as exc:
            logger.warning("Ollama connection failed: %s", exc.__class__.__name__)
            raise AIProviderUnavailableError(
                "Cannot connect to Ollama. Start Ollama and ensure the configured model is available."
            ) from exc
        except OSError as exc:
            logger.warning("Ollama response could not be read: %s", exc.__class__.__name__)
            raise AIProviderUnavailableError(
                "Ollama could not complete the request. Check that the local service is running."
            ) from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise AIProviderError("Ollama returned an invalid response.") from exc

        if not isinstance(response_data, dict):
            raise AIProviderError("Ollama returned an invalid response object.")
        if response_data.get("done_reason") == "length":
            raise AIProviderError(
                "Ollama reached its response token limit before completing the evaluation. "
                "The output was discarded; reduce the number of jobs or use a faster model."
            )
        message = response_data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        try:
            result = json.loads(content or "")
        except (TypeError, json.JSONDecodeError) as exc:
            raise AIProviderError("Ollama returned invalid JSON content.") from exc
        if not isinstance(result, dict):
            raise AIProviderError("Ollama response content must be a JSON object.")
        if "candidate" in payload and isinstance(result.get("evaluations"), list):
            self._sanitize_evaluation_evidence(result, payload)
        return result

    @staticmethod
    def _sanitize_evaluation_evidence(
        result: dict[str, Any],
        payload: dict[str, Any],
    ) -> None:
        candidate_text = payload["candidate"].get("cv_evidence", "")
        jobs_by_id = {job["id"]: job for job in payload.get("jobs", [])}
        discarded = 0

        for evaluation in result["evaluations"]:
            if not isinstance(evaluation, dict):
                continue
            job = jobs_by_id.get(evaluation.get("job_id"))
            evidence_items = evaluation.get("evidence")
            if not isinstance(evidence_items, list):
                continue

            verified_items = []
            for item in evidence_items:
                if not isinstance(item, dict):
                    discarded += 1
                    continue

                candidate_quote = item.get("candidate_quote")
                job_quote = item.get("job_quote")
                if candidate_quote is None and job_quote is None:
                    content = item.get("content")
                    evidence_type = item.get("type")
                    if (
                        isinstance(content, str)
                        and evidence_type in {"candidate", "resume"}
                    ):
                        candidate_quote = content
                        job_quote = ""
                    elif isinstance(content, str) and evidence_type == "job":
                        candidate_quote = ""
                        job_quote = content
                    else:
                        discarded += 1
                        continue

                if not isinstance(candidate_quote, str) or not isinstance(job_quote, str):
                    discarded += 1
                    continue

                candidate_quote = candidate_quote.strip()
                job_quote = job_quote.strip()
                if (
                    candidate_quote
                    and candidate_quote.casefold() not in candidate_text.casefold()
                ):
                    candidate_quote = ""
                    discarded += 1
                if (
                    job_quote
                    and (
                        job is None
                        or job_quote.casefold()
                        not in job.get("description", "").casefold()
                    )
                ):
                    job_quote = ""
                    discarded += 1
                if candidate_quote or job_quote:
                    verified_items.append(
                        {
                            "candidate_quote": candidate_quote,
                            "job_quote": job_quote,
                        }
                    )
                else:
                    discarded += 1

            evaluation["evidence"] = verified_items

        if discarded:
            logger.warning(
                "Ollama returned unsupported evaluation evidence; discarded %s quote(s)",
                discarded,
            )

    def evaluate_jobs(
        self,
        candidate_text: str,
        candidate_data: dict[str, Any],
        jobs: list[Any],
    ) -> dict[int, dict[str, Any]]:
        compact_candidate_data = self._compact_candidate_data(candidate_data)
        compact_jobs = []
        for job in jobs:
            skill_names = list(job.skills.values_list("name", flat=True))[:15]
            required_skills = list(
                dict.fromkeys([
                    *skill_names,
                    *(
                        job.required_skills
                        if isinstance(getattr(job, "required_skills", None), list)
                        else []
                    ),
                ])
            )[:20]
            compact_jobs.append(
                SimpleNamespace(
                    pk=job.pk,
                    title=job.title[:200],
                    company_name=job.company_name[:200],
                    description=job.description[:1_200],
                    min_years_experience=job.min_years_experience,
                    required_skills=required_skills,
                    preferred_skills=list(
                        getattr(job, "preferred_skills", []) or []
                    )[:10],
                    education_requirements=list(
                        getattr(job, "education_requirements", []) or []
                    )[:5],
                    responsibilities=list(
                        getattr(job, "responsibilities", []) or []
                    )[:5],
                    eligible_regions=list(
                        getattr(job, "eligible_regions", []) or []
                    )[:5],
                    requirements_evidence=getattr(
                        job,
                        "requirements_evidence",
                        {},
                    ),
                    skills=SimpleNamespace(
                        values_list=lambda *args, _names=skill_names, **kwargs: _names
                    ),
                )
            )
        return super().evaluate_jobs(
            candidate_text=candidate_text[:3_000],
            candidate_data=compact_candidate_data,
            jobs=compact_jobs,
        )

    @staticmethod
    def _compact_candidate_data(candidate_data: dict[str, Any]) -> dict[str, Any]:
        compact = {}
        for field, limit in (
            ("summary", 250),
            ("career_level", 80),
        ):
            value = candidate_data.get(field)
            if isinstance(value, str) and value:
                compact[field] = value[:limit]
        years = candidate_data.get("years_of_experience")
        if isinstance(years, (int, float)) and not isinstance(years, bool):
            compact["years_of_experience"] = years
        for field, count, limit in (
            ("skills", 12, 60),
            ("transferable_skills", 4, 60),
        ):
            value = candidate_data.get(field)
            if isinstance(value, list):
                compact[field] = [
                    item[:limit] for item in value[:count] if isinstance(item, str)
                ]

        experiences = candidate_data.get("experience")
        if isinstance(experiences, list):
            compact["experience"] = []
            for entry in experiences[:2]:
                if not isinstance(entry, dict):
                    continue
                compact_entry = {}
                for field, limit in (
                    ("title", 100),
                    ("job_title", 100),
                    ("company", 100),
                    ("description", 160),
                    ("start_date", 30),
                    ("end_date", 30),
                ):
                    value = entry.get(field)
                    if isinstance(value, str) and value:
                        compact_entry[field] = value[:limit]
                if isinstance(entry.get("currently_working"), bool):
                    compact_entry["currently_working"] = entry["currently_working"]
                for field, count, limit in (
                    ("responsibilities", 3, 120),
                    ("technologies", 8, 60),
                    ("outcomes", 3, 120),
                    ("skills", 8, 60),
                ):
                    value = entry.get(field)
                    if isinstance(value, list):
                        compact_entry[field] = [
                            item[:limit] for item in value[:count]
                            if isinstance(item, str)
                        ]
                compact["experience"].append(compact_entry)
        career_progression = candidate_data.get("career_progression")
        if isinstance(career_progression, list):
            compact["career_progression"] = [
                {
                    key: entry[key][:100] if isinstance(entry[key], str) else entry[key]
                    for key in (
                        "title",
                        "organization",
                        "start_date",
                        "end_date",
                        "currently_working",
                    )
                    if isinstance(entry.get(key), (str, bool))
                    and entry.get(key) is not None
                }
                for entry in career_progression[:5]
                if isinstance(entry, dict)
            ]
        education = candidate_data.get("education")
        if isinstance(education, list):
            compact["education"] = [
                {
                    key: entry[key][:100]
                    for key in ("institution", "degree", "field_of_study")
                    if isinstance(entry.get(key), str)
                }
                for entry in education[:1]
                if isinstance(entry, dict)
            ]
        projects = candidate_data.get("projects")
        if isinstance(projects, list):
            compact["projects"] = []
            for entry in projects[:2]:
                if not isinstance(entry, dict):
                    continue
                compact_entry = {
                    key: entry[key][:120]
                    for key in ("name", "role", "description")
                    if isinstance(entry.get(key), str)
                }
                for field, count, limit in (
                    ("technologies", 8, 60),
                    ("outcomes", 3, 120),
                    ("skills", 8, 60),
                ):
                    value = entry.get(field)
                    if isinstance(value, list):
                        compact_entry[field] = [
                            item[:limit] for item in value[:count]
                            if isinstance(item, str)
                        ]
                compact["projects"].append(compact_entry)
        for field, count in (("certifications", 4), ("achievements", 6)):
            records = candidate_data.get(field)
            if isinstance(records, list):
                compact[field] = [
                    {
                        key: entry[key][:120] if isinstance(entry[key], str) else entry[key]
                        for key in (
                            (
                                "name",
                                "issuing_organization",
                                "issue_date",
                                "expiration_date",
                            )
                            if field == "certifications"
                            else (
                                "title",
                                "description",
                                "outcome",
                                "metric",
                                "achieved_on",
                            )
                        )
                        if isinstance(entry.get(key), (str, int, float))
                        and not isinstance(entry.get(key), bool)
                    }
                    for entry in records[:count]
                    if isinstance(entry, dict)
                ]
        return compact

    def extract(self, text: str) -> dict[str, Any]:
        result = super().extract(text)
        result["extraction_method"] = "ollama"
        return result

    def assess_application(
        self,
        candidate_text: str,
        candidate_data: dict[str, Any],
        job: Any,
    ) -> dict[str, Any]:
        return super().assess_application(
            candidate_text=candidate_text[:3_000],
            candidate_data=self._compact_candidate_data(candidate_data),
            job=job,
        )

    def generate_application_document(
        self,
        *,
        document_type: str,
        candidate_text: str,
        candidate_data: dict[str, Any],
        job: Any,
        instructions: str = "",
        questions: list[str] | None = None,
    ) -> dict[str, Any]:
        return super().generate_application_document(
            document_type=document_type,
            candidate_text=candidate_text[:3_000],
            candidate_data=self._compact_candidate_data(candidate_data),
            job=job,
            instructions=instructions,
            questions=questions,
        )
