import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

from django.conf import settings

from apps.jobs.models import JobSource

logger = logging.getLogger(__name__)


class JobSourceAdapterError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        retry_after: int | None = None,
    ):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class _SameHostRedirectHandler(HTTPRedirectHandler):
    def __init__(self, allowed_host: str):
        super().__init__()
        self.allowed_host = allowed_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).hostname != self.allowed_host:
            raise HTTPError(
                req.full_url,
                code,
                "Refusing a cross-host job-source redirect.",
                headers,
                fp,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class BaseJobSourceAdapter(ABC):
    slug = "base"
    max_response_bytes = 25 * 1024 * 1024
    live_ingestion = True

    def __init__(self, source: JobSource | str | None = None):
        self.source_record = source if isinstance(source, JobSource) else None
        self.source = (
            source.slug if isinstance(source, JobSource)
            else source or self.slug
        )

    @abstractmethod
    def fetch_jobs(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    def _configuration(self) -> dict[str, Any]:
        if self.source_record is None:
            return {}
        configuration = self.source_record.configuration
        return configuration if isinstance(configuration, dict) else {}

    def _company_name(self) -> str:
        return (
            str(self._configuration().get("company_name") or "").strip()
            or (self.source_record.name if self.source_record else self.source.title())
        )

    @staticmethod
    def _request_json(url: str, expected_host: str) -> Any:
        if urlparse(url).scheme != "https" or urlparse(url).hostname != expected_host:
            raise JobSourceAdapterError("Job-source URL is not an approved HTTPS endpoint.")
        request = Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": getattr(
                    settings,
                    "JOB_SOURCE_USER_AGENT",
                    "CareerIntelligenceJobAggregator/1.0",
                ),
            },
        )
        opener = build_opener(_SameHostRedirectHandler(expected_host))
        try:
            with opener.open(
                request,
                timeout=getattr(settings, "JOB_SOURCE_HTTP_TIMEOUT", 20),
            ) as response:
                body = response.read(BaseJobSourceAdapter.max_response_bytes + 1)
                if len(body) > BaseJobSourceAdapter.max_response_bytes:
                    raise JobSourceAdapterError(
                        "Job source response exceeded the configured size limit."
                    )
                return json.loads(body)
        except HTTPError as exc:
            retry_after = None
            try:
                retry_after = int((exc.headers or {}).get("Retry-After"))
            except (TypeError, ValueError):
                pass
            retryable = exc.code == 429 or exc.code >= 500
            logger.warning(
                "Job source returned HTTP status %s host=%s",
                exc.code,
                expected_host,
            )
            raise JobSourceAdapterError(
                f"Job source returned HTTP status {exc.code}.",
                retryable=retryable,
                retry_after=retry_after,
            ) from exc
        except (URLError, TimeoutError, ConnectionError) as exc:
            logger.warning(
                "Job source request failed host=%s error=%s",
                expected_host,
                exc.__class__.__name__,
            )
            raise JobSourceAdapterError(
                "Could not connect to the configured job source.",
                retryable=True,
            ) from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise JobSourceAdapterError(
                "Job source returned invalid JSON."
            ) from exc
        except OSError as exc:
            raise JobSourceAdapterError(
                "Could not read the job-source response.",
                retryable=True,
            ) from exc

    @staticmethod
    def _post_json(url: str, expected_host: str, payload: dict[str, Any]) -> Any:
        if urlparse(url).scheme != "https" or urlparse(url).hostname != expected_host:
            raise JobSourceAdapterError("Job-source URL is not an approved HTTPS endpoint.")
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            url,
            data=body,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": getattr(
                    settings,
                    "JOB_SOURCE_USER_AGENT",
                    "CareerIntelligenceJobAggregator/1.0",
                ),
            },
            method="POST",
        )
        opener = build_opener(_SameHostRedirectHandler(expected_host))
        try:
            with opener.open(
                request,
                timeout=getattr(settings, "JOB_SOURCE_HTTP_TIMEOUT", 20),
            ) as response:
                response_body = response.read(BaseJobSourceAdapter.max_response_bytes + 1)
                if len(response_body) > BaseJobSourceAdapter.max_response_bytes:
                    raise JobSourceAdapterError(
                        "Job source response exceeded the configured size limit."
                    )
                return json.loads(response_body)
        except HTTPError as exc:
            retry_after = None
            try:
                retry_after = int((exc.headers or {}).get("Retry-After"))
            except (TypeError, ValueError):
                pass
            raise JobSourceAdapterError(
                f"Job source returned HTTP status {exc.code}.",
                retryable=exc.code == 429 or exc.code >= 500,
                retry_after=retry_after,
            ) from exc
        except (URLError, TimeoutError, ConnectionError) as exc:
            raise JobSourceAdapterError(
                "Could not connect to the configured job source.",
                retryable=True,
            ) from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise JobSourceAdapterError("Job source returned invalid JSON.") from exc


class GreenhouseJobAdapter(BaseJobSourceAdapter):
    """Fetch published listings from one configured Greenhouse job board."""

    slug = "greenhouse"
    api_host = "boards-api.greenhouse.io"

    def fetch_jobs(self) -> list[dict[str, Any]]:
        token = str(self._configuration().get("board_token") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", token):
            raise JobSourceAdapterError(
                "Configure a valid Greenhouse board_token for this job source."
            )
        url = f"https://{self.api_host}/v1/boards/{token}/jobs?content=true"
        response = self._request_json(url, self.api_host)
        jobs = response.get("jobs") if isinstance(response, dict) else None
        if not isinstance(jobs, list):
            raise JobSourceAdapterError("Greenhouse returned an invalid jobs response.")

        payloads = []
        for item in jobs:
            if not isinstance(item, dict):
                continue
            location = item.get("location") or {}
            location_name = (
                location.get("name", "")
                if isinstance(location, dict)
                else str(location)
            )
            metadata = item.get("metadata") or []
            if not isinstance(metadata, list):
                metadata = []
            employment_type = next(
                (
                    value
                    for entry in metadata
                    if isinstance(entry, dict)
                    and "employment" in str(entry.get("name", "")).casefold()
                    and (value := entry.get("value"))
                ),
                "",
            )
            salary_ranges = item.get("pay_input_ranges") or []
            if not isinstance(salary_ranges, list):
                salary_ranges = []
            application_url = str(item.get("absolute_url") or "").strip()
            payloads.append(
                {
                    "external_id": str(item.get("id") or ""),
                    "title": item.get("title") or "",
                    "company_name": self._company_name(),
                    "description": item.get("content") or "",
                    "location": location_name,
                    "work_type": "",
                    "employment_type": employment_type or "",
                    "application_url": application_url,
                    "source_url": application_url,
                    "posted_at": item.get("first_published"),
                    "expires_at": item.get("application_deadline"),
                    "salary": salary_ranges[0] if salary_ranges else {},
                    "industry": "",
                    "skills": [],
                    "raw_payload": item,
                }
            )
        return payloads


class LeverJobAdapter(BaseJobSourceAdapter):
    """Fetch published listings from one configured Lever employer site."""

    slug = "lever"
    api_hosts = {
        "global": "api.lever.co",
        "eu": "api.eu.lever.co",
    }
    page_size = 100
    max_pages = 100

    def fetch_jobs(self) -> list[dict[str, Any]]:
        config = self._configuration()
        site = str(config.get("site") or "").strip()
        region = str(config.get("region") or "global").strip().lower()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", site):
            raise JobSourceAdapterError(
                "Configure a valid Lever site for this job source."
            )
        if region not in self.api_hosts:
            raise JobSourceAdapterError("Lever region must be 'global' or 'eu'.")
        host = self.api_hosts[region]
        payloads = []

        for page in range(self.max_pages):
            skip = page * self.page_size
            query = urlencode(
                {"skip": skip, "limit": self.page_size, "mode": "json"}
            )
            url = f"https://{host}/v0/postings/{site}?{query}"
            response = self._request_json(url, host)
            if not isinstance(response, list):
                raise JobSourceAdapterError("Lever returned an invalid postings response.")
            for item in response:
                if isinstance(item, dict):
                    payloads.append(self._normalize_posting(item))
            if len(response) < self.page_size:
                return payloads

        raise JobSourceAdapterError(
            "Lever listing pagination exceeded the configured safety limit."
        )

    def _normalize_posting(self, item: dict[str, Any]) -> dict[str, Any]:
        categories = item.get("categories") or {}
        if not isinstance(categories, dict):
            categories = {}
        sections = []
        for section in item.get("lists") or []:
            if not isinstance(section, dict):
                continue
            title = str(section.get("text") or "").strip()
            content = str(section.get("content") or "").strip()
            if title or content:
                sections.append(f"{title}\n{content}".strip())
        description = "\n\n".join(
            value
            for value in (
                str(item.get("descriptionPlain") or "").strip(),
                str(item.get("description") or "").strip(),
                *sections,
            )
            if value
        )
        hosted_url = str(item.get("hostedUrl") or "").strip()
        apply_url = str(item.get("applyUrl") or hosted_url).strip()
        workplace = item.get("workplaceType") or ""
        if isinstance(workplace, dict):
            workplace = workplace.get("label") or workplace.get("name") or ""
        return {
            "external_id": str(item.get("id") or ""),
            "title": item.get("text") or "",
            "company_name": self._company_name(),
            "description": description,
            "location": categories.get("location") or "",
            "work_type": workplace,
            "employment_type": categories.get("commitment") or "",
            "industry": categories.get("team") or categories.get("department") or "",
            "application_url": apply_url,
            "source_url": hosted_url or apply_url,
            "posted_at": item.get("createdAt"),
            "expires_at": item.get("expiresAt"),
            "salary": item.get("salaryRange"),
            "skills": [],
            "raw_payload": item,
        }


class AdzunaJobAdapter(BaseJobSourceAdapter):
    slug = "adzuna"
    api_host = "api.adzuna.com"
    max_pages = 50
    page_size = 50

    def fetch_jobs(self) -> list[dict[str, Any]]:
        app_id = str(
            self._configuration().get("app_id")
            or getattr(settings, "ADZUNA_APP_ID", "")
        ).strip()
        app_key = str(
            self._configuration().get("app_key")
            or getattr(settings, "ADZUNA_APP_KEY", "")
        ).strip()
        if not app_id or not app_key:
            raise JobSourceAdapterError(
                "Set ADZUNA_APP_ID and ADZUNA_APP_KEY or configure adzuna app_id/app_key."
            )

        config = self._configuration()
        country = str(
            config.get("country")
            or (self.source_record.target_countries[0] if self.source_record and self.source_record.target_countries else "gb")
        ).strip().lower()
        if not re.fullmatch(r"[a-z]{2}", country):
            raise JobSourceAdapterError("Adzuna country must be a two-letter country code.")

        locations = (
            config.get("locations")
            or (self.source_record.target_locations if self.source_record else [])
        )
        locations = [str(item).strip() for item in (locations or []) if str(item).strip()]
        configured_keywords = (
            config.get("keywords")
            or (self.source_record.search_keywords if self.source_record else [])
        )
        keywords = [str(item).strip() for item in (configured_keywords or []) if str(item).strip()]
        if not keywords:
            keywords = [str(config.get("what") or "software").strip()]

        employment_types = (
            config.get("employment_types")
            or (self.source_record.employment_types if self.source_record else [])
        )
        employment_types = {
            str(item).strip().casefold().replace("-", "_")
            for item in (employment_types or [])
        }
        salary_min = config.get("salary_min")
        salary_max = config.get("salary_max")
        page_limit = min(
            max(1, int(config.get("max_pages") or self.max_pages)),
            self.max_pages,
        )
        page_size = min(
            max(1, int(config.get("results_per_page") or self.page_size)),
            50,
        )

        payloads = []
        seen_ids = set()
        search_locations = locations or [""]
        for keyword in keywords:
            for location in search_locations:
                for page in range(1, page_limit + 1):
                    params = {
                        "app_id": app_id,
                        "app_key": app_key,
                        "results_per_page": page_size,
                        "what": keyword,
                        "content-type": "application/json",
                    }
                    if location:
                        params["where"] = location
                    if config.get("what_exclude"):
                        params["what_exclude"] = str(config["what_exclude"])
                    if salary_min is not None:
                        params["salary_min"] = int(salary_min)
                    if salary_max is not None:
                        params["salary_max"] = int(salary_max)
                    if "full_time" in employment_types:
                        params["full_time"] = 1
                    if "part_time" in employment_types:
                        params["part_time"] = 1
                    if "contract" in employment_types:
                        params["contract"] = 1
                    if "permanent" in employment_types or "full_time" in employment_types:
                        params["permanent"] = 1
                    if config.get("remote_only") or (
                        self.source_record and self.source_record.remote_only
                    ):
                        params["what"] = f"{keyword} remote"

                    query = urlencode(params)
                    url = (
                        f"https://{self.api_host}/v1/api/jobs/{country}/search/{page}"
                        f"?{query}"
                    )
                    response = self._request_json(url, self.api_host)
                    if not isinstance(response, dict):
                        raise JobSourceAdapterError("Adzuna returned an invalid JSON response.")
                    results = response.get("results")
                    if not isinstance(results, list):
                        raise JobSourceAdapterError("Adzuna returned an invalid jobs list.")

                    for item in results:
                        if not isinstance(item, dict):
                            continue
                        external_id = str(item.get("id") or "").strip()
                        if external_id and external_id in seen_ids:
                            continue
                        if external_id:
                            seen_ids.add(external_id)

                        location_data = item.get("location") or {}
                        location_name = (
                            location_data.get("display_name", "")
                            if isinstance(location_data, dict)
                            else str(location_data)
                        )
                        area = location_data.get("area") if isinstance(location_data, dict) else []
                        region = ""
                        if isinstance(area, list) and len(area) > 1:
                            region = str(area[-2] if len(area) >= 3 else area[-1]).strip()
                        company_data = item.get("company") or {}
                        company_name = (
                            company_data.get("display_name", "")
                            if isinstance(company_data, dict)
                            else str(company_data)
                        )
                        contract_time = str(
                            item.get("contract_time") or ""
                        ).strip().lower()
                        contract_type = str(
                            item.get("contract_type") or ""
                        ).strip().lower()
                        employment_type = contract_time or contract_type
                        description = str(item.get("description") or "").strip()
                        payloads.append(
                            {
                                "external_id": external_id,
                                "title": item.get("title") or "",
                                "company_name": company_name or self._company_name(),
                                "description": description,
                                "location": location_name or location,
                                "country": country,
                                "region": region,
                                "work_type": "remote" if "remote" in description.casefold() else "",
                                "employment_type": employment_type,
                                "industry": (
                                    item.get("category", {}).get("label", "")
                                    if isinstance(item.get("category"), dict)
                                    else ""
                                ),
                                "application_url": str(item.get("redirect_url") or "").strip(),
                                "source_url": str(item.get("redirect_url") or "").strip(),
                                "posted_at": item.get("created"),
                                "salary_min": item.get("salary_min"),
                                "salary_max": item.get("salary_max"),
                                "salary_currency": str(
                                    config.get("currency")
                                    or {
                                        "gb": "GBP",
                                        "us": "USD",
                                        "ca": "CAD",
                                        "au": "AUD",
                                        "de": "EUR",
                                        "fr": "EUR",
                                        "nl": "EUR",
                                        "in": "INR",
                                        "ch": "CHF",
                                    }.get(country, "")
                                ).upper(),
                                "salary_period": str(
                                    config.get("salary_period") or "yearly"
                                ).lower(),
                                "raw_payload": item,
                            }
                        )

                    count = response.get("count")
                    if not isinstance(count, int) or page * page_size >= count:
                        break
        return payloads


class JoobleJobAdapter(BaseJobSourceAdapter):
    slug = "jooble"
    api_hosts = {
        "global": "jooble.org",
        "eu": "jooble.org",
        "ru": "jooble.org",
        "ua": "jooble.org",
        "uk": "jooble.org",
    }
    max_pages = 50

    def fetch_jobs(self) -> list[dict[str, Any]]:
        config = self._configuration()
        api_key = str(
            config.get("api_key")
            or getattr(settings, "JOOBLE_API_KEY", "")
        ).strip()
        if not api_key:
            raise JobSourceAdapterError(
                "Set JOOBLE_API_KEY or configure jooble api_key."
            )

        region = str(
            config.get("region")
            or (config.get("country") or "global")
        ).strip().lower()
        host = self.api_hosts.get(region)
        if host is None:
            host = "jooble.org"
        if not country_region_is_valid(region):
            region = "global"
            host = "jooble.org"
        configured_host = str(config.get("api_host") or "").strip().lower()
        if configured_host:
            if not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
                configured_host,
            ):
                raise JobSourceAdapterError(
                    "Jooble api_host must be a valid HTTPS hostname."
                )
            host = configured_host

        locations = (
            config.get("locations")
            or (self.source_record.target_locations if self.source_record else [])
        )
        locations = [str(item).strip() for item in (locations or []) if str(item).strip()]
        keywords = (
            config.get("keywords")
            or (self.source_record.search_keywords if self.source_record else [])
        )
        keywords = [str(item).strip() for item in (keywords or []) if str(item).strip()]
        if not keywords:
            keywords = [str(config.get("keywords") or "software").strip()]
        page_limit = min(
            max(1, int(config.get("max_pages") or self.max_pages)),
            self.max_pages,
        )

        employment_types = (
            config.get("employment_types")
            or (self.source_record.employment_types if self.source_record else [])
        )
        employment_types = [
            str(item).strip()
            for item in (employment_types or [])
            if str(item).strip()
        ]

        payloads = []
        seen_ids = set()
        search_locations = locations or [str(config.get("location") or "")]
        for keyword in keywords:
            for location in search_locations:
                for page in range(1, page_limit + 1):
                    body = {
                        "keywords": keyword,
                        "location": location,
                        "page": page,
                    }
                    if config.get("salary_min") is not None:
                        body["salary"] = str(config["salary_min"])
                    if employment_types:
                        body["employment"] = employment_types
                    if config.get("radius") is not None:
                        body["radius"] = int(config["radius"])
                    if config.get("remote_only") or (
                        self.source_record and self.source_record.remote_only
                    ):
                        body["keywords"] = f"{keyword} remote"

                    url = f"https://{host}/api/{api_key}"
                    response = self._post_json(url, host, body)
                    if not isinstance(response, dict):
                        raise JobSourceAdapterError("Jooble returned an invalid JSON response.")
                    jobs = response.get("jobs")
                    if not isinstance(jobs, list):
                        raise JobSourceAdapterError("Jooble returned an invalid jobs list.")

                    for item in jobs:
                        if not isinstance(item, dict):
                            continue
                        link = str(
                            item.get("link")
                            or item.get("applyUrl")
                            or item.get("url")
                            or ""
                        ).strip()
                        external_id = str(
                            item.get("id")
                            or item.get("job_id")
                            or link
                        ).strip()
                        if external_id and external_id in seen_ids:
                            continue
                        if external_id:
                            seen_ids.add(external_id)

                        salary_min = item.get("salary") or item.get("salary_min")
                        salary_max = item.get("salary_max")
                        payloads.append(
                            {
                                "external_id": external_id,
                                "title": item.get("title") or "",
                                "company_name": (
                                    item.get("company")
                                    or item.get("company_name")
                                    or self._company_name()
                                ),
                                "description": item.get("snippet") or item.get("description") or "",
                                "location": item.get("location") or location,
                                "country": str(
                                    config.get("country") or ""
                                ).upper()[:2],
                                "region": str(
                                    config.get("region_name") or ""
                                ).strip(),
                                "work_type": "remote" if "remote" in str(item).casefold() else "",
                                "employment_type": str(
                                    item.get("employment_type")
                                    or item.get("employment")
                                    or ""
                                ).strip(),
                                "application_url": link,
                                "source_url": link,
                                "posted_at": item.get("updated") or item.get("created"),
                                "salary_min": salary_min,
                                "salary_max": salary_max,
                                "salary_currency": str(
                                    config.get("currency") or ""
                                ).upper(),
                                "salary_period": str(
                                    config.get("salary_period") or ""
                                ).lower(),
                                "raw_payload": item,
                            }
                        )
                    if not jobs:
                        break
                    total_count = response.get("totalCount")
                    if isinstance(total_count, int) and page * 20 >= total_count:
                        break
        return payloads


def country_region_is_valid(region: str) -> bool:
    return region in {"global", "eu", "ru", "ua", "uk"} or re.fullmatch(r"[a-z]{2}", region)

class LinkedInJobAdapter(BaseJobSourceAdapter):
    """Manual LinkedIn URL/detail source; no scraping or automated retrieval."""

    slug = "linkedin"
    live_ingestion = False

    def fetch_jobs(self) -> list[dict[str, Any]]:
        manual_listings = self._configuration().get("manual_listings") or []
        if not isinstance(manual_listings, list):
            raise JobSourceAdapterError(
                "LinkedIn manual_listings must be a list of user-provided job objects."
            )
        payloads = []
        for item in manual_listings:
            if not isinstance(item, dict):
                continue
            application_url = str(
                item.get("application_url")
                or item.get("url")
                or item.get("source_url")
                or ""
            ).strip()
            if not application_url:
                continue
            payloads.append(
                {
                    "external_id": str(
                        item.get("external_id")
                        or item.get("job_id")
                        or application_url
                    ).strip(),
                    "title": item.get("title") or "",
                    "company_name": item.get("company_name") or item.get("company") or "",
                    "description": item.get("description") or "",
                    "location": item.get("location") or "Not specified",
                    "country": str(item.get("country") or "").upper()[:2],
                    "region": str(item.get("region") or "").strip(),
                    "work_type": item.get("work_type") or "",
                    "employment_type": item.get("employment_type") or "",
                    "application_url": application_url,
                    "source_url": application_url,
                    "posted_at": item.get("posted_at"),
                    "expires_at": item.get("expires_at"),
                    "salary": item.get("salary"),
                    "skills": item.get("skills") or [],
                    "raw_payload": item,
                }
            )
        return payloads


class IndeedJobAdapter(BaseJobSourceAdapter):
    """Readiness-only Indeed integration; no live retrieval until approved access exists."""

    slug = "indeed"
    live_ingestion = False

    def fetch_jobs(self) -> list[dict[str, Any]]:
        raise JobSourceAdapterError(
            "Indeed live ingestion is not enabled. Obtain approved Indeed API or "
            "partner access before configuring this connector."
        )


JOB_SOURCE_ADAPTERS = {
    GreenhouseJobAdapter.slug: GreenhouseJobAdapter,
    LeverJobAdapter.slug: LeverJobAdapter,
    AdzunaJobAdapter.slug: AdzunaJobAdapter,
    JoobleJobAdapter.slug: JoobleJobAdapter,
    LinkedInJobAdapter.slug: LinkedInJobAdapter,
    IndeedJobAdapter.slug: IndeedJobAdapter,
}


def get_job_source_adapter(source: JobSource) -> BaseJobSourceAdapter:
    adapter_class = JOB_SOURCE_ADAPTERS.get(source.connector or source.slug)
    if adapter_class is None:
        raise JobSourceAdapterError(
            f"No connector is registered for job source '{source.slug}'."
        )
    return adapter_class(source)
