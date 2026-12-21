from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

# Ensure consistent test configuration if this file runs standalone
if "DATABASE_URL" not in os.environ:
    TEST_DB = API_ROOT / "test_careeros.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
    os.environ["DATABASE_SYNC_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ.setdefault("LLM_PROVIDER", "local_deterministic")
os.environ.setdefault("MULTI_USER_MODE", "true")
os.environ["CRON_SECRET"] = "test-cron-secret-123"
os.environ["APP_BASE_URL"] = "https://careeros.example.com"

from core.config import get_settings

get_settings.cache_clear()

from agents.discovery_layers import (
    build_rotating_search_queries,
    load_watchlist_config,
    normalize_canonical_url,
)
from db.models import Job, UserProfile
from main import app
from services.eligibility import evaluate_rule_based_eligibility
from services.notifications import build_mime_email, render_job_alert_email


def test_canonical_url_dedup_and_watchlist_coverage():
    u1 = normalize_canonical_url("https://www.isro.gov.in/Careers.html?utm_source=rss&ref=home#top")
    u2 = normalize_canonical_url("https://isro.gov.in/Careers.html/")
    assert u1 == u2 == "https://isro.gov.in/Careers.html"

    cfg = load_watchlist_config()
    assert len(cfg.get("rss_radar", [])) >= 3
    assert len(cfg.get("watchlist_monitor", [])) >= 25
    ats = cfg.get("ats_feeds", {})
    total_ats = len(ats.get("greenhouse", [])) + len(ats.get("lever", [])) + len(ats.get("ashby", []))
    assert total_ats >= 20


def test_rotating_queries_from_profile():
    profile = UserProfile(
        full_name="Test Candidate",
        email="cand@example.com",
        degree="B.Tech",
        branch="Electronics and Communication",
        skills=["Embedded C", "Python", "FastAPI", "RTOS"],
        target_roles=["Embedded Systems Engineer"],
        preferred_locations=["Bengaluru"],
    )
    queries = build_rotating_search_queries(profile, max_queries=10)
    assert len(queries) == 10
    joined = " ".join(q["query"] for q in queries)
    assert "ISRO" in joined
    assert "site:gov.in" in joined
    assert "Embedded" in joined


def test_gatekeeper_needs_verification_fallback_on_unreadable_pdf():
    profile = UserProfile(
        full_name="Candidate",
        email="cand@example.com",
        degree="B.Tech",
        branch="Computer Science",
        branch_aliases=["CSE"],
        cgpa=8.2,
        graduation_year=2025,
        experience_years=1.0,
        exam_scores={},
    )
    unreadable_pdf_job = {
        "sector": "GOVERNMENT",
        "structured_details": {
            "required_degrees": ["M.Sc"],
            "mandatory_exams": ["GATE (EC)"],
            "pdf_unreadable": True,
            "pdf_needs_deep_scan": True,
        },
    }
    res = evaluate_rule_based_eligibility(profile, unreadable_pdf_job)
    assert res["eligibility_status"] == "NEEDS_VERIFICATION"

    explicit_hard_fail_job = {
        "sector": "PSU",
        "structured_details": {
            "required_degrees": ["M.Tech"],
            "mandatory_exams": ["GATE (ME)"],
            "pdf_unreadable": False,
        },
    }
    res_fail = evaluate_rule_based_eligibility(profile, explicit_hard_fail_job)
    assert res_fail["eligibility_status"] == "NOT_ELIGIBLE"


def test_mime_email_generation_and_links():
    job = Job(
        id="job-123",
        external_hash="hash-123",
        title="Scientist/Engineer SC",
        organization="ISRO",
        sector="GOVERNMENT",
        source_platform="ISRO Portal",
        apply_url="https://isro.gov.in/apply",
        official_pdf_url="https://isro.gov.in/notice.pdf",
        location="Bengaluru",
        work_mode="ONSITE",
        compensation_text="Level 10",
        description_raw="ISRO Recruitment",
        structured_details={
            "pay_scale": "Level 10 (56,100 - 1,77,500)",
            "vacancies_total": 92,
            "application_fee": "Rs. 250",
        },
        deadline_at=datetime.now(timezone.utc) + timedelta(days=2),
        eligibility_status="ELIGIBLE",
        eligibility_reasoning=[{"criterion": "Degree", "passed": True, "detail": "B.Tech matches"}],
        match_score=93.0,
    )
    subj, plain, html_body = render_job_alert_email([(job, None)], app_base_url="https://careeros.example.com")
    assert "[CareerOS] 1 New Eligible Govt/PSU Openings" in subj
    assert "ISRO" in subj
    assert "https://careeros.example.com/jobs/job-123" in html_body
    assert "https://isro.gov.in/notice.pdf" in html_body
    assert "93% Match" in html_body

    msg, b64 = build_mime_email("CareerOS <test@example.com>", "user@gmail.com", subj, plain, html_body)
    assert msg["To"] == "user@gmail.com"
    assert len(b64) > 100


def test_notification_endpoints_dedup_and_cron_security():
    with TestClient(app) as client:
        # 1. Fail-closed cron auth check
        assert client.post("/api/cron/sync?tier=rss").status_code == 401
        assert client.post("/api/cron/notify").status_code == 401

        # 2. Register user & check notification preferences
        reg = client.post(
            "/api/v1/auth/register",
            json={"full_name": "Alert Tester", "email": "alerttester@example.com", "password": "password123"},
        )
        assert reg.status_code == 200
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        pref_res = client.get("/api/v1/notifications/preferences", headers=headers)
        assert pref_res.status_code == 200
        assert pref_res.json()["recipient_email"] == "alerttester@example.com"
        assert pref_res.json()["alert_sectors"] == ["GOVERNMENT", "PSU", "PUBLIC"]

        upd_res = client.put(
            "/api/v1/notifications/preferences",
            headers=headers,
            json={"min_match_score": 50, "cadence": "INSTANT", "alert_sectors": ["GOVERNMENT", "PSU", "PUBLIC"]},
        )
        assert upd_res.status_code == 200
        assert upd_res.json()["min_match_score"] == 50

        # 3. Test alert delivery + mocked send_email
        with patch(
            "services.notifications.email_notification_service.send_email",
            new=AsyncMock(return_value={"ok": True, "provider": "GMAIL_SMTP", "message_id": "smtp-1", "error": None}),
        ):
            t_res = client.post("/api/v1/notifications/test", headers=headers)
            assert t_res.status_code == 200
            assert t_res.json()["ok"] is True
            assert t_res.json()["provider_used"] == "GMAIL_SMTP"

            # 4. Trigger notify cron twice -> unique dedup ensures jobs are never double-emailed
            cron_hdrs = {"Authorization": "Bearer test-cron-secret-123"}
            c1 = client.post("/api/cron/notify", headers=cron_hdrs)
            assert c1.status_code == 200
            c2 = client.post("/api/cron/notify", headers=cron_hdrs)
            assert c2.status_code == 200
            assert c2.json()["reminders_sent"] == 0


def test_watchlist_sha256_hash_skip_and_post_sync_alert_dedup():
    import asyncio
    from sqlalchemy import select
    from agents.discovery_layers import run_watchlist_monitor
    from db.models import IntegrationState, JobSource, NotificationPreference, User
    from db.session import session_scope
    from services.notifications import trigger_post_sync_alerts

    async def _run():
        async with session_scope() as session:
            # Verify SHA-256 watchlist hash-skip logic
            with patch(
                "agents.discovery_layers.fetch_via_jina_reader",
                new=AsyncMock(return_value="ISRO Recruitment Advt 2026 Scientist SC Electronics"),
            ), patch(
                "agents.discovery_layers.llm_gateway.complete_json",
                new=AsyncMock(return_value={"vacancies": []}),
            ) as mock_llm:
                await run_watchlist_monitor(session, set(), max_pages=50)
                first_calls = mock_llm.call_count
                await run_watchlist_monitor(session, set(), max_pages=50)
                # Second scan on identical text must skip LLM completely across all watchlist pages
                assert first_calls >= 1
                assert mock_llm.call_count == first_calls

            # Verify post-sync instant alerts batching + unique deduplication
            user = (
                await session.execute(select(User).where(User.email == "alerttester@example.com"))
            ).scalar_one()
            pref = (
                await session.execute(
                    select(NotificationPreference).where(NotificationPreference.user_id == user.id)
                )
            ).scalar_one()
            pref.cadence = "INSTANT"
            pref.min_match_score = 0
            pref.alert_sectors = ["GOVERNMENT", "PSU", "PUBLIC", "PRIVATE_MNC", "PRIVATE_STARTUP"]
            pref.include_likely_eligible = True
            await session.flush()

            with patch(
                "services.notifications.email_notification_service.send_email",
                new=AsyncMock(return_value={"ok": True, "provider": "GMAIL_OAUTH", "message_id": "gm-1", "error": None}),
            ) as mock_send:
                r1 = await trigger_post_sync_alerts(session)
                r2 = await trigger_post_sync_alerts(session)
                assert r1["emails_sent"] >= 1
                assert r2["emails_sent"] == 0
                assert mock_send.call_count == r1["emails_sent"]

    asyncio.run(_run())

