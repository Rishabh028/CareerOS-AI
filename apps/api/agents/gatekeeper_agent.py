from __future__ import annotations

from typing import Any, Dict, List, Set

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.discovery_layers import normalize_canonical_url
from db.models import Job, UserJobScore, UserProfile
from services.eligibility import score_job_against_profile, upsert_user_job_score
from services.llm import llm_gateway


async def run_gatekeeper_for_jobs(
    session: AsyncSession,
    profile: UserProfile,
    raw_jobs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Deduplicates by external_hash and canonical_url, evaluates strict rule-based eligibility
    + hybrid RAG scoring ONLY for new postings, and persists shared jobs and per-user scores.
    """
    inserted = 0
    updated = 0
    skipped_unchanged = 0
    eligible_count = 0
    needs_verification_count = 0
    filtered_out_count = 0
    new_job_ids_by_user: Dict[str, List[str]] = {}

    existing_hashes: Set[str] = set(
        (await session.execute(select(Job.external_hash))).scalars().all()
    )
    existing_canon_urls: Set[str] = {
        u
        for u in (await session.execute(select(Job.canonical_url))).scalars().all()
        if u
    }

    all_profiles = list((await session.execute(select(UserProfile))).scalars().all())
    if not all_profiles:
        all_profiles = [profile]

    for item in raw_jobs:
        ext_hash = item["external_hash"]
        canon = item.get("canonical_url") or normalize_canonical_url(
            item.get("official_pdf_url") or item.get("apply_url")
        )
        # Do not collapse distinct notifications hosted on a single generic career homepage
        has_distinct_canon = bool(canon) and not canon.endswith("/careers") and not canon.endswith("/jobs")

        if ext_hash in existing_hashes or (has_distinct_canon and canon in existing_canon_urls):
            skipped_unchanged += 1
            continue

        existing_hashes.add(ext_hash)
        if canon:
            existing_canon_urls.add(canon)

        scored = await score_job_against_profile(session, profile, item)
        emb = await llm_gateway.embed_text(
            f"{item['title']} {item['organization']} {item.get('description_raw', '')[:1200]}"
        )

        job = Job(
            external_hash=ext_hash,
            canonical_url=canon or None,
            discovery_tier=item.get("discovery_tier", "curated"),
            title=item["title"],
            organization=item["organization"],
            sector=item["sector"],
            source_platform=item["source_platform"],
            apply_url=item["apply_url"],
            official_pdf_url=item.get("official_pdf_url"),
            location=item.get("location", "India"),
            work_mode=item.get("work_mode", "HYBRID"),
            compensation_text=item.get("compensation_text"),
            description_raw=item.get("description_raw", ""),
            structured_details=item.get("structured_details", {}),
            deadline_at=item.get("deadline_at"),
            eligibility_status=scored["eligibility_status"],
            eligibility_reasoning=scored["eligibility_reasoning"],
            match_score=scored["match_score"],
            score_breakdown=scored["score_breakdown"],
            priority_score=scored["priority_score"],
            matched_skills=scored["matched_skills"],
            missing_skills=scored["missing_skills"],
            embedding=emb,
        )
        session.add(job)
        await session.flush()
        inserted += 1

        # Score new job for every registered user profile
        for p in all_profiles:
            if p.user_id:
                if p.id == profile.id:
                    session.add(UserJobScore(user_id=p.user_id, job_id=job.id, **scored))
                    user_elig = scored["eligibility_status"]
                else:
                    ujs = await upsert_user_job_score(session, p.user_id, p, job)
                    user_elig = ujs.eligibility_status
                if user_elig in {"ELIGIBLE", "LIKELY_ELIGIBLE"}:
                    new_job_ids_by_user.setdefault(p.user_id, []).append(job.id)

        if scored["eligibility_status"] == "NOT_ELIGIBLE":
            filtered_out_count += 1
        elif scored["eligibility_status"] == "NEEDS_VERIFICATION":
            needs_verification_count += 1
            eligible_count += 1
        else:
            eligible_count += 1

    await session.flush()
    return {
        "total_scanned": len(raw_jobs),
        "inserted": inserted,
        "updated": updated,
        "skipped_unchanged": skipped_unchanged,
        "eligible_new": eligible_count,
        "needs_verification_new": needs_verification_count,
        "filtered_out_new": filtered_out_count,
        "new_job_ids_by_user": new_job_ids_by_user,
    }
