<div align="center">

<img src="./docs/assets/hero-banner.svg" alt="CareerOS AI Hero Banner" width="100%" />

<br />
<br />

<a href="https://careeros-ai-gold-kappa.vercel.app/">
  <img src="https://img.shields.io/badge/LIVE_APP-Vercel_Production-10B981?style=for-the-badge&logo=vercel&logoColor=white" alt="Live App" />
</a>
<a href="#-system-architecture">
  <img src="https://img.shields.io/badge/Architecture-Mermaid_Diagram-3B82F6?style=for-the-badge&logo=diagramsdotnet&logoColor=white" alt="Architecture" />
</a>
<a href="#-cloud-deployment-vercel--render--neon">
  <img src="https://img.shields.io/badge/Deploy-Render_%2B_Neon_pgvector-F59E0B?style=for-the-badge&logo=render&logoColor=white" alt="Deploy Stack" />
</a>
<a href="#-chrome-extension-1-click-apply">
  <img src="https://img.shields.io/badge/Extension-Manifest_V3_HUD-8B5CF6?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Chrome Extension" />
</a>

<br />

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async-009688?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_18-Vite_5-61DAFB?style=flat-square&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?style=flat-square&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-10B981?style=flat-square)
![Celery](https://img.shields.io/badge/Celery-Redis_Beat-37814A?style=flat-square&logo=celery&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)

<p>
  <strong>A production-grade, multi-user autonomous AI Career Operating System</strong> across
  <strong>Private MNCs</strong>, <strong>Startups</strong>, <strong>PSUs</strong>, and <strong>Government</strong> roles —
  powered by hybrid <code>pgvector</code> RAG, LangGraph agents, Gmail read-only intelligence, and a Manifest V3 1-Click Apply Chrome Extension.
</p>

[Live Demo](https://careeros-ai-gold-kappa.vercel.app/) · [Workflow Preview](#-pipeline-walkthrough) · [Architecture](#-system-architecture) · [Quick Start](#-quick-start-local-docker-compose) · [Cloud Deploy](./DEPLOY.md) · [Chrome Extension](#-chrome-extension-1-click-apply)

</div>

---

## 🎬 Pipeline Walkthrough

> Animated walkthrough of CareerOS AI's 4-stage autonomous career loop (`Scout` → `Gatekeeper` → `Tailor & MV3 HUD` → `Gmail Sentinel`):

<div align="center">
  <img src="./docs/assets/careeros-workflow.gif" alt="CareerOS AI 4-Agent Pipeline Walkthrough" width="100%" />
</div>

---

## ⚡ Core Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3><img src="./docs/assets/logo.svg" width="20" align="absmiddle" /> Multi-User Vault &amp; Hybrid RAG</h3>
      <ul>
        <li>Email/password JWT (<code>PBKDF2-SHA256</code> + <code>HS256</code>) and public <strong>Continue with Google</strong> OAuth (<code>openid email profile</code>).</li>
        <li>Parses PDF/DOCX resumes, transcripts, and Q&amp;A banks into <code>profile_chunks</code> with document + page provenance (<code>fact_provenance</code>).</li>
        <li>Never fabricates skills or silently overwrites verified facts; optional <code>data/profile.seed.json</code> bootstrap.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🛰️ 24/7 Multi-Sector Job Scout</h3>
      <ul>
        <li>Direct ATS connectors: <strong>Greenhouse</strong>, <strong>Lever</strong>, and <strong>Ashby</strong>.</li>
        <li><strong>Govt / PSU Notification Parser:</strong> PyMuPDF + structured LLM JSON extraction for vacancies, age limit, pay level, exam pattern, fee &amp; dates.</li>
        <li>Optional aggregators: Google Custom Search, SerpAPI Google Jobs (LinkedIn, Naukri, Indeed, Wellfound, Unstop), and Adzuna India, deduplicated via <code>external_hash</code>.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🛡️ Deterministic Gatekeeper &amp; Match Scoring</h3>
      <ul>
        <li>Evaluates hard constraints first (degree, branch aliases, CGPA, graduation year, YoE, age limit, category, GATE/exams).</li>
        <li>Classifies per user into <code>ELIGIBLE</code>, <code>LIKELY_ELIGIBLE</code>, <code>NEEDS_VERIFICATION</code>, or <code>NOT_ELIGIBLE</code> with line-by-line evidence.</li>
        <li>Ranks top opportunities daily via <code>pgvector</code> cosine + keyword hybrid scoring (<code>0–100</code>) and logs blocks in <code>/agents</code>.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>✍️ Tailor Studio, Sentinel &amp; MV3 Extension</h3>
      <ul>
        <li>Generates JD-grounded ATS <strong>PDF &amp; DOCX</strong> resumes (ReportLab + <code>python-docx</code>), cover letters, and 3-sentence outreach notes.</li>
        <li><strong>MV3 Chrome Extension:</strong> Auto-fills forms &amp; attaches tailored PDFs on 11 portals with a floating Human-in-the-Loop HUD pill.</li>
        <li><strong>Gmail Sentinel &amp; Copilot:</strong> Syncs <code>Applied → OA → Interview → Offer</code> statuses and builds grounded prep kits + mock answer feedback.</li>
      </ul>
    </td>
  </tr>
</table>

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    subgraph Client["Client Layer"]
        WEB["Vercel Web App<br/>React 18 · Vite · Tailwind · Framer Motion"]
        EXT["Chrome Extension MV3<br/>Floating HUD · Form Autofill · PDF Attacher"]
    end

    subgraph API["Render Backend (apps/api)"]
        FAST["FastAPI REST API<br/>JWT Auth · Rate Limiter · Input Sanitizer"]
        LG["LangGraph Orchestrator<br/>Scout → Gatekeeper → Tailor → Sentinel → Copilot"]
        PDF["PyMuPDF + ReportLab / python-docx"]
        CEL["Celery Worker + Beat<br/>(or GitHub Actions Cron Webhook)"]
    end

    subgraph Data["Data & External Services"]
        PG[("Neon PostgreSQL + pgvector<br/>10 Normalized Multi-User Tables")]
        REDIS[("Redis Broker / Cache")]
        LLM["LLM & Embedding Gateway<br/>Gemini · OpenAI · Anthropic · Ollama"]
        GMAIL["Google OAuth 2.0<br/>Sign-In + Read-Only Gmail API"]
        PORTALS["ATS Feeds · Govt/PSU PDFs · Job Portals"]
    end

    WEB <-->|HTTPS + Bearer JWT| FAST
    EXT <-->|X-CareerOS-Token| FAST
    FAST --> LG
    LG --> PDF
    CEL --> LG
    FAST <--> PG
    LG <--> PG
    CEL <--> REDIS
    LG <--> LLM
    FAST <--> GMAIL
    LG -->|Content-Hashed Fetch| PORTALS
```

---

## 🔄 End-to-End Agent Workflow

```mermaid
sequenceDiagram
    autonumber
    actor User as Candidate
    participant Web as Web UI (/profile, /, /tracker)
    participant API as FastAPI + LangGraph
    participant DB as Neon pgvector DB
    participant Ext as Chrome Extension HUD
    participant Gmail as Gmail API (Read-Only)

    User->>Web: Sign in (Google OAuth / Email) & upload Resume PDF
    Web->>API: POST /api/v1/profile/upload
    API->>DB: Extract facts with provenance + store vector chunks
    API->>DB: Scout fetches ATS/Govt/Portal JDs -> dedup external_hash
    API->>DB: Gatekeeper evaluates rules + hybrid RAG -> UserJobScore
    User->>Web: Inspect Eligible Job & generate Tailored Pack
    API-->>Web: Grounded ATS PDF/DOCX + Cover Letter + Outreach Note
    User->>Ext: Open Job Portal & click Auto-Fill
    Ext->>API: POST /api/v1/extension/autofill + fetch PDF bytes
    Ext-->>User: Floating HUD waits for explicit Human Review
    User->>Ext: Confirm Submit -> POST /extension/confirm-submit (APPLIED)
    Gmail->>API: Sentinel syncs OA / Interview / Offer emails
    API->>DB: Update Application status + extract deadlines
```

---

## 🖥️ Application Views & Keyboard Shortcuts

| Route | View | Key Capabilities |
| :--- | :--- | :--- |
| **`/`** | **Eligible Job Feed** | Animated sector tabs (`All`, `Private MNC`, `Startup`, `PSU`, `Govt`, `Public`), multi-facet filters, slide-over **Job Intelligence Drawer**, 1-click Tailor & Apply |
| **`/tracker`** | **Live Application Tracker** | Drag-and-drop Kanban board + Table view synced with Gmail Sentinel, email-parsed deadline badges, **Interview Copilot Prep Kit** & mock evaluator |
| **`/profile`** | **Master Profile Vault** | Structured fact editor (`unverified` → `verified`), PDF/DOCX uploader, Hybrid RAG search inspector, Gmail OAuth & Personal Extension Token |
| **`/agents`** | **Agents Control & Audit Log** | Live worker/integration status, manual **Run Discovery Now**, and **Filtered Out** transparency table showing blocked jobs & exact reasons |
| **`/privacy` · `/terms`** | **Public Legal Pages** | Publicly accessible policy pages for Google OAuth Branding verification |

**Keyboard-First Navigation:** `Cmd/Ctrl + K` (Global Command Palette) · `J` / `K` (Navigate job rows) · `Enter` (Open Job Intelligence Drawer)

---

<details>
<summary><strong>📁 Monorepo Structure (Click to expand)</strong></summary>

```text
careeros-ai/
├── .github/workflows/
│   └── keepalive-and-discover.yml   # Scheduled Render wake-up & 6h cron-discover trigger
├── docs/assets/
│   ├── logo.svg                     # Swiss-minimal brand emblem
│   ├── hero-banner.svg              # Animated SVG repository header
│   └── careeros-workflow.gif        # 4-stage pipeline walkthrough animation
├── apps/
│   ├── api/                         # FastAPI + LangGraph + SQLAlchemy + Celery Workers
│   │   ├── agents/                  # scout_agent, gatekeeper_agent, tailor_agent, sentinel_agent, copilot_agent, graph
│   │   ├── core/                    # config, auth (PBKDF2/JWT), security (sanitizer), rate_limit
│   │   ├── db/                      # models, session (asyncpg SSL + pgvector init), init.sql, Dockerfile.postgres
│   │   ├── routers/                 # routes.py (/api/v1/*)
│   │   ├── schemas/                 # Pydantic v2 contracts
│   │   ├── scripts/                 # migrate_sqlite_to_postgres.py
│   │   ├── services/                # llm, rag, ingestion, pdf_parser, eligibility
│   │   ├── tests/                   # test_careeros_e2e.py
│   │   ├── workers/                 # celery_app, tasks
│   │   ├── Dockerfile               # Production container ($PORT-aware Uvicorn)
│   │   └── main.py                  # FastAPI lifespan bootstrap
│   ├── web/                         # React + Vite + TypeScript + Tailwind + Framer Motion + TanStack Query
│   │   ├── src/components/          # Shell, JobIntelligenceDrawer, PrepKitModal
│   │   ├── src/pages/               # AuthPage, FeedPage, TrackerPage, ProfilePage, AgentsPage, LegalPage
│   │   ├── src/lib/                 # Typed API client & auth session helpers
│   │   ├── Dockerfile               # Multi-stage Nginx build for Docker Compose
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

</details>

<details>
<summary><strong>🗄️ Database Schema & Key API Endpoints (Click to expand)</strong></summary>

### PostgreSQL (`pgvector`) Tables (`apps/api/db/models.py`)
`users` · `user_profile` · `profile_documents` · `profile_chunks` (`vector(768)`) · `jobs` (`external_hash`, `structured_details` JSONB) · `user_job_scores` · `applications` · `email_events` · `agent_runs` · `integration_state`

### Core REST Routes (`/api/v1/*` in `apps/api/routers/routes.py`)
- **Auth:** `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `GET /auth/google/url`, `GET /auth/google/callback`
- **Profile & Hybrid RAG:** `GET|PUT /profile`, `POST /profile/verify`, `POST /profile/upload`, `POST /profile/rag-search`
- **Jobs & Discovery:** `GET /jobs`, `GET /jobs/prioritized`, `POST /jobs/parse-pdf`, `POST /agents/discover`, `POST /agents/cron-discover` (`X-Cron-Secret`), `GET /agents/filtered-out`
- **Tailor, Tracker & Copilot:** `POST /applications/{job_id}/tailor`, `GET|POST /applications`, `PATCH /applications/{app_id}`, `POST /applications/{job_id}/prep-kit`, `POST /applications/{job_id}/mock-eval`, `GET /artifacts/tailored/{filename}`
- **Gmail Sentinel:** `GET /auth/gmail/auth-url`, `GET /auth/gmail/callback`, `POST /sentinel/sync`, `GET /sentinel/emails`, `GET /sentinel/analytics`
- **Chrome Extension:** `POST /extension/heartbeat`, `POST /extension/autofill`, `POST /extension/confirm-submit`, `POST /extension/clip-job`

</details>

---

## 🚀 Quick Start (Local Docker Compose)

1. Copy `.env.example` to `.env` and configure your LLM provider (e.g., `LLM_PROVIDER=gemini` and `GEMINI_API_KEY=...`) plus optional Google OAuth / aggregator keys:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Launch the full stack (`PostgreSQL + pgvector`, `Redis`, `FastAPI`, `Celery Worker`, `Celery Beat`, and `Nginx Web UI`):
   ```powershell
   docker compose up --build
   ```
3. Open **Web UI** at `http://localhost:5173` · **Swagger Docs** at `http://localhost:8000/docs` · **Health** at `http://localhost:8000/health`.
   *(Docker Compose maps host Postgres to `5433` and host Redis to `6380`.)*

---

## ☁️ Cloud Deployment (Vercel + Render + Neon)

Full step-by-step instructions live in [`DEPLOY.md`](./DEPLOY.md):

1. **Neon (`pgvector` PostgreSQL):** Create a database and run `CREATE EXTENSION IF NOT EXISTS vector;`. `db/session.py` automatically normalizes Neon's `sslmode=require` and `channel_binding=require` query parameters for `asyncpg`.
2. **Render (`apps/api/Dockerfile`):** Deploy as a Docker Web Service (`Health Check: /health`) with `MULTI_USER_MODE=true`, `APP_SECRET_KEY`, `CRON_SECRET`, `DATABASE_URL`, `DATABASE_SYNC_URL`, `GEMINI_API_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`, and Google OAuth variables.
3. **Vercel (`apps/web`):** Import repo with Root Directory `apps/web` (`npm run build` → `dist`) and set `VITE_API_BASE_URL=https://<your-render-url>/api/v1`.
4. **Google Cloud Console:** Configure Branding with `/privacy` and `/terms`, register `.../api/v1/auth/google/callback` and `.../api/v1/auth/gmail/callback`, and publish to **In Production** for public **Continue with Google** login.
5. **Automated Free-Tier Discovery:** Set `RENDER_API_URL` and `CRON_SECRET` in GitHub Repository Secrets to enable [`.github/workflows/keepalive-and-discover.yml`](./.github/workflows/keepalive-and-discover.yml).

---

## 🧩 Chrome Extension (1-Click Apply)

1. Build the unpacked extension bundle:
   ```powershell
   cd apps/extension
   npm install
   npm run build
   ```
2. Open `chrome://extensions` → enable **Developer mode** → **Load unpacked** → select `apps/extension/dist`.
3. Copy your **Personal Extension Token** from `/profile` on [careeros-ai-gold-kappa.vercel.app](https://careeros-ai-gold-kappa.vercel.app/profile).
4. Paste your Render API Base URL (`https://<your-render-url>/api/v1`) and token into the extension popup and click **Save & Test Connection**.

---

## 🧪 Verification & Tooling

```powershell
# Backend E2E & multi-user isolation tests (apps/api)
.\.venv\Scripts\python.exe -m pytest tests/test_careeros_e2e.py -v

# Frontend production build (apps/web)
npm run build

# Chrome Extension bundle (apps/extension)
npm run build

# Optional: migrate local SQLite DB into PostgreSQL / Neon (apps/api)
$env:TARGET_DATABASE_URL="<POSTGRESQL_URL>"
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py
```
