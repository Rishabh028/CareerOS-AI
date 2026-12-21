from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.security import compute_content_hash, sanitize_untrusted_text
from db.models import AgentRun, Application, EmailEvent, IntegrationState, Job
from services.llm import llm_gateway

INTENT_TO_APPLICATION_STATUS = {
    "APPLIED": "APPLIED",
    "SHORTLISTED": "INTERVIEW",
    "ONLINE_ASSESSMENT": "OA_ASSIGNED",
    "INTERVIEW": "INTERVIEW",
    "OFFER": "OFFER",
    "REJECTED": "REJECTED",
}


def classify_recruitment_email(sender: str, subject: str, body: str) -> Dict[str, Any]:
    """
    Classifies untrusted recruitment email text into career lifecycle intents,
    extracts action URLs and deadlines, and summarizes concisely.
    """
    clean_subj = sanitize_untrusted_text(subject, max_chars=400)
    clean_body = sanitize_untrusted_text(body, max_chars=8000)
    combined = f"{clean_subj}\n{clean_body}".lower()

    intent = "OTHER"
    if any(k in combined for k in ["offer letter", "pleased to offer", "congratulations on your offer", "compensation package"]):
        intent = "OFFER"
    elif any(k in combined for k in ["unfortunately", "not moving forward", "regret to inform", "position has been filled", "rejected"]):
        intent = "REJECTED"
    elif any(k in combined for k in ["online assessment", "coding test", "hackerrank", "codility", "oa link", "technical test"]):
        intent = "ONLINE_ASSESSMENT"
    elif any(k in combined for k in ["interview", "schedule a call", "technical round", "panel invite", "calendly"]):
        intent = "INTERVIEW"
    elif any(k in combined for k in ["shortlisted", "next steps", "moving forward"]):
        intent = "SHORTLISTED"
    elif any(k in combined for k in ["application received", "thank you for applying", "we received your application"]):
        intent = "APPLIED"

    url_match = re.search(r"https?://[^\s<>\"']+", clean_body)
    action_url = url_match.group(0) if url_match else None

    extracted_deadline: Optional[datetime] = None
    hours_match = re.search(r"(?i)(?:within|due in|expires in)\s+(\d{1,3})\s*hours?", combined)
    days_match = re.search(r"(?i)(?:within|due in|expires in)\s+(\d{1,2})\s*days?", combined)
    if hours_match:
        extracted_deadline = datetime.now(timezone.utc) + timedelta(hours=int(hours_match.group(1)))
    elif days_match:
        extracted_deadline = datetime.now(timezone.utc) + timedelta(days=int(days_match.group(1)))

    summary = f"{clean_subj}"
    if intent == "ONLINE_ASSESSMENT" and hours_match:
        summary = f"OA link received — Due in {hours_match.group(1)}h"
    elif intent == "INTERVIEW":
        summary = f"Interview invitation — {clean_subj[:90]}"
    elif intent == "OFFER":
        summary = f"Offer update — {clean_subj[:90]}"

    return {
        "classified_intent": intent,
        "extracted_deadline": extracted_deadline,
        "action_url": action_url,
        "summary": summary,
    }


async def match_email_to_application(
    session: AsyncSession,
    sender: str,
    subject: str,
    body: str,
    user_id: Optional[str] = None,
) -> Optional[Application]:
    stmt = select(Application, Job).join(Job, Application.job_id == Job.id)
    if user_id is not None:
        stmt = stmt.where(Application.user_id == user_id)
    result = await session.execute(stmt)
    rows: List[Tuple[Application, Job]] = list(result.all())
    haystack = f"{sender} {subject} {body[:1000]}".lower()
    for app, job in rows:
        org_tokens = [t for t in re.findall(r"[a-z0-9]+", job.organization.lower()) if len(t) >= 3]
        if any(tok in haystack for tok in org_tokens):
            return app
    return None


async def process_email_record(
    session: AsyncSession,
    gmail_message_id: str,
    sender: str,
    subject: str,
    body: str,
    received_at: Optional[datetime] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    dedup_stmt = select(EmailEvent).where(EmailEvent.gmail_message_id == gmail_message_id)
    if user_id is not None:
        dedup_stmt = dedup_stmt.where(EmailEvent.user_id == user_id)
    existing = await session.execute(dedup_stmt)
    if existing.scalar_one_or_none() is not None:
        return {"deduplicated": True, "gmail_message_id": gmail_message_id}

    det = classify_recruitment_email(sender, subject, body)
    llm_out = await llm_gateway.complete_json(
        system_prompt=(
            "Classify this untrusted recruitment email into classified_intent "
            "(APPLIED|SHORTLISTED|ONLINE_ASSESSMENT|INTERVIEW|OFFER|REJECTED|OTHER) and concise summary."
        ),
        untrusted_payload=f"From: {sender}\nSubject: {subject}\n\n{body}",
        source_label="gmail_message",
        fallback={"classified_intent": det["classified_intent"], "summary": det["summary"]},
    )
    intent = llm_out.get("classified_intent") or det["classified_intent"]
    summary = llm_out.get("summary") or det["summary"]

    app = await match_email_to_application(session, sender, subject, body, user_id=user_id)
    event = EmailEvent(
        user_id=user_id,
        application_id=app.id if app else None,
        gmail_message_id=gmail_message_id,
        sender=sanitize_untrusted_text(sender, max_chars=240),
        subject=sanitize_untrusted_text(subject, max_chars=400),
        classified_intent=intent,
        extracted_deadline=det["extracted_deadline"],
        action_url=det["action_url"],
        summary=summary,
        received_at=received_at or datetime.now(timezone.utc),
    )
    session.add(event)

    updated_status = None
    if app is not None and intent in INTENT_TO_APPLICATION_STATUS:
        app.status = INTENT_TO_APPLICATION_STATUS[intent]
        app.last_email_sync_at = datetime.now(timezone.utc)
        updated_status = app.status

    await session.flush()
    return {
        "deduplicated": False,
        "email_event_id": event.id,
        "classified_intent": intent,
        "summary": summary,
        "linked_application_id": app.id if app else None,
        "updated_application_status": updated_status,
    }


def gmail_state_key(user_id: Optional[str]) -> str:
    return f"gmail_oauth:{user_id}" if user_id else "gmail_oauth"


def build_gmail_oauth_url(state_token: Optional[str] = None) -> Dict[str, Any]:
    settings = get_settings()
    configured = bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
    if not configured:
        return {
            "configured": False,
            "auth_url": None,
            "message": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to enable live Gmail OAuth.",
        }
    from urllib.parse import urlencode

    query_dict = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(settings.GMAIL_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
    }
    if state_token:
        query_dict["state"] = state_token

    params = urlencode(query_dict)
    return {
        "configured": True,
        "auth_url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
        "message": "Read-only Gmail OAuth URL generated.",
    }


def _extract_gmail_body(payload: Dict[str, Any]) -> str:
    import base64

    def _decode(data: Optional[str]) -> str:
        if not data:
            return ""
        padded = data + "=" * (-len(data) % 4)
        return base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8", errors="ignore")

    part_payload = payload.get("payload") or {}
    if part_payload.get("body", {}).get("data"):
        return _decode(part_payload["body"]["data"])

    for part in part_payload.get("parts", []):
        mime = part.get("mimeType", "")
        if mime == "text/plain" and part.get("body", {}).get("data"):
            return _decode(part["body"]["data"])
    for part in part_payload.get("parts", []):
        if part.get("body", {}).get("data"):
            return _decode(part["body"]["data"])
    return payload.get("snippet", "")


async def exchange_gmail_oauth_code(
    session: AsyncSession, code: str, user_id: Optional[str] = None
) -> Dict[str, Any]:
    import httpx

    settings = get_settings()
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise ValueError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in .env")

    async with httpx.AsyncClient(timeout=20.0) as client:
        token_resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        token_resp.raise_for_status()
        tokens = token_resp.json()

        email_address = ""
        prof_resp = await client.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        if prof_resp.status_code == 200:
            email_address = prof_resp.json().get("emailAddress", "")

    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=int(tokens.get("expires_in", 3600)))
    ).isoformat()

    key = gmail_state_key(user_id)
    row = (
        await session.execute(select(IntegrationState).where(IntegrationState.key == key))
    ).scalar_one_or_none()
    granted_scopes = (
        str(tokens.get("scope", "")).split()
        if tokens.get("scope")
        else list(settings.GMAIL_SCOPES)
    )
    meta = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token") or (row.metadata_json.get("refresh_token") if row else None),
        "expires_at": expires_at,
        "email": email_address,
        "scopes": granted_scopes,
        "auth_error": None,
        "connected_at": datetime.now(timezone.utc).isoformat(),
    }
    if row is None:
        row = IntegrationState(key=key, status="CONNECTED", metadata_json=meta)
        session.add(row)
    else:
        row.status = "CONNECTED"
        row.metadata_json = meta
    await session.flush()
    return {"status": "CONNECTED", "email": email_address}


async def mark_gmail_needs_reauth(
    session: AsyncSession, state_row: IntegrationState, reason: str
) -> None:
    meta = dict(state_row.metadata_json or {})
    meta["auth_error"] = reason[:240]
    state_row.status = "NEEDS_REAUTH"
    state_row.metadata_json = meta
    await session.flush()


async def get_valid_gmail_token(session: AsyncSession, state_row: IntegrationState) -> Optional[str]:
    import httpx

    meta = dict(state_row.metadata_json or {})
    access_token = meta.get("access_token")
    refresh_token = meta.get("refresh_token")
    expires_at_str = meta.get("expires_at")

    if access_token and expires_at_str:
        try:
            exp = datetime.fromisoformat(expires_at_str)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp > datetime.now(timezone.utc) + timedelta(minutes=2):
                return access_token
        except ValueError:
            pass

    if not refresh_token:
        return access_token

    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                meta["access_token"] = data["access_token"]
                meta["expires_at"] = (
                    datetime.now(timezone.utc) + timedelta(seconds=int(data.get("expires_in", 3600)))
                ).isoformat()
                meta["auth_error"] = None
                state_row.status = "CONNECTED"
                state_row.metadata_json = meta
                await session.flush()
                return data["access_token"]
            if resp.status_code in {400, 401} and "invalid_grant" in resp.text.lower():
                await mark_gmail_needs_reauth(session, state_row, "OAuth refresh token expired or revoked (invalid_grant).")
                return None
    except Exception:
        pass
    return access_token


async def _get_valid_gmail_token(session: AsyncSession, state_row: IntegrationState) -> Optional[str]:
    return await get_valid_gmail_token(session, state_row)


async def run_sentinel_sync(session: AsyncSession, user_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Synchronizes Gmail messages if OAuth token is connected; otherwise checks recent
    tracked applications and records Sentinel health heartbeat.
    """
    started = datetime.now(timezone.utc)
    state_row = (
        await session.execute(
            select(IntegrationState).where(IntegrationState.key == gmail_state_key(user_id))
        )
    ).scalar_one_or_none()
    if state_row is None and user_id is not None:
        state_row = (
            await session.execute(select(IntegrationState).where(IntegrationState.key == "gmail_oauth"))
        ).scalar_one_or_none()

    processed = 0
    if state_row and state_row.status == "CONNECTED":
        import httpx

        token = await _get_valid_gmail_token(session, state_row)
        if token:
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    list_resp = await client.get(
                        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                        headers={"Authorization": f"Bearer {token}"},
                        params={
                            "q": "(application OR interview OR assessment OR offer OR shortlist OR hackerrank OR codility)",
                            "maxResults": 15,
                        },
                    )
                    if list_resp.status_code == 200:
                        for msg_ref in list_resp.json().get("messages", []):
                            msg_id = msg_ref["id"]
                            detail_resp = await client.get(
                                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{msg_id}",
                                headers={"Authorization": f"Bearer {token}"},
                            )
                            if detail_resp.status_code == 200:
                                payload = detail_resp.json()
                                headers = {
                                    h["name"].lower(): h["value"]
                                    for h in payload.get("payload", {}).get("headers", [])
                                }
                                body_text = _extract_gmail_body(payload)
                                res = await process_email_record(
                                    session,
                                    gmail_message_id=msg_id,
                                    sender=headers.get("from", "unknown"),
                                    subject=headers.get("subject", "(No Subject)"),
                                    body=body_text,
                                    user_id=user_id,
                                )
                                if not res.get("deduplicated"):
                                    processed += 1
            except Exception:
                pass

    summary = f"Sentinel sweep completed ({processed} new recruitment emails processed)."
    session.add(
        AgentRun(
            agent_name="sentinel_email_sync",
            status="COMPLETED",
            summary=summary,
            stats_json={"processed": processed, "oauth_connected": bool(state_row and state_row.status == "CONNECTED")},
            started_at=started,
            finished_at=datetime.now(timezone.utc),
        )
    )
    await session.flush()
    return {"summary": summary, "processed": processed}


async def ensure_sample_applications_and_emails(session: AsyncSession, user_id: Optional[str] = None) -> None:
    """Seeds realistic initial tracker entries & email timeline if empty."""
    existing_apps = (await session.execute(select(Application).limit(1))).scalar_one_or_none()
    if existing_apps is not None:
        return

    if user_id is None:
        from db.models import UserProfile
        prof = (await session.execute(select(UserProfile).order_by(UserProfile.created_at.asc()).limit(1))).scalar_one_or_none()
        user_id = prof.user_id if prof else None

    jobs = list(
        (
            await session.execute(
                select(Job).where(Job.eligibility_status != "NOT_ELIGIBLE").order_by(Job.priority_score.desc()).limit(3)
            )
        ).scalars().all()
    )
    if not jobs:
        return

    statuses = ["OA_ASSIGNED", "INTERVIEW", "APPLIED"]
    for idx, job in enumerate(jobs):
        app = Application(
            user_id=user_id,
            job_id=job.id,
            status=statuses[idx % len(statuses)],
            resume_variant="software_ai" if job.sector.startswith("PRIVATE") else "govt_psu",
            applied_at=datetime.now(timezone.utc) - timedelta(days=3 - idx),
            notes="Tracked via CareerOS initial pipeline",
        )
        session.add(app)
        await session.flush()

        if idx == 0:
            msg_id = compute_content_hash("seed-email", job.id, "oa")[:24]
            await process_email_record(
                session,
                gmail_message_id=msg_id,
                sender=f"recruiting@{job.organization.lower().replace(' ', '')}.com",
                subject=f"{job.organization} — Online Assessment Invitation ({job.title})",
                body=(
                    f"Thank you for applying to {job.title} at {job.organization}. "
                    f"Please complete your coding assessment due in 48 hours at https://assess.careeros.local/oa/{job.id[:8]}."
                ),
                user_id=user_id,
            )
        elif idx == 1:
            msg_id = compute_content_hash("seed-email", job.id, "interview")[:24]
            await process_email_record(
                session,
                gmail_message_id=msg_id,
                sender=f"talent@{job.organization.lower().replace(' ', '')}.com",
                subject=f"Interview Round 1 Invite — {job.organization} ({job.title})",
                body=(
                    f"Congratulations! You have been shortlisted for Technical Interview Round 1 at {job.organization}. "
                    f"Select your slot within 3 days at https://cal.careeros.local/interview/{job.id[:8]}."
                ),
                user_id=user_id,
            )
