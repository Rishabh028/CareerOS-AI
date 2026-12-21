from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import html
import smtplib
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.sentinel_agent import get_valid_gmail_token, gmail_state_key, mark_gmail_needs_reauth
from core.config import get_settings
from db.models import (
    Application,
    IntegrationState,
    Job,
    JobEmailNotification,
    NotificationPreference,
    User,
    UserJobScore,
)

IST_OFFSET = timedelta(hours=5, minutes=30)
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def current_ist_hour() -> int:
    return (datetime.now(timezone.utc) + IST_OFFSET).hour


def is_in_quiet_hours(pref: NotificationPreference, hour_ist: Optional[int] = None) -> bool:
    if pref.quiet_hours_start is None or pref.quiet_hours_end is None:
        return False
    h = current_ist_hour() if hour_ist is None else hour_ist
    start, end = int(pref.quiet_hours_start), int(pref.quiet_hours_end)
    if start == end:
        return False
    if start < end:
        return start <= h < end
    return h >= start or h < end


async def get_gmail_integration_summary(session: AsyncSession, user: User) -> Dict[str, Any]:
    settings = get_settings()
    row = (
        await session.execute(select(IntegrationState).where(IntegrationState.key == gmail_state_key(user.id)))
    ).scalar_one_or_none()
    if row is None:
        row = (
            await session.execute(select(IntegrationState).where(IntegrationState.key == "gmail_oauth"))
        ).scalar_one_or_none()

    meta = dict(row.metadata_json or {}) if row else {}
    scopes = list(meta.get("scopes") or [])
    has_send_scope = GMAIL_SEND_SCOPE in scopes
    smtp_ready = bool(settings.SMTP_USER and settings.SMTP_APP_PASSWORD)
    resend_ready = bool(settings.RESEND_API_KEY)
    return {
        "status": row.status if row else "DISCONNECTED",
        "email": meta.get("email"),
        "scopes": scopes,
        "has_send_scope": has_send_scope,
        "auth_error": meta.get("auth_error"),
        "smtp_fallback_configured": smtp_ready,
        "resend_fallback_configured": resend_ready,
    }


async def resolve_locked_recipient_email(session: AsyncSession, user: User) -> str:
    """
    Security rule: Hard-locks email delivery recipient strictly to the authenticated user's
    connected verified Gmail address (or their authenticated account email if Gmail OAuth is disconnected).
    """
    summary = await get_gmail_integration_summary(session, user)
    connected_email = str(summary.get("email") or "").strip().lower()
    if summary.get("status") in {"CONNECTED", "NEEDS_REAUTH"} and connected_email:
        return connected_email
    return user.email.strip().lower()


async def get_or_create_notification_preference(
    session: AsyncSession, user: User
) -> NotificationPreference:
    pref = (
        await session.execute(
            select(NotificationPreference).where(NotificationPreference.user_id == user.id)
        )
    ).scalar_one_or_none()
    locked_email = await resolve_locked_recipient_email(session, user)
    if pref is None:
        pref = NotificationPreference(
            user_id=user.id,
            email_alerts_enabled=True,
            recipient_email=locked_email,
            alert_sectors=["GOVERNMENT", "PSU", "PUBLIC"],
            include_likely_eligible=False,
            min_match_score=60,
            cadence="INSTANT",
            digest_hour_ist=9,
            deadline_reminder_days=[3, 1],
        )
        session.add(pref)
        await session.flush()
    elif pref.recipient_email != locked_email:
        pref.recipient_email = locked_email
        await session.flush()
    return pref


def build_mime_email(
    sender_header: str,
    recipient_email: str,
    subject: str,
    plain_text: str,
    html_body: str,
) -> Tuple[MIMEMultipart, str]:
    msg = MIMEMultipart("alternative")
    msg["To"] = recipient_email
    msg["From"] = sender_header
    msg["Subject"] = subject
    msg.attach(MIMEText(plain_text, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    return msg, raw_b64


def render_job_alert_email(
    jobs_with_scores: List[Tuple[Job, Optional[UserJobScore]]],
    alert_type: str = "NEW_ELIGIBLE",
    app_base_url: Optional[str] = None,
) -> Tuple[str, str, str]:
    settings = get_settings()
    base_url = (app_base_url or settings.effective_app_base_url).rstrip("/")

    orgs: List[str] = []
    for j, _ in jobs_with_scores:
        if j.organization and j.organization not in orgs:
            orgs.append(j.organization)
    top_orgs = ", ".join(orgs[:2]) if orgs else "CareerOS Matches"

    if alert_type in {"DEADLINE_3D", "DEADLINE_1D"}:
        days_lbl = "1 Day" if alert_type == "DEADLINE_1D" else "3 Days"
        subject = f"[CareerOS] Closing Soon ({days_lbl}): {len(jobs_with_scores)} Eligible Openings — {top_orgs}"
        headline = f"Closing in {days_lbl}: {len(jobs_with_scores)} Eligible Opening(s)"
    else:
        subject = f"[CareerOS] {len(jobs_with_scores)} New Eligible Govt/PSU Openings — {top_orgs}"
        headline = f"{len(jobs_with_scores)} New Eligible Opening(s) Matched Your Vault"

    plain_lines = [headline, "=" * 54, ""]
    cards_html: List[str] = []

    for job, score_obj in jobs_with_scores:
        details = job.structured_details or {}
        match_score = round(float(score_obj.match_score if score_obj else job.match_score))
        reasoning = (score_obj.eligibility_reasoning if score_obj else job.eligibility_reasoning) or []
        proof_parts = [
            f"✓ {r.get('criterion')}"
            for r in reasoning
            if r.get("passed") is True
        ][:4]
        proof_strip = " · ".join(proof_parts) if proof_parts else "✓ Verified Profile Match"

        pay_val = details.get("pay_scale") or details.get("pay_level") or job.compensation_text or "Govt/PSU Pay Scale"
        vac_val = details.get("vacancies_total")
        vac_text = f"{vac_val} Posts" if vac_val else "See Notification"
        fee_val = details.get("application_fee") or "Check Notice"

        closing_text = "Rolling / Check Notice"
        is_urgent = False
        if job.deadline_at:
            dl = job.deadline_at if job.deadline_at.tzinfo else job.deadline_at.replace(tzinfo=timezone.utc)
            days_left = max(0, (dl - datetime.now(timezone.utc)).days)
            closing_text = f"{dl.strftime('%d %b %Y')} ({days_left}d left)"
            is_urgent = days_left < 5
        elif details.get("closing_date"):
            closing_text = str(details["closing_date"])

        official_url = job.official_pdf_url or job.apply_url
        careeros_url = f"{base_url}/jobs/{job.id}"

        plain_lines.extend(
            [
                f"* {job.organization} — {job.title} [{job.sector} | {match_score}% Match]",
                f"  Proof: {proof_strip}",
                f"  Pay: {pay_val} | Vacancies: {vac_text} | Fee: {fee_val} | Closing: {closing_text}",
                f"  Official Notice: {official_url}",
                f"  View & Tailor: {careeros_url}",
                "",
            ]
        )

        closing_color = "#B45309" if is_urgent else "#18181B"
        closing_bg = "#FEF3C7" if is_urgent else "#F4F4F5"
        cards_html.append(
            f"""
            <div style="border:1px solid #E4E4E7;border-radius:8px;padding:18px;margin-bottom:14px;background:#FFFFFF;">
              <div style="font-size:12px;color:#52525B;margin-bottom:6px;">
                <span style="display:inline-block;padding:2px 8px;border:1px solid #D4D4D8;border-radius:4px;font-family:monospace;font-size:11px;color:#18181B;background:#FAFAFA;">{html.escape(job.sector)}</span>
                &nbsp;
                <span style="display:inline-block;padding:2px 8px;border-radius:4px;font-family:monospace;font-size:11px;color:#047857;background:#ECFDF5;font-weight:700;">{match_score}% Match</span>
              </div>
              <div style="font-size:16px;font-weight:700;color:#09090B;margin-bottom:2px;">{html.escape(job.title)}</div>
              <div style="font-size:13px;color:#52525B;margin-bottom:10px;">{html.escape(job.organization)} · {html.escape(job.location)}</div>
              <div style="font-size:12px;color:#065F46;background:#F0FDF4;border:1px solid #BBF7D0;border-radius:6px;padding:8px 10px;margin-bottom:12px;">
                {html.escape(proof_strip)}
              </div>
              <table width="100%" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:12px;margin-bottom:14px;">
                <tr>
                  <td style="border:1px solid #E4E4E7;background:#FAFAFA;width:50%;"><strong>Pay / CTC:</strong><br/>{html.escape(str(pay_val))}</td>
                  <td style="border:1px solid #E4E4E7;background:#FAFAFA;width:50%;"><strong>Total Vacancies:</strong><br/>{html.escape(str(vac_text))}</td>
                </tr>
                <tr>
                  <td style="border:1px solid #E4E4E7;background:#FAFAFA;"><strong>Application Fee:</strong><br/>{html.escape(str(fee_val))}</td>
                  <td style="border:1px solid #E4E4E7;background:{closing_bg};color:{closing_color};"><strong>Closing Date:</strong><br/>{html.escape(closing_text)}</td>
                </tr>
              </table>
              <div>
                <a href="{html.escape(official_url)}" style="display:inline-block;padding:8px 14px;background:#18181B;color:#FFFFFF;text-decoration:none;border-radius:6px;font-size:12px;font-weight:600;margin-right:8px;">Official Notification / Apply</a>
                <a href="{html.escape(careeros_url)}" style="display:inline-block;padding:8px 14px;background:#059669;color:#FFFFFF;text-decoration:none;border-radius:6px;font-size:12px;font-weight:600;">View &amp; Tailor in CareerOS</a>
              </div>
            </div>
            """
        )

    html_body = f"""<!doctype html>
<html>
  <body style="margin:0;padding:24px;background:#F4F4F5;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Inter,Arial,sans-serif;color:#18181B;">
    <div style="max-width:640px;margin:0 auto;">
      <div style="background:#09090B;color:#FAFAFA;padding:18px 22px;border-radius:10px 10px 0 0;">
        <div style="font-family:monospace;font-size:11px;color:#34D399;letter-spacing:0.06em;">CAREEROS AI · ELIGIBILITY VERIFIED</div>
        <div style="font-size:18px;font-weight:700;margin-top:4px;">{html.escape(headline)}</div>
      </div>
      <div style="background:#FAFAFA;padding:20px;border:1px solid #E4E4E7;border-top:none;border-radius:0 0 10px 10px;">
        {''.join(cards_html)}
        <div style="font-size:11px;color:#71717A;text-align:center;margin-top:16px;">
          Automated alert from CareerOS AI · Manage alert settings at <a href="{html.escape(base_url)}/profile" style="color:#3B82F6;">Profile &amp; Notifications</a>
        </div>
      </div>
    </div>
  </body>
</html>"""

    return subject, "\n".join(plain_lines), html_body


class EmailNotificationService:
    """Dual-mode email delivery service (Gmail OAuth API primary -> Gmail SMTP / Resend fallback)."""

    @staticmethod
    def _send_via_smtp_sync(sender_email: str, sender_name: str, app_password: str, recipient: str, msg: MIMEMultipart) -> str:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
            server.login(sender_email, app_password)
            server.sendmail(sender_email, [recipient], msg.as_string())
        return f"smtp-{int(datetime.now(timezone.utc).timestamp())}"

    async def send_email(
        self,
        session: AsyncSession,
        user: User,
        recipient_email: str,
        subject: str,
        plain_text: str,
        html_body: str,
    ) -> Dict[str, Any]:
        settings = get_settings()

        # Hard-lock check: never permit arbitrary external recipient overrides
        locked_email = await resolve_locked_recipient_email(session, user)
        target_email = locked_email if recipient_email.strip().lower() != locked_email else recipient_email.strip().lower()

        # 1. Try Primary Transport: Connected Gmail API (GMAIL_OAUTH)
        state_row = (
            await session.execute(select(IntegrationState).where(IntegrationState.key == gmail_state_key(user.id)))
        ).scalar_one_or_none()
        if state_row is None:
            state_row = (
                await session.execute(select(IntegrationState).where(IntegrationState.key == "gmail_oauth"))
            ).scalar_one_or_none()

        oauth_error: Optional[str] = None
        if state_row and state_row.status == "CONNECTED":
            scopes = list((state_row.metadata_json or {}).get("scopes") or [])
            if scopes and GMAIL_SEND_SCOPE not in scopes:
                oauth_error = "Connected Gmail token missing gmail.send scope (reconnect Gmail to grant alert permission)."
            else:
                token = await get_valid_gmail_token(session, state_row)
                if token:
                    _, raw_b64 = build_mime_email(
                        f"{settings.SMTP_FROM_NAME} <{target_email}>",
                        target_email,
                        subject,
                        plain_text,
                        html_body,
                    )
                    try:
                        async with httpx.AsyncClient(timeout=15.0) as client:
                            resp = await client.post(
                                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                                headers={"Authorization": f"Bearer {token}"},
                                json={"raw": raw_b64},
                            )
                            if resp.status_code in {200, 201}:
                                msg_id = str(resp.json().get("id") or "")
                                return {"ok": True, "provider": "GMAIL_OAUTH", "message_id": msg_id, "error": None}
                            oauth_error = f"Gmail API HTTP {resp.status_code}: {resp.text[:180]}"
                            if resp.status_code in {401, 403} or "invalid_grant" in resp.text.lower():
                                await mark_gmail_needs_reauth(session, state_row, oauth_error)
                    except Exception as exc:
                        oauth_error = f"Gmail API send error: {str(exc)[:180]}"
                else:
                    oauth_error = "Gmail OAuth token unavailable or marked NEEDS_REAUTH."

        # 2. Fallback Transport: Gmail SMTP (smtp.gmail.com:465)
        if settings.SMTP_USER and settings.SMTP_APP_PASSWORD:
            msg, _ = build_mime_email(
                f"{settings.SMTP_FROM_NAME} <{settings.SMTP_USER}>",
                target_email,
                subject,
                plain_text,
                html_body,
            )
            try:
                msg_id = await asyncio.to_thread(
                    self._send_via_smtp_sync,
                    settings.SMTP_USER,
                    settings.SMTP_FROM_NAME,
                    settings.SMTP_APP_PASSWORD,
                    target_email,
                    msg,
                )
                return {"ok": True, "provider": "GMAIL_SMTP", "message_id": msg_id, "error": None}
            except Exception as exc:
                oauth_error = f"SMTP fallback failed: {str(exc)[:180]}"

        # 3. Fallback Transport: Resend API
        if settings.RESEND_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.post(
                        "https://api.resend.com/emails",
                        headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
                        json={
                            "from": f"{settings.SMTP_FROM_NAME} <onboarding@resend.dev>",
                            "to": [target_email],
                            "subject": subject,
                            "html": html_body,
                            "text": plain_text,
                        },
                    )
                    if resp.status_code in {200, 201}:
                        return {
                            "ok": True,
                            "provider": "RESEND",
                            "message_id": str(resp.json().get("id") or ""),
                            "error": None,
                        }
                    oauth_error = f"Resend HTTP {resp.status_code}: {resp.text[:180]}"
            except Exception as exc:
                oauth_error = f"Resend fallback failed: {str(exc)[:180]}"

        return {
            "ok": False,
            "provider": "GMAIL_OAUTH" if state_row else "GMAIL_SMTP",
            "message_id": None,
            "error": oauth_error or "No email delivery transport configured (reconnect Gmail with send scope or set SMTP_USER/SMTP_APP_PASSWORD).",
        }


email_notification_service = EmailNotificationService()


async def _find_unsent_matching_jobs(
    session: AsyncSession,
    user: User,
    pref: NotificationPreference,
    alert_type: str = "NEW_ELIGIBLE",
    candidate_job_ids: Optional[List[str]] = None,
) -> List[Tuple[Job, UserJobScore]]:
    allowed_statuses = ["ELIGIBLE", "LIKELY_ELIGIBLE"] if pref.include_likely_eligible else ["ELIGIBLE"]
    allowed_sectors = set(pref.alert_sectors or ["GOVERNMENT", "PSU", "PUBLIC"])

    stmt = (
        select(Job, UserJobScore)
        .join(UserJobScore, UserJobScore.job_id == Job.id)
        .where(
            UserJobScore.user_id == user.id,
            UserJobScore.eligibility_status.in_(allowed_statuses),
            UserJobScore.match_score >= float(pref.min_match_score),
        )
        .order_by(UserJobScore.priority_score.desc())
    )
    if candidate_job_ids:
        stmt = stmt.where(Job.id.in_(candidate_job_ids))

    rows = list((await session.execute(stmt)).all())

    already_sent_ids = set(
        (
            await session.execute(
                select(JobEmailNotification.job_id).where(
                    JobEmailNotification.user_id == user.id,
                    JobEmailNotification.alert_type == alert_type,
                    JobEmailNotification.status == "SENT",
                )
            )
        ).scalars().all()
    )

    now = datetime.now(timezone.utc)
    matched: List[Tuple[Job, UserJobScore]] = []
    for job, score_obj in rows:
        if job.id in already_sent_ids:
            continue
        if allowed_sectors and job.sector not in allowed_sectors:
            continue
        if job.deadline_at:
            dl = job.deadline_at if job.deadline_at.tzinfo else job.deadline_at.replace(tzinfo=timezone.utc)
            if dl < now:
                continue
        matched.append((job, score_obj))
    return matched


async def _record_notification_batch(
    session: AsyncSession,
    user: User,
    recipient: str,
    jobs_with_scores: List[Tuple[Job, Optional[UserJobScore]]],
    alert_type: str,
    send_res: Dict[str, Any],
) -> None:
    status_val = "SENT" if send_res["ok"] else "FAILED"
    for job, _ in jobs_with_scores:
        existing = (
            await session.execute(
                select(JobEmailNotification).where(
                    JobEmailNotification.user_id == user.id,
                    JobEmailNotification.job_id == job.id,
                    JobEmailNotification.alert_type == alert_type,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.status = status_val
            existing.provider_used = send_res["provider"]
            existing.provider_message_id = send_res.get("message_id")
            existing.error_message = send_res.get("error")
            existing.sent_at = datetime.now(timezone.utc)
        else:
            session.add(
                JobEmailNotification(
                    user_id=user.id,
                    job_id=job.id,
                    alert_type=alert_type,
                    recipient_email=recipient,
                    provider_used=send_res["provider"],
                    provider_message_id=send_res.get("message_id"),
                    status=status_val,
                    error_message=send_res.get("error"),
                )
            )
    await session.flush()


async def trigger_post_sync_alerts(
    session: AsyncSession,
    candidate_job_ids_by_user: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """
    Runs after Scout + Gatekeeper discovery. For users with INSTANT cadence (outside quiet hours),
    batches newly discovered eligible jobs into a single alert email per user.
    """
    users = list((await session.execute(select(User))).scalars().all())
    emails_sent = 0
    jobs_notified = 0

    for user in users:
        pref = await get_or_create_notification_preference(session, user)
        if not pref.email_alerts_enabled or pref.cadence != "INSTANT":
            continue
        if is_in_quiet_hours(pref):
            continue

        cand_ids = (candidate_job_ids_by_user or {}).get(user.id)
        if candidate_job_ids_by_user is not None and not cand_ids:
            continue

        matched = await _find_unsent_matching_jobs(
            session, user, pref, alert_type="NEW_ELIGIBLE", candidate_job_ids=cand_ids
        )
        if not matched:
            continue

        batch = matched[:10]
        subject, plain, html_body = render_job_alert_email(batch, alert_type="NEW_ELIGIBLE")
        recipient = await resolve_locked_recipient_email(session, user)
        res = await email_notification_service.send_email(session, user, recipient, subject, plain, html_body)
        await _record_notification_batch(session, user, recipient, batch, "NEW_ELIGIBLE", res)
        if res["ok"]:
            emails_sent += 1
            jobs_notified += len(batch)

    return {"emails_sent": emails_sent, "jobs_notified": jobs_notified}


async def run_daily_digest_and_deadline_notifications(session: AsyncSession) -> Dict[str, Any]:
    """Runs daily digest emails and 3-day / 1-day closing deadline reminders for un-applied jobs."""
    users = list((await session.execute(select(User))).scalars().all())
    now = datetime.now(timezone.utc)
    digests_sent = 0
    reminders_sent = 0

    for user in users:
        pref = await get_or_create_notification_preference(session, user)
        if not pref.email_alerts_enabled or is_in_quiet_hours(pref):
            continue

        recipient = await resolve_locked_recipient_email(session, user)

        # 1. Digest alerts
        if pref.cadence in {"DAILY_DIGEST", "WEEKLY_DIGEST"}:
            is_weekly_day = (now + IST_OFFSET).weekday() == 0
            if pref.cadence == "DAILY_DIGEST" or is_weekly_day:
                matched = await _find_unsent_matching_jobs(session, user, pref, alert_type="NEW_ELIGIBLE")
                if matched:
                    batch = matched[:12]
                    subject, plain, html_body = render_job_alert_email(batch, alert_type="NEW_ELIGIBLE")
                    res = await email_notification_service.send_email(session, user, recipient, subject, plain, html_body)
                    await _record_notification_batch(session, user, recipient, batch, "NEW_ELIGIBLE", res)
                    if res["ok"]:
                        digests_sent += 1

        # 2. Deadline reminders for un-applied eligible Govt/PSU jobs
        applied_ids = set(
            (
                await session.execute(
                    select(Application.job_id).where(
                        Application.user_id == user.id,
                        Application.status.in_(["APPLIED", "OA_ASSIGNED", "INTERVIEW", "OFFER", "REJECTED"]),
                    )
                )
            ).scalars().all()
        )
        for day_threshold in (pref.deadline_reminder_days or [3, 1]):
            alert_type = f"DEADLINE_{int(day_threshold)}D"
            candidates = await _find_unsent_matching_jobs(session, user, pref, alert_type=alert_type)
            due_jobs: List[Tuple[Job, UserJobScore]] = []
            for job, score_obj in candidates:
                if job.id in applied_ids or not job.deadline_at:
                    continue
                dl = job.deadline_at if job.deadline_at.tzinfo else job.deadline_at.replace(tzinfo=timezone.utc)
                days_left = (dl - now).total_seconds() / 86400.0
                if 0 < days_left <= float(day_threshold) + 0.5:
                    due_jobs.append((job, score_obj))
            if due_jobs:
                batch = due_jobs[:8]
                subject, plain, html_body = render_job_alert_email(batch, alert_type=alert_type)
                res = await email_notification_service.send_email(session, user, recipient, subject, plain, html_body)
                await _record_notification_batch(session, user, recipient, batch, alert_type, res)
                if res["ok"]:
                    reminders_sent += 1

    return {"digests_sent": digests_sent, "reminders_sent": reminders_sent}


async def send_test_govt_psu_alert(session: AsyncSession, user: User) -> Dict[str, Any]:
    """Sends a real test email using the user's latest 1-3 eligible Govt/PSU openings."""
    pref = await get_or_create_notification_preference(session, user)
    recipient = await resolve_locked_recipient_email(session, user)

    stmt = (
        select(Job, UserJobScore)
        .join(UserJobScore, UserJobScore.job_id == Job.id)
        .where(
            UserJobScore.user_id == user.id,
            Job.sector.in_(["GOVERNMENT", "PSU", "PUBLIC"]),
            UserJobScore.eligibility_status.in_(["ELIGIBLE", "LIKELY_ELIGIBLE", "NEEDS_VERIFICATION"]),
        )
        .order_by(UserJobScore.priority_score.desc())
        .limit(3)
    )
    rows = list((await session.execute(stmt)).all())

    if not rows:
        fallback_job = (
            await session.execute(select(Job).order_by(Job.discovered_at.desc()).limit(1))
        ).scalar_one_or_none()
        if fallback_job is not None:
            rows = [(fallback_job, None)]

    if not rows:
        subject = "[CareerOS] Gmail Alert Verification — Pipeline Ready"
        plain = "Your CareerOS AI Gmail/SMTP notification pipeline is connected and active."
        html_body = (
            "<html><body style='font-family:Inter,Arial,sans-serif;padding:24px;'>"
            "<h3>CareerOS AI Alert Test</h3>"
            "<p>Your notification pipeline is configured. Eligible Govt/PSU openings will appear here automatically.</p>"
            "</body></html>"
        )
    else:
        subject, plain, html_body = render_job_alert_email(rows, alert_type="NEW_ELIGIBLE")
        subject = f"[TEST] {subject}"

    res = await email_notification_service.send_email(session, user, recipient, subject, plain, html_body)
    return {
        "ok": res["ok"],
        "recipient_email": recipient,
        "provider_used": res["provider"],
        "message_id": res.get("message_id"),
        "jobs_included": len(rows),
        "error": res.get("error"),
        "pref_id": pref.id,
    }
