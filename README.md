# Brief Ready

Brief Ready helps users turn natural-language project descriptions into structured project briefs.

This repository currently contains the React and TypeScript frontend foundation.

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

Copy `.env.example` to `.env.local` when a backend URL is available:

```bash
VITE_API_BASE_URL=
```

Do not add secrets or privileged credentials to `VITE_*` variables. Backend API endpoint paths and response formats must be integrated only after the API contract is approved.
