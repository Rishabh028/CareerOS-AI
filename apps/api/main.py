from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agents.graph import run_discovery_workflow
from agents.sentinel_agent import ensure_sample_applications_and_emails
from core.config import get_settings
from db.models import Job
from db.session import init_db, session_scope
from routers.routes import cron_router, router
from services.ingestion import ensure_seed_profile
from sqlalchemy import select


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with session_scope() as session:
        profile = await ensure_seed_profile(session)
        has_jobs = (await session.execute(select(Job).limit(1))).scalar_one_or_none()
        if has_jobs is None:
            await run_discovery_workflow(session, profile, include_live_ats=False)
            await ensure_sample_applications_and_emails(session)
    yield


settings = get_settings()
app = FastAPI(
    title="CareerOS AI API",
    version="1.0.0",
    description="Autonomous Personal AI Career Operating System Backend",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS + ["chrome-extension://*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(cron_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "careeros-api"}
