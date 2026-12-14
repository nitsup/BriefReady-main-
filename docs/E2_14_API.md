# E2_14 API contract — implemented foundations

This document records routes and behavior present in the current E2 backend.
It is not a frontend-readiness declaration. The E2 migrations have not been
applied or verified against PostgreSQL. Worker identity, database HMAC
configuration, and the private Storage bucket/policies therefore remain
unverified external prerequisites.

The running FastAPI application generates the authoritative OpenAPI document
at `GET /openapi.json` (OpenAPI 3.1). Generate it from the exact application
revision being integrated; do not treat this summary as a replacement for the
generated schemas.

## Authentication and ownership

All `/api/v2` routes require `Authorization: Bearer <Supabase access token>`.
The backend verifies the token and derives the actor from its subject. Project
ownership is checked by Supabase RLS and the E2 database functions. Owner IDs
are never accepted in request bodies. A missing, invalid, expired, or
database-rejected token returns `401`.

The API uses the public Supabase anon/publishable key and caller JWT; it does
not use a service-role key. Storage outages return `503`, not an empty or
success-shaped fallback.

## Projects

### `GET /api/v2/projects?limit=50&offset=0`

Returns `200` with:

```json
{
  "items": [],
  "next_offset": null,
  "limit": 50
}
```

`limit` is 1–100; `offset` is 0–1,000,000. Items are ordered by
`created_at DESC, id DESC`. When more results are available, `next_offset` is
the current offset plus the returned page size.

### `POST /api/v2/projects`

Creates an owner-scoped project and returns `201` with a `ProjectRecord`.
`client_request_id` is required and provides idempotent retry behavior.

Request fields:

```json
{
  "client_request_id": "UUID",
  "title": "Community website",
  "description": "Build a community website.",
  "status": "draft",
  "project_type": "website_development",
  "custom_project_type": null
}
```

The project fields and limits match `ProjectCreate` in the generated OpenAPI
schema. Repeating the same request ID and content returns the original project;
reusing the ID with different content returns `409`.

### `GET /api/v2/projects/{project_id}`

Returns an owned `ProjectRecord`, or `404` for an unknown or non-owned ID.

## Canonical state and change history

### `GET /api/v2/projects/{project_id}/state`

Returns the authoritative `ProjectStateView`, including its integer `version`,
`schema_version`, facts, questions, conflicts, recommendations, and approved
decisions. Use this endpoint to refresh after a patch or approved proposal.

### `GET /api/v2/projects/{project_id}/state/changes?after_version=0&limit=50`

Returns a `StateChangePage` ordered by ascending `to_version`. The cursor is
exclusive: only changes with `to_version > after_version` are returned.
`limit` is 1–100. `next_after_version` is set to the last returned version
only when another page exists.

### `POST /api/v2/projects/{project_id}/state/patches`

Request fields:

```json
{
  "base_state_version": 0,
  "task_id": null,
  "idempotency_key": "UUID",
  "operations": [],
  "evidence": []
}
```

`operations` is a non-empty, discriminated `StateOperation` list; supported
operation schemas are in OpenAPI. Evidence must be project-scoped and include
a source locator, exact quote, and SHA-256 content hash. The migration RPC
verifies project-description evidence or immutable E2 user-message evidence
whose locator includes the exact message position. E2 message evidence does
not accept a resource version. Document and external-source evidence are
rejected until their provenance can be verified. This database behavior has
not been executed or verified.

A successful patch returns the new `ProjectStateView`. Writes use a database
transaction and compare-and-set against `base_state_version`. Repeating the
same idempotency key and payload returns the current canonical state; using
that key for different content returns `409`.

## Proposals and approvals

### `GET /api/v2/projects/{project_id}/proposals?limit=50&offset=0`

Returns `ProposalPage`, ordered newest first, with `limit` 1–100 and an
optional `next_offset`.

### `POST /api/v2/projects/{project_id}/proposals`

Creates a user-authored immutable proposal and returns `201` with its
`proposal_digest` and `pending` status. Request fields are `proposal_id`,
`base_state_version`, optional `task_id`, `operations`, and `evidence`.
Evidence is verified against the project description or persisted user
messages at proposal creation and again at approval.
The API supplies `author_type="user"` and the authenticated actor; clients
cannot choose proposal provenance. AI-authored proposals are blocked: although
the storage model can represent `author_type="model"`, no trusted worker-only
proposal writer or operational model execution path exists. The database RPC
also rejects non-user authorship. Do not enable model-authored proposal writes
until a restricted worker identity and a separately reviewed writer contract
are operational.

### `POST /api/v2/projects/{project_id}/proposals/{proposal_id}/decision`

Request fields:

```json
{
  "decision": "approve",
  "expected_state_version": 0,
  "proposal_digest": "sha256:<64 lowercase hex characters>",
  "rationale": null
}
```

`rationale` is optional. A successful response contains both the persisted
decision and the resulting canonical state. Approval applies only the pending
proposal whose digest and base version exactly match the request. Rejections
do not change canonical state. A stale version returns `409`; fetch state and
proposal again, then request a new explicit review.

## Conversations and messages

### `POST /api/v2/projects/{project_id}/conversations`

Requires `title` and `client_request_id`. Creates an E2 conversation distinct
from the legacy `/api` conversation tables. Ownership is derived from the JWT.
Retrying the same request ID and title returns the original record; different
content with the same ID returns `409`.

### `GET /api/v2/projects/{project_id}/conversations?limit=50&offset=0`

Returns an `E2ConversationPage`, ordered by recent activity. Pages use a
limit/offset cursor with a `next_offset` when more rows exist.

### `GET /api/v2/projects/{project_id}/conversations/{conversation_id}/messages`

Returns an `E2MessagePage` in ascending position order. `before_position` is an
exclusive cursor for fetching older messages.

### `POST /api/v2/projects/{project_id}/conversations/{conversation_id}/messages`

Request:

```json
{
  "content": "Please include a contact form.",
  "client_request_id": "UUID",
  "expected_state_version": 0,
  "action": "message"
}
```

Returns `202` with the durable user message and linked `answer_discovery` task.
The SQL transaction checks project/conversation ownership, expected canonical
state version, idempotency, rate limits, message position, task record, and
initial task event together. A retried request returns the same message/task;
changed content or task context with the same request ID returns `409`.
Assistant messages can be written only by a fenced worker completion function.
No assistant response is generated by this HTTP request.

## Tasks and events

### `POST /api/v2/projects/{project_id}/tasks`

Accepts `task_type` (`understand_project`, `answer_discovery`,
`generate_recommendation`, or `generate_plan`), `idempotency_key`, optional
`conversation_id`, optional `expected_state_version`, and an object-valued
`input_payload` (maximum 64 KiB in the database). Plan and recommendation
tasks require an expected state version. The authenticated request creates
the durable task, idempotency record, rolling-window request record, initial
event, and outbox row atomically. Returns `202` and the task projection.

Task submission requires `E2_IP_HASH_SECRET` in the API environment and the
same secret in the trusted PostgreSQL setting `app.e2_rate_limit_hmac_key`.
Without both settings, submission returns `503` before creating a task. The
API signs an HMAC of the authenticated user and direct peer IP fingerprint;
forwarded proxy headers are not trusted by application code.

### `GET /api/v2/projects/{project_id}/tasks?limit=50&offset=0`

Returns a page of task status projections. `GET /api/v2/tasks/{task_id}` reads
one owned task. `POST /api/v2/tasks/{task_id}/cancel` cancels queued work or
requests cancellation of a leased attempt; terminal task cancellation returns
`409`, while repeating cancellation of an already-cancelled task is safe.

### `GET /api/v2/tasks/{task_id}/events?after_event_id=0&limit=50`

Returns durable task events in ascending, task-local event ID order. The
exclusive `after_event_id` cursor supports replay and pagination.

### `GET /api/v2/tasks/{task_id}/events/stream`

Streams the same persisted events as Server-Sent Events. Reconnect with
`Last-Event-ID` to resume after the last received event. Event delivery polls
the durable event table; the outbox is persisted but no external event broker
or outbox dispatcher is configured.

The worker claim/finish SQL functions enforce leases, fencing tokens, a
three-attempt ceiling, lease-expiry recovery, safe cancellation, retry delays,
and optional assistant-message persistence. They are revoked from public and authenticated roles. The manual
`supabase/provisioning/e2_worker_role.sql` script provisions a NOLOGIN
capability role and grants only the worker SQL functions; it does not create a
login, set a password, or execute itself. No worker identity or grant has been
applied or verified. The included `TaskWorker` never invokes a provider: AI
tasks fail closed under the locked $0 budgets, and document tasks fail with an
explicit unavailable code because a document-processing worker is not
operational.

## Usage and paid-provider controls

### `GET /api/v2/usage`

Returns UTC calendar-month boundaries, `$0` user and global budgets,
`paid_execution_enabled: false`, and `accounting_status: "blocked"`. Unknown
cost is never treated as zero. AI task submissions are limited atomically to
10 requests per rolling 60 seconds per user and 20 per rolling 60 seconds per
signed peer-IP fingerprint, with `429` and `Retry-After` on overflow.

Durable reservation, attempt-usage, and concurrency-lease tables are present.
Reservation lifecycle states are `reserved`, `settled`, `released`, and
`expired`; attempt usage separately represents `pending`, `reported`,
`estimated`, `unknown`, and `reconciled` outcomes. Rate-window events retain their user/IP
fingerprint when a task is deleted; usage-accounting rows retain task UUIDs and
attempt numbers without cascading with project task deletion. Deleting a
project therefore cannot erase rate-limit history or recorded provider costs.
The worker reservation function always denies paid execution under the locked
zero budgets; it does not create a successful reservation. Since no provider
call is permitted, the 2-per-user and 10-global concurrent-call slots are not
operationally acquired. No paid calls were made.

## Documents

### `POST /api/v2/projects/{project_id}/documents`

Accepts `client_request_id`, `filename`, `media_type`, declared `byte_size`,
and `content_hash`. Formats are PDF, DOCX, TXT, Markdown, CSV, and XLSX. The
API rejects path-like names and mismatched extension/media-type pairs; the
default and database-enforced upload limit is 10 MiB. A successful response
includes document metadata plus a short-lived signed upload URL/token for the
fixed private bucket `briefready-e2-documents`.

### `POST /api/v2/documents/{document_id}/complete`

Downloads the stored object through the caller JWT, verifies actual size,
SHA-256 and basic file signature, then atomically marks metadata queued and
creates a `process_document` task. It does not claim extraction is complete.

### `GET /api/v2/projects/{project_id}/documents?limit=50&offset=0`

Returns paginated owner-scoped metadata without file contents.

### `GET /api/v2/projects/{project_id}/documents/{document_id}/blocks?query=...&after_order=-1&limit=50`

Searches persisted extracted blocks and returns their structural evidence
locators. Non-ready documents return `409 document_not_ready`. The standalone
extractor supports all six formats with bounded parsing and page/line/sheet/
cell/paragraph locators, but no operational worker currently writes blocks.
OCR is unsupported. Extracted content remains untrusted and is never executed
as instructions or silently applied to canonical state.

The migration creates a private bucket with an exact 10 MiB limit and
owner/path-bound Storage policies. This has not been applied or verified; the
bucket privacy setting and access policy are not claimed operational.

## Memory and research-source foundations

### `POST /api/v2/memory`

Creates idempotent user-, project-, or conversation-scoped memory. Only
`user_assertion`/`user_submission` provenance is accepted; project and
conversation source IDs, when supplied, must reference owned user messages,
documents, or research sources. AI inference is not accepted as user memory.

### `GET /api/v2/memory?scope=...&query=...`

Selectively retrieves active records using full-text ranking constrained by
the caller and requested scope. Memory records do not update canonical state.

### `POST|GET /api/v2/projects/{project_id}/research`

`POST` stores an idempotent HTTPS source URL, title, excerpt, content hash, and
locator. The response is always labelled `user_assertion` and
`user_supplied_unverified`, with `freshness_status: "unknown"` and a
`recorded_at` timestamp; the backend does not fetch or verify the source.
`GET` pages those records. No research agent, freshness verifier, or
evidence-backed recommendation generator is operational. State changes still
require the existing proposal/approval workflow.

## Errors and retries

Known E2 errors use:

```json
{
  "error": "state_version_conflict",
  "detail": "Project state changed; reload before applying.",
  "current_state_version": 1
}
```

Implemented stable error codes include `not_found`,
`state_version_conflict`, `idempotency_conflict`, `proposal_conflict`,
`invalid_state_operation`, `invalid_state_request`, `invalid_request`,
`rate_limited`, `paid_execution_disabled`, `task_conflict`,
`document_not_ready`, `unauthorized`, and `storage_unavailable`. Rate-limit
errors include `Retry-After`. Conflict and validation responses are not
retryable without changing or refreshing the request. Storage failures may
be retried with the same idempotency key. FastAPI request-shape validation
uses its standard `422` validation response.

## Operational blockers and unverified behavior

No migration has been applied. Database syntax, RLS isolation, storage
policies, HMAC configuration, task retry/recovery, event replay, and
authenticated multi-user behavior remain unverified. No least-privilege worker
database identity/execute grants, document-processing runtime, outbox
dispatcher, research verifier, or paid-provider accounting approval is
configured. The current endpoints expose persistent contracts when migrations
and required settings are available, but are not a declaration of frontend
integration readiness.
