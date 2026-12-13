from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Job, UserProfile
from services.llm import llm_gateway
from services.rag import hybrid_search_profile_chunks


async def generate_interview_prep_kit(
    session: AsyncSession,
    profile: UserProfile,
    job: Job,
    focus_area: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generates a JD- and project-grounded interview prep kit covering technical/core topics,
    DSA & system design prompts, behavioral questions tied to profile_chunks, and study checklist.
    """
    chunks = await hybrid_search_profile_chunks(
        session=session,
        profile_id=profile.id,
        query_text=f"{job.title} {job.organization} {' '.join(job.matched_skills or [])} {focus_area or ''}",
        top_k=5,
    )
    project_titles = [c.chunk.title for c in chunks if c.chunk.chunk_type == "project"] or [
        p.get("title", "Core Project") for p in (profile.projects or [])
    ]
    primary_proj = project_titles[0] if project_titles else "your flagship engineering project"
    skills = list(job.matched_skills or profile.skills or ["Python", "Systems"])[:6]
    is_govt_psu = job.sector in {"GOVERNMENT", "PSU", "PUBLIC"}

    technical_questions = [
        {
            "category": "Core / Domain",
            "question": (
                f"Walk through the architecture of {primary_proj} and explain how you validated "
                f"{skills[0] if skills else 'performance'} under constraints."
            ),
            "expected_points": [
                "Clear system boundaries and data flow",
                "Verified metrics from your actual project without exaggeration",
                "Trade-offs made for latency, memory, or fault tolerance",
            ],
        },
        {
            "category": "Govt/PSU Technical" if is_govt_psu else "System Design",
            "question": (
                "Explain signal quantization, interrupt latency budgeting, and deterministic scheduling in real-time embedded telemetry."
                if is_govt_psu
                else f"Design a fault-tolerant, low-latency pipeline relevant to {job.organization}'s {job.title} stack ({', '.join(skills[:3])})."
            ),
            "expected_points": [
                "Throughput/latency SLOs and bottleneck analysis",
                "Idempotency, backpressure, or deterministic deadline guarantees",
                "Observability and failure recovery strategy",
            ],
        },
        {
            "category": "DSA & Problem Solving",
            "question": "Given a stream of job postings or sensor frames with sliding-window dedup, design an O(1) amortized deduplication & priority scheduler.",
            "expected_points": [
                "Hash map + min-heap / priority queue",
                "Time and space complexity analysis",
                "Edge cases: hash collisions, tie-breaking, stale eviction",
            ],
        },
        {
            "category": "Behavioral (STAR)",
            "question": f"Describe a complex debugging bottleneck you resolved in {primary_proj} and what measurable impact it had.",
            "expected_points": ["Situation & root-cause hypothesis", "Instrumentation used", "Verified outcome metric"],
        },
    ]

    if job.missing_skills:
        technical_questions.append(
            {
                "category": "Gap Closure",
                "question": f"How would you ramp up quickly on {', '.join(job.missing_skills[:3])} using your existing foundation in {', '.join(skills[:2])}?",
                "expected_points": ["Transferable primitives", "Concrete 2-week ramp plan"],
            }
        )

    return {
        "job_id": job.id,
        "job_title": job.title,
        "organization": job.organization,
        "sector": job.sector,
        "grounded_projects": project_titles,
        "key_topics": skills + (job.missing_skills[:3] if job.missing_skills else []),
        "selection_process": (job.structured_details or {}).get("selection_process", []),
        "questions": technical_questions,
    }


async def evaluate_mock_answer(
    profile: UserProfile,
    job: Job,
    question: str,
    user_answer: str,
) -> Dict[str, Any]:
    answer_clean = (user_answer or "").strip()
    word_count = len(answer_clean.split())
    skills_used = [s for s in (profile.skills or []) if s.lower() in answer_clean.lower()]

    score = min(95, 45 + min(30, word_count // 3) + min(20, len(skills_used) * 5))
    fallback = {
        "score": score,
        "strengths": [
            f"Referenced {len(skills_used)} concrete technical skills ({', '.join(skills_used[:4])})."
            if skills_used
            else "Clear direct response to the prompt.",
            "Structured explanation." if word_count >= 35 else "Concise baseline answer.",
        ],
        "improvements": [
            "Include a quantified metric or latency/throughput bound from your project."
            if not any(ch.isdigit() for ch in answer_clean)
            else "Great use of concrete numbers; tighten the trade-off comparison.",
            "State failure modes and edge cases explicitly." if word_count < 50 else "Good depth.",
        ],
        "model_followup": f"What happens in your design for {job.title} if throughput spikes 10x or a downstream node fails?",
    }

    llm_eval = await llm_gateway.complete_json(
        system_prompt=(
            "Evaluate this candidate's mock interview answer strictly and return JSON with keys: "
            "score (0-100 int), strengths (list[str]), improvements (list[str]), model_followup (str)."
        ),
        untrusted_payload=f"Job: {job.title} at {job.organization}\nQuestion: {question}\nCandidate Answer: {answer_clean}",
        source_label="mock_interview_answer",
        fallback=fallback,
    )
    return {**fallback, **{k: v for k, v in llm_eval.items() if v is not None}}
