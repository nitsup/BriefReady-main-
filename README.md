Brief Ready

From scattered thoughts to structured projects.

Live App: https://briefready.webraiser.co.in

Brief Ready turns unstructured project ideas and raw client messages into structured project briefs while enforcing a Zero-Assumption Rule. Quote-backed user-stated facts are separated from uncertainties, assumptions, conflicts, and AI suggestions, while missing decisions remain explicitly marked as To be confirmed.

Current Status & Implementation Notes

To give reviewers and users a transparent view of our final submission build:

AI Engine & Backend Wiring: Core AI engine hardening and backend structures are in place across E1_13 and E2_14—including tolerant JSON extraction, Pydantic schema validation, a single controlled retry using sanitized error feedback (field paths and error categories rather than raw invalid values), whitespace-normalized quote verification, and versioned discovery/plan endpoints. However, the AI engine still carries a meaningful risk of failing or hitting edge-case errors—we are actively completing the live route wiring between the backend and frontend, and live model or routing calls can still fail on real inputs.

Live Deployment & Post-Submission Updates: We will not be able to push further updates to the live website after the deadline. The state of the live deployment and integration at submission represents our final submitted build.

Three-Improvement Roadmap: Our planned improvements span three core areas: AI engine hardening, direct file and document review, and user personalization with saved preferences. Developing and hardening the AI engine consumed the majority of our available time, leaving direct multi-format file review (.txt foundation tested offline; .pdf/.docx deferred) and deeper user personalization unfinished by the deadline. We still intend to explore work across all three areas when time permits, without committing to post-deadline updates on the live deployment.

Product Capabilities & Architecture

Brief Ready is maintained across separate frontend (frontend-dev) and backend (e2_14 / backend-dev) repositories and worktrees:

Frontend (React, TypeScript, Vite, Tailwind CSS v4, React Router): Deployed on Cloudflare Pages with Supabase Auth (email/password registration, email verification, Google OAuth, password recovery, session persistence) and Cloudflare Turnstile bot protection.

Backend (Python, FastAPI, Pydantic): Backed by Supabase PostgreSQL (Row-Level Security and JWT bearer authentication), Supabase Storage (private document store foundation with a 10 MiB cap design), and an Adaption provider abstraction and task-based model gateway.

Project Discovery & Plans:

Supports 24 grouped project types plus a custom type alongside quick-analysis presets (website, mobile_app, ui_ux_design, general).

Persists multi-turn project discovery conversations (/api/projects/{project_id}/conversations) with client idempotency keys, atomic message/state writes, explicit suggestion approval/rejection (/suggestions/{suggestion_id}), and immutable, version-linked project plans (/api/projects/{project_id}/plans).

Separates confirmed source quotes, unclear wording, missing information, deliverables checklists, and client questions formatted for Email or WhatsApp/Chat.

Local Development Setup

1. Frontend Setup

Requirements: Node.js 20.19+ or 22.12+ and npm.

cd "D:\PY Projects\W\briefready"
npm install
npm run dev
# Serves at http://localhost:5173


Additional frontend scripts:

npm run build      # Create production bundle
npm run typecheck  # Run TypeScript type check
npm test           # Run frontend test suite


Create .env.local in the frontend root (leave .env untouched):

VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=your_supabase_project_url
VITE_SUPABASE_ANON_KEY=your_supabase_anon_key
VITE_TURNSTILE_SITE_KEY=your_cloudflare_turnstile_site_key


Auth Redirect URLs (Supabase Dashboard): Configure /auth/callback and /reset-password for both http://localhost:5173 and https://briefready.webraiser.co.in.

Turnstile & Key Safety: Configure the Turnstile secret only in the Supabase Dashboard (allowing localhost and briefready.webraiser.co.in). Never place service-role keys, admin credentials, or secrets in VITE_* variables.

2. Backend Setup

The backend settings read process environment variables directly (env_file=None) and do not auto-load .env files.

cd "D:\PY Projects\W\briefready-backend-e2_14\pyproject\W\backend"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# API: http://127.0.0.1:8000 | Docs: http://127.0.0.1:8000/docs


Set required environment variables in your terminal before starting the server:

SUPABASE_URL
SUPABASE_ANON_KEY
SUPABASE_JWT_AUDIENCE
AI_PROVIDER
ADAPTION_API_KEY
ADAPTION_MODEL
ADAPTION_TIMEOUT_SECONDS
CORS_ORIGINS=http://localhost:5173
ADMIN_API_KEY
DATABASE_URL
E2_IP_HASH_SECRET
E2_WORKER_DATABASE_URL


(Note: When unconfigured, the legacy backend defaults to deterministic mock analysis and in-memory feedback; live AI analysis requires configuring the Adaption provider credentials. E2_WORKER_DATABASE_URL is reserved for deferred worker execution.)

Disclosures & Limitations

Third-Party Services & Data: Submitted text is processed through an external AI provider via our Adaption integration, alongside Supabase (Auth, PostgreSQL, Storage) and Cloudflare (Pages, DNS, Turnstile). Avoid submitting sensitive credentials or regulated personal data.

Output Reliability & Human Review: Model responses can fail, misclassify statements, or miss edge cases—especially while backend-to-frontend routing is being finalized. Always review generated briefs, plans, checklists, and client questions before sharing them externally.

Account Deletion: Self-service account deletion is not exposed directly in the browser; user removal requires a backend cascade operation with explicit confirmation.

Team

Shubham Sahu — Product, Research, QA & Documentation

Akshat Sharma — Lead Developer & Architecture
