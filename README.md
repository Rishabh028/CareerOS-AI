# CareerOS AI

Production-grade, personal autonomous AI Career Operating System across Private MNCs, Startups, PSUs, and Government engineering opportunities.

## Monorepo Architecture
- `apps/web` — React + Vite + TypeScript + Tailwind CSS + Framer Motion + TanStack Query UI (`#09090B` Swiss-minimal Linear/Vercel aesthetic, dark/light toggle, `Cmd+K` palette, `J/K` + `Enter` keyboard navigation)
- `apps/api` — FastAPI + Async SQLAlchemy (`PostgreSQL + pgvector`) + LangGraph (`Scout -> Gatekeeper`) + Celery & Redis workers + PyMuPDF notification parser + ReportLab/python-docx ATS resume tailor + Gmail read-only Sentinel + Interview Copilot
- `apps/extension` — Manifest V3 Chrome Extension (TypeScript + Vite) for safe, human-in-the-loop 1-click autofill across LinkedIn, Naukri, Instahyre, Indeed, HirePro, Wellfound, YC, Workday, Greenhouse, and Lever
- `packages/schemas` — Shared JSON schemas & TypeScript contracts
- `data/profile.seed.json` — Configurable initial candidate profile (starts `unverified` until confirmed in UI)

## Quick Start (Docker Compose)
1. Copy `.env.example` to `.env` and set your LLM provider & optional Gmail OAuth credentials.
2. Start the full stack:
   ```bash
   docker compose up --build
   ```
3. Web UI: `http://localhost:5173` · API Docs: `http://localhost:8000/docs`

## Local Development & Verification
- **API & Tests (`apps/api`)**:
  ```bash
  cd apps/api
  .\.venv\Scripts\python.exe -m pytest tests/test_careeros_e2e.py -v
  ```
- **Web (`apps/web`)**:
  ```bash
  cd apps/web
  npm run build
  ```
- **Chrome Extension (`apps/extension`)**:
  ```bash
  cd apps/extension
  npm run build
  ```
  Load `apps/extension/dist` via `chrome://extensions` → **Load unpacked**.
