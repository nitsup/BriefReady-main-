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

For local backend integration, create `.env.local` (it is ignored by Git) with:

```text
VITE_API_BASE_URL=http://127.0.0.1:8000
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

`VITE_API_BASE_URL` is used by the analysis service. The browser sends the
documented `POST /api/analyze/stream` request and reads `status`, `result`,
`done`, and `error` Server-Sent Events. The backend currently sends a complete
analysis result rather than incremental generated text.

Never put secrets, admin credentials, or privileged keys in `VITE_*` variables:
frontend environment values are public in the built client.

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

- The analysis form accepts a description and the backend-supported project
  preset (`website`, `mobile_app`, `ui_ux_design`, or `general`).
- The workspace displays confirmed source quotes, unclear wording, missing
  information, the draft brief, deliverables checklist, and client questions
  returned by the backend.
- Analysis results are held in frontend memory only and are cleared on refresh.
  The backend does not currently expose project persistence, user
  authentication, suggestion approval, conflicts, assumptions, or a
  conversational reply API. The frontend does not simulate those features or
  fabricate analysis data.
