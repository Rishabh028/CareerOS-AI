# CareerOS AI

**Live Web App:** https://careeros-ai-gold-kappa.vercel.app/  
**Repository:** https://github.com/Rishabh028/CareerOS-AI

CareerOS AI is a production-grade, multi-user autonomous AI Career Operating System covering **Private MNCs**, **Startups**, **PSUs**, **Public Sector**, and **Government** opportunities—backed by PostgreSQL + `pgvector` hybrid RAG, LangGraph agents, Celery Beat scheduling, Gmail read-only intelligence, and a Manifest V3 Chrome Extension with human-in-the-loop 1-Click Apply.

---

## Core Capabilities

1. **Multi-User Vault & Hybrid RAG (`pgvector` + Keyword):**
   - Supports email/password JWT authentication (`PBKDF2-SHA256` + `HS256`) and public **Continue with Google** OAuth (`openid email profile`).
   - Isolates each user's profile (`UserProfile`), uploaded documents (`ProfileDocument`), RAG embeddings (`ProfileChunk`), personalized job scores (`UserJobScore`), applications (`Application`), and Gmail events (`EmailEvent`).
   - Ingests PDFs/DOCX resumes, transcripts, and Q&A banks with document + page provenance (`fact_provenance`) and locks verified user facts from silent overwrites.
   - Supports optional seed initialization via `data/profile.seed.json` (`unverified` until confirmed in UI).

2. **Multi-Sector Job Discovery (`Scout Agent`):**
   - **Direct ATS feeds:** Greenhouse (`GREENHOUSE_BOARDS`), Lever (`LEVER_COMPANIES`), Ashby (`ASHBY_COMPANIES`).
   - **Govt / PSU PDF & Vacancy Discovery:** Official notification parser using **PyMuPDF** + structured LLM extraction (`services/pdf_parser.py`) to extract post, vacancies, age limits, pay level, exam pattern, application fee, and deadlines.
   - **Aggregators & Search (optional APIs):** Google Custom Search (`GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`), SerpAPI Google Jobs (`SERPAPI_API_KEY` aggregating LinkedIn, Naukri, Indeed, Wellfound, Unstop), Adzuna India (`ADZUNA_APP_ID` + `ADZUNA_APP_KEY`).
   - Content-hash deduplication (`external_hash`) so expensive LLM scoring only runs on new/updated postings.

3. **Evidence-Backed Eligibility & Scoring (`Gatekeeper Agent`):**
   - Deterministic rule checks (degree, branch aliases, CGPA, graduation year, experience years, age limits, category, mandatory exam scores) classify every job per user into `ELIGIBLE`, `LIKELY_ELIGIBLE`, `NEEDS_VERIFICATION`, or `NOT_ELIGIBLE` with line-by-line evidence.
   - Computes weighted `0–100` match scores (`match_score`, `score_breakdown`, `priority_score`) using hybrid `pgvector` cosine + keyword retrieval.
   - Blocks ineligible jobs from the main feed while exposing exact reasons in `/agents` (**Filtered Out** audit log).

4. **Application Studio & Safe 1-Click Apply (`Tailor Agent` + Chrome Extension):**
   - Generates JD-grounded tailored ATS **PDF & DOCX** resumes (`ReportLab` + `python-docx`), cover letters, screening answers, and 3-sentence outreach notes strictly from `profile_chunks`.
   - **Manifest V3 Chrome Extension (`apps/extension`):** Auto-fills forms and attaches the tailored resume PDF on LinkedIn, Naukri, Instahyre, Indeed, HirePro, Wellfound, Work at a Startup (YC), Unstop, Workday, Greenhouse, and Lever, displaying a floating HUD pill requiring explicit human approval before submitting.

5. **Gmail Read-Only Email Intelligence (`Sentinel Agent`) & Interview Copilot:**
   - Read-only Gmail OAuth (`gmail.readonly`) classifies recruitment updates (`APPLIED`, `OA_ASSIGNED`, `INTERVIEW`, `OFFER`, `REJECTED`), extracts deadlines/action links, and updates the live Kanban/Table tracker.
   - Generates JD- and project-grounded interview prep kits and evaluates mock answers (`copilot_agent.py`).

6. **Security & Untrusted Input Hardening:**
   - Sanitizes scraped JDs, PDFs, and email content against prompt-injection attempts (`core/security.py`).
   - Per-user sliding-window rate limiting (`core/rate_limit.py`) and fail-closed `X-Cron-Secret` protection (`POST /api/v1/agents/cron-discover`).

---

## Architecture Overview

```text
+----------------------------------+        HTTPS / JWT        +-----------------------------------+
|  Vercel Frontend (apps/web)      | <-----------------------> |  Render FastAPI API (apps/api)    |
|  React + Vite + Tailwind         |                           |  Auth, Vault, LangGraph, Tailor,  |
|  Feed / Tracker / Profile /      |                           |  Sentinel, Copilot, Extension API |
|  Agents / Privacy & Terms        |                           +-----------------+-----------------+
+----------------------------------+                                             |
                                                                SQLAlchemy Async | +asyncpg (SSL)
+----------------------------------+        X-CareerOS-Token                     v
|  Chrome Extension (MV3)          | ------------------------> +-----------------------------------+
|  Floating HUD + PDF Attacher     |                           |  Neon PostgreSQL + pgvector       |
+----------------------------------+                           |  Users, Profiles, Chunks, Jobs,   |
                                                               |  UserJobScores, Apps, EmailEvents |
+----------------------------------+   Every 6h (X-Cron-Secret)+-----------------------------------+
|  GitHub Actions Cron             | ------------------------>   POST /api/v1/agents/cron-discover
+----------------------------------+                             (or Celery Worker + Beat + Redis)
```

---

## Monorepo Layout

```text
careeros-ai/
├── .github/workflows/
│   └── keepalive-and-discover.yml   # Free scheduled Render wake-up & 6h job discovery
├── apps/
│   ├── api/                         # FastAPI + LangGraph + SQLAlchemy + Celery Workers
│   │   ├── agents/                  # scout_agent, gatekeeper_agent, tailor_agent, sentinel_agent, copilot_agent, graph
│   │   ├── core/                    # config, auth (JWT/PBKDF2), security, rate_limit
│   │   ├── db/                      # models, session (asyncpg/psycopg + pgvector init), init.sql, Dockerfile.postgres
│   │   ├── routers/                 # REST API routes (/api/v1/*)
│   │   ├── schemas/                 # Pydantic v2 contracts
│   │   ├── scripts/                 # migrate_sqlite_to_postgres.py
│   │   ├── services/                # llm, rag, ingestion, pdf_parser, eligibility
│   │   ├── tests/                   # test_careeros_e2e.py
│   │   ├── workers/                 # celery_app, tasks
│   │   ├── Dockerfile               # Production container ($PORT-aware Uvicorn)
│   │   └── main.py                  # FastAPI entrypoint with lifespan schema bootstrap
│   ├── web/                         # React + Vite + TypeScript + Tailwind + Framer Motion + TanStack Query
│   │   ├── src/components/          # Shell (Cmd+K), JobIntelligenceDrawer, PrepKitModal
│   │   ├── src/pages/               # AuthPage, FeedPage (J/K), TrackerPage, ProfilePage, AgentsPage, LegalPage
│   │   ├── src/lib/                 # Typed API client & session state
│   │   ├── Dockerfile               # Multi-stage Nginx build for local Docker Compose
│   │   ├── nginx.conf
│   │   └── vercel.json              # SPA rewrites for Vercel
│   └── extension/                   # Manifest V3 Chrome Extension (TypeScript + Vite)
│       ├── public/                  # manifest.json, popup.html
│       └── src/                     # config.ts, background.ts, content.ts, popup.ts
├── packages/schemas/                # Shared JSON schemas & TypeScript contracts
├── data/profile.seed.json           # Initial candidate seed template
├── docker-compose.yml               # Postgres (pgvector), Redis, optional RustFS S3, API, Worker, Beat, Web
├── render.yaml                      # Render Blueprint (API, Redis, Worker, Beat)
├── DEPLOY.md                        # Step-by-step cloud deployment checklist
└── .env.example                     # Environment variable template
```

---

## Quick Start (Local Docker Compose)

1. Copy `.env.example` to `.env` and add your LLM provider key (e.g., `LLM_PROVIDER=gemini` and `GEMINI_API_KEY=...`) plus optional Google OAuth / job aggregator keys.
2. Start PostgreSQL (`pgvector`), Redis, FastAPI, Celery Worker, Celery Beat, and Nginx Web UI:
   ```powershell
   docker compose up --build
   ```
3. Open:
   - **Web UI:** `http://localhost:5173`
   - **API Swagger Docs:** `http://localhost:8000/docs`
   - **Health Check:** `http://localhost:8000/health`

*(Note: `docker-compose.yml` exposes Postgres on host port `5433` and Redis on host port `6380` to avoid conflicts with local DB instances.)*

---

## Cloud Production Deployment (Vercel + Render + Neon)

Full walkthrough in [`DEPLOY.md`](./DEPLOY.md):

1. **Neon (`pgvector` PostgreSQL):** Create a free project, run `CREATE EXTENSION IF NOT EXISTS vector;`, and copy the connection URI (`db/session.py` automatically normalizes `sslmode=require` and `channel_binding=require` for `asyncpg`).
2. **Render (`apps/api`):** Deploy `./apps/api/Dockerfile` as a Web Service (`/health` check) with `MULTI_USER_MODE=true`, `APP_SECRET_KEY`, `CRON_SECRET`, `DATABASE_URL`, `DATABASE_SYNC_URL`, `GEMINI_API_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`, and Google OAuth variables (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_LOGIN_REDIRECT_URI`, `GOOGLE_REDIRECT_URI`).
3. **Vercel (`apps/web`):** Import repo with Root Directory `apps/web` (`npm run build` -> `dist`) and set `VITE_API_BASE_URL=https://<your-render-url>/api/v1`.
4. **Google Cloud Console:** Add `/privacy` and `/terms` links on the Branding page, register both `.../api/v1/auth/google/callback` and `.../api/v1/auth/gmail/callback`, and publish the app to **In Production** for public **Continue with Google** login.
5. **Automated Discovery on Free Tier:** Add `RENDER_API_URL` and `CRON_SECRET` as GitHub Repository Secrets to enable [`.github/workflows/keepalive-and-discover.yml`](./.github/workflows/keepalive-and-discover.yml).

---

## Chrome Extension Setup (1-Click Apply)

1. Build the extension bundle:
   ```powershell
   cd apps/extension
   npm install
   npm run build
   ```
2. Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select `apps/extension/dist`.
3. Sign in to CareerOS AI → `/profile` → click **Copy Token** next to **Personal Extension Token**.
4. Open the extension popup, enter your API Base URL (`https://<your-render-url>/api/v1` or `http://localhost:8000/api/v1`), paste your token, and click **Save & Test Connection**.

---

## Local Development & Verification

- **Backend E2E Tests (`apps/api`):**
  ```powershell
  cd apps/api
  .\.venv\Scripts\python.exe -m pytest tests/test_careeros_e2e.py -v
  ```
- **Frontend Production Build (`apps/web`):**
  ```powershell
  cd apps/web
  npm run build
  ```
- **Chrome Extension Build (`apps/extension`):**
  ```powershell
  cd apps/extension
  npm run build
  ```
- **Optional SQLite → PostgreSQL Migration:**
  ```powershell
  cd apps/api
  $env:TARGET_DATABASE_URL="<POSTGRESQL_URL>"
  .\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py
  ```
