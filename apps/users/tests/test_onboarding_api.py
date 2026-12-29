import tempfile
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from docx import Document
from rest_framework import status
from rest_framework.test import APIClient

from apps.users.models import (
    CVDocument,
    CareerPreferences,
    CareerProfile,
    Experience,
    OnboardingSession,
)


class OnboardingAPITests(TestCase):
    def setUp(self):
        self.media_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_directory.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_directory.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="onboarding-user",
            email="onboarding@example.com",
            password="SecurePassword123!",
        )
        self.other_user = user_model.objects.create_user(
            username="another-user",
            email="another@example.com",
            password="SecurePassword123!",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.session_url = reverse("onboarding-session")

    def start_guided_session(self):
        return self.client.post(
            self.session_url,
            {
                "mode": "guided",
                "candidate_name": "Avery Candidate",
                "target_roles": ["Backend Engineer"],
                "preferred_locations": ["Remote"],
                "preferred_work_type": "remote",
            },
            format="json",
        )

    def test_start_and_interview_persist_only_the_authenticated_users_conversation(self):
        response = self.start_guided_session()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["session"]["status"], "interview")

        provider = Mock()
        provider.conduct_onboarding_interview.return_value = {
            "reply": "What did you build in that role?",
            "ready_for_cv": True,
        }
        with patch(
            "apps.users.api.onboarding.get_intelligence_provider",
            return_value=provider,
        ):
            interview_response = self.client.post(
                reverse("onboarding-interview"),
                {"message": "I built Python services at Example Co."},
                format="json",
            )

        self.assertEqual(interview_response.status_code, status.HTTP_200_OK)
        session = OnboardingSession.objects.get(user=self.user)
        self.assertEqual(session.status, OnboardingSession.Status.INTERVIEW_READY)
        self.assertEqual(session.messages[-2]["role"], "user")
        self.assertEqual(session.messages[-1]["role"], "assistant")
        provider.conduct_onboarding_interview.assert_called_once()

        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)
        self.assertIsNone(other_client.get(self.session_url).data["session"])
        self.assertEqual(
            other_client.post(
                reverse("onboarding-interview"),
                {"message": "Try to access another user's session"},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_structured_cv_intake_generates_from_each_section_and_sets_profile_experience(self):
        self.start_guided_session()
        intake = {
            "years_experience": 5,
            "introduction": "Backend engineer who enjoys making reliable services.",
            "experiences": [
                {
                    "title": "Backend Engineer",
                    "company": "Example Co",
                    "start_date": "2021",
                    "end_date": "Present",
                    "responsibilities": "Built Python services for customers.",
                    "achievements": "Reduced deployment time by 30%.",
                },
                {
                    "title": "Junior Developer",
                    "company": "Earlier Co",
                    "start_date": "2019",
                    "end_date": "2021",
                    "responsibilities": "Maintained internal tools.",
                    "achievements": "",
                },
            ],
            "education": [
                {
                    "qualification": "BSc",
                    "institution": "Example University",
                    "field_of_study": "Computer Science",
                    "graduation_year": "2019",
                }
            ],
            "technical_skills": ["Python", "Django"],
            "soft_skills": ["Mentoring", "Communication"],
            "projects": [],
            "certifications": ["AWS Certified Developer"],
        }
        intake_response = self.client.patch(
            reverse("onboarding-intake"),
            intake,
            format="json",
        )
        self.assertEqual(intake_response.status_code, status.HTTP_200_OK)
        session = OnboardingSession.objects.get(user=self.user)
        self.assertEqual(session.intake_data["years_experience"], 5)
        self.assertEqual(session.status, OnboardingSession.Status.INTERVIEW_READY)

        provider = Mock()
        provider.generate_candidate_cv.return_value = {
            "headline": "Backend Engineer",
            "headline_evidence": ["Role: Backend Engineer"],
            "summary": "Experienced backend engineer.",
            "summary_evidence": ["Professional introduction: Backend engineer"],
            "skills": [],
            "experience": [
                {
                    "title": "Backend Engineer",
                    "company": "Example Co",
                    "date_range": "2021 – Present",
                    "evidence": "Experience 1 — Role: Backend Engineer",
                    "bullets": [],
                }
            ],
            "education": [],
            "projects": [],
            "certifications": [],
        }
        with patch(
            "apps.users.api.onboarding.get_intelligence_provider",
            return_value=provider,
        ):
            generated = self.client.post(
                reverse("onboarding-cv-draft"),
                {},
                format="json",
            )

        self.assertEqual(generated.status_code, status.HTTP_200_OK)
        provider.generate_candidate_cv.assert_called_once()
        messages = provider.generate_candidate_cv.call_args.kwargs["messages"]
        message_text = "\n".join(message["content"] for message in messages)
        for expected in (
            "Years of professional experience: 5",
            (
                "Experience 2: Junior Developer at Earlier Co "
                "(2019 – 2021) | Responsibilities: Maintained internal tools."
            ),
            "Achievements and impact: Reduced deployment time by 30%.",
            "Education 1: BSc in Computer Science at Example University (2019)",
            "Transferable or soft skill: Mentoring",
            "Certification: AWS Certified Developer",
        ):
            self.assertIn(expected, message_text)

        self.client.patch(
            reverse("onboarding-draft"),
            {"cv_draft": generated.data["session"]["cv_draft"]},
            format="json",
        )
        completed = self.client.post(
            reverse("onboarding-complete"),
            {},
            format="json",
        )
        self.assertEqual(completed.status_code, status.HTTP_200_OK)
        profile = CareerProfile.objects.get(user=self.user)
        self.assertEqual(profile.year_of_experience, 5)
        self.assertEqual(profile.transferable_skills, ["Mentoring", "Communication"])
        document = CVDocument.objects.get(pk=completed.data["cv_document_id"])
        generated_cv = Document(document.file.open("rb"))
        generated_text = "\n".join(
            paragraph.text for paragraph in generated_cv.paragraphs
        )
        self.assertIn(self.user.email, generated_text)
        self.assertIn("5 years of professional experience", generated_text)

    def test_structured_intake_requires_at_least_one_cv_section_and_valid_entry_fields(self):
        self.start_guided_session()
        empty_intake = {
            "years_experience": None,
            "introduction": "",
            "experiences": [],
            "education": [],
            "technical_skills": [],
            "soft_skills": [],
            "projects": [],
            "certifications": [],
        }
        response = self.client.patch(
            reverse("onboarding-intake"),
            empty_intake,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        invalid_intake = {
            **empty_intake,
            "experiences": [
                {
                    "title": "",
                    "company": "",
                    "responsibilities": "This has no role or company.",
                }
            ],
        }
        invalid_response = self.client.patch(
            reverse("onboarding-intake"),
            invalid_intake,
            format="json",
        )
        self.assertEqual(invalid_response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_generated_cv_requires_review_and_saves_profile_after_approval(self):
        self.start_guided_session()
        session = OnboardingSession.objects.get(user=self.user)
        session.messages.extend(
            [
                {"role": "user", "content": "I work as a Backend Engineer at Example Co."},
                {"role": "user", "content": "I built Python services for customers."},
            ]
        )
        session.status = OnboardingSession.Status.INTERVIEW_READY
        session.save()
        draft = {
            "headline": "Backend Engineer",
            "headline_evidence": ["I work as a Backend Engineer at Example Co."],
            "summary": "Backend Engineer who built Python services for customers.",
            "summary_evidence": ["I built Python services for customers."],
            "skills": [
                {
                    "name": "Python",
                    "evidence": "I built Python services for customers.",
                }
            ],
            "experience": [
                {
                    "title": "Backend Engineer",
                    "company": "Example Co",
                    "date_range": "",
                    "evidence": "I work as a Backend Engineer at Example Co.",
                    "bullets": [
                        {
                            "text": "Built Python services for customers.",
                            "evidence": "I built Python services for customers.",
                        }
                    ],
                }
            ],
            "education": [],
            "projects": [],
            "certifications": [],
        }
        provider = Mock()
        provider.generate_candidate_cv.return_value = draft
        with patch(
            "apps.users.api.onboarding.get_intelligence_provider",
            return_value=provider,
        ):
            generated = self.client.post(
                reverse("onboarding-cv-draft"),
                {},
                format="json",
            )

        self.assertEqual(generated.status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post(
                reverse("onboarding-complete"),
                {},
                format="json",
            ).status_code,
            status.HTTP_409_CONFLICT,
        )

        edited_draft = generated.data["session"]["cv_draft"]
        edited_draft["summary"] = "My reviewed professional summary."
        invalid_draft = {
            **edited_draft,
            "skills": [
                {
                    **edited_draft["skills"][0],
                    "name": "S" * 101,
                }
            ],
        }
        invalid_response = self.client.patch(
            reverse("onboarding-draft"),
            {"cv_draft": invalid_draft},
            format="json",
        )
        self.assertEqual(invalid_response.status_code, status.HTTP_400_BAD_REQUEST)
        saved = self.client.patch(
            reverse("onboarding-draft"),
            {"cv_draft": edited_draft},
            format="json",
        )
        self.assertEqual(saved.status_code, status.HTTP_200_OK)
        completed = self.client.post(
            reverse("onboarding-complete"),
            {},
            format="json",
        )

        self.assertEqual(completed.status_code, status.HTTP_200_OK)
        profile = CareerProfile.objects.get(user=self.user)
        self.assertEqual(profile.related_name, "Backend Engineer")
        self.assertEqual(profile.bio, "My reviewed professional summary.")
        self.assertEqual(
            CareerPreferences.objects.get(career_profile=profile).target_job_titles,
            ["Backend Engineer"],
        )
        self.assertTrue(Experience.objects.filter(career_profile=profile).exists())
        self.assertEqual(
            list(profile.skills.values_list("name", flat=True)),
            ["Python"],
        )
        document = CVDocument.objects.get(pk=completed.data["cv_document_id"])
        self.assertEqual(document.status, CVDocument.Status.APPROVED)
        self.assertTrue(document.file.storage.exists(document.file.name))
        self.assertEqual(document.extracted_data["summary"], "My reviewed professional summary.")

    def test_uploaded_cv_must_be_owned_and_approved_before_completion(self):
        start = self.client.post(
            self.session_url,
            {
                "mode": "resume",
                "candidate_name": "Avery",
                "target_roles": ["Designer"],
                "preferred_locations": [],
                "preferred_work_type": "",
            },
            format="json",
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK)
        other_document = CVDocument.objects.create(
            user=self.other_user,
            file=ContentFile(b"other user's CV", name="other.docx"),
            original_filename="other.docx",
            status=CVDocument.Status.REVIEW,
            extracted_data={"summary": "", "skills": []},
        )

        denied = self.client.patch(
            reverse("onboarding-cv-document"),
            {"cv_document_id": other_document.pk},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_404_NOT_FOUND)

        document = CVDocument.objects.create(
            user=self.user,
            file=ContentFile(b"my CV", name="candidate.docx"),
            original_filename="candidate.docx",
            status=CVDocument.Status.REVIEW,
            extracted_data={"summary": "Designer.", "skills": []},
        )
        attached = self.client.patch(
            reverse("onboarding-cv-document"),
            {"cv_document_id": document.pk},
            format="json",
        )
        self.assertEqual(attached.status_code, status.HTTP_200_OK)
        blocked = self.client.post(reverse("onboarding-complete"), {}, format="json")
        self.assertEqual(blocked.status_code, status.HTTP_409_CONFLICT)

        self.client.post(reverse("cv-approve", args=[document.pk]), {}, format="json")
        completed = self.client.post(reverse("onboarding-complete"), {}, format="json")
        self.assertEqual(completed.status_code, status.HTTP_200_OK)
        self.assertEqual(CareerProfile.objects.get(user=self.user).related_name, "Designer")
