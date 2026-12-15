import logging

from django.core.mail import EmailMessage
from django.utils import timezone

from apps.applications.models import (
    ApplicationDocument,
    ApplicationSubmission,
    JobApplication,
)
from apps.intelligence.ai.providers.base import (
    AIProviderError,
)
from apps.intelligence.candidates.services import build_candidate_intelligence
from apps.users.models import CVDocument

logger = logging.getLogger(__name__)


def get_approved_candidate_context(profile):
    candidate_document = (
        CVDocument.objects.filter(
            user=profile.user,
            status=CVDocument.Status.APPROVED,
        )
        .order_by("-reviewed_at", "-pk")
        .first()
    )
    candidate_text = candidate_document.extracted_text if candidate_document else ""
    candidate_data = build_candidate_intelligence(profile)
    return candidate_text, candidate_data


def _get_application_profile(application):
    try:
        return application.user.careerprofile
    except AttributeError:
        raise AIProviderError(
            "Create and approve candidate profile information before preparing an application."
        )


def prepare_application(application: JobApplication, provider) -> dict:
    profile = _get_application_profile(application)
    candidate_text, candidate_data = get_approved_candidate_context(profile)
    if not candidate_text and not candidate_data.get("experience") and not candidate_data.get("skills"):
        raise AIProviderError(
            "Approve candidate profile information before assessing or preparing an application."
        )
    return provider.assess_application(
        candidate_text=candidate_text,
        candidate_data=candidate_data,
        job=application.job,
    )


def generate_application_document(
    application: JobApplication,
    *,
    provider,
    document_type: str,
    instructions: str = "",
    questions: list[str] | None = None,
) -> dict:
    profile = _get_application_profile(application)
    candidate_text, candidate_data = get_approved_candidate_context(profile)
    if not candidate_text and not candidate_data.get("experience") and not candidate_data.get("skills"):
        raise AIProviderError(
            "Approve candidate profile information before generating application materials."
        )
    return provider.generate_application_document(
        document_type=document_type,
        candidate_text=candidate_text,
        candidate_data=candidate_data,
        job=application.job,
        instructions=instructions,
        questions=questions,
    )


def submit_application_email(
    application: JobApplication,
    *,
    document: ApplicationDocument,
    recipient: str,
    subject: str,
    confirmed: bool,
):
    if not confirmed:
        raise ValueError("Explicit external-submission approval is required.")
    if document.status != ApplicationDocument.Status.APPROVED:
        raise ValueError("The email document must be approved before submission.")
    if document.document_type not in {
        ApplicationDocument.Type.APPLICATION_EMAIL,
        ApplicationDocument.Type.COVER_LETTER,
    }:
        raise ValueError("The approved document is not an email or cover letter.")
    if not recipient or not subject:
        raise ValueError("Recipient and subject are required.")

    submission = ApplicationSubmission.objects.create(
        application=application,
        method=ApplicationSubmission.Method.EMAIL,
        status=ApplicationSubmission.Status.PENDING,
        recipient=recipient,
        subject=subject,
        external_url=application.job.application_url,
        metadata={"document_id": document.pk, "document_version": document.version},
    )
    try:
        message = EmailMessage(
            subject=subject,
            body=document.content,
            from_email=None,
            to=[recipient],
        )
        sent = message.send(fail_silently=False)
        if sent != 1:
            raise RuntimeError("The email backend did not send the message.")
        now = timezone.now()
        submission.status = ApplicationSubmission.Status.SUBMITTED
        submission.approved_at = now
        submission.submitted_at = now
        submission.save(
            update_fields=[
                "status",
                "approved_at",
                "submitted_at",
                "updated_at",
            ]
        )
        application.submission_status = JobApplication.SubmissionStatus.SUBMITTED
        application.submission_method = "email"
        application.submission_approved_at = now
        application.status = JobApplication.Status.APPLIED
        application.applied_at = now
        application.save(
            update_fields=[
                "submission_status",
                "submission_method",
                "submission_approved_at",
                "status",
                "applied_at",
                "updated_at",
            ]
        )
        return submission
    except Exception as exc:
        logger.exception(
            "Email submission failed application_id=%s",
            application.pk,
        )
        submission.status = ApplicationSubmission.Status.FAILED
        submission.error_message = str(exc)[:4_000]
        submission.save(
            update_fields=["status", "error_message", "updated_at"]
        )
        application.submission_status = JobApplication.SubmissionStatus.FAILED
        application.save(
            update_fields=["submission_status", "updated_at"]
        )
        raise
