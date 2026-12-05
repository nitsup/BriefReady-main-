# briefready
This is a project made for participating in hackathron and we will be able to show you what we have build
# BriefReady Backend

FastAPI backend for analyzing pasted client requests, generating a cautious project brief, and collecting/administering user feedback.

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

- `GET /health` reports service version, provider configuration, and database availability.
- `POST /api/analyze` analyzes `{"original_text": "...", "preset": "website"}`. Presets: `website`, `mobile_app`, `ui_ux_design`, and `general`.
- `POST /api/analyze/stream` accepts the same payload and emits Server-Sent Events: `status`, `result`, `done` (or `error`).
- `POST /api/feedback` accepts a name, valid email, feedback type, message, and optional context.
- `GET /api/admin/feedback` and `PATCH /api/admin/feedback/{feedback_id}` require `X-Admin-Key`.

The analysis keeps confirmed details grounded in explicit source fragments. Each confirmed/unclear quote is normalized and substring-verified against the original text; verified matches include half-open character offsets. Unverified items are excluded from confirmed brief/checklist content. Missing decisions are preset-aware and displayed as **To be confirmed**. Briefs and questions include email and WhatsApp/chat variants.

## Configuration

All settings are optional process environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | unset | PostgreSQL connection string. Supports `postgres://`, `postgresql://`, and `postgresql+psycopg://`. |
| `ADMIN_API_KEY` | `briefready-dev-admin` | Admin header secret; set a strong private value in production. |
| `AI_PROVIDER` | `mock` | `mock` / `fallback` uses deterministic offline analysis; `adaption` selects the Adaption adapter. |
| `ADAPTION_API_KEY` | unset | Credential passed to the Adaption SDK. |
| `CORS_ORIGINS` | unset | Comma-separated explicit frontend origins. `https://<project>.pages.dev` origins are also allowed. |
| `MAX_REQUEST_CHARACTERS` | `20000` | Maximum analysis input length. |

With no `DATABASE_URL`, feedback uses an in-memory repository (suitable for tests and development only). Set `DATABASE_URL` to Render PostgreSQL for durable production feedback. The feedback table is created idempotently on first database use.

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
- `adaption` is installed and isolated behind `app/services/ai_provider.py`. The published Adaption Python SDK currently documents dataset-management/invention APIs, not a text-inference API. Accordingly, the adapter checks for a generation-capable client and raises an explicit `503` if one is unavailable; it never misuses dataset operations as text completion. The default mock/fallback provider requires no API key and runs the full workflow offline.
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


--------- here is the prompt ---------





We've completed the initial frontend foundation on `frontend-dev`. Now we need to move towards the first Brief Ready MVP.

Please push your completed backend implementation to `origin/backend-dev`.

Before pushing:
- Verify your repository root and current branch.
- Inspect all modified and untracked files.
- Ensure no secrets, `.env` files or credentials are committed.
- Run your backend tests.
- Review the complete Git diff.
- Commit and push only to `backend-dev`.
- Do not merge into main or modify frontend work.

Alongside the implementation, prepare a backend handoff document containing:

1. Complete API endpoint list, HTTP methods and purposes.
2. Request and response JSON schemas with examples.
3. SSE event names and payload formats.
4. Database schema, relationships and migrations.
5. Environment variables required to run the backend (names and descriptions, never actual secrets).
6. Local setup and execution instructions.
7. Test commands and actual results.
8. AI provider/library currently used and its configuration.
9. Implemented features versus incomplete features.
10. Known limitations and outstanding issues.

Brief Ready is moving from foundation setup into MVP product development.

Your next responsibility is frontend product architecture and UI planning.

The target product workflow is:

1. Create a project.
2. Describe the project naturally.
3. View AI-extracted requirements.
4. See confirmed, missing, assumed, suggested and conflicting information.
5. Interact with AI questions.
6. Accept or reject suggestions.
7. Maintain an organised project workspace.

For now, work on the frontend independently.

First inspect the existing implementation and produce:

1. Proposed page and navigation structure.
2. Component hierarchy.
3. Proposed frontend folder structure.
4. State management requirements.
5. UI design direction.
6. Responsive layout strategy.
7. Empty states and loading states.
8. Accessibility considerations.
9. Exact files you intend to create or modify.

Design the following screens:

- Dashboard / project overview.
- Create project.
- Main project workspace.
- AI conversation panel.
- Requirements and project aspects panel.
- Suggestions and missing information panel.

Important constraints:

- Do not invent backend endpoints or response structures.
- Do not implement fake API behavior.
- Do not add unnecessary dependencies.
- Do not implement authentication before we agree on its integration.
- Do not modify backend files.
- Preserve the current frontend foundation.
- Keep all work on `frontend-dev`.

The backend developer is preparing the actual API contract. We will integrate only after reviewing it.

For now, deliver the frontend architecture and UI implementation plan. Do not edit files until the plan is reviewed and approved.

Our target is a working MVP covering project creation, AI analysis, structured requirements, missing information, questions, suggestions and user confirmation.

Please don't add unrelated features or make architectural changes without discussing them first.

Once pushed, share the commit hash and handoff document with us.
