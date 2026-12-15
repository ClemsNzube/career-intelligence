import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.users.models import (
    CandidateSuggestion,
    CareerProfile,
    CVDocument,
    Experience,
)


class CandidateSuggestionAPITests(TestCase):
    def setUp(self):
        self.media_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_directory.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_directory.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="suggestion-owner",
            email="suggestion-owner@example.com",
            password="test-password",
        )
        self.other_user = user_model.objects.create_user(
            username="suggestion-other",
            email="suggestion-other@example.com",
            password="test-password",
        )
        self.profile = CareerProfile.objects.create(user=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.document = self._document(self.user, "Backend Engineer at Example Corp built Python APIs.")
        self.suggestion = self._suggestion(
            self.document,
            {
                "job_title": "Backend Engineer",
                "company": "Example Corp",
                "description": "Built Python APIs.",
                "responsibilities": [
                    {
                        "text": "Built Python APIs.",
                        "evidence": "Backend Engineer at Example Corp built Python APIs.",
                    }
                ],
                "technologies": ["Python"],
                "outcomes": [],
            },
            "Backend Engineer at Example Corp built Python APIs.",
        )

    @staticmethod
    def _document(user, text):
        return CVDocument.objects.create(
            user=user,
            file=ContentFile(b"cv fixture", name="candidate.docx"),
            original_filename="candidate.docx",
            status=CVDocument.Status.REVIEW,
            extracted_text=text,
        )

    @staticmethod
    def _suggestion(document, data, evidence, *, entity_type="experience", fingerprint="a" * 64):
        return CandidateSuggestion.objects.create(
            cv_document=document,
            entity_type=entity_type,
            data=data,
            evidence=evidence,
            fingerprint=fingerprint,
        )

    def test_owner_can_list_edit_and_approve_evidence_backed_suggestion(self):
        list_response = self.client.get(
            reverse("cv-suggestion-list", args=[self.document.pk])
        )
        edit_response = self.client.patch(
            reverse("candidate-suggestion-detail", args=[self.suggestion.pk]),
            {
                "data": {
                    **self.suggestion.data,
                    "description": "Python APIs.",
                }
            },
            format="json",
        )
        approve_response = self.client.post(
            reverse("candidate-suggestion-approve", args=[self.suggestion.pk]),
            {},
            format="json",
        )

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data["results"]), 1)
        self.assertEqual(edit_response.status_code, status.HTTP_200_OK)
        self.assertEqual(approve_response.status_code, status.HTTP_200_OK)
        self.assertEqual(approve_response.data["duplicate"], False)
        self.document.refresh_from_db()
        self.assertEqual(self.document.status, CVDocument.Status.APPROVED)
        experience = Experience.objects.get(career_profile=self.profile)
        self.assertEqual(experience.job_title, "Backend Engineer")
        self.assertEqual(experience.company, "Example Corp")
        self.assertEqual(experience.responsibilities, ["Built Python APIs."])
        self.assertEqual(experience.technologies, ["Python"])
        self.assertEqual(experience.description, "Python APIs.")

    def test_suggestion_evidence_must_be_present_in_original_cv(self):
        response = self.client.patch(
            reverse("candidate-suggestion-detail", args=[self.suggestion.pk]),
            {"evidence": "Invented experience at another company."},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.suggestion.refresh_from_db()
        self.assertEqual(
            self.suggestion.evidence,
            "Backend Engineer at Example Corp built Python APIs.",
        )

    def test_rejecting_suggestion_does_not_create_profile_data(self):
        response = self.client.post(
            reverse("candidate-suggestion-reject", args=[self.suggestion.pk]),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["suggestion"]["status"],
            CandidateSuggestion.Status.REJECTED,
        )
        self.assertFalse(Experience.objects.exists())

    def test_approving_duplicate_does_not_create_or_overwrite_record(self):
        existing = Experience.objects.create(
            career_profile=self.profile,
            job_title="Backend Engineer",
            company="Example Corp",
            description="Candidate-entered description.",
        )

        response = self.client.post(
            reverse("candidate-suggestion-approve", args=[self.suggestion.pk]),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["duplicate"])
        self.assertEqual(Experience.objects.count(), 1)
        existing.refresh_from_db()
        self.assertEqual(existing.description, "Candidate-entered description.")

    def test_foreign_user_cannot_view_or_review_suggestions(self):
        self.client.force_authenticate(user=self.other_user)

        list_response = self.client.get(
            reverse("cv-suggestion-list", args=[self.document.pk])
        )
        detail_response = self.client.get(
            reverse("candidate-suggestion-detail", args=[self.suggestion.pk])
        )
        approve_response = self.client.post(
            reverse("candidate-suggestion-approve", args=[self.suggestion.pk]),
            {},
            format="json",
        )

        self.assertEqual(list_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(detail_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(approve_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Experience.objects.exists())

    def test_incomplete_suggestion_cannot_be_approved(self):
        self.suggestion.data = {"job_title": "Backend Engineer"}
        self.suggestion.save(update_fields=["data"])

        response = self.client.post(
            reverse("candidate-suggestion-approve", args=[self.suggestion.pk]),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.suggestion.refresh_from_db()
        self.assertEqual(self.suggestion.status, CandidateSuggestion.Status.PENDING)
        self.assertFalse(Experience.objects.exists())
