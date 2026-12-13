from __future__ import annotations

import asyncio
from typing import Any, Dict

from agents.graph import run_discovery_workflow
from agents.sentinel_agent import run_sentinel_sync
from db.session import session_scope
from services.ingestion import ensure_seed_profile
from workers.celery_app import celery_app


async def _run_discovery_async() -> Dict[str, Any]:
    async with session_scope() as session:
        profile = await ensure_seed_profile(session)
        return await run_discovery_workflow(session, profile, include_live_ats=True)


async def _run_sentinel_async() -> Dict[str, Any]:
    async with session_scope() as session:
        return await run_sentinel_sync(session)


@celery_app.task(name="workers.tasks.run_discovery_task")
def run_discovery_task() -> Dict[str, Any]:
    return asyncio.run(_run_discovery_async())


@celery_app.task(name="workers.tasks.run_sentinel_task")
def run_sentinel_task() -> Dict[str, Any]:
    return asyncio.run(_run_sentinel_async())
