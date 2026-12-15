from datetime import date
import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.intelligence.candidates.services import build_candidate_intelligence
from apps.matching.services.match_job_to_profile import match_job_to_profile
from apps.users.models import (
    Achievement,
    CareerProfile,
    Certification,
    Education,
    Experience,
    Project,
)


class CandidateIntelligenceTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="candidate-intelligence")
        self.profile = CareerProfile.objects.create(
            user=user,
            career_level="Senior",
            additional_skills=["Python"],
            transferable_skills=["Mentoring"],
        )
        self.first_experience = Experience.objects.create(
            career_profile=self.profile,
            job_title="Backend Engineer",
            company="Example One",
            start_date=date(2020, 1, 1),
            end_date=date(2022, 1, 1),
            responsibilities=["Designed APIs"],
            technologies=["Django"],
            outcomes=["Improved reliability"],
        )
        Experience.objects.create(
            career_profile=self.profile,
            job_title="Senior Backend Engineer",
            company="Example Two",
            start_date=date(2021, 1, 1),
            end_date=date(2023, 1, 1),
        )
        Education.objects.create(
            career_profile=self.profile,
            institution="Example University",
            degree="BSc",
            qualification="Computer Science",
        )
        Project.objects.create(
            career_profile=self.profile,
            name="Career Platform",
            technologies=["PostgreSQL"],
            outcomes=["Launched recommendations"],
        )
        Certification.objects.create(
            career_profile=self.profile,
            name="Cloud Practitioner",
            issuing_organization="Example Cloud",
        )
        Achievement.objects.create(
            career_profile=self.profile,
            title="Reduced latency",
            metric="30%",
        )

    def test_candidate_service_consolidates_approved_records_and_unique_experience_time(self):
        candidate = build_candidate_intelligence(self.profile)

        json.dumps(candidate)
        self.assertEqual(candidate["career_level"], "Senior")
        self.assertEqual(candidate["years_of_experience"], 3)
        self.assertEqual(
            set(candidate["skills"]),
            {"Python", "Django", "PostgreSQL"},
        )
        self.assertEqual(candidate["transferable_skills"], ["Mentoring"])
        backend_experience = next(
            item
            for item in candidate["experience"]
            if item["job_title"] == "Backend Engineer"
        )
        self.assertEqual(backend_experience["responsibilities"], ["Designed APIs"])
        self.assertEqual(candidate["education"][0]["institution"], "Example University")
        self.assertEqual(candidate["projects"][0]["technologies"], ["PostgreSQL"])
        self.assertEqual(candidate["certifications"][0]["name"], "Cloud Practitioner")
        self.assertEqual(candidate["achievements"][0]["metric"], "30%")

    def test_matching_uses_saved_structured_skills_and_experience_when_profile_values_absent(self):
        result = match_job_to_profile(
            self.profile,
            {
                "title": "Backend Engineer",
                "location": "",
                "work_type": "",
                "min_years_experience": 2,
                "skills": ["Python", "Django"],
            },
        )

        self.assertEqual(result["skill"], 1.0)
        self.assertEqual(result["experience"], 1.0)
