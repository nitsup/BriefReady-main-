# Brief Ready

Brief Ready turns unstructured project ideas into structured project briefs.
Our product identity is: **From scattered thoughts to structured projects.**

This repository contains the React, TypeScript, Vite, and Tailwind CSS frontend.

## Frontend setup

Requirements:

- Node.js 20.19+ or 22.12+
- npm

Install and run locally:

```bash
npm install
npm run dev
```

For local backend and authentication integration, create `.env.local` (it is
ignored by Git) with the public configuration names below:

```text
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=
VITE_SUPABASE_ANON_KEY=
VITE_TURNSTILE_SITE_KEY=
```

The existing `.env` is not needed for this setting and should be left untouched.
Start the backend separately; Vite serves the frontend at `http://localhost:5173`.

Create a production build:

```bash
npm run build
```

Run the TypeScript check:

```bash
npm run typecheck
```

Run frontend tests:

```bash
npm test
```

## Environment variables

Set the public backend base URL in `.env.local` for local development or in the
Cloudflare Pages environment settings for deployment:

```bash
VITE_API_BASE_URL=https://your-backend-host
```

`VITE_API_BASE_URL` is used by the project, analysis, and conversation services.
The browser sends authenticated project, analysis-run, and project-conversation
requests. A saved analysis is requested from
`POST /api/projects/{project_id}/analysis-runs`; the backend returns the
completed result rather than incremental generated text.

Project discovery uses `POST /api/projects/{project_id}/conversations` and
`GET /api/projects/{project_id}/conversations`, retrieves a selected conversation
with `GET /api/projects/{project_id}/conversations/{conversation_id}`, and
submits turns to its `/messages` route. Suggestions are explicitly approved or
rejected through the conversation's `/suggestions/{suggestion_id}` route. Each message includes a client
idempotency key and the expected discovery-state version. The backend persists
user/assistant messages and state atomically; failed AI requests are reported
and are not represented as saved replies.

The project workspace supports 24 grouped project types, including a custom
type. Discovery displays domain understanding, evidence-backed facts,
uncertainties, and pending suggestions separately. Project plans are generated
from the selected conversation with `POST /api/projects/{project_id}/plans`;
`GET /api/projects/{project_id}/plans` restores plan history. Plans are clearly
marked provisional or ready for review and remain separate from confirmed
project facts.

`VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` configure Supabase Auth in the
browser. The anon/publishable key is public by design; never use a service-role
key. Configure email confirmation, the Google provider, and these allowed
redirect URLs in Supabase Auth:

- `http://localhost:5173/auth/callback`
- `http://localhost:5173/reset-password`
- `https://briefready.webraiser.co.in/auth/callback`
- `https://briefready.webraiser.co.in/reset-password`

Configure the Google OAuth client and allowed callback URL in the Google
provider settings. The redirect URL registered with Google is Supabase's
provider callback URL shown in the Supabase dashboard, not the frontend URL.

`VITE_TURNSTILE_SITE_KEY` is the public Cloudflare Turnstile sitekey. Enable
Turnstile CAPTCHA in Supabase Auth and configure its secret only in the
Supabase dashboard. Allow `localhost` and `briefready.webraiser.co.in` in the
Turnstile widget. The Turnstile secret must never be placed in frontend
configuration.

Never put secrets, admin credentials, or privileged keys in `VITE_*` variables:
frontend environment values are public in the built client.

Account deletion is not available in the frontend. It requires a backend
operation that removes the authenticated user and their owned data with
explicit confirmation and defined cascade behavior; never delete the auth
identity directly from the browser.

## Local backend integration

The backend is maintained in the separate `backend-dev` worktree at
`D:\PY Projects\W\briefready-backend\pyproject\W\backend`. Its settings read
process environment variables and do not load `.env` files. Set
`CORS_ORIGINS=http://localhost:5173` in the backend terminal before starting it.
See the backend README for its Windows setup, provider configuration, and
PowerShell start command.

The backend defaults to deterministic mock analysis and in-memory feedback when
not configured. For live AI analysis, explicitly configure the Adaption provider
and its backend-only credentials; provider errors must be resolved rather than
silently switching to deterministic output. A database URL is only needed for
persistent feedback storage.

## Current product scope

- Project creation offers 24 project types and supports a custom type; the
  existing analysis form retains its compatible preset (`website`,
  `mobile_app`, `ui_ux_design`, or `general`).
- Supabase Auth provides email/password registration and login, email
  verification, Google OAuth, password recovery, persistent session
  restoration, and logout.
- Private project and analysis-run requests use the current Supabase access
  token as a bearer token. Ownership enforcement remains in the backend and
  database policies; the frontend does not accept or set project owner IDs.
- Projects can be listed, created, retrieved, updated, and deleted. Analysis
  runs are persisted under a project and are reloaded when its workspace opens.
- Project discovery conversations can be created, switched, renamed, archived,
  restored, and continued after refresh. Their ordered messages and versioned
  state are persisted by the backend.
- Discovery state separates quote-backed user-stated facts, unresolved
  questions, assumptions, conflicts, and AI suggestions. Suggestions remain
  pending until the user explicitly approves or rejects them.
- Discovery presents AI-understood domains and project goals, with inferred
  details and suggested type corrections visibly distinguished from confirmed
  facts.
- Plans support domain-shaped sections, ordered milestones and tasks, explicit
  provisional status, and immutable revisions tied to discovery versions.
- The workspace displays confirmed source quotes, unclear wording, missing
  information, the draft brief, deliverables checklist, and client questions
  returned by the backend.
- The frontend does not simulate persistence or fabricate analysis data.
  Production use requires the backend conversation/plan endpoints and the
  intelligence-engine migration to be deployed and configured separately. No
  production backend or database changes are made by this frontend project.
