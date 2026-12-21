from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Set, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.gatekeeper_agent import run_gatekeeper_for_jobs
from agents.scout_agent import run_scout_connectors
from db.models import AgentRun, Job, UserProfile


class DiscoveryState(TypedDict, total=False):
    include_live_ats: bool
    tier: str
    discovered_jobs: List[Dict[str, Any]]
    gatekeeper_stats: Dict[str, Any]
    summary: str


async def run_discovery_workflow(
    session: AsyncSession,
    profile: UserProfile,
    include_live_ats: bool = True,
    tier: str = "all",
    send_alerts: bool = False,
) -> Dict[str, Any]:
    """
    Executes the LangGraph Scout -> Gatekeeper discovery pipeline, records an AgentRun audit log,
    and optionally triggers post-sync Gmail/SMTP notification alerts.
    """
    started = datetime.now(timezone.utc)
    known_urls: Set[str] = {
        u
        for u in (await session.execute(select(Job.canonical_url))).scalars().all()
        if u
    }

    async def scout_node(state: DiscoveryState) -> DiscoveryState:
        jobs = await run_scout_connectors(
            include_live_ats=state.get("include_live_ats", True),
            tier=state.get("tier", "all"),
            session=session,
            profile=profile,
            known_urls=known_urls,
        )
        return {"discovered_jobs": jobs}

    async def gatekeeper_node(state: DiscoveryState) -> DiscoveryState:
        stats = await run_gatekeeper_for_jobs(
            session=session,
            profile=profile,
            raw_jobs=state.get("discovered_jobs", []),
        )
        summary = (
            f"Tier[{tier}] scanned {stats['total_scanned']} postings -> "
            f"{stats['inserted']} new ({stats['eligible_new']} eligible/verify, "
            f"{stats['filtered_out_new']} filtered out), "
            f"{stats['skipped_unchanged']} deduplicated."
        )
        return {"gatekeeper_stats": stats, "summary": summary}

    builder = StateGraph(DiscoveryState)
    builder.add_node("scout", scout_node)
    builder.add_node("gatekeeper", gatekeeper_node)
    builder.set_entry_point("scout")
    builder.add_edge("scout", "gatekeeper")
    builder.add_edge("gatekeeper", END)

    graph = builder.compile()
    final_state = await graph.ainvoke({"include_live_ats": include_live_ats, "tier": tier})

    finished = datetime.now(timezone.utc)
    raw_stats = dict(final_state.get("gatekeeper_stats", {}))
    new_by_user = raw_stats.pop("new_job_ids_by_user", {})
    summary = final_state.get("summary", "Discovery completed")

    emailed_count = 0
    if send_alerts and new_by_user:
        from services.notifications import trigger_post_sync_alerts

        notif_res = await trigger_post_sync_alerts(session, candidate_job_ids_by_user=new_by_user)
        emailed_count = int(notif_res.get("emails_sent", 0))
        raw_stats["emailed"] = emailed_count
        summary = f"{summary} Emailed {emailed_count} alert(s)."

    session.add(
        AgentRun(
            agent_name=f"scout_gatekeeper_{tier}",
            status="COMPLETED",
            summary=summary,
            stats_json=raw_stats,
            started_at=started,
            finished_at=finished,
        )
    )
    await session.flush()

    return {"summary": summary, "stats": raw_stats, "emailed": emailed_count}
