# BriefReady Backend

FastAPI backend for analyzing project requests, maintaining persistent adaptive
project discovery, generating revisable plans, and collecting/administering user
feedback.

## Local setup

Python 3.10+ is supported. From this `backend` directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
```

Unit tests use the in-process FastAPI test client and do not start a development server or make network requests. The optional live Adaption integration test makes a provider request only when both `ADAPTION_API_KEY` and `ADAPTION_MODEL` are present; otherwise pytest skips it. There is no `.env` dependency. Settings are read from process environment variables and have safe defaults.

## Local development with the frontend

The frontend runs at `http://localhost:5173`; configure the frontend's ignored
`.env.local` with `VITE_API_BASE_URL=http://127.0.0.1:8000`. The backend reads
settings from process environment variables only (`env_file=None`); it does not
load `.env` files.

On Windows, from this backend directory, create and populate a virtual
environment outside the Git worktree to keep generated files out of source
control:

```powershell
$venv = "$env:LOCALAPPDATA\BriefReady\backend-venv"
uv venv $venv --python 3.11
uv pip install --python "$venv\Scripts\python.exe" -r requirements.txt
```

In the backend terminal, allow the local Vite origin and explicitly select live
Adaption analysis:

```powershell
$env:CORS_ORIGINS = "http://localhost:5173"
$env:AI_PROVIDER = "adaption"
& "$env:LOCALAPPDATA\BriefReady\backend-venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Before starting, configure `ADAPTION_API_KEY` and `ADAPTION_MODEL` in the
backend process environment using your local secret-management method. Do not
put these values in frontend variables or commit them. If either is missing,
the live analysis endpoint returns a provider configuration error; it does not
fall back to mock analysis. `ADAPTION_TIMEOUT_SECONDS` is optional.

`DATABASE_URL` is optional for analysis. Without it, the existing service
reports `database: "memory"` and feedback is not persistent. To use PostgreSQL,
set `DATABASE_URL` in the backend process environment; the value is never
needed by the frontend.

The full backend variable list and defaults are in the Configuration table
below. In particular, `CORS_ORIGINS` must include the exact frontend origin.
The development server binds only to loopback; it is not exposed to the LAN.

## API

- `GET /health` is a liveness endpoint. It reports process health, feedback-storage mode/availability, Supabase project-storage configuration (without a network check), and selected AI provider configuration independently. The legacy `database` field continues to describe feedback storage only.
- `GET /ready` reports Supabase PostgREST storage reachability only. Its response scope explicitly excludes complete application or feature readiness; it does not check feedback storage, database migrations, required tables or RPCs, RLS policies, Supabase Auth/JWKS, or live AI-provider availability. It makes no AI calls.
- `POST /api/analyze` analyzes `{"original_text": "...", "preset": "website"}`. Presets: `website`, `mobile_app`, `ui_ux_design`, and `general`. Requires a Supabase bearer access token.
- `POST /api/analyze/stream` accepts the same payload and emits Server-Sent Events: `status`, `result`, `done` (or `error`). Requires a Supabase bearer access token. The `status` payload identifies `analysis_source`; this endpoint sends a complete result, not token-by-token model output.
- `POST /api/projects`, `GET /api/projects`, `GET /api/projects/{project_id}`, `PATCH /api/projects/{project_id}`, and `DELETE /api/projects/{project_id}` provide authenticated, owner-scoped project operations.
- `POST /api/projects/{project_id}/analysis-runs` analyzes and persists a result for an owned project. `GET /api/projects/{project_id}/analysis-runs` and `GET /api/projects/{project_id}/analysis-runs/{run_id}` read its owner-scoped history.
- Projects accept the 24 `project_type` slugs defined by `ProjectType`; `other` may include a `custom_project_type`.
- `POST /api/projects/{project_id}/conversations`, `GET /api/projects/{project_id}/conversations`, and `GET|PATCH /api/projects/{project_id}/conversations/{conversation_id}` create, list, restore, rename, and archive conversations.
- `POST /api/projects/{project_id}/conversations/{conversation_id}/messages` submits a discovery turn or explicit `skip_question` action. `PATCH /api/projects/{project_id}/conversations/{conversation_id}/suggestions/{suggestion_id}` records explicit approval or rejection.
- `POST /api/projects/{project_id}/plans` generates an idempotent plan revision from the current conversation; `GET /api/projects/{project_id}/plans` and `GET /api/projects/{project_id}/plans/{plan_id}` read plan history.
- `POST /api/feedback` accepts a name, valid email, feedback type, message, and optional context.
- `GET /api/admin/feedback` and `PATCH /api/admin/feedback/{feedback_id}` require `X-Admin-Key`.

The analysis keeps confirmed details grounded in explicit source fragments. Each confirmed/unclear quote is normalized and substring-verified against the original text; verified matches include half-open character offsets. Unverified items are excluded from confirmed brief/checklist content. Missing decisions are preset-aware and displayed as **To be confirmed**. Briefs and questions include email and WhatsApp/chat variants.
`POST /api/analyze` returns `X-Analysis-Source: adaption` for live model output or `X-Analysis-Source: deterministic_fallback` when the explicitly selected offline provider is used. This header is exposed through CORS.

Private routes require `Authorization: Bearer <Supabase access token>`. The backend verifies the token signature, issuer, audience, expiry, and UUID subject. Project data requests send the public anon/publishable key and that same caller JWT to Supabase REST, where row-level security policies enforce ownership. The owner ID is never accepted from project-create or project-update bodies. Conversation state preserves evidence-backed facts separately from inferences, conflicts, unresolved questions, and suggestions; suggestions remain unconfirmed until explicitly approved. Plans are immutable revisions tied to a conversation version, with domain-shaped sections and ordered milestones/tasks. The health endpoint and public feedback submission remain unauthenticated; admin feedback continues to use `X-Admin-Key`.

## Configuration

All settings are optional process environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | unset | PostgreSQL connection string. Supports `postgres://`, `postgresql://`, and `postgresql+psycopg://`. |
| `ADMIN_API_KEY` | `briefready-dev-admin` | Admin header secret; set a strong private value in production. |
| `AI_PROVIDER` | `mock` | `mock` (the default), `fallback`, or `deterministic` selects offline analysis; `adaption` selects live Adaption inference for analysis, project discovery, and plans. The result labels its source, and provider errors do not fall back silently. |
| `ADAPTION_API_KEY` | unset | Credential passed to the Adaption SDK; this is the SDK's documented key name. |
| `ADAPTION_MODEL` | unset | Required for `AI_PROVIDER=adaption`; set to a model available to the account (the SDK documents model listing). No model is assumed by the backend. |
| `ADAPTION_TIMEOUT_SECONDS` | `30` | Per-request timeout passed to the SDK; allowed range is 1–180 seconds. |
| `CORS_ORIGINS` | unset | Comma-separated explicit frontend origins. `https://<project>.pages.dev` origins are also allowed. |
| `MAX_REQUEST_CHARACTERS` | `20000` | Maximum analysis input length. |
| `SUPABASE_URL` | unset | HTTPS URL of the Supabase project; required for authenticated requests. |
| `SUPABASE_ANON_KEY` | unset | Public anon/publishable key sent as the Supabase `apikey` header; never use a service-role key here. |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Expected audience for Supabase access tokens. The current verifier accepts ES256 tokens using the project JWKS. |
| `E2_IP_HASH_SECRET` | unset | Shared HMAC key for E2 per-IP request identity. Set the same value in the trusted database setting `app.e2_rate_limit_hmac_key`; task submission fails closed unless both sides are configured. |
| `E2_WORKER_DATABASE_URL` | unset | Direct or session-mode connection for a restricted E2 worker login. Never use a service-role or superuser connection. The manual NOLOGIN capability-role template is `supabase/provisioning/e2_worker_role.sql`; it does not provision login credentials and has not been applied. |
| `E2_DOCUMENT_BUCKET` | `briefready-e2-documents` | Fixed private Supabase Storage bucket created and policy-bound by the additive E2 migration. |
| `E2_DOCUMENT_MAX_BYTES` | `10485760` | Maximum upload size (10 MiB); the E2 migration enforces the same upper bound. |

With no `DATABASE_URL`, feedback uses an in-memory repository (suitable for tests and development only). Set `DATABASE_URL` to Render PostgreSQL for durable production feedback. The feedback table is created idempotently on first database use. `/health` reports this feedback store separately from Supabase project/conversation storage. `/ready` reports only Supabase PostgREST storage reachability; it neither checks feedback storage nor establishes that migrations, tables, RPCs, RLS policies, Auth/JWKS, or AI services are ready.

## Render deployment

Create a Python web service rooted at `backend`, install with `pip install -r requirements.txt`, and use the start command:

```text
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Set `DATABASE_URL` to the Render PostgreSQL internal URL and configure `ADMIN_API_KEY`, `CORS_ORIGINS`, and provider settings in the Render dashboard. To enable live analysis, set `AI_PROVIDER=adaption`, `ADAPTION_API_KEY`, and `ADAPTION_MODEL` to values configured in the Adaption account. Host the frontend on Cloudflare Pages and set its exact origin in `CORS_ORIGINS` if it is not a `pages.dev` hostname.

For authenticated project storage, configure `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_JWT_AUDIENCE` in the backend environment, and ensure the Supabase project issues ES256 access tokens. Apply the already-approved projects/analysis-runs migration through the authorized database workflow; this backend change does not apply migrations.

The intelligence-engine schema is an additive migration at
`supabase/migrations/20261209001228_add_intelligence_engine.sql`. Apply the
existing migrations and the E2 state migration in this order:

1. `20261208094216_create_projects_and_analysis_runs.sql`
2. `20261208205605_create_project_conversations.sql`
3. `20261209001228_add_intelligence_engine.sql`
4. `20261209145500_ai_controlled_project_updates.sql`
5. `20261214010000_e2_canonical_state_and_proposals.sql`
6. `20261214020000_e2_interactions_tasks_usage_resources.sql`

Verify the full sequence in an isolated Supabase project and review its RLS
policies before any rollout. Do not apply it from the application or against
production as part of local tests.

## Project intelligence

The conversation API uses the configured live provider and returns a structured
discovery state with provenance; the `mock` provider intentionally rejects
conversation and plan generation rather than fabricating model responses.
Discovery state and plan revisions are stored in Supabase, not the feedback
PostgreSQL database. Plans are generated against a specific conversation version;
subsequent discovery changes can produce a new revision without overwriting the
prior plan. Provider usage metadata is stored when returned by the provider.

The E2 `app.intelligence` package provides a provider-neutral generation
contract, deterministic mock, immutable versioned model-registry and routing
contracts, and typed contracts for project state/proposals, tasks, usage,
documents, and scoped memory. The router filters by reviewed status, measured
quality, privacy, capabilities, context, latency, provider availability, and
verified pricing. Paid-provider routing is disabled by default; unknown
provider cost is never treated as zero. Its pure state engine applies typed
patches and binds proposal decisions to the reviewed digest and base version;
the E2 routes validate ownership while the E2 database RPCs provide atomic
persistence when the migration is applied.

The E2 API exposes owner-scoped project/state/proposal operations plus
persistent conversation/message submission, durable task/event retrieval,
zero-budget usage status, scoped user-assertion memory, explicitly unverified
research-source records, and private-document upload/retrieval contracts under
`/api/v2`. The additive SQL migrations have **not** been applied or verified
against PostgreSQL. Read `../../../docs/E2_14_API.md` and
`../../../supabase/E2_14_MIGRATION_NOTES.md` for implemented contracts and
external dependencies.

The document extractor supports PDF, DOCX, TXT, Markdown, CSV, and XLSX with
bounded parsing, format-specific locators, and an untrusted-evidence label.
OCR is not implemented. Document-processing tasks currently fail honestly
because no verified worker/storage identity is configured. AI tasks are durably
queued, but no provider is invoked: the approved budgets remain $0 and the
worker cannot run until a restricted identity and grants are separately
verified. The E2 task RPC also fails closed until `E2_IP_HASH_SECRET` and the
matching trusted database setting are configured. None of these contracts or
RLS policies have been verified against the development database.

## Round 2 architecture notes

- Pydantic v2 request/response models reject unknown fields and validate email, enums, lengths, and identifiers.
- Quote verification is deterministic and includes source-index hints for highlighting.
- The deterministic provider is an explicit offline fallback. Live analysis uses the documented Adaption `AsyncAdaption.responses.create(...)` API and validates its JSON output with strict internal Pydantic models.
- AI-proposed details and quotes are independently verified against the source before they appear as confirmed brief/checklist items. Unverified items remain flagged and are excluded from confirmed output. AI suggestions are not part of this endpoint or promoted to confirmed requirements.
- Provider rate limits map to HTTP 429, timeouts to 504, malformed output to 502, and unavailable credentials/provider access to 503. SSE emits corresponding `error` events after its `status` event.
- Feedback storage is PostgreSQL-backed when configured and safely falls back to in-memory storage otherwise.

# Backend edit1 shubh
 Build the complete Python + FastAPI backend for **BriefReady** (Round 2: The Build) following the exact architecture and competition scoring criteria below.

### CRITICAL EXECUTION & ENVIRONMENT RULES
1. **DO NOT run servers or localhost commands on this computer.** Do NOT instruct me to start uvicorn/localhost servers or run live local network servers. Write clean, modular production code, configuration, and automated `pytest` tests that can be verified via static test suites and deployed directly to **Render** (with frontend hosted on **Cloudflare Pages**).
2. **NO `.env` file dependency / NO `.env` headaches:** There is no `.env` file currently present. Use `os.environ.get(...)` / `pydantic_settings` with safe defaults and clean mock/fallback modes when external API keys or a database URL are not yet configured, so importing modules, running `pytest`, and starting the app never crash due to a missing `.env` file. Never hardcode secret keys.
3. **Hands-off, working, tested code:** Provide complete files (no placeholders like `// TODO` or `...`), clear docstrings, and runnable `pytest` unit/integration tests covering schemas, quote verification, brief generation, and feedback/admin endpoints.

### ADAPTATION AI LIBRARY REQUIREMENT
- Include `adaption` in `requirements.txt` (`pip install adaption` / Adaption Python SDK) and build an **AI Provider Abstraction layer** (`app/services/ai_provider.py`) that uses the `adaption` library as the primary integration path, while supporting clean configuration switches and a deterministic fallback/mock adapter for offline/test environments when no live API key is set.
- Document in code and `README.md` that `adaption` is installed and used via the provider abstraction.

### CORE BRIEFREADY DOMAIN & ROUND 2 SCORING MAXIMIZATION
Judges score Round 2 on:
- **Core workflow runs end to end (30 pts):** Analyze a pasted client request (`POST /api/analyze` and streaming option `POST /api/analyze/stream` using Server-Sent Events / SSE) returning:
  - `original_text`
  - `preset` (`website`, `mobile_app`, `ui_ux_design`, `general`)
  - `confirmed`: list of explicit requirements/constraints/deliverables with `quote`
  - `unclear`: list of vague/ambiguous phrases (e.g., "modern", "simple", "quickly", "ASAP") with `quote` and `reason`
  - `missing`: list of unstated decisions tailored to the chosen `preset` (e.g., pages/screens, content ownership, budget, deadline, acceptance criteria)
  - `draft_brief` and `deliverables_checklist`: built **strictly from confirmed details**, marking all unresolved items as `"To be confirmed"` (enforcing the Zero-Assumption Rule—never silently inventing confirmed facts)
  - `client_questions`: prioritized list of clarification questions (with ready-to-send formats for Email and WhatsApp/Chat)
- **Technical depth & reliability (25 pts):**
  - Strict **Pydantic v2** request/response models and validation.
  - **Deterministic Substring Quote Verification** (`app/services/quote_verifier.py`): normalize whitespace/punctuation and verify whether every `quote` in `confirmed` and `unclear` actually appears in `original_text`. Set `quote_verified: bool` and flag/downgrade unverified quotes instead of presenting hallucinated quotes as verified facts.
  - Clean HTTP error handling (400/422/502/503) with structured JSON error responses and CORS configured for Cloudflare Pages + configurable origins.
- **Progress against plan & Named Improvements (35 pts combined):**
  - Support the 3 planned improvements cleanly in the backend API:
    1. Quote verification + character span/index hints (`start_index`, `end_index` when matched) so the frontend can highlight verified quotes in the pinned original text.
    2. Channel-ready formatted outputs (`email_text` and `whatsapp_text`) for briefs and client questions.
    3. Preset-aware missing-decision logic (`website`, `mobile_app`, `ui_ux_design`, `general`).
- **Milestone 1 Foundation & Database (PostgreSQL):**
  - `GET /health` endpoint returning service status, version, and DB/provider configuration status.
  - **PostgreSQL** persistence (`SQLAlchemy` / `psycopg` with safe fallback when `DATABASE_URL` is unset so unit tests still pass cleanly) for storing submitted user feedback/issues/feature requests.

### USER FEEDBACK & ADMIN PANEL BACKEND FEATURE
- **User submission endpoint (`POST /api/feedback`):** Accepts:
  - `name` (required string)
  - `email` (required valid email/Gmail string)
  - `feedback_type` (`"issue"` | `"feature_request"` | `"general"`)
  - `message` (required string describing the issue or requested feature)
  - Optional `page_or_context`
  - Stores the record with `id`, `created_at`, and `status` (`"new"`).
- **Admin panel endpoints (`GET /api/admin/feedback` and `PATCH /api/admin/feedback/{feedback_id}`):**
  - Allows viewing all submitted feedback items (including user `name`, `email`, `feedback_type`, `message`, `created_at`, and `status`) and updating status (`"new"`, `"reviewed"`, `"planned"`, `"resolved"`).
  - Protect admin endpoints with a simple header check (`X-Admin-Key`) using `os.environ.get("ADMIN_API_KEY", "briefready-dev-admin")` so it works out of the box without a `.env` file while remaining configurable in production.

### DELIVERABLES TO OUTPUT
1. Complete folder structure (`backend/app/...`, `backend/tests/...`, `backend/requirements.txt`, `backend/README.md`).
2. All Python source files and `pytest` test suite ready to drop into the repo.
3. Concise `README.md` covering setup, Render deployment notes, environment variables (optional/safe defaults), and Round 2 architecture decisions.

Result:-
Implemented the backend under backend/, with 11 tests passing. No server was started.
backend/
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── main.py
│   ├── schemas.py
│   ├── storage.py
│   └── services/
│       ├── __init__.py
│       ├── ai_provider.py
│       ├── brief_builder.py
│       └── quote_verifier.py
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_analyze.py
│   ├── test_feedback_admin.py
│   └── test_quote_verifier.py
├── requirements.txt
└── README.md
Includes the analysis and SSE endpoints, quote verification with character spans, preset-aware missing decisions, channel-formatted briefs/questions, feedback/admin endpoints, health reporting, optional PostgreSQL storage, CORS configuration, and safe defaults without a .env file. Setup and Render deployment notes are in README.md.

Adaption note: adaption is included and isolated behind the provider abstraction. The published SDK documents dataset APIs, not text inference; the adapter reports that limitation explicitly rather than treating dataset operations as brief generation. The deterministic mock provider is the default and is covered by the tests.