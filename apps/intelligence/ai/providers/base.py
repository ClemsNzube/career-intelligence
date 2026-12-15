from abc import ABC, abstractmethod
from typing import Any


class AIProviderError(RuntimeError):
    pass


class AIProviderConfigurationError(AIProviderError):
    pass


class AIProviderUnavailableError(AIProviderError):
    pass


class JobEvaluationProvider(ABC):
    @abstractmethod
    def evaluate_jobs(
        self,
        candidate_text: str,
        candidate_data: dict[str, Any],
        jobs: list[Any],
    ) -> dict[int, dict[str, Any]]:
        raise NotImplementedError

    def assess_application(
        self,
        candidate_text: str,
        candidate_data: dict[str, Any],
        job: Any,
    ) -> dict[str, Any]:
        raise AIProviderError(
            "This AI provider does not support application assessment."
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
        raise AIProviderError(
            "This AI provider does not support application document generation."
        )
