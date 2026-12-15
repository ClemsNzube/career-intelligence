import json

from django.core.management.base import BaseCommand, CommandError

from apps.jobs.models import JobSource
from apps.jobs.services.adapters import JOB_SOURCE_ADAPTERS


class Command(BaseCommand):
    help = "Register or update a configured job source."

    def add_arguments(self, parser):
        parser.add_argument("--slug", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument(
            "--connector",
            required=True,
            choices=sorted(JOB_SOURCE_ADAPTERS),
        )
        parser.add_argument("--config", default="{}")
        parser.add_argument("--base-url", default="")
        parser.add_argument("--poll-interval-minutes", type=int, default=240)
        parser.add_argument(
            "--search-keywords",
            default="",
            help="Comma-separated discovery keywords.",
        )
        parser.add_argument(
            "--countries",
            default="",
            help="Comma-separated two-letter target country codes.",
        )
        parser.add_argument(
            "--locations",
            default="",
            help="Comma-separated target cities or regions.",
        )
        parser.add_argument(
            "--employment-types",
            default="",
            help="Comma-separated full_time, part_time, contract, or internship values.",
        )
        parser.add_argument(
            "--remote-only",
            action="store_true",
        )
        parser.add_argument(
            "--disabled",
            action="store_true",
            help="Register this source without scheduling it.",
        )

    def handle(self, *args, **options):
        try:
            configuration = json.loads(options["config"])
        except json.JSONDecodeError as exc:
            raise CommandError("--config must be valid JSON.") from exc
        if not isinstance(configuration, dict):
            raise CommandError("--config must be a JSON object.")

        interval = options["poll_interval_minutes"]
        if not 1 <= interval <= 10_080:
            raise CommandError("--poll-interval-minutes must be between 1 and 10080.")

        search_keywords = [
            value.strip()
            for value in options["search_keywords"].split(",")
            if value.strip()
        ]
        target_countries = [
            value.strip().lower()
            for value in options["countries"].split(",")
            if value.strip()
        ]
        if any(len(value) != 2 for value in target_countries):
            raise CommandError("--countries must contain two-letter country codes.")
        target_locations = [
            value.strip()
            for value in options["locations"].split(",")
            if value.strip()
        ]
        allowed_employment_types = {
            "full_time",
            "part_time",
            "contract",
            "internship",
        }
        employment_types = [
            value.strip().lower()
            for value in options["employment_types"].split(",")
            if value.strip()
        ]
        if any(
            value not in allowed_employment_types
            for value in employment_types
        ):
            raise CommandError(
                "--employment-types may contain full_time, part_time, contract, or internship."
            )

        source, created = JobSource.objects.update_or_create(
            slug=options["slug"],
            defaults={
                "name": options["name"],
                "connector": options["connector"],
                "configuration": configuration,
                "base_url": options["base_url"],
                "poll_interval_minutes": interval,
                "search_keywords": search_keywords,
                "target_countries": target_countries,
                "target_locations": target_locations,
                "remote_only": options["remote_only"],
                "employment_types": employment_types,
                "enabled": not options["disabled"],
            },
        )
        action = "Registered" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} {source.name} ({source.slug}, {source.connector})."
            )
        )
