# Cron Scheduling & Gmail Alerts Setup Guide

## 1. Environment Variables

### Render (`apps/api`)
Set these environment variables in Render Dashboard → Environment:
- `APP_BASE_URL` = `https://careeros-ai-gold-kappa.vercel.app` (used for `/jobs/{id}` deep links in emails)
- `CRON_SECRET` = 32+ char random secret (must match Vercel & GitHub Secrets)
- `TAVILY_API_KEY` = Tavily Search key for Layer 2 live Govt/PSU/Private web discovery
- `JINA_API_KEY` = *(optional)* Jina Reader key for `https://r.jina.ai/<url>` Layer 3 watchlist scans
- `GOOGLE_CLIENT_ID` & `GOOGLE_CLIENT_SECRET`
- `GMAIL_SCOPES` = `["https://www.googleapis.com/auth/gmail.readonly","https://www.googleapis.com/auth/gmail.send"]`
- **SMTP / Resend Fallbacks (zero-downtime if Gmail OAuth expires or lacks send scope):**
  - `SMTP_USER` = your Gmail address
  - `SMTP_APP_PASSWORD` = Google 16-char App Password (requires 2FA enabled on Google Account)
  - `RESEND_API_KEY` = *(optional)* Resend API key

### Vercel (`apps/web`)
Set in Vercel Project Settings → Environment Variables:
- `VITE_API_BASE_URL` = `https://<your-render-url>/api/v1`
- `RENDER_API_URL` = `https://<your-render-url>` (used by `/api/cron/sync` & `/api/cron/notify` proxies)
- `CRON_SECRET` = *(same secret as Render — Vercel sends `Authorization: Bearer ${CRON_SECRET}` automatically to `vercel.json` crons)*

---

## 2. Google Cloud OAuth Setup for Gmail Alerts

1. Open Google Cloud Console → **APIs & Services → Enabled APIs & Services** and ensure **Gmail API** is enabled.
2. Under **OAuth Consent Screen / Data Access**, add scopes:
   - `openid`, `email`, `profile` (for public Google Sign-In)
   - `https://www.googleapis.com/auth/gmail.readonly` (Sentinel email tracker sync)
   - `https://www.googleapis.com/auth/gmail.send` (Eligible Govt/PSU alert emails)
3. Ensure your Gmail account is listed under **Audience → Test Users** while `gmail.readonly`/`gmail.send` remain unverified, OR complete Google verification for public Gmail OAuth.
4. In CareerOS UI → `/profile` → **Notifications & Gmail Alerts**, click **Reconnect Gmail (Enable Alerts)** once so Google issues a fresh offline refresh token with `gmail.send` scope.
5. Configure `SMTP_USER` + `SMTP_APP_PASSWORD` on Render as an automatic fallback if Google revokes a 7-day Testing token (`NEEDS_REAUTH`).

---

## 3. Secured Cron Endpoints

All cron endpoints require `Authorization: Bearer <CRON_SECRET>`:

| Endpoint | Schedule | Purpose |
| :--- | :--- | :--- |
| `POST /api/cron/sync?tier=rss` | Every 4 hours (GitHub Actions) | Layer 1 RSS Radar → official `.gov.in`/PSU PDF parsing + Instant alerts |
| `POST /api/cron/sync?tier=search` | Twice daily | Layer 2 Tavily rotating profile search + URL dedup |
| `POST /api/cron/sync?tier=watchlist` | Daily (`vercel.json` cron) | Layer 3 Jina Reader SHA-256 watchlist monitor + ATS feeds |
| `POST /api/cron/notify` | Daily 09:00 IST (`vercel.json` + Actions) | `DAILY_DIGEST` / `WEEKLY_DIGEST` + 3-day / 1-day closing deadline reminders |
