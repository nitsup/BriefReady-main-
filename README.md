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

Create a production build:

```bash
npm run build
```

Run the TypeScript check:

```bash
npm run typecheck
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
