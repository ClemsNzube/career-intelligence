# Career Intelligence

Career Intelligence is a Django REST API for managing career profiles and job
postings, matching candidates to roles, and returning ranked job recommendations
with deterministic explanations.

## Features

- Career profiles, preferences, skills, experience, education, certifications,
  and projects.
- Private PDF/DOCX CV uploads with text extraction, editable structured
  suggestions, and explicit approval before candidate-profile updates.
- Evidence-backed CV suggestions for experience, education, projects,
  certifications, achievements, skills, and career level. Each suggestion can be
  reviewed independently without overwriting existing profile data.
- Job listing, filtering, management, and ingestion endpoints.
- Scheduled Greenhouse and Lever job-board ingestion with retries, expiry and
  stale-listing archiving, and source-specific provenance.
- Normalized salary, work eligibility, experience, skills, education, and
  responsibility data; optional evidence-backed AI requirement extraction.
- Conservative cross-source duplicate consolidation using source IDs, canonical
  URLs, or exact job details.
- Rule-based matching across skills, experience, work type, location, and title.
- Hybrid recommendations combining rule-based scores (60%) and semantic
  similarity (40%) when both profile and job embeddings are available.
- Human-readable match summaries, strengths, and gaps.
- Rule-score fallback when embeddings are missing. Missing data is marked in
  the response rather than silently treated as zero semantic similarity.
- Idempotent command to create embeddings for profiles and jobs that do not
  already have one.

## Tech stack

- Python 3.12+
- Django 6.1 and Django REST Framework
- PostgreSQL 16 with the `pgvector` extension
- FastEmbed (`BAAI/bge-small-en-v1.5`) for local embedding generation

## Local setup

### 1. Install dependencies

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 2. Start PostgreSQL

The included Compose file starts PostgreSQL with pgvector on host port `5433`:

```bash
docker compose up -d db
```

For local development, the Compose service is configured with:

| Setting | Value |
| --- | --- |
| Database | `career_intelligence` |
| User | `career_user` |
| Password | `career_password` |
| Host port | `5433` |

These credentials are for local development only. Do not reuse them in
production.

### 3. Configure environment

Create a `.env` file in the repository root. It is loaded by the Django
settings; keep secrets out of version control.

```dotenv
DJANGO_SECRET_KEY=replace-with-a-random-secret
DJANGO_DEBUG=True
POSTGRES_DB=career_intelligence
POSTGRES_USER=career_user
POSTGRES_PASSWORD=career_password
POSTGRES_HOST=localhost
POSTGRES_PORT=5433
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
AI_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b
OLLAMA_TIMEOUT=120
JOB_SOURCE_HTTP_TIMEOUT=20
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
JOOBLE_API_KEY=
```

Generate a suitable local secret with:

```bash
openssl rand -hex 32
```

### 4. Apply migrations and start Django

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

The API is available at `http://127.0.0.1:8000/`. The interactive API schema is
at `http://127.0.0.1:8000/api/docs/`.

## API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health/` | Health check |
| `GET`, `POST` | `/api/profiles/` | List or create career profiles |
| `GET`, `PUT`, `PATCH`, `DELETE` | `/api/profiles/{id}/` | Manage a career profile |
| `GET`, `POST` | `/api/preferences/` | List or create career preferences |
| `GET`, `POST` | `/api/education/` | List or create education entries |
| `GET`, `POST` | `/api/experience/` | List or create experience entries |
| `GET`, `POST` | `/api/certifications/` | List or create certifications |
| `GET`, `POST` | `/api/projects/` | List or create projects |
| `GET`, `POST` | `/api/achievements/` | List or create measurable achievements |
| `GET`, `POST` | `/api/jobs/` | List or create jobs |
| `POST` | `/api/jobs/ingest/` | Ingest job postings |
| `GET` | `/api/jobs/sources/health/` | Admin-only source health and latest run status |
| `GET` | `/api/jobs/{id}/match/` | Get a rule-based match for one job |
| `GET` | `/api/recommendations/` | Get the authenticated user's ranked recommendations |
| `GET`, `POST` | `/api/cvs/` | List or upload the authenticated user's CVs |
| `GET`, `PATCH`, `DELETE` | `/api/cvs/{id}/` | Review/edit extraction or delete a CV |
| `GET` | `/api/cvs/{id}/download/` | Download the original CV |
| `POST` | `/api/cvs/{id}/approve/` | Apply reviewed summary and known skills to the career profile |
| `GET` | `/api/cvs/{id}/suggestions/` | List evidence-backed suggestions for a CV |
| `GET`, `PATCH` | `/api/candidate-suggestions/{id}/` | View or edit one pending suggestion |
| `POST` | `/api/candidate-suggestions/{id}/approve/` | Approve one suggestion for the career profile |
| `POST` | `/api/candidate-suggestions/{id}/reject/` | Reject one suggestion |
| `GET`, `POST` | `/api/applications/` | List or track jobs for the authenticated user |
| `GET`, `POST` | `/api/applications/{id}/assessment/` | Generate or retrieve suitability assessment |
| `GET`, `POST` | `/api/applications/{id}/documents/` | View or generate application documents |
| `PATCH` | `/api/applications/documents/{id}/` | Create an edited document version |
| `POST` | `/api/applications/documents/{id}/approve/` | Approve a document for submission |
| `POST` | `/api/applications/documents/{id}/reject/` | Reject a document |
| `POST` | `/api/applications/{id}/submit-email/` | Submit an approved document by email with explicit confirmation |
| `POST` | `/api/applications/{id}/submit-manual/` | Record a manual or portal submission |
| `GET` | `/api/applications/submissions/` | View the authenticated user's submission history |
| `GET` | `/api/applications/dashboard/` | Get tracking counts, scheduled follow-ups, and recent applications |
| `GET` | `/api/applications/follow-ups/` | Get due or overdue follow-ups |
| `GET` | `/api/applications/stats/` | Get application-status counts |

### Intelligent application workspace

Applications retain the existing saved/applied/interview/offer/rejected/
withdrawn status history and add separate preparation and submission states.
They are private to the authenticated owner.

Create an application for a discovered or recommended job, then use:

```text
POST /api/applications/{id}/assessment/
GET  /api/applications/{id}/assessment/
POST /api/applications/{id}/documents/
PATCH /api/applications/documents/{document_id}/
POST /api/applications/documents/{document_id}/approve/
POST /api/applications/documents/{document_id}/reject/
```

Assessment uses approved career profile information and, when available, the
latest approved CV. It separates confirmed missing qualifications from
information that was unavailable. Every assessment conclusion includes
candidate and job evidence where a provider supplies it. The provider is
selected by `AI_PROVIDER`; OpenAI and Ollama use the same evidence-validation
contract. Provider failures return explicit 502/503 responses instead of
silently fabricating a result.

Generate cover letters, application emails, screening responses,
employer-specific answers, or CV tailoring recommendations:

```json
{
  "document_type": "cover_letter",
  "instructions": "Keep it concise and emphasize backend experience.",
  "questions": ["Why do you want to work here?"]
}
```

Generated claims are checked against approved candidate information or the job
listing. Unsupported claims are rejected. Editing a document creates a new
immutable version; drafts, approved, and rejected versions remain in the
workspace.

Email submission uses the existing Django email backend and never sends before
the user approves both the document and the external action. An email request
requires `document_id`, `recipient`, `subject`, and `"confirmed": true`.

For employer portals and unsupported application methods, preserve the original
job URL and record manual completion only with
`{"confirmed": true, "confirmation_reference": "optional reference"}`. The API
does not attempt to bypass CAPTCHAs, authentication, or portal restrictions.

### Job discovery and aggregation

The ingestion service uses the documented public endpoints for configured
employer career sites; it is not a general job-search API and does not scrape
pages:

- [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) exposes
  published jobs for a specific board token. Register one source per employer.
- [Lever Postings API](https://github.com/Lever/postings-api) exposes published
  jobs for a specific employer site, with global and EU endpoints. It does not
  provide full-text search across employers.

Create a Greenhouse source (use the employer's actual board token and name):

```bash
python manage.py register_job_source \
  --slug acme-greenhouse \
  --name "Acme" \
  --connector greenhouse \
  --config '{"board_token":"acme","company_name":"Acme"}' \
  --base-url https://boards.greenhouse.io/acme
```

Create a Lever source:

```bash
python manage.py register_job_source \
  --slug beta-lever \
  --name "Beta" \
  --connector lever \
  --config '{"site":"beta","region":"eu","company_name":"Beta"}' \
  --base-url https://jobs.eu.lever.co/beta
```

`region` is `global` (the default) or `eu`. The registered source name is used
as the company fallback when `company_name` is not configured. Source
configuration is stored in the database; it should contain public board/site
identifiers, not credentials.

Additional permitted discovery connectors are:

- [Adzuna](https://developer.adzuna.com/overview), which uses `ADZUNA_APP_ID`
  and `ADZUNA_APP_KEY` and an official REST country search endpoint.
- Jooble, which uses a partner-issued API key. Regional hosts and API-key
  requirements differ; configure only a regional host/key pair supplied for
  that deployment.
- LinkedIn, in manual-entry mode only. It preserves user-provided listing URLs
  and manually entered details, but performs no search, scraping, browser
  automation, or access-control bypass. Automatic LinkedIn ingestion is
  intentionally disabled until approved partner/API access exists.
- Indeed, in readiness-only mode. It is not live-ingested until appropriate
  documented approved API or partner access is available for this use case.

Configure Adzuna credentials through `.env` or source JSON. The country,
keywords, locations, salary, and employment settings can be source fields or
JSON configuration:

```bash
python manage.py register_job_source \
  --slug adzuna-uk \
  --name "Adzuna UK" \
  --connector adzuna \
  --config '{"country":"gb","keywords":["python","django"],"locations":["London"],"salary_min":50000,"employment_types":["full_time","contract"],"remote_only":false,"max_pages":5}' \
  --search-keywords "python,django" \
  --countries "gb" \
  --locations "London" \
  --employment-types "full_time,contract"
```

Configure Jooble with the key from your Jooble/Jooble partner account:

```bash
python manage.py register_job_source \
  --slug jooble-de \
  --name "Jooble Germany" \
  --connector jooble \
  --config '{"api_key":"replace-me","region":"eu","country":"de","region_name":"Berlin","keywords":["python"],"locations":["Berlin"],"currency":"EUR","max_pages":5}' \
  --search-keywords "python" \
  --countries "de" \
  --locations "Berlin"
```

Jooble API keys may be regional. Use the host supplied by your documented
account through the optional `api_host` JSON setting; the connector rejects
invalid hostnames and uses only HTTPS endpoints.

Register manual LinkedIn URLs without claiming live discovery:

```bash
python manage.py register_job_source \
  --slug linkedin-manual \
  --name "LinkedIn (Manual)" \
  --connector linkedin \
  --config '{"manual_listings":[{"external_id":"linkedin-123","title":"Python Engineer","company_name":"Example","description":"Manually entered detail","location":"Remote","country":"gb","application_url":"https://www.linkedin.com/jobs/view/123"}]}' \
  --disabled
```

Job discovery API filters preserve the existing endpoints:

```text
GET /api/jobs/?country=gb&location=London&remote_only=true
GET /api/jobs/?employment_type=contract&salary_min=50000&salary_max=90000
GET /api/jobs/?source=adzuna-uk&posted_after=2026-12-01T00:00:00Z
GET /api/jobs/?search=python&include_expired=false
```

Source health is available to authenticated administrators at
`GET /api/jobs/sources/health/`. It reports enabled state, poll interval,
last successful sync, consecutive failures, next fetch time, and latest run
counts/errors.

Run one configured source immediately:

```bash
python manage.py ingest_jobs --source acme-greenhouse
```

Run all enabled sources that are due:

```bash
python manage.py ingest_jobs
```

Schedule the due-source command with cron or a systemd timer. For example, run
it every 15 minutes; each source's persisted interval controls whether a fetch
is due:

```cron
*/15 * * * * cd /path/to/career-intelligence && .venv/bin/python manage.py ingest_jobs
```

Run records, retry counts, errors, and per-listing ingestion logs are available
in Django admin under Job sources and Job source runs. Retryable HTTP/network
failures use bounded exponential retries; unsuccessful sources receive a
persisted exponential retry time. A successful complete source snapshot marks
previously unseen listings inactive, but never deletes jobs or listing
provenance. Expired listings and DELETE requests are archived from active
discovery; application records remain attached. Use
`GET /api/jobs/?include_expired=true` to include archived jobs.

Listings retain their original source payload, source URL, application URL,
external ID, publication/expiry dates, and salary when provided. Duplicate
detection prioritizes a source ID or canonical URL and otherwise requires an
exact match on company, title, location, work/employment type, and description;
similar titles or descriptions alone are not merged. If any record in a source
snapshot fails validation, unseen listings are not marked stale.

Job requirement extraction is opt-in. Pass `--enrich` when running ingestion,
or set `"enrich_requirements": true` in a source's configuration. The configured
`AI_PROVIDER` (Ollama or OpenAI) extracts skills, experience, education,
responsibilities, and explicitly stated eligible regions. Each result must have
a verbatim quote from the job description; unsupported claims are rejected and
logged. OpenAI sends descriptions to OpenAI; Ollama keeps processing on the
configured local service. Without enrichment, the existing deterministic
extraction and matching behavior remain available.

The connectors intentionally do not use sources whose terms restrict
third-party redistribution, and do not bypass access controls or use browser
scraping. Greenhouse and Lever are employer-specific connectors, not global
search providers; add only employer boards whose permitted use matches the
application.

### CV upload and review

Upload a PDF or DOCX as multipart form data using the `file` field. Files are
limited to 10 MB. Text is extracted locally; scanned PDFs that require OCR are
reported as failed rather than sent to an external service. Extracted claims
include source evidence and remain suggestions until reviewed. Use the CV's
suggestions endpoint to list them, PATCH a pending suggestion to correct its
data, then call its approve or reject endpoint. Approved records are added
without changing existing records; duplicate suggestions do not create
duplicate records. The legacy CV approve endpoint remains available for its
summary/known-skill behavior. Candidate and CV APIs require authentication and
are scoped to the current user's profile.

The default candidate extractor is rule-based and does not require an LLM. CV
text is not sent to OpenAI or Ollama unless
`CV_CANDIDATE_INTELLIGENCE_PROVIDER` is explicitly configured. To use Ollama
for CV interpretation, run Ollama locally, pull the configured model, and set:

```dotenv
CV_CANDIDATE_INTELLIGENCE_PROVIDER=apps.intelligence.ai.providers.ollama.OllamaIntelligenceProvider
```

For OpenAI extraction, configure
`CV_CANDIDATE_INTELLIGENCE_PROVIDER=apps.intelligence.ai.providers.openai.OpenAIIntelligenceProvider`
and set `OPENAI_API_KEY`. Both AI providers require verbatim evidence for each
extracted claim and reject unsupported claims. The original CV remains private,
and extracted suggestions require user review and approval before updating the
career profile.

Approved work experience, skills, education, projects, certifications, career
level, and achievements are consolidated for downstream AI evaluation. Rule
matching also uses approved technical skills, project/experience technologies,
titles, and dated experience when the profile has no manually supplied years
of experience. The existing hybrid scoring weights and fallback behavior are
unchanged.

### Optional AI job evaluation

The default AI provider is local Ollama. Install Ollama using its official
instructions, then start the Ollama service and download the configured model:

```bash
ollama pull qwen2.5:1.5b
```

The app connects to `OLLAMA_BASE_URL` (default `http://localhost:11434`), using
`OLLAMA_MODEL` and a bounded `OLLAMA_TIMEOUT`. No Ollama request is made during
normal recommendations. To opt in, call
`GET /api/recommendations/?include_ai=true` with an approved CV. Ollama
evaluates and reranks up to three hybrid recommendations, blending the existing
hybrid score (75%) with AI suitability (25%). If Ollama is not running or the
model is missing, the endpoint returns an explicit service-unavailable error.
For smaller local models, candidate and job context is trimmed and generation
is capped to keep requests within a small context window;
it does not silently switch providers or alter the ordinary recommendation
scores.

To select OpenAI instead, set `AI_PROVIDER=openai` and configure
`OPENAI_API_KEY` and optionally `OPENAI_MODEL`. OpenAI is never selected
automatically. OpenAI evaluation sends the approved CV text and job descriptions
to OpenAI and may incur API charges. Requests without `include_ai=true` make no
LLM call and preserve existing scores and ranking.

The recommendation endpoint requires authentication and a career profile for
the authenticated user. Use `?limit=10` to request a page size from 1 to 50;
pagination links and total count are returned by the API.

Example request using HTTP Basic authentication:

```bash
curl -u 'your-username' \
  'http://127.0.0.1:8000/api/recommendations/?limit=10'
```

## Recommendations and embeddings

Each recommendation includes the job details, rank, rule components, scores,
and a deterministic explanation. `scores.final` is the ranking score and
`score` is retained as a compatibility field:

```json
{
  "rank": 1,
  "score": 0.82,
  "match": true,
  "scores": {
    "rule": 0.74,
    "semantic": 0.94,
    "final": 0.82,
    "semantic_available": true
  },
  "explanation": {
    "summary": "Strong match for this role.",
    "score_band": "Strong match",
    "strengths": ["Strong semantic similarity"],
    "gaps": [],
    "recommendation": "Apply",
    "matched_skills": ["Python"],
    "missing_skills": []
  }
}
```

The hybrid score uses `0.6 * rule + 0.4 * semantic`. Cosine similarities below
zero are floored at zero before blending. If the profile or job has no saved
embedding, the final score falls back to the rule score, `semantic` is `null`,
and `semantic_available` is `false`.

Generate embeddings for profiles and jobs that are missing one:

```bash
python manage.py backfill_embeddings
```

The command skips existing embeddings and reports objects without usable text.
It is safe to run repeatedly to embed newly added objects. Existing embeddings
are not refreshed when profile or job text changes; regenerate them through
`EmbeddingService.save_for_object()` when needed. The first run may download
the FastEmbed model.

## Tests

Run the intelligence, matching, and recommendation tests:

```bash
python manage.py test \
  apps.intelligence.ai.tests \
  apps.intelligence.candidates.tests \
  apps.intelligence.embeddings.tests \
  apps.intelligence.explanations.tests \
  apps.intelligence.matching.tests \
  apps.intelligence.similarity.tests \
  apps.users.tests.test_candidate_suggestions_api \
  apps.users.tests.test_cv_api \
  apps.users.tests.test_profile_api \
  apps.recommendations.tests.test_recommendations \
  apps.matching.tests.test_matching_engine
```

## Project layout

```text
apps/
  intelligence/    Embedding, semantic similarity, explanations, hybrid matching
  jobs/            Job models and API
  matching/        Rule-based matchers and scoring
  recommendations/ Ranked recommendation API
  skills/          Shared skill data
  users/           Career profiles and preferences
config/            Django project settings and root URLs
```
