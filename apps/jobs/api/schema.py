from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema


job_list_schema = extend_schema(
    tags=["Jobs"],
    summary="List and create jobs",
    description=(
        "Retrieve a paginated list of active jobs or create a job posting. "
        "Combine title, company, location, skills, work_type, and employment_type "
        "filters to discover relevant opportunities. The search parameter also "
        "matches title, company, description, location, and skill names. Imported "
        "listings include salary, structured requirements, and source provenance when available."
    ),
    parameters=[
        OpenApiParameter("search", OpenApiTypes.STR, description="Search across title, company, description, location, and skills."),
        OpenApiParameter("title", OpenApiTypes.STR, description="Filter by a partial job title."),
        OpenApiParameter("company", OpenApiTypes.STR, description="Filter by a partial company name."),
        OpenApiParameter("location", OpenApiTypes.STR, description="Filter by a partial location."),
        OpenApiParameter("country", OpenApiTypes.STR, description="Filter by a two-letter country code."),
        OpenApiParameter("region", OpenApiTypes.STR, description="Filter by region or state."),
        OpenApiParameter("source", OpenApiTypes.STR, description="Filter by source slug or source name."),
        OpenApiParameter("remote_only", OpenApiTypes.BOOL, description="Only return remote jobs."),
        OpenApiParameter("salary_min", OpenApiTypes.NUMBER, description="Minimum annual or displayed salary."),
        OpenApiParameter("salary_max", OpenApiTypes.NUMBER, description="Maximum annual or displayed salary."),
        OpenApiParameter("posted_after", OpenApiTypes.DATETIME, description="Only include listings published at or after this timestamp."),
        OpenApiParameter(
            "include_expired",
            OpenApiTypes.BOOL,
            description="Include inactive or expired listings when true.",
        ),
        OpenApiParameter(
            "skills",
            OpenApiTypes.STR,
            many=True,
            description="Filter by one or more exact skill names; repeat the parameter or provide comma-separated names.",
        ),
    ],
    examples=[
        OpenApiExample(
            "Job creation example",
            value={
                "title": "Senior Python Developer",
                "company_name": "Example Corp",
                "description": "Build and maintain backend services.",
                "location": "Remote",
                "work_type": "remote",
                "employment_type": "full_time",
                "application_url": "https://example.com/jobs/123",
                "source": "linkedin",
                "external_id": "linkedin-123",
                "skills": ["Python", "Django", "PostgreSQL"],
                "salary_min": "90000.00",
                "salary_max": "120000.00",
                "salary_currency": "USD",
                "salary_period": "yearly",
                "required_skills": ["Python", "Django"],
                "preferred_skills": ["Kubernetes"],
                "eligible_regions": ["Canada"],
            },
            request_only=True,
            response_only=False,
        )
    ],
)

job_detail_schema = extend_schema(
    tags=["Jobs"],
    summary="Retrieve, update, or delete a job",
    description=(
        "Fetch or update a job. DELETE archives it from active discovery while "
        "preserving its provenance and application history."
    ),
)
