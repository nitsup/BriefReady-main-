# briefready
This is a project made for participating in hackathron and we will be able to show you what we have build
# BriefReady Backend

FastAPI backend for authenticated project analysis, persistent discovery conversations, and user feedback.

## Local setup

Python 3.10+ is supported. From this `backend` directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
```

Tests use the in-process FastAPI test client; they do not start a development server or make network requests. There is no `.env` dependency. Settings are read from process environment variables and have safe defaults.

## API

- `GET /health` is a liveness endpoint. It reports process health, feedback-storage mode and availability, Supabase project-storage configuration, and selected AI provider configuration independently. Supabase reachability is not checked here; the legacy `database` field describes feedback storage only.
- `GET /ready` reports Supabase PostgREST storage reachability only. Its response scope explicitly excludes complete application or feature readiness; it does not check feedback storage, database migrations, required tables or RPCs, RLS policies, Supabase Auth/JWKS, or live AI-provider availability. It makes no AI calls.
- `POST /api/analyze` analyzes `{"original_text": "...", "preset": "website"}`. Presets: `website`, `mobile_app`, `ui_ux_design`, and `general`.
- `POST /api/analyze/stream` accepts the same payload and emits Server-Sent Events: `status`, `result`, `done` (or `error`).
- Authenticated project CRUD and saved analysis runs are scoped under `/api/projects`.
- Authenticated project conversations support create/list/retrieve, rename/archive, message turns, and explicit suggestion decisions:
  - `POST` / `GET /api/projects/{project_id}/conversations`
  - `GET` / `PATCH /api/projects/{project_id}/conversations/{conversation_id}`
  - `POST /api/projects/{project_id}/conversations/{conversation_id}/messages`
  - `PATCH /api/projects/{project_id}/conversations/{conversation_id}/suggestions/{suggestion_id}`
- `POST /api/feedback` accepts a name, valid email, feedback type, message, and optional context.
- `GET /api/admin/feedback` and `PATCH /api/admin/feedback/{feedback_id}` require `X-Admin-Key`.

The analysis keeps confirmed details grounded in explicit source fragments. Each confirmed/unclear quote is normalized and substring-verified against the original text; verified matches include half-open character offsets. Unverified items are excluded from confirmed brief/checklist content. Missing decisions are preset-aware and displayed as **To be confirmed**. Briefs and questions include email and WhatsApp/chat variants.

Project conversations persist ordered messages and versioned discovery state in Supabase. User-stated facts require exact source quotes; assumptions and conflicts remain separate; AI suggestions stay pending until an explicit user decision. Each turn uses the configured live AI provider and is saved atomically with its state. Deterministic analysis mode does not fabricate conversation replies.

## Configuration

All settings are optional process environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | unset | PostgreSQL connection string. Supports `postgres://`, `postgresql://`, and `postgresql+psycopg://`. |
| `SUPABASE_URL` | unset | Existing Supabase project URL used for Auth verification and product persistence. |
| `SUPABASE_ANON_KEY` | unset | Supabase public anon/publishable key; requests use the caller's verified JWT and RLS. |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Expected audience for Supabase Auth access tokens. |
| `ADMIN_API_KEY` | `briefready-dev-admin` | Admin header secret; set a strong private value in production. |
| `AI_PROVIDER` | `mock` | `mock` / `fallback` uses deterministic offline analysis; `adaption` enables live analysis and conversation inference. |
| `ADAPTION_API_KEY` | unset | Credential passed to the Adaption SDK. |
| `ADAPTION_MODEL` | unset | Model available to the configured Adaption account. |
| `CORS_ORIGINS` | unset | Comma-separated explicit frontend origins. `https://<project>.pages.dev` origins are also allowed. |
| `MAX_REQUEST_CHARACTERS` | `20000` | Maximum analysis input length. |

With no `DATABASE_URL`, feedback uses an in-memory repository (suitable for tests and development only). Set `DATABASE_URL` to Render PostgreSQL for durable production feedback. The feedback table is created idempotently on first database use. `/health` reports feedback storage separately from Supabase project/conversation storage. `/ready` reports only Supabase PostgREST storage reachability; it neither checks feedback storage nor establishes that migrations, tables, RPCs, RLS policies, Auth/JWKS, or AI services are ready.

Project and conversation data use Supabase, not the feedback database. Apply migrations in timestamp order to an isolated test Supabase project:

1. `supabase/migrations/20261208094216_create_projects_and_analysis_runs.sql`
2. `supabase/migrations/20261208205605_create_project_conversations.sql`
3. `supabase/migrations/20261209001228_add_intelligence_engine.sql`
4. `supabase/migrations/20261209145500_ai_controlled_project_updates.sql`

The API's metadata approval and turn-persistence paths require the v2 RPC functions from the last migration. Migrations are not applied automatically by the API. Verify RLS policies and RPC behavior with two authenticated test users in the isolated project before considering any separately approved production migration process. Never use a production project for migration tests.

## Render deployment

Create a Python web service rooted at `backend`, install with `pip install -r requirements.txt`, and use the start command:

```text
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Set `DATABASE_URL` to the Render PostgreSQL internal URL and configure `ADMIN_API_KEY`, `CORS_ORIGINS`, and provider settings in the Render dashboard. Host the frontend on Cloudflare Pages and set its exact origin in `CORS_ORIGINS` if it is not a `pages.dev` hostname.

## Round 2 architecture notes

- Pydantic v2 request/response models reject unknown fields and validate email, enums, lengths, and identifiers.
- Quote verification is deterministic and includes source-index hints for highlighting.
- The brief builder is deterministic, preset-aware, and applies the Zero-Assumption Rule rather than filling gaps with invented details.
- `adaption` is isolated behind `app/services/ai_provider.py`. When configured with a supported model, its Responses API performs real analysis and discovery inference; malformed or unavailable responses produce explicit errors. The default mock/fallback provider remains available for offline analysis tests, but conversational turns require a live provider.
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
Includes the analysis and SSE endpoints, quote verification with character spans, preset-aware missing decisions, channel-formatted briefs/questions, 
feedback/admin endpoints, health reporting, optional PostgreSQL storage, CORS configuration, and safe defaults without a .env file. Setup and Render deployment notes are in README.md.

Adaption note: adaption is included and isolated behind the provider abstraction. The published SDK documents dataset APIs, not text inference; the adapter reports that limitation explicitly rather than treating dataset operations as brief generation. The deterministic mock provider is the default and is covered by the tests.

_--------- here is the prompt ------------

We are now developing the actual Brief Ready application, not just a backend prototype.

Repository: `D:\PY Projects\W\briefready`
Your branch: `backend-dev`
Frontend branch: `frontend-dev`
Main branch: `main`

You own all backend implementation. Work only on `backend-dev`.

### Current situation

The existing backend has:
- FastAPI
- Pydantic schemas
- PostgreSQL support
- `/health`
- `/api/analyze`
- `/api/analyze/stream`
- Feedback and admin endpoints
- An AI provider abstraction

However:
- There is no user authentication.
- There are no persistent projects.
- There are no project CRUD endpoints.
- The current analysis result is produced by a deterministic builder rather than the configured AI provider.
- There is no proper project requirements/suggestions/confirmation persistence.

### Objective

Turn the backend into the real foundation of Brief Ready.

### Phase 1: Architecture and API contract

Inspect the existing implementation before editing.

Prepare an API contract covering:

1. Registration and login.
2. Current authenticated user.
3. Project creation, listing, retrieval, updating and deletion.
4. Project analysis.
5. Requirements and their confirmation states.
6. Missing information and clarification questions.
7. AI suggestions and accept/reject actions.
8. Project updates and change history.

Define exact HTTP methods, paths, request schemas, response schemas, errors and authentication requirements.

Publish the contract in a backend API documentation file.

### Phase 2: Database and authentication

Implement a secure, persistent foundation.

Required:
- User accounts.
- Secure password hashing.
- Secure authentication tokens.
- User-owned projects.
- Project requirements and source provenance.
- Missing information.
- Suggestions and their approval status.
- Conversation or analysis history.
- Database relationships and migrations.

Every project must belong to its owner. Users must never access another user's projects.

Do not use the existing admin key as user authentication.

Do not store plaintext passwords or expose secrets.

### Phase 3: Real AI integration

Inspect the currently installed Adaption package and its actual capabilities.

The configured provider must genuinely contribute to generating the analysis response.

Requirements:
- Keep the provider behind an abstraction.
- Validate AI output with Pydantic.
- Handle malformed output and provider errors.
- Preserve source quotes and provenance.
- Never turn an AI suggestion into a confirmed requirement automatically.
- Keep a deterministic fallback only if explicitly identified as fallback behavior, never misrepresent it as AI-generated.

The existing environment variable documented for the provider is `ADAPTION_API_KEY`. Check whether this is correct for the installed package before changing it.

### Phase 4: SSE

Keep streaming compatible with the existing frontend plan.

Document event names and payloads. Clearly distinguish status events from completed analysis results. Do not claim token streaming if the implementation only sends whole results.

### Phase 5: Tests and documentation

Add tests for:
- Registration and login.
- Invalid credentials.
- Access control and project ownership.
- Project CRUD.
- Analysis and AI provider errors.
- Requirement confirmation.
- Suggestion approval/rejection.
- Database persistence.
- SSE behavior.

Update setup instructions and `.env.example`.

### Strict rules

- Work only on `backend-dev`.
- Never edit frontend files.
- Never merge into main.
- Do not force-push or rewrite history.
- Never commit `.env`, API keys, database credentials or secrets.
- Do not invent functionality that has not been implemented.
- Do not introduce unnecessary frameworks.
- Keep migrations versioned.
- Run all backend tests before committing.

First publish the API contract and implementation plan. Then implement the backend in small, reviewable stages

Our target is a working MVP covering project creation, AI analysis, structured requirements, missing information, questions, suggestions and user confirmation.

Please don't add unrelated features or make architectural changes without discussing them first.

Once pushed, share the commit hash and handoff document with us.
