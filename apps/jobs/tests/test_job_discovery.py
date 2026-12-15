import json
from datetime import timedelta
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.intelligence.ai.providers.base import AIProviderError
from apps.intelligence.ai.providers.structured import StructuredIntelligenceProvider
from apps.jobs.models import (
    Job,
    JobIngestionLog,
    JobSource,
    JobSourceListing,
    JobSourceRun,
)
from apps.jobs.services.adapters import (
    AdzunaJobAdapter,
    GreenhouseJobAdapter,
    JobSourceAdapterError,
    JoobleJobAdapter,
    LeverJobAdapter,
    LinkedInJobAdapter,
    IndeedJobAdapter,
)
from apps.jobs.services.ingestion import JobIngestionService, JobParser
from apps.jobs.services.scheduling import JobSourceIngestionRunner
from apps.matching.services.match_job_to_profile import match_job_to_profile
from apps.skills.models import Skill
from apps.users.models import CareerProfile


class JobParserTests(SimpleTestCase):
    def test_normalizes_source_dates_salary_work_type_and_employment_type(self):
        parsed = JobParser.parse(
            {
                "external_id": "listing-1",
                "title": "Engineer",
                "company_name": "Example",
                "description": "Work remotely with the team.",
                "location": "Canada",
                "employment_type": "Part-time",
                "application_url": "https://example.com/jobs/1",
                "posted_at": 1_767_225_600_000,
                "expires_at": "2027-01-31",
                "salary": {
                    "min": 85_000,
                    "max": 105_000,
                    "currency": "CAD",
                    "interval": "yearly",
                },
                "required_skills": ["Python"],
                "preferred_skills": ["Django"],
                "eligible_regions": ["Canada"],
            }
        )

        self.assertEqual(parsed.work_type, "remote")
        self.assertEqual(parsed.employment_type, "part_time")
        self.assertEqual(parsed.salary_min, 85_000)
        self.assertEqual(parsed.salary_currency, "CAD")
        self.assertEqual(parsed.salary_period, "yearly")
        self.assertEqual(parsed.required_skills, ["Python"])
        self.assertEqual(parsed.preferred_skills, ["Django"])
        self.assertEqual(parsed.eligible_regions, ["Canada"])
        self.assertIsNotNone(parsed.posted_at)
        self.assertEqual(parsed.expires_at.date().isoformat(), "2027-01-31")
        remote_region = JobParser.parse(
            {
                "work_type": "remote",
                "location": "Remote - Canada",
            }
        )
        self.assertEqual(remote_region.eligible_regions, ["Canada"])
        unspecified = JobParser.parse({"title": "Engineer"})
        self.assertEqual(unspecified.work_type, "unspecified")
        self.assertEqual(unspecified.employment_type, "unspecified")

    def test_rejects_invalid_salary_range_without_reversing_it(self):
        parsed = JobParser.parse(
            {
                "salary_min": 120_000,
                "salary_max": 90_000,
            }
        )

        self.assertIsNone(parsed.salary_min)
        self.assertIsNone(parsed.salary_max)


class JobSourceAdapterTests(TestCase):
    def setUp(self):
        self.greenhouse = JobSource.objects.create(
            name="Acme",
            slug="acme-greenhouse",
            connector="greenhouse",
            configuration={"board_token": "acme", "company_name": "Acme Inc"},
        )
        self.lever = JobSource.objects.create(
            name="Beta",
            slug="beta-lever",
            connector="lever",
            configuration={"site": "beta", "region": "eu"},
        )

    def test_greenhouse_maps_job_board_fields_and_keeps_raw_payload(self):
        listing = {
            "id": 123,
            "title": "Backend Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
            "first_published": "2026-12-01T10:00:00Z",
            "application_deadline": "2027-01-01",
            "location": {"name": "Remote - Canada"},
            "content": "<p>Build Python services.</p>",
            "metadata": [{"name": "Employment Type", "value": "Full-time"}],
            "pay_input_ranges": [
                {
                    "min_cents": 10_000_000,
                    "max_cents": 15_000_000,
                    "currency_type": "USD",
                    "interval": "Yearly",
                }
            ],
        }
        adapter = GreenhouseJobAdapter(self.greenhouse)
        with self.subTest("GET published board listing"):
            adapter._request_json = Mock(return_value={"jobs": [listing]})
            jobs = adapter.fetch_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["external_id"], "123")
        self.assertEqual(jobs[0]["company_name"], "Acme Inc")
        self.assertEqual(jobs[0]["location"], "Remote - Canada")
        self.assertEqual(jobs[0]["raw_payload"], listing)

    def test_greenhouse_requires_configured_board_token(self):
        self.greenhouse.configuration = {}
        adapter = GreenhouseJobAdapter(self.greenhouse)

        with self.assertRaises(JobSourceAdapterError):
            adapter.fetch_jobs()

    def test_lever_maps_site_fields_and_keeps_raw_payload(self):
        listing = {
            "id": "lever-1",
            "text": "Senior Engineer",
            "hostedUrl": "https://jobs.lever.co/beta/lever-1",
            "applyUrl": "https://jobs.lever.co/beta/lever-1/apply",
            "createdAt": 1_767_225_600_000,
            "categories": {
                "location": "Remote",
                "commitment": "Full-time",
                "team": "Engineering",
            },
            "workplaceType": "Remote",
            "descriptionPlain": "Build distributed systems.",
            "lists": [{"text": "Requirements", "content": "<li>Python</li>"}],
            "salaryRange": {
                "currency": "EUR",
                "interval": "yearly",
                "min": 90_000,
                "max": 110_000,
            },
        }
        adapter = LeverJobAdapter(self.lever)
        adapter._request_json = Mock(return_value=[listing])

        jobs = adapter.fetch_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Senior Engineer")
        self.assertEqual(jobs[0]["location"], "Remote")
        self.assertEqual(jobs[0]["employment_type"], "Full-time")
        self.assertEqual(jobs[0]["raw_payload"], listing)
        self.assertIn("Python", jobs[0]["description"])
        adapter._request_json.assert_called_once()
        self.assertIn("api.eu.lever.co", adapter._request_json.call_args.args[0])

    def test_lever_fetches_all_pages(self):
        adapter = LeverJobAdapter(self.lever)
        first_page = [
            {
                "id": f"lever-{index}",
                "text": "Engineer",
                "hostedUrl": f"https://jobs.lever.co/beta/{index}",
                "categories": {},
            }
            for index in range(adapter.page_size)
        ]
        adapter._request_json = Mock(side_effect=[first_page, []])

        jobs = adapter.fetch_jobs()

        self.assertEqual(len(jobs), adapter.page_size)
        self.assertEqual(adapter._request_json.call_count, 2)
        self.assertIn("skip=100", adapter._request_json.call_args_list[1].args[0])

    def test_http_rate_limit_is_retryable_and_respects_retry_after(self):
        adapter = GreenhouseJobAdapter()
        error = HTTPError(
            "https://boards-api.greenhouse.io",
            429,
            "Rate limited",
            {"Retry-After": "7"},
            None,
        )
        opener = Mock()
        opener.open.side_effect = error

        with patch(
            "apps.jobs.services.adapters.build_opener",
            return_value=opener,
        ):
            with self.assertRaises(JobSourceAdapterError) as raised:
                adapter._request_json(
                    "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
                    "boards-api.greenhouse.io",
                )

        self.assertTrue(raised.exception.retryable)
        self.assertEqual(raised.exception.retry_after, 7)


class JobRequirementExtractionTests(SimpleTestCase):
    class Provider(StructuredIntelligenceProvider):
        provider_name = "test"

        def __init__(self, response):
            self.response = response

        def _complete_json(self, _system_prompt, _payload):
            return self.response

    def test_job_requirements_are_returned_only_with_verbatim_evidence(self):
        response = {
            "required_skills": [
                {"name": "Python", "evidence": "Python"},
            ],
            "preferred_skills": [
                {"name": "Django", "evidence": "Django is preferred."},
            ],
            "minimum_experience": {
                "years": 3,
                "evidence": "At least 3 years of experience.",
            },
            "education_requirements": [
                {
                    "text": "Bachelor's degree",
                    "evidence": "Bachelor's degree required.",
                }
            ],
            "responsibilities": [
                {
                    "text": "Build Python services",
                    "evidence": "Build Python services.",
                }
            ],
            "eligible_regions": [
                {"text": "Canada", "evidence": "Remote within Canada."}
            ],
        }
        provider = self.Provider(response)

        result = provider.extract_job_requirements(
            "Python. Django is preferred. At least 3 years of experience. "
            "Bachelor's degree required. Build Python services. "
            "Remote within Canada."
        )

        self.assertEqual(result["required_skills"][0]["name"], "Python")
        self.assertEqual(result["minimum_experience"]["years"], 3)
        self.assertEqual(result["eligible_regions"][0]["text"], "Canada")

    def test_job_requirement_claim_without_matching_listing_quote_is_rejected(self):
        provider = self.Provider(
            {
                "required_skills": [
                    {"name": "Rust", "evidence": "Python required."},
                ],
                "minimum_experience": {"years": None, "evidence": ""},
            }
        )

        with self.assertRaises(AIProviderError):
            provider.extract_job_requirements("Python required.")


class MultiSourceAdapterTests(TestCase):
    def test_adzuna_normalizes_listing_and_paginates_until_count(self):
        source = JobSource.objects.create(
            name="Adzuna UK",
            slug="adzuna-uk",
            connector="adzuna",
            configuration={
                "app_id": "test-id",
                "app_key": "test-key",
                "country": "gb",
                "keywords": ["python"],
                "locations": ["London"],
                "salary_min": 50000,
                "employment_types": ["full_time"],
            },
            search_keywords=["python"],
            target_countries=["gb"],
            target_locations=["London"],
            employment_types=["full_time"],
        )
        adapter = AdzunaJobAdapter(source)
        adapter._request_json = Mock(
            side_effect=[
                {
                    "count": 1,
                    "results": [
                        {
                            "id": "adzuna-1",
                            "title": "Python Engineer",
                            "description": "Build remote Python services.",
                            "created": "2026-12-10T10:00:00Z",
                            "redirect_url": "https://www.adzuna.co.uk/jobs/123",
                            "salary_min": 60000,
                            "salary_max": 80000,
                            "contract_time": "full_time",
                            "contract_type": "permanent",
                            "company": {"display_name": "Example Ltd"},
                            "location": {
                                "display_name": "London",
                                "area": ["UK", "London"],
                            },
                            "category": {"label": "IT Jobs"},
                        }
                    ],
                }
            ]
        )

        jobs = adapter.fetch_jobs()

        self.assertEqual(len(jobs), 1)
        listing = jobs[0]
        self.assertEqual(listing["external_id"], "adzuna-1")
        self.assertEqual(listing["company_name"], "Example Ltd")
        self.assertEqual(listing["country"], "gb")
        self.assertEqual(listing["salary_currency"], "GBP")
        self.assertEqual(listing["work_type"], "remote")
        self.assertEqual(listing["employment_type"], "full_time")
        self.assertEqual(listing["raw_payload"]["id"], "adzuna-1")
        request_url = adapter._request_json.call_args.args[0]
        self.assertIn("/jobs/gb/search/1", request_url)
        self.assertIn("where=London", request_url)
        self.assertIn("what=python", request_url)

    def test_adzuna_requires_credentials(self):
        source = JobSource.objects.create(
            name="Adzuna",
            slug="adzuna-no-creds",
            connector="adzuna",
            configuration={"country": "gb"},
        )
        adapter = AdzunaJobAdapter(source)

        with override_settings(ADZUNA_APP_ID="", ADZUNA_APP_KEY=""):
            with self.assertRaisesRegex(JobSourceAdapterError, "ADZUNA"):
                adapter.fetch_jobs()

    def test_adzuna_rejects_invalid_response(self):
        source = JobSource.objects.create(
            name="Adzuna",
            slug="adzuna-invalid",
            connector="adzuna",
            configuration={
                "app_id": "test",
                "app_key": "test",
                "country": "gb",
            },
        )
        adapter = AdzunaJobAdapter(source)
        adapter._request_json = Mock(return_value={"unexpected": []})

        with self.assertRaisesRegex(JobSourceAdapterError, "invalid jobs list"):
            adapter.fetch_jobs()

    def test_jooble_normalizes_posted_job_and_calls_regional_endpoint(self):
        source = JobSource.objects.create(
            name="Jooble EU",
            slug="jooble-eu",
            connector="jooble",
            configuration={
                "api_key": "test-key",
                "region": "eu",
                "country": "de",
                "keywords": ["django"],
                "locations": ["Berlin"],
                "salary_min": 60000,
                "currency": "EUR",
            },
        )
        adapter = JoobleJobAdapter(source)
        adapter._post_json = Mock(
            side_effect=[
                {
                    "totalCount": 1,
                    "jobs": [
                        {
                            "id": "jooble-1",
                            "title": "Django Developer",
                            "company": "Example GmbH",
                            "snippet": "Build Django APIs. Remote in Germany.",
                            "location": "Berlin",
                            "updated": "2026-12-11T12:00:00Z",
                            "salary": "€60000-80000",
                            "employment_type": "Full-time",
                            "link": "https://example.com/jobs/jooble-1",
                        }
                    ],
                },
                {
                    "totalCount": 1,
                    "jobs": [],
                },
            ]
        )

        jobs = adapter.fetch_jobs()

        self.assertEqual(len(jobs), 1)
        listing = jobs[0]
        self.assertEqual(listing["external_id"], "jooble-1")
        self.assertEqual(listing["company_name"], "Example GmbH")
        self.assertEqual(listing["country"], "DE")
        self.assertEqual(listing["work_type"], "remote")
        self.assertEqual(listing["application_url"], "https://example.com/jobs/jooble-1")
        self.assertEqual(listing["raw_payload"]["id"], "jooble-1")
        first_url = adapter._post_json.call_args_list[0].args[0]
        self.assertIn("jooble.org/api/test-key", first_url)
        self.assertEqual(
            adapter._post_json.call_args_list[0].args[2]["location"],
            "Berlin",
        )

    def test_jooble_requires_api_key(self):
        source = JobSource.objects.create(
            name="Jooble",
            slug="jooble-no-key",
            connector="jooble",
            configuration={"region": "global"},
        )
        adapter = JoobleJobAdapter(source)

        with override_settings(JOOBLE_API_KEY=""):
            with self.assertRaisesRegex(JobSourceAdapterError, "JOOBLE"):
                adapter.fetch_jobs()

    def test_jooble_rejects_invalid_response(self):
        source = JobSource.objects.create(
            name="Jooble",
            slug="jooble-invalid",
            connector="jooble",
            configuration={"api_key": "test", "keywords": ["python"]},
        )
        adapter = JoobleJobAdapter(source)
        adapter._post_json = Mock(return_value={"unexpected": []})

        with self.assertRaisesRegex(JobSourceAdapterError, "invalid jobs list"):
            adapter.fetch_jobs()

    def test_linkedin_manual_url_and_detail_entry_preserve_original_url(self):
        source = JobSource.objects.create(
            name="LinkedIn User URLs",
            slug="linkedin-user-urls",
            connector="linkedin",
            configuration={
                "manual_listings": [
                    {
                        "external_id": "linkedin-url-1",
                        "title": "Platform Engineer",
                        "company_name": "Example",
                        "description": "User-provided listing detail.",
                        "location": "Remote",
                        "country": "gb",
                        "application_url": "https://www.linkedin.com/jobs/view/123",
                    }
                ]
            },
        )
        adapter = LinkedInJobAdapter(source)

        jobs = adapter.fetch_jobs()

        self.assertEqual(len(jobs), 1)
        self.assertFalse(adapter.live_ingestion)
        self.assertEqual(
            jobs[0]["application_url"],
            "https://www.linkedin.com/jobs/view/123",
        )
        self.assertEqual(jobs[0]["raw_payload"]["external_id"], "linkedin-url-1")

    def test_indeed_connector_is_readiness_only_until_approved_access_exists(self):
        source = JobSource.objects.create(
            name="Indeed",
            slug="indeed",
            connector="indeed",
            configuration={},
        )
        adapter = IndeedJobAdapter(source)

        self.assertFalse(adapter.live_ingestion)
        with self.assertRaisesRegex(JobSourceAdapterError, "approved Indeed"):
            adapter.fetch_jobs()


class JobDiscoveryLifecycleTests(TestCase):
    def setUp(self):
        self.source = JobSource.objects.create(
            name="Example Board",
            slug="example-board",
            connector="greenhouse",
            configuration={"board_token": "example"},
        )

    def payload(self, **overrides):
        return {
            "external_id": "external-1",
            "title": "Backend Engineer",
            "company_name": "Example Co",
            "description": "Build Python services.",
            "location": "Remote",
            "work_type": "remote",
            "employment_type": "full_time",
            "application_url": "https://example.com/jobs/1",
            "source_url": "https://example.com/jobs/1?utm_source=board",
            "raw_payload": {"original": "payload"},
            **overrides,
        }

    def test_canonical_url_deduplicates_but_distinct_job_details_do_not(self):
        first = self.payload()
        JobIngestionService(source=self.source).ingest([first])
        other_source = JobSource.objects.create(
            name="Other Board",
            slug="other-board",
        )
        same_listing = self.payload(
            external_id="external-2",
            source_url="https://example.com/jobs/1?utm_medium=email",
            description="Updated description for the same canonical listing.",
        )

        duplicate_result = JobIngestionService(source=other_source).ingest(
            [same_listing]
        )
        distinct_result = JobIngestionService(source=other_source).ingest(
            [
                self.payload(
                    external_id="external-3",
                    application_url="https://example.com/jobs/2",
                    source_url="https://example.com/jobs/2",
                    description="Build Python services with a different vacancy scope.",
                )
            ]
        )

        self.assertEqual(duplicate_result["updated_count"], 1)
        self.assertEqual(distinct_result["created_count"], 1)
        self.assertEqual(Job.objects.count(), 2)
        self.assertEqual(
            Job.objects.get(source="example-board").description,
            "Build Python services.",
        )
        self.assertEqual(JobSourceListing.objects.count(), 3)
        self.assertEqual(
            JobSourceListing.objects.get(
                source=self.source,
                source_listing_id="external-1",
            ).raw_payload,
            {"original": "payload"},
        )

    def test_successful_empty_snapshot_deactivates_without_deleting_history(self):
        user = get_user_model().objects.create_user(
            username="candidate",
            password="secret",
        )
        JobIngestionService(source=self.source).ingest([self.payload()])
        job = Job.objects.get()
        from apps.applications.models import JobApplication

        application = JobApplication.objects.create(user=user, job=job)

        JobIngestionService(source=self.source).ingest(
            [],
            complete_snapshot=True,
        )

        job.refresh_from_db()
        application.refresh_from_db()
        listing = JobSourceListing.objects.get(job=job)
        self.assertFalse(job.is_active)
        self.assertFalse(listing.is_active)
        self.assertEqual(application.job_id, job.pk)
        self.assertEqual(listing.raw_payload, {"original": "payload"})

    def test_delete_archives_job_and_preserves_application_history(self):
        from apps.applications.models import JobApplication

        user = get_user_model().objects.create_user(
            username="applicant",
            password="secret",
        )
        JobIngestionService(source=self.source).ingest([self.payload()])
        job = Job.objects.get()
        application = JobApplication.objects.create(user=user, job=job)

        response = self.client.delete(f"/api/jobs/{job.pk}/")

        job.refresh_from_db()
        application.refresh_from_db()
        self.assertEqual(response.status_code, 204)
        self.assertFalse(job.is_active)
        self.assertEqual(application.job_id, job.pk)
        self.assertTrue(JobSourceListing.objects.filter(job=job).exists())

    def test_failed_partial_snapshot_does_not_deactivate_unseen_listings(self):
        JobIngestionService(source=self.source).ingest([self.payload()])
        JobIngestionService(source=self.source).ingest(
            [{"title": "", "company_name": "Broken"}],
            complete_snapshot=True,
        )

        listing = JobSourceListing.objects.get()

        self.assertTrue(listing.is_active)
        self.assertTrue(listing.job.is_active)

    def test_discovery_api_filters_country_source_remote_salary_and_publication(self):
        source = JobSource.objects.create(
            name="Adzuna UK",
            slug="adzuna-uk",
            connector="adzuna",
        )
        job = Job.objects.create(
            title="Remote Python Engineer",
            company_name="Example UK",
            description="Build Python services.",
            location="London",
            country="gb",
            region="London",
            work_type="remote",
            employment_type="full_time",
            application_url="https://example.com/jobs/uk-python",
            source="adzuna",
            posted_at=timezone.now() - timedelta(days=2),
            salary_min=60000,
            salary_max=80000,
        )
        JobSourceListing.objects.create(
            job=job,
            source=source,
            source_listing_id="uk-1",
            source_url="https://example.com/jobs/uk-python",
            application_url="https://example.com/jobs/uk-python",
            raw_payload={"id": "uk-1"},
        )
        Job.objects.create(
            title="Office Java Engineer",
            company_name="Example DE",
            description="Build Java services.",
            location="Berlin",
            country="de",
            region="Berlin",
            work_type="onsite",
            employment_type="full_time",
            application_url="https://example.com/jobs/de-java",
            source="jooble",
            posted_at=timezone.now() - timedelta(days=20),
            salary_min=40000,
            salary_max=50000,
        )

        response = self.client.get(
            "/api/jobs/",
            {
                "country": "gb",
                "region": "London",
                "source": "adzuna",
                "remote_only": "true",
                "salary_min": "55000",
                "salary_max": "85000",
                "posted_after": (timezone.now() - timedelta(days=3)).isoformat(),
                "search": "python",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], job.pk)

    def test_ingestion_retries_transient_connector_failure_and_logs_success(self):
        class Adapter:
            def __init__(self):
                self.calls = 0

            def fetch_jobs(self):
                self.calls += 1
                if self.calls == 1:
                    raise JobSourceAdapterError("temporary", retryable=True)
                return []

        sleep = Mock()
        result = JobSourceIngestionRunner(
            max_attempts=2,
            sleep=sleep,
            base_retry_delay_seconds=1,
        ).run_source(
            self.source,
            force=True,
            adapter=Adapter(),
        )

        self.source.refresh_from_db()
        run = JobSourceRun.objects.get(source=self.source)
        self.assertEqual(result["status"], JobSourceRun.Status.SUCCEEDED)
        self.assertEqual(result["attempt_count"], 2)
        self.assertEqual(run.attempt_count, 2)
        self.assertEqual(sleep.call_args.args[0], 1)
        self.assertIsNotNone(self.source.last_successful_sync)

    def test_failed_connector_attempts_are_logged_and_backed_off(self):
        class Adapter:
            def fetch_jobs(self):
                raise JobSourceAdapterError("unavailable", retryable=True)

        result = JobSourceIngestionRunner(
            max_attempts=2,
            sleep=Mock(),
        ).run_source(
            self.source,
            force=True,
            adapter=Adapter(),
        )

        self.source.refresh_from_db()
        run = JobSourceRun.objects.get(source=self.source)
        self.assertEqual(result["status"], JobSourceRun.Status.FAILED)
        self.assertEqual(run.error_message, "unavailable")
        self.assertEqual(self.source.consecutive_failures, 1)
        self.assertGreater(self.source.next_fetch_at, timezone.now())

    def test_provider_failure_preserves_ingested_listing_and_is_logged(self):
        class FailedProvider:
            provider_name = "test"

            def extract_job_requirements(self, _description):
                raise AIProviderError("provider unavailable")

        result = JobIngestionService(
            source=self.source,
            intelligence_provider=FailedProvider(),
        ).ingest([self.payload()])

        self.assertEqual(result["created_count"], 1)
        self.assertEqual(result["enrichment_failed_count"], 1)
        self.assertEqual(Job.objects.count(), 1)
        self.assertTrue(JobSourceListing.objects.get().is_active)
        self.assertTrue(
            JobIngestionLog.objects.filter(
                job=Job.objects.get(),
                status="failed",
                error_message="provider unavailable",
            ).exists()
        )

    def test_expired_listing_is_archived_by_scheduler_without_deletion(self):
        expired_at = timezone.now() - timedelta(days=1)
        result = JobIngestionService(source=self.source).ingest(
            [self.payload(expires_at=expired_at)]
        )
        job = Job.objects.get()
        self.assertFalse(job.is_active)
        self.assertEqual(result["created_count"], 1)
        self.assertTrue(JobSourceListing.objects.filter(job=job).exists())

    def test_expiry_archiving_runs_without_due_source_ingestion(self):
        JobIngestionService(source=self.source).ingest(
            [
                self.payload(
                    expires_at=timezone.now() - timedelta(hours=1),
                )
            ]
        )
        job = Job.objects.get()
        listing = JobSourceListing.objects.get(job=job)
        job.is_active = True
        job.save(update_fields=["is_active"])
        listing.is_active = True
        listing.save(update_fields=["is_active"])

        archived_count = JobIngestionService.archive_expired_listings()

        job.refresh_from_db()
        self.assertEqual(archived_count, 1)
        self.assertFalse(job.is_active)
        self.assertTrue(JobSourceListing.objects.filter(job=job).exists())

    def test_structured_required_skills_participate_in_existing_match_score(self):
        user = get_user_model().objects.create_user(
            username="matcher",
            password="secret",
        )
        profile = CareerProfile.objects.create(
            user=user,
            related_name="Python Engineer",
            preferred_work_type="remote",
            preferred_locations=["Remote"],
        )
        python = Skill.objects.create(name="Python", slug="python")
        profile.skills.add(python)
        job = Job.objects.create(
            title="Python Engineer",
            company_name="Example Co",
            description="Build Python systems.",
            location="Remote",
            work_type="remote",
            employment_type="full_time",
            application_url="https://example.com/jobs/match",
            required_skills=["Python"],
        )

        result = match_job_to_profile(profile, job)

        self.assertEqual(result["skill"], 1.0)
        self.assertTrue(result["match"])

    def test_job_api_accepts_and_returns_structured_listing_fields(self):
        response = self.client.post(
            "/api/jobs/",
            {
                "title": "Data Engineer",
                "company_name": "Example Co",
                "description": "Build data systems.",
                "location": "Toronto",
                "work_type": "hybrid",
                "employment_type": "contract",
                "application_url": "https://example.com/jobs/api-data",
                "source": "manual",
                "salary_min": "80000.00",
                "salary_max": "100000.00",
                "salary_currency": "CAD",
                "salary_period": "yearly",
                "required_skills": ["Python"],
                "preferred_skills": ["Airflow"],
                "eligible_regions": ["Canada"],
                "education_requirements": ["Bachelor's degree"],
                "responsibilities": ["Build data pipelines"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["salary_currency"], "CAD")
        self.assertEqual(response.data["required_skills"], ["Python"])
        self.assertEqual(response.data["eligible_regions"], ["Canada"])

    def test_description_edit_invalidates_old_ai_evidence(self):
        job = Job.objects.create(
            title="Python Engineer",
            company_name="Example Co",
            description="Build Python services.",
            location="Remote",
            work_type="remote",
            employment_type="full_time",
            application_url="https://example.com/jobs/evidence",
            requirements_evidence={
                "required_skills": [
                    {"name": "Python", "evidence": "Build Python services."}
                ]
            },
            intelligence_provider="openai",
            intelligence_updated_at=timezone.now(),
        )

        response = self.client.patch(
            f"/api/jobs/{job.pk}/",
            data=json.dumps({"description": "Build Go services."}),
            content_type="application/json",
        )

        job.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(job.requirements_evidence, {})
        self.assertEqual(job.intelligence_provider, "")
        self.assertIsNone(job.intelligence_updated_at)
