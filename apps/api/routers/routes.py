from __future__ import annotations

from datetime import datetime, timezone
import hmac
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.copilot_agent import evaluate_mock_answer, generate_interview_prep_kit
from agents.graph import run_discovery_workflow
from agents.sentinel_agent import (
    build_gmail_oauth_url,
    exchange_gmail_oauth_code,
    gmail_state_key,
    process_email_record,
    run_sentinel_sync,
)
from agents.tailor_agent import generate_tailored_application_pack
from core.auth import create_access_token, decode_access_token, hash_password, verify_password
from core.config import get_settings
from core.rate_limit import rate_limiter
from core.security import compute_content_hash, sanitize_untrusted_text, verify_extension_token
from db.models import (
    AgentRun,
    Application,
    EmailEvent,
    IntegrationState,
    Job,
    JobEmailNotification,
    ProfileChunk,
    ProfileDocument,
    User,
    UserJobScore,
    UserProfile,
)
from db.session import get_db
from schemas.api import (
    ApplicationCreateRequest,
    ApplicationStatusUpdateRequest,
    EmailIngestRequest,
    ExtensionAutofillRequest,
    ExtensionClipJobRequest,
    ExtensionConfirmSubmitRequest,
    JobEmailNotificationResponse,
    JobResponse,
    LoginRequest,
    MockAnswerEvalRequest,
    NotificationPreferenceResponse,
    NotificationPreferenceUpdateRequest,
    PrepKitRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RAGSearchRequest,
    RegisterRequest,
    TailorRequest,
)
from services.eligibility import sync_user_job_scores, upsert_user_job_score
from services.ingestion import (
    ensure_seed_profile,
    get_or_create_user_profile,
    ingest_uploaded_document,
    rebuild_profile_chunks,
)
from services.notifications import (
    get_gmail_integration_summary,
    get_or_create_notification_preference,
    run_daily_digest_and_deadline_notifications,
    send_test_govt_psu_alert,
)
from services.pdf_parser import download_and_parse_pdf_url, parse_govt_psu_pdf_bytes
from services.rag import hybrid_search_profile_chunks

router = APIRouter(prefix="/api/v1")
cron_router = APIRouter(prefix="/api/cron", tags=["cron"])


def _verify_cron_auth(authorization: Optional[str], x_cron_secret: Optional[str]) -> None:
    settings = get_settings()
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_cron_secret:
        token = x_cron_secret.strip()
    if not settings.CRON_SECRET or not token or not hmac.compare_digest(token, settings.CRON_SECRET):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or unconfigured CRON_SECRET credentials",
        )


async def _resolve_user_from_token(session: AsyncSession, token: str) -> Optional[User]:
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        return None
    sub = str(payload["sub"])
    user = (await session.execute(select(User).where(User.id == sub))).scalar_one_or_none()
    if user is None and payload.get("email"):
        # Auto-provision user record on first login with an external Supabase JWT
        email = str(payload["email"]).lower()
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(
                id=sub,
                email=email,
                full_name=str(payload.get("name") or email.split("@")[0]),
                password_hash=hash_password(sub),
                role="user",
            )
            session.add(user)
            await session.flush()
    return user


async def get_current_user(
    authorization: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> User:
    settings = get_settings()
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        user = await _resolve_user_from_token(session, raw_token)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
        return user

    if not settings.MULTI_USER_MODE:
        seed_profile = await ensure_seed_profile(session)
        user = (await session.execute(select(User).where(User.id == seed_profile.user_id))).scalar_one()
        return user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Please sign in or create an account.",
    )


async def get_extension_user(
    x_careeros_token: str = Depends(verify_extension_token),
    session: AsyncSession = Depends(get_db),
) -> User:
    user = await _resolve_user_from_token(session, x_careeros_token)
    if user is not None:
        return user
    seed_profile = await ensure_seed_profile(session)
    user = (await session.execute(select(User).where(User.id == seed_profile.user_id))).scalar_one()
    return user


def _ext_state_key(user_id: str) -> str:
    return f"chrome_extension:{user_id}"


async def _serialize_profile(session: AsyncSession, profile: UserProfile) -> ProfileResponse:
    chunk_count = (
        await session.execute(
            select(func.count(ProfileChunk.id)).where(ProfileChunk.profile_id == profile.id)
        )
    ).scalar_one()
    doc_count = (
        await session.execute(
            select(func.count(ProfileDocument.id)).where(ProfileDocument.profile_id == profile.id)
        )
    ).scalar_one()

    return ProfileResponse(
        id=profile.id,
        full_name=profile.full_name,
        email=profile.email,
        phone=profile.phone,
        location=profile.location,
        date_of_birth=profile.date_of_birth,
        nationality=profile.nationality,
        category=profile.category,
        pwd_status=profile.pwd_status,
        degree=profile.degree,
        branch=profile.branch,
        branch_aliases=profile.branch_aliases or [],
        institution=profile.institution,
        cgpa=profile.cgpa,
        cgpa_scale=profile.cgpa_scale,
        graduation_year=profile.graduation_year,
        experience_years=profile.experience_years,
        exam_scores=profile.exam_scores or {},
        skills=profile.skills or [],
        target_roles=profile.target_roles or [],
        preferred_locations=profile.preferred_locations or [],
        work_modes=profile.work_modes or [],
        expected_ctc_lpa=profile.expected_ctc_lpa,
        portal_links=profile.portal_links or {},
        resume_variants=profile.resume_variants or [],
        projects=profile.projects or [],
        qa_bank=profile.qa_bank or [],
        verification_status=profile.verification_status,
        fact_provenance=profile.fact_provenance or {},
        chunk_count=chunk_count,
        document_count=doc_count,
    )


def _serialize_job(
    job: Job,
    app: Optional[Application] = None,
    user_score: Optional[UserJobScore] = None,
) -> JobResponse:
    src = user_score if user_score is not None else job
    return JobResponse(
        id=job.id,
        external_hash=job.external_hash,
        title=job.title,
        organization=job.organization,
        sector=job.sector,
        source_platform=job.source_platform,
        apply_url=job.apply_url,
        official_pdf_url=job.official_pdf_url,
        location=job.location,
        work_mode=job.work_mode,
        compensation_text=job.compensation_text,
        description_raw=job.description_raw,
        structured_details=job.structured_details or {},
        deadline_at=job.deadline_at,
        eligibility_status=src.eligibility_status,
        eligibility_reasoning=src.eligibility_reasoning or [],
        match_score=src.match_score,
        score_breakdown=src.score_breakdown or {},
        priority_score=src.priority_score,
        matched_skills=src.matched_skills or [],
        missing_skills=src.missing_skills or [],
        discovered_at=job.discovered_at,
        application_status=app.status if app else None,
        application_id=app.id if app else None,
    )


async def _get_scored_jobs_for_user(
    session: AsyncSession, user: User, profile: UserProfile
) -> List[Tuple[Job, UserJobScore]]:
    await sync_user_job_scores(session, user.id, profile, force_recompute=False)
    rows = list(
        (
            await session.execute(
                select(Job, UserJobScore)
                .join(UserJobScore, UserJobScore.job_id == Job.id)
                .where(UserJobScore.user_id == user.id)
            )
        ).all()
    )
    return rows


# ---------------- MULTI-USER AUTHENTICATION ---------------- #

@router.post("/auth/register")
async def register_user(payload: RegisterRequest, session: AsyncSession = Depends(get_db)):
    email = payload.email.strip().lower()
    existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="user",
    )
    session.add(user)
    await session.flush()

    profile = await get_or_create_user_profile(session, user)
    await sync_user_job_scores(session, user.id, profile, force_recompute=True)
    await session.commit()

    token = create_access_token(user.id, user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role},
    }


@router.post("/auth/login")
async def login_user(payload: LoginRequest, session: AsyncSession = Depends(get_db)):
    email = payload.email.strip().lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    profile = await get_or_create_user_profile(session, user)
    await sync_user_job_scores(session, user.id, profile, force_recompute=False)
    await session.commit()

    token = create_access_token(user.id, user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role},
    }


@router.get("/auth/me")
async def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "full_name": current_user.full_name,
        "role": current_user.role,
    }


@router.get("/auth/google/url")
async def get_google_login_url():
    settings = get_settings()
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        return {
            "configured": False,
            "auth_url": None,
            "message": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to enable Google Sign-In.",
        }
    from urllib.parse import urlencode

    params = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_LOGIN_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "prompt": "select_account",
        }
    )
    return {
        "configured": True,
        "auth_url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
        "message": "Google OAuth Sign-In URL generated.",
    }


@router.get("/auth/google/callback")
async def google_login_callback(
    code: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    import httpx

    settings = get_settings()
    if error or not code:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?auth_error=google_denied")

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            tok_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_LOGIN_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
            )
            tok_resp.raise_for_status()
            access_token = tok_resp.json()["access_token"]

            info_resp = await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            info_resp.raise_for_status()
            info = info_resp.json()

        email = str(info.get("email", "")).strip().lower()
        if not email:
            return RedirectResponse(url=f"{settings.FRONTEND_URL}/?auth_error=missing_email")

        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        is_new = False
        if user is None:
            is_new = True
            user = User(
                email=email,
                full_name=str(info.get("name") or email.split("@")[0]),
                password_hash=hash_password(info.get("id") or email),
                role="user",
            )
            session.add(user)
            await session.flush()

        profile = await get_or_create_user_profile(session, user)
        await sync_user_job_scores(session, user.id, profile, force_recompute=is_new)
        await session.commit()

        jwt_token = create_access_token(user.id, user.email)
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/?auth_token={jwt_token}&new_user={'1' if is_new else '0'}"
        )
    except Exception:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?auth_error=google_failed")


# ---------------- PROFILE VAULT & HYBRID RAG ---------------- #

@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    await session.commit()
    return await _serialize_profile(session, profile)


@router.put("/profile", response_model=ProfileResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    updates = payload.model_dump(exclude_unset=True)
    for field, val in updates.items():
        setattr(profile, field, val)
    await session.flush()
    await rebuild_profile_chunks(session, profile)
    await sync_user_job_scores(session, current_user.id, profile, force_recompute=True)
    await session.commit()
    return await _serialize_profile(session, profile)


@router.post("/profile/verify", response_model=ProfileResponse)
async def confirm_profile_verification(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    profile.verification_status = "verified"
    prov = dict(profile.fact_provenance or {})
    prov["user_confirmed_at"] = datetime.now(timezone.utc).isoformat()
    profile.fact_provenance = prov
    await rebuild_profile_chunks(session, profile)
    await session.commit()
    return await _serialize_profile(session, profile)


@router.post("/profile/upload")
async def upload_profile_document(
    file: UploadFile = File(...),
    doc_type: str = Form("resume"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "upload_document", limit=25, window_seconds=3600)
    profile = await get_or_create_user_profile(session, current_user)
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    result = await ingest_uploaded_document(
        session=session,
        profile=profile,
        filename=file.filename or "document.pdf",
        doc_type=doc_type,
        content=raw_bytes,
    )
    await sync_user_job_scores(session, current_user.id, profile, force_recompute=True)
    await session.commit()
    return result


@router.get("/profile/documents")
async def list_profile_documents(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    rows = list(
        (
            await session.execute(
                select(ProfileDocument)
                .where(ProfileDocument.profile_id == profile.id)
                .order_by(ProfileDocument.ingested_at.desc())
            )
        ).scalars().all()
    )
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "doc_type": d.doc_type,
            "page_count": d.page_count,
            "extracted_facts": d.extracted_facts,
            "ingested_at": d.ingested_at,
        }
        for d in rows
    ]


@router.post("/profile/rag-search")
async def rag_search_profile(
    payload: RAGSearchRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    hits = await hybrid_search_profile_chunks(
        session=session,
        profile_id=profile.id,
        query_text=payload.query,
        top_k=payload.top_k,
        chunk_types=payload.chunk_types,
    )
    return {
        "query": payload.query,
        "results": [
            {
                "chunk_id": h.chunk.id,
                "chunk_type": h.chunk.chunk_type,
                "title": h.chunk.title,
                "content": h.chunk.content,
                "source_doc": h.chunk.source_doc,
                "page_number": h.chunk.page_number,
                "verified": h.chunk.verified,
                "vector_score": h.vector_score,
                "keyword_score": h.keyword_score,
                "hybrid_score": h.hybrid_score,
            }
            for h in hits
        ],
    }


# ---------------- JOB DISCOVERY & PER-USER ELIGIBILITY FEED ---------------- #

@router.get("/jobs", response_model=List[JobResponse])
async def list_jobs(
    sector: Optional[str] = Query(default=None),
    eligibility: Optional[str] = Query(default=None),
    work_mode: Optional[str] = Query(default=None),
    source_platform: Optional[str] = Query(default=None),
    min_score: float = Query(default=0.0, ge=0.0, le=100.0),
    search: Optional[str] = Query(default=None),
    include_ineligible: bool = Query(default=False),
    sort: str = Query(default="priority"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    pairs = await _get_scored_jobs_for_user(session, current_user, profile)
    await session.commit()

    filtered: List[Tuple[Job, UserJobScore]] = []
    for job, ujs in pairs:
        if not include_ineligible and not eligibility and ujs.eligibility_status == "NOT_ELIGIBLE":
            continue
        if sector and sector != "ALL" and job.sector != sector:
            continue
        if eligibility and ujs.eligibility_status != eligibility:
            continue
        if work_mode and work_mode != "ALL" and job.work_mode != work_mode:
            continue
        if source_platform and source_platform != "ALL" and job.source_platform != source_platform:
            continue
        if min_score > 0 and ujs.match_score < min_score:
            continue
        if search:
            s_low = search.lower()
            if not (
                s_low in job.title.lower()
                or s_low in job.organization.lower()
                or s_low in job.description_raw.lower()
                or any(s_low in sk.lower() for sk in (ujs.matched_skills or []))
            ):
                continue
        filtered.append((job, ujs))

    if sort == "match":
        filtered.sort(key=lambda pair: pair[1].match_score, reverse=True)
    elif sort == "deadline":
        filtered.sort(
            key=lambda pair: (
                pair[0].deadline_at is None,
                pair[0].deadline_at or datetime.max.replace(tzinfo=timezone.utc),
            )
        )
    else:
        filtered.sort(key=lambda pair: pair[1].priority_score, reverse=True)

    apps = list(
        (await session.execute(select(Application).where(Application.user_id == current_user.id))).scalars().all()
    )
    app_by_job = {a.job_id: a for a in apps}
    return [_serialize_job(job, app_by_job.get(job.id), ujs) for job, ujs in filtered]


@router.get("/jobs/prioritized", response_model=List[JobResponse])
async def get_prioritized_jobs(
    limit: int = Query(default=15, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    pairs = await _get_scored_jobs_for_user(session, current_user, profile)
    await session.commit()

    eligible = [(j, s) for j, s in pairs if s.eligibility_status != "NOT_ELIGIBLE"]
    eligible.sort(key=lambda pair: pair[1].priority_score, reverse=True)
    eligible = eligible[:limit]

    apps = list(
        (await session.execute(select(Application).where(Application.user_id == current_user.id))).scalars().all()
    )
    app_by_job = {a.job_id: a for a in apps}
    return [_serialize_job(j, app_by_job.get(j.id), s) for j, s in eligible]


@router.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job_detail(
    job_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    profile = await get_or_create_user_profile(session, current_user)
    ujs = await upsert_user_job_score(session, current_user.id, profile, job)
    await session.commit()
    app = (
        await session.execute(
            select(Application).where(Application.job_id == job.id, Application.user_id == current_user.id)
        )
    ).scalar_one_or_none()
    return _serialize_job(job, app, ujs)


@router.post("/jobs/parse-pdf")
async def parse_and_ingest_govt_psu_pdf(
    file: UploadFile = File(...),
    organization: str = Form("Govt / PSU"),
    sector: str = Form("PSU"),
    apply_url: str = Form("https://ncs.gov.in"),
    official_pdf_url: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "parse_pdf", limit=20, window_seconds=3600)
    profile = await get_or_create_user_profile(session, current_user)
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty PDF file")
    parsed = await parse_govt_psu_pdf_bytes(raw_bytes, official_pdf_url=official_pdf_url)
    title = parsed.get("post") or file.filename or "Govt/PSU Notification"
    desc = parsed.get("extracted_text_preview", "")

    ext_hash = compute_content_hash(organization, title, "PDF Notification", desc[:400])
    existing = (await session.execute(select(Job).where(Job.external_hash == ext_hash))).scalar_one_or_none()
    if existing is None:
        job = Job(
            external_hash=ext_hash,
            title=title,
            organization=organization,
            sector=sector,
            source_platform="Official Notification PDF",
            apply_url=apply_url,
            official_pdf_url=official_pdf_url,
            location="India",
            work_mode="ONSITE",
            compensation_text=parsed.get("pay_level") or "Govt/PSU Pay Scale",
            description_raw=desc,
            structured_details=parsed,
            deadline_at=None,
        )
        session.add(job)
        await session.flush()
    else:
        job = existing

    ujs = await upsert_user_job_score(session, current_user.id, profile, job)
    await session.commit()
    return {"parsed": parsed, "job": _serialize_job(job, user_score=ujs)}


@router.post("/jobs/{job_id}/deep-scan-pdf", response_model=JobResponse)
async def deep_scan_job_official_pdf(
    job_id: str,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Layer 4 fallback: re-downloads and parses the official PDF/link and updates eligibility."""
    rate_limiter.check(current_user.id, "deep_scan_pdf", limit=30, window_seconds=3600)
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    target_pdf = job.official_pdf_url or (job.apply_url if str(job.apply_url).lower().endswith(".pdf") else None)
    if not target_pdf:
        raise HTTPException(status_code=400, detail="This job has no linked official PDF URL to deep-scan.")

    parsed = await download_and_parse_pdf_url(target_pdf, apply_url=job.apply_url, timeout_seconds=18.0)
    details = dict(job.structured_details or {})
    for k, v in parsed.items():
        if v not in (None, "", [], {}) or k in {"pdf_unreadable", "pdf_needs_deep_scan"}:
            details[k] = v
    job.structured_details = details
    if parsed.get("extracted_text_preview") and len(parsed["extracted_text_preview"]) > len(job.description_raw or ""):
        job.description_raw = parsed["extracted_text_preview"]

    profile = await get_or_create_user_profile(session, current_user)
    ujs = await upsert_user_job_score(session, current_user.id, profile, job)
    await session.commit()
    app = (
        await session.execute(
            select(Application).where(Application.job_id == job.id, Application.user_id == current_user.id)
        )
    ).scalar_one_or_none()
    return _serialize_job(job, app, ujs)


# ---------------- APPLICATION STUDIO & TRACKER ---------------- #

@router.get("/applications")
async def list_applications(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    rows = list(
        (
            await session.execute(
                select(Application, Job)
                .join(Job, Application.job_id == Job.id)
                .where(Application.user_id == current_user.id)
                .order_by(Application.updated_at.desc())
            )
        ).all()
    )
    scores = list(
        (await session.execute(select(UserJobScore).where(UserJobScore.user_id == current_user.id))).scalars().all()
    )
    score_by_job = {s.job_id: s for s in scores}

    events = list(
        (
            await session.execute(
                select(EmailEvent)
                .where(EmailEvent.user_id == current_user.id)
                .order_by(EmailEvent.received_at.desc())
            )
        ).scalars().all()
    )
    events_by_app: Dict[str, List[Dict[str, Any]]] = {}
    for ev in events:
        if ev.application_id:
            events_by_app.setdefault(ev.application_id, []).append(
                {
                    "id": ev.id,
                    "subject": ev.subject,
                    "sender": ev.sender,
                    "classified_intent": ev.classified_intent,
                    "extracted_deadline": ev.extracted_deadline,
                    "action_url": ev.action_url,
                    "summary": ev.summary,
                    "received_at": ev.received_at,
                }
            )

    result = []
    for app, job in rows:
        ujs = score_by_job.get(job.id)
        if ujs is None:
            ujs = await upsert_user_job_score(session, current_user.id, profile, job)
        result.append(
            {
                "id": app.id,
                "job_id": app.job_id,
                "status": app.status,
                "resume_variant": app.resume_variant,
                "tailored_resume_url": app.tailored_resume_url,
                "cover_letter_text": app.cover_letter_text,
                "screening_answers": app.screening_answers or [],
                "outreach_note": app.outreach_note,
                "prep_kit": app.prep_kit or {},
                "applied_at": app.applied_at,
                "last_email_sync_at": app.last_email_sync_at,
                "notes": app.notes,
                "updated_at": app.updated_at,
                "job": _serialize_job(job, app, ujs),
                "email_events": events_by_app.get(app.id, []),
            }
        )
    await session.commit()
    return result


@router.post("/applications")
async def create_or_update_application(
    payload: ApplicationCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    job = (await session.execute(select(Job).where(Job.id == payload.job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    app = (
        await session.execute(
            select(Application).where(
                Application.job_id == payload.job_id,
                Application.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if app is None:
        app = Application(
            user_id=current_user.id,
            job_id=payload.job_id,
            status=payload.status,
            resume_variant=payload.resume_variant or "software_ai",
            notes=payload.notes,
            applied_at=datetime.now(timezone.utc) if payload.status == "APPLIED" else None,
        )
        session.add(app)
    else:
        app.status = payload.status
        if payload.notes is not None:
            app.notes = payload.notes
        if payload.status == "APPLIED" and app.applied_at is None:
            app.applied_at = datetime.now(timezone.utc)
    await session.commit()
    return {"id": app.id, "job_id": app.job_id, "status": app.status}


@router.patch("/applications/{app_id}")
async def update_application_status(
    app_id: str,
    payload: ApplicationStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    app = (
        await session.execute(
            select(Application).where(
                Application.id == app_id,
                Application.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    app.status = payload.status
    if payload.notes is not None:
        app.notes = payload.notes
    if payload.status == "APPLIED" and app.applied_at is None:
        app.applied_at = payload.applied_at or datetime.now(timezone.utc)
    await session.commit()
    return {"id": app.id, "status": app.status, "updated_at": app.updated_at}


@router.post("/applications/{job_id}/tailor")
async def tailor_application_materials(
    job_id: str,
    payload: TailorRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "tailor", limit=30, window_seconds=3600)
    profile = await get_or_create_user_profile(session, current_user)
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    pack = await generate_tailored_application_pack(
        session=session,
        profile=profile,
        job=job,
        requested_variant=payload.resume_variant,
    )

    app = (
        await session.execute(
            select(Application).where(
                Application.job_id == job_id,
                Application.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if app is None:
        app = Application(user_id=current_user.id, job_id=job_id, status="SAVED")
        session.add(app)
    app.resume_variant = pack["resume_variant"]
    app.tailored_resume_url = pack["tailored_resume_url"]
    app.cover_letter_text = pack["cover_letter_text"]
    app.screening_answers = pack["screening_answers"]
    app.outreach_note = pack["outreach_note"]
    await session.commit()

    return {"application_id": app.id, **pack}


@router.post("/applications/{job_id}/prep-kit")
async def create_prep_kit(
    job_id: str,
    payload: PrepKitRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "prep_kit", limit=30, window_seconds=3600)
    profile = await get_or_create_user_profile(session, current_user)
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    kit = await generate_interview_prep_kit(session, profile, job, focus_area=payload.focus_area)
    app = (
        await session.execute(
            select(Application).where(
                Application.job_id == job_id,
                Application.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if app is not None:
        app.prep_kit = kit
        await session.commit()
    return kit


@router.post("/applications/{job_id}/mock-eval")
async def evaluate_mock_interview(
    job_id: str,
    payload: MockAnswerEvalRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "mock_eval", limit=40, window_seconds=3600)
    profile = await get_or_create_user_profile(session, current_user)
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return await evaluate_mock_answer(profile, job, payload.question, payload.user_answer)


@router.get("/artifacts/tailored/{filename}")
async def download_tailored_artifact(filename: str):
    settings = get_settings()
    safe_name = Path(filename).name
    target = Path(settings.LOCAL_STORAGE_DIR) / "tailored" / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Artifact not found")
    media = (
        "application/pdf"
        if safe_name.endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(path=target, media_type=media, filename=safe_name)


# ---------------- SENTINEL EMAIL INTELLIGENCE & ANALYTICS ---------------- #

@router.get("/sentinel/emails")
async def list_email_events(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    events = list(
        (
            await session.execute(
                select(EmailEvent)
                .where(EmailEvent.user_id == current_user.id)
                .order_by(EmailEvent.received_at.desc())
                .limit(50)
            )
        ).scalars().all()
    )
    return [
        {
            "id": e.id,
            "application_id": e.application_id,
            "gmail_message_id": e.gmail_message_id,
            "sender": e.sender,
            "subject": e.subject,
            "classified_intent": e.classified_intent,
            "extracted_deadline": e.extracted_deadline,
            "action_url": e.action_url,
            "summary": e.summary,
            "received_at": e.received_at,
        }
        for e in events
    ]


@router.post("/sentinel/ingest-email")
async def ingest_email_event(
    payload: EmailIngestRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    msg_id = payload.gmail_message_id or compute_content_hash(
        current_user.id, payload.sender, payload.subject, payload.body[:200]
    )[:24]
    res = await process_email_record(
        session=session,
        gmail_message_id=msg_id,
        sender=payload.sender,
        subject=payload.subject,
        body=payload.body,
        received_at=payload.received_at,
        user_id=current_user.id,
    )
    await session.commit()
    return res


@router.post("/sentinel/sync")
async def trigger_sentinel_sync(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    res = await run_sentinel_sync(session, user_id=current_user.id)
    await session.commit()
    return res


@router.get("/auth/gmail/auth-url")
async def get_gmail_auth_url(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    summary = await get_gmail_integration_summary(session, current_user)
    state_token = create_access_token(current_user.id, current_user.email, expires_seconds=900)
    info = build_gmail_oauth_url(state_token=state_token)
    info.update(summary)
    return info


@router.get("/auth/gmail/callback")
async def gmail_oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    if error or not code:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/profile?gmail=error")
    user_id: Optional[str] = None
    if state:
        decoded = decode_access_token(state)
        if decoded and decoded.get("sub"):
            user_id = str(decoded["sub"])
    try:
        await exchange_gmail_oauth_code(session, code, user_id=user_id)
        await session.commit()
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/profile?gmail=connected")
    except Exception:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/profile?gmail=error")


@router.post("/auth/gmail/disconnect")
async def disconnect_gmail_oauth(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    for key in [gmail_state_key(current_user.id), "gmail_oauth"]:
        state = (
            await session.execute(select(IntegrationState).where(IntegrationState.key == key))
        ).scalar_one_or_none()
        if state is not None:
            state.status = "DISCONNECTED"
            state.metadata_json = {}
    await session.commit()
    return {"status": "DISCONNECTED"}


@router.get("/sentinel/analytics")
async def get_career_analytics(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    pairs = await _get_scored_jobs_for_user(session, current_user, profile)
    apps = list(
        (await session.execute(select(Application).where(Application.user_id == current_user.id))).scalars().all()
    )
    await session.commit()

    eligible_pairs = [(j, s) for j, s in pairs if s.eligibility_status != "NOT_ELIGIBLE"]
    funnel = {
        "discovered": len(pairs),
        "eligible": len(eligible_pairs),
        "applied": sum(1 for a in apps if a.status in {"APPLIED", "OA_ASSIGNED", "INTERVIEW", "OFFER", "REJECTED"}),
        "oa_assigned": sum(1 for a in apps if a.status in {"OA_ASSIGNED", "INTERVIEW", "OFFER"}),
        "interview": sum(1 for a in apps if a.status in {"INTERVIEW", "OFFER"}),
        "offer": sum(1 for a in apps if a.status == "OFFER"),
    }

    by_sector: Dict[str, int] = {}
    for j, _ in eligible_pairs:
        by_sector[j.sector] = by_sector.get(j.sector, 0) + 1

    variant_stats: Dict[str, Dict[str, int]] = {}
    for a in apps:
        bucket = variant_stats.setdefault(a.resume_variant, {"total": 0, "progressed": 0})
        bucket["total"] += 1
        if a.status in {"OA_ASSIGNED", "INTERVIEW", "OFFER"}:
            bucket["progressed"] += 1

    return {
        "funnel": funnel,
        "eligible_by_sector": by_sector,
        "resume_variant_performance": variant_stats,
        "filtered_out_count": len(pairs) - len(eligible_pairs),
    }


# ---------------- AGENTS CONTROL & AUDIT LOGS ---------------- #

@router.get("/agents/status")
async def get_agents_status(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    runs = list(
        (await session.execute(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(25))).scalars().all()
    )
    ext_state = (
        await session.execute(
            select(IntegrationState).where(IntegrationState.key == _ext_state_key(current_user.id))
        )
    ).scalar_one_or_none()
    gmail_state = (
        await session.execute(
            select(IntegrationState).where(IntegrationState.key == gmail_state_key(current_user.id))
        )
    ).scalar_one_or_none()

    return {
        "workers": [
            {"name": "Scout Agent", "schedule": "Every 60m (Celery Beat)", "status": "READY"},
            {"name": "Gatekeeper Agent", "schedule": "On Discovery (LangGraph)", "status": "READY"},
            {"name": "Tailor Agent", "schedule": "On Demand", "status": "READY"},
            {"name": "Sentinel Agent", "schedule": "Every 15m (Gmail Read-Only)", "status": "READY"},
        ],
        "integrations": {
            "gmail_oauth": gmail_state.status if gmail_state else "DISCONNECTED",
            "chrome_extension": {
                "status": ext_state.status if ext_state else "WAITING_HEARTBEAT",
                "metadata": ext_state.metadata_json if ext_state else {},
                "updated_at": ext_state.updated_at if ext_state else None,
            },
        },
        "recent_runs": [
            {
                "id": r.id,
                "agent_name": r.agent_name,
                "status": r.status,
                "summary": r.summary,
                "stats": r.stats_json,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
            }
            for r in runs
        ],
    }


@router.post("/agents/discover")
async def trigger_discovery_now(
    include_live_ats: bool = Query(default=True),
    tier: str = Query(default="all", pattern="^(all|rss|search|watchlist|ats)$"),
    send_alerts: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "discover", limit=20, window_seconds=3600)
    profile = await get_or_create_user_profile(session, current_user)
    res = await run_discovery_workflow(
        session,
        profile,
        include_live_ats=include_live_ats,
        tier=tier,
        send_alerts=send_alerts,
    )
    await sync_user_job_scores(session, current_user.id, profile, force_recompute=False)
    await session.commit()
    return res


@router.post("/agents/cron-discover")
async def trigger_cron_discovery(
    include_live_ats: bool = Query(default=True),
    tier: str = Query(default="all", pattern="^(all|rss|search|watchlist|ats)$"),
    send_alerts: bool = Query(default=True),
    authorization: Optional[str] = Header(default=None),
    x_cron_secret: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
):
    """Scheduled webhook endpoint for free-tier Render cron / GitHub Actions."""
    _verify_cron_auth(authorization, x_cron_secret)
    profile = await ensure_seed_profile(session)
    res = await run_discovery_workflow(
        session,
        profile,
        include_live_ats=include_live_ats,
        tier=tier,
        send_alerts=send_alerts,
    )
    await session.commit()
    return {"ok": True, **res}


# ---------------- GMAIL ALERTS & NOTIFICATION PREFERENCES ---------------- #

@router.get("/notifications/preferences", response_model=NotificationPreferenceResponse)
async def get_notification_preferences(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    pref = await get_or_create_notification_preference(session, current_user)
    await session.commit()
    return NotificationPreferenceResponse(
        email_alerts_enabled=pref.email_alerts_enabled,
        recipient_email=pref.recipient_email or current_user.email,
        alert_sectors=pref.alert_sectors or ["GOVERNMENT", "PSU", "PUBLIC"],
        include_likely_eligible=pref.include_likely_eligible,
        min_match_score=pref.min_match_score,
        cadence=pref.cadence,
        digest_hour_ist=pref.digest_hour_ist,
        deadline_reminder_days=pref.deadline_reminder_days or [3, 1],
        quiet_hours_start=pref.quiet_hours_start,
        quiet_hours_end=pref.quiet_hours_end,
    )


@router.put("/notifications/preferences", response_model=NotificationPreferenceResponse)
async def update_notification_preferences(
    payload: NotificationPreferenceUpdateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    pref = await get_or_create_notification_preference(session, current_user)
    updates = payload.model_dump(exclude_unset=True)
    for field, val in updates.items():
        setattr(pref, field, val)
    await session.commit()
    return NotificationPreferenceResponse(
        email_alerts_enabled=pref.email_alerts_enabled,
        recipient_email=pref.recipient_email or current_user.email,
        alert_sectors=pref.alert_sectors or ["GOVERNMENT", "PSU", "PUBLIC"],
        include_likely_eligible=pref.include_likely_eligible,
        min_match_score=pref.min_match_score,
        cadence=pref.cadence,
        digest_hour_ist=pref.digest_hour_ist,
        deadline_reminder_days=pref.deadline_reminder_days or [3, 1],
        quiet_hours_start=pref.quiet_hours_start,
        quiet_hours_end=pref.quiet_hours_end,
    )


@router.post("/notifications/test")
async def test_notification_delivery(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rate_limiter.check(current_user.id, "test_email", limit=10, window_seconds=3600)
    res = await send_test_govt_psu_alert(session, current_user)
    await session.commit()
    return res


@router.get("/notifications/history", response_model=List[JobEmailNotificationResponse])
async def list_notification_history(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    rows = list(
        (
            await session.execute(
                select(JobEmailNotification, Job)
                .outerjoin(Job, JobEmailNotification.job_id == Job.id)
                .where(JobEmailNotification.user_id == current_user.id)
                .order_by(JobEmailNotification.sent_at.desc())
                .limit(50)
            )
        ).all()
    )
    return [
        JobEmailNotificationResponse(
            id=n.id,
            job_id=n.job_id,
            job_title=j.title if j else None,
            organization=j.organization if j else None,
            alert_type=n.alert_type,
            recipient_email=n.recipient_email,
            provider_used=n.provider_used,
            provider_message_id=n.provider_message_id,
            status=n.status,
            error_message=n.error_message,
            sent_at=n.sent_at,
        )
        for n, j in rows
    ]


# ---------------- VERCEL / EXTERNAL CRON ROUTER (/api/cron/*) ---------------- #

@cron_router.api_route("/sync", methods=["GET", "POST"])
async def cron_sync_tier(
    tier: str = Query(default="rss", pattern="^(all|rss|search|watchlist|ats)$"),
    authorization: Optional[str] = Header(default=None),
    x_cron_secret: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
):
    _verify_cron_auth(authorization, x_cron_secret)
    profile = await ensure_seed_profile(session)
    res = await run_discovery_workflow(
        session,
        profile,
        include_live_ats=True,
        tier=tier,
        send_alerts=True,
    )
    await session.commit()
    return {"ok": True, "tier": tier, **res}


@cron_router.api_route("/notify", methods=["GET", "POST"])
async def cron_run_notifications(
    authorization: Optional[str] = Header(default=None),
    x_cron_secret: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_db),
):
    _verify_cron_auth(authorization, x_cron_secret)
    res = await run_daily_digest_and_deadline_notifications(session)
    await session.commit()
    return {"ok": True, **res}


@router.get("/agents/filtered-out", response_model=List[JobResponse])
async def get_filtered_out_jobs(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, current_user)
    pairs = await _get_scored_jobs_for_user(session, current_user, profile)
    await session.commit()
    blocked = [(j, s) for j, s in pairs if s.eligibility_status == "NOT_ELIGIBLE"]
    blocked.sort(key=lambda pair: pair[0].discovered_at, reverse=True)
    return [_serialize_job(j, user_score=s) for j, s in blocked]


# ---------------- CHROME EXTENSION 1-CLICK APPLY ---------------- #

@router.post("/extension/heartbeat")
async def extension_heartbeat(
    payload: Dict[str, Any],
    ext_user: User = Depends(get_extension_user),
    session: AsyncSession = Depends(get_db),
):
    key = _ext_state_key(ext_user.id)
    row = (
        await session.execute(select(IntegrationState).where(IntegrationState.key == key))
    ).scalar_one_or_none()
    if row is None:
        row = IntegrationState(key=key, status="CONNECTED", metadata_json=payload)
        session.add(row)
    else:
        row.status = "CONNECTED"
        row.metadata_json = payload
    await session.commit()
    return {"ok": True, "status": "CONNECTED", "user_email": ext_user.email}


@router.post("/extension/autofill")
async def extension_autofill_mapping(
    payload: ExtensionAutofillRequest,
    ext_user: User = Depends(get_extension_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, ext_user)
    job: Optional[Job] = None
    if payload.job_id:
        job = (await session.execute(select(Job).where(Job.id == payload.job_id))).scalar_one_or_none()

    tailored_pack = None
    if job is not None:
        tailored_pack = await generate_tailored_application_pack(session, profile, job)

    full_name_parts = profile.full_name.split(" ", 1)
    first_name = full_name_parts[0]
    last_name = full_name_parts[1] if len(full_name_parts) > 1 else ""

    field_values = {
        "full_name": profile.full_name,
        "first_name": first_name,
        "last_name": last_name,
        "email": profile.email,
        "phone": profile.phone or "",
        "location": profile.location or "",
        "linkedin": (profile.portal_links or {}).get("linkedin", ""),
        "github": (profile.portal_links or {}).get("github", ""),
        "portfolio": (profile.portal_links or {}).get("portfolio", ""),
        "degree": profile.degree or "",
        "branch": profile.branch or "",
        "institution": profile.institution or "",
        "cgpa": str(profile.cgpa or ""),
        "graduation_year": str(profile.graduation_year or ""),
        "experience_years": str(profile.experience_years),
        "cover_letter": tailored_pack["cover_letter_text"] if tailored_pack else "",
        "resume_url": tailored_pack["tailored_resume_url"] if tailored_pack else "",
        "screening_answers": tailored_pack["screening_answers"] if tailored_pack else (profile.qa_bank or []),
    }

    await session.commit()
    return {
        "requires_human_approval": True,
        "page_url": sanitize_untrusted_text(payload.page_url, max_chars=500),
        "job_title": job.title if job else None,
        "organization": job.organization if job else None,
        "field_values": field_values,
        "resume_variant": tailored_pack["resume_variant"] if tailored_pack else "software_ai",
    }


@router.post("/extension/confirm-submit")
async def extension_confirm_submit(
    payload: ExtensionConfirmSubmitRequest,
    ext_user: User = Depends(get_extension_user),
    session: AsyncSession = Depends(get_db),
):
    if not payload.human_approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit human approval is required before logging submission.",
        )

    job: Optional[Job] = None
    if payload.job_id:
        job = (await session.execute(select(Job).where(Job.id == payload.job_id))).scalar_one_or_none()
    if job is None:
        return {"logged": False, "message": "No matching job_id provided; external submission noted."}

    app = (
        await session.execute(
            select(Application).where(Application.job_id == job.id, Application.user_id == ext_user.id)
        )
    ).scalar_one_or_none()
    if app is None:
        app = Application(
            user_id=ext_user.id,
            job_id=job.id,
            status="APPLIED",
            applied_at=datetime.now(timezone.utc),
            notes=f"Submitted via Chrome Extension ({payload.portal}) with human review.",
        )
        session.add(app)
    else:
        app.status = "APPLIED"
        app.applied_at = app.applied_at or datetime.now(timezone.utc)
        app.notes = payload.notes or f"Submitted via Chrome Extension ({payload.portal}) with human review."

    await session.commit()
    return {"logged": True, "application_id": app.id, "status": app.status}


@router.post("/extension/clip-job")
async def extension_clip_and_score_job(
    payload: ExtensionClipJobRequest,
    ext_user: User = Depends(get_extension_user),
    session: AsyncSession = Depends(get_db),
):
    profile = await get_or_create_user_profile(session, ext_user)
    clean_title = sanitize_untrusted_text(payload.title, max_chars=240)
    clean_org = sanitize_untrusted_text(payload.organization, max_chars=180)
    clean_desc = sanitize_untrusted_text(payload.description_raw, max_chars=12000)
    ext_hash = compute_content_hash(clean_org, clean_title, payload.portal, payload.page_url[:300])

    existing = (await session.execute(select(Job).where(Job.external_hash == ext_hash))).scalar_one_or_none()
    if existing is None:
        job = Job(
            external_hash=ext_hash,
            title=clean_title,
            organization=clean_org,
            sector=payload.sector,
            source_platform=payload.portal,
            apply_url=sanitize_untrusted_text(payload.page_url, max_chars=600),
            official_pdf_url=None,
            location=sanitize_untrusted_text(payload.location, max_chars=120),
            work_mode=payload.work_mode,
            compensation_text="See Portal Listing",
            description_raw=clean_desc or f"{clean_title} at {clean_org} ({payload.portal})",
            structured_details={
                "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                "required_branches": [],
                "selection_process": ["Portal Application"],
            },
            deadline_at=None,
        )
        session.add(job)
        await session.flush()
    else:
        job = existing

    ujs = await upsert_user_job_score(session, ext_user.id, profile, job)
    await session.commit()
    return {
        "job_id": job.id,
        "title": job.title,
        "organization": job.organization,
        "eligibility_status": ujs.eligibility_status,
        "match_score": ujs.match_score,
        "eligibility_reasoning": ujs.eligibility_reasoning,
    }
