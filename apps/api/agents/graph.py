from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from agents.gatekeeper_agent import run_gatekeeper_for_jobs
from agents.scout_agent import run_scout_connectors
from db.models import AgentRun, UserProfile


class DiscoveryState(TypedDict, total=False):
    include_live_ats: bool
    discovered_jobs: List[Dict[str, Any]]
    gatekeeper_stats: Dict[str, Any]
    summary: str


async def run_discovery_workflow(
    session: AsyncSession,
    profile: UserProfile,
    include_live_ats: bool = True,
) -> Dict[str, Any]:
    """
    Executes the LangGraph Scout -> Gatekeeper discovery pipeline and records an AgentRun audit log.
    """
    started = datetime.now(timezone.utc)

    async def scout_node(state: DiscoveryState) -> DiscoveryState:
        jobs = await run_scout_connectors(include_live_ats=state.get("include_live_ats", True))
        return {"discovered_jobs": jobs}

    async def gatekeeper_node(state: DiscoveryState) -> DiscoveryState:
        stats = await run_gatekeeper_for_jobs(
            session=session,
            profile=profile,
            raw_jobs=state.get("discovered_jobs", []),
        )
        summary = (
            f"Scanned {stats['total_scanned']} postings -> "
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
    final_state = await graph.ainvoke({"include_live_ats": include_live_ats})

    finished = datetime.now(timezone.utc)
    stats = final_state.get("gatekeeper_stats", {})
    summary = final_state.get("summary", "Discovery completed")

    session.add(
        AgentRun(
            agent_name="scout_gatekeeper_graph",
            status="COMPLETED",
            summary=summary,
            stats_json=stats,
            started_at=started,
            finished_at=finished,
        )
    )
    await session.flush()

    return {"summary": summary, "stats": stats}
