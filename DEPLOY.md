# CareerOS AI — Public Multi-User Deployment Guide (Option A)

**Architecture:** Vercel (Frontend) + Supabase or Neon (`pgvector` PostgreSQL) + Render or Railway (FastAPI + Celery Worker + Celery Beat + Redis).

---

## 1. Database (`pgvector` PostgreSQL on Supabase or Neon — Free Tier)
1. Create a project on **Supabase** (https://supabase.com/) or **Neon** (https://neon.tech/).
2. Enable `vector` extension in SQL Editor:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
3. Copy the PostgreSQL connection string (`postgresql://...`).  
   *(CareerOS automatically normalizes `postgresql://` into `postgresql+asyncpg://` and `postgresql+psycopg://`.)*

---

## 2. Backend (`apps/api`) on Railway or Render
- **Option 2A — Render (Blueprint):**
  1. Push this repo to GitHub.
  2. In Render → **New → Blueprint**, select your repo (uses [`render.yaml`](./render.yaml)).
  3. Fill in the prompted environment variables (`DATABASE_URL`, `DATABASE_SYNC_URL`, `GEMINI_API_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`).
  4. *(Free tier tip: if staying 100% free on Render, deploy only `careeros-api` + `careeros-redis`, and use `/agents` → **Run Discovery Now** or an external cron ping to `/api/v1/agents/discover`, since Render's persistent `worker` services require a paid instance.)*
- **Option 2B — Railway (Best for always-on Celery Worker + Beat):**
  1. Create a Railway project from your GitHub repo.
  2. Add a **Redis** service, and 3 Docker services pointing to `apps/api/Dockerfile`:
     - `api`: `uvicorn main:app --host 0.0.0.0 --port $PORT`
     - `worker`: `celery -A workers.celery_app worker --loglevel=info --concurrency=2`
     - `beat`: `celery -A workers.celery_app beat --loglevel=info`
  3. Set env vars: `MULTI_USER_MODE=true`, `APP_SECRET_KEY=<64-char-random>`, `DATABASE_URL`, `DATABASE_SYNC_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, `FRONTEND_URL=https://your-app.vercel.app`, `CORS_ORIGINS=["https://your-app.vercel.app"]`.

---

## 3. Frontend (`apps/web`) on Vercel (Free Tier)
1. Import the GitHub repo in **Vercel** (https://vercel.com/).
2. Set **Root Directory** to `apps/web` (Framework: `Vite`, Build Command: `npm run build`, Output Directory: `dist`).
3. Add Environment Variable:
   ```env
   VITE_API_BASE_URL=https://your-api-url.onrender.com/api/v1
   ```
4. Deploy! [`apps/web/vercel.json`](./apps/web/vercel.json) handles React Router SPA rewrites (`/tracker`, `/profile`, `/agents`).

---

## 4. Migrate Existing Local SQLite Data to PostgreSQL (`pgvector`)
Instead of starting with an empty PostgreSQL database, you can copy all your existing `careeros_local.db` data (users, verified profile, uploaded resumes, `pgvector` embeddings, jobs, applications, and Gmail OAuth tokens) into Docker Postgres or Supabase/Neon in one command:
```powershell
cd C:\Users\Rishabh\.gemini\antigravity\scratch\careeros-ai\apps\api
$env:TARGET_DATABASE_URL="postgresql://careeros:careeros@localhost:5433/careeros"
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py
```
*(Replace `TARGET_DATABASE_URL` with your Supabase or Neon connection string when deploying to the cloud.)*

---

## 5. Enable "Continue with Google" Sign-In for All Public Users
In Google Cloud Console → **Clients / Credentials → Web OAuth Client**, add this second redirect URI alongside your Gmail callback:
- Local: `http://localhost:8000/api/v1/auth/google/callback`
- Production: `https://your-api-url.onrender.com/api/v1/auth/google/callback`

Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_LOGIN_REDIRECT_URI` on your API service. Note: "Continue with Google" uses only non-restricted `openid email profile` scopes—when you switch your Google Cloud OAuth Consent Screen from **Testing** to **In Production** (without requesting `gmail.readonly`), **anyone** can sign in with Google immediately.

---

## 6. How Public Users Use It
1. Anyone opens your Vercel URL → signs in with Google or creates an account on the **Create Account** screen.
2. Each user fills in their own `/profile` details and uploads their resume PDF/DOCX.
3. CareerOS computes **per-user** eligibility (`ELIGIBLE`, `LIKELY_ELIGIBLE`, `NEEDS_VERIFICATION`, `NOT_ELIGIBLE`) and match scores in `user_job_scores` against the shared discovered `jobs` catalog.
4. Each user can copy their **Personal Extension Token** from `/profile` into the Chrome Extension popup and point the Extension's API Base URL to your deployed API URL.
