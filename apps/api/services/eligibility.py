from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Job, UserJobScore, UserProfile
from services.rag import hybrid_search_profile_chunks

DEGREE_EQUIVALENTS = {
    "b.tech": {"b.tech", "btech", "b.e", "b.e.", "be", "bachelor of technology", "bachelor of engineering"},
    "b.e.": {"b.tech", "btech", "b.e", "b.e.", "be", "bachelor of technology", "bachelor of engineering"},
    "m.tech": {"m.tech", "mtech", "m.e", "m.e.", "ms", "m.s.", "master of technology"},
    "m.sc": {"m.sc", "msc", "master of science"},
}

AGE_RELAXATION_YEARS = {
    "GENERAL": 0,
    "EWS": 0,
    "OBC": 3,
    "OBC-NCL": 3,
    "SC": 5,
    "ST": 5,
}


def _compute_age_years(dob_str: Optional[str]) -> Optional[float]:
    if not dob_str:
        return None
    try:
        dob = date.fromisoformat(dob_str[:10])
        today = date.today()
        return round((today - dob).days / 365.2425, 2)
    except ValueError:
        return None


def _normalize_degree(val: Optional[str]) -> str:
    return (val or "").strip().lower().replace(" ", "")


def _degree_matches(user_degree: Optional[str], required_degrees: List[str]) -> Tuple[Optional[bool], str]:
    if not required_degrees:
        return True, "No explicit degree restriction listed; general engineering/technical fit."
    if not user_degree:
        return None, f"JD requires {', '.join(required_degrees)}, but user degree is not filled."
    u_norm = _normalize_degree(user_degree)
    u_set = DEGREE_EQUIVALENTS.get(u_norm, {u_norm})
    req_norms = {_normalize_degree(r) for r in required_degrees}
    if any(r in u_set or u_norm in DEGREE_EQUIVALENTS.get(r, {r}) for r in req_norms):
        return True, f"User degree ({user_degree}) satisfies required ({', '.join(required_degrees)})."
    return False, f"User degree ({user_degree}) does not match required ({', '.join(required_degrees)})."


def _branch_matches(
    user_branch: Optional[str],
    user_aliases: List[str],
    required_branches: List[str],
) -> Tuple[Optional[bool], str]:
    if not required_branches:
        return True, "Open across engineering/software disciplines."
    if not user_branch:
        return None, f"JD specifies branch ({', '.join(required_branches)}), user branch missing."
    haystack = " ".join([user_branch] + list(user_aliases or [])).lower()
    for req in required_branches:
        r_low = req.lower()
        if r_low in haystack or any(tok in haystack for tok in r_low.split() if len(tok) > 2):
            return True, f"User branch '{user_branch}' (aliases: {', '.join(user_aliases or [])}) matches '{req}'."
    return False, f"Required branches ({', '.join(required_branches)}) exclude '{user_branch}'."


def evaluate_rule_based_eligibility(profile: UserProfile, job_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic rule-based eligibility engine with line-by-line evidence comparing
    JD / notification requirements against user_profile facts.
    """
    details = job_data.get("structured_details") or {}
    evidence: List[Dict[str, Any]] = []
    hard_fail = False
    needs_verification = False

    pdf_unreadable = bool(details.get("pdf_unreadable") or details.get("pdf_needs_deep_scan"))
    if pdf_unreadable:
        needs_verification = True
        evidence.append(
            {
                "criterion": "Official PDF Readability",
                "passed": None,
                "detail": "Official PDF text is unreadable/scanned or incomplete; run Deep-Scan Official PDF to verify constraints.",
            }
        )

    # 1. Degree check
    req_degrees = details.get("required_degrees") or []
    deg_ok, deg_msg = _degree_matches(profile.degree, req_degrees)
    if pdf_unreadable and deg_ok is False:
        deg_ok = None
        deg_msg = f"Unreadable PDF fallback: could not confirm degree restriction ({', '.join(req_degrees)})."
    evidence.append({"criterion": "Degree", "passed": deg_ok, "detail": deg_msg})
    if deg_ok is False:
        hard_fail = True
    elif deg_ok is None:
        needs_verification = True

    # 2. Branch check
    req_branches = details.get("required_branches") or []
    br_ok, br_msg = _branch_matches(profile.branch, profile.branch_aliases or [], req_branches)
    if pdf_unreadable and br_ok is False:
        br_ok = None
        br_msg = f"Unreadable PDF fallback: could not confirm branch restriction ({', '.join(req_branches)})."
    evidence.append({"criterion": "Branch / Discipline", "passed": br_ok, "detail": br_msg})
    if br_ok is False:
        hard_fail = True
    elif br_ok is None:
        needs_verification = True

    # 3. CGPA check
    min_cgpa = details.get("min_cgpa")
    if min_cgpa is not None:
        if profile.cgpa is None:
            needs_verification = True
            evidence.append(
                {
                    "criterion": "Minimum CGPA",
                    "passed": None,
                    "detail": f"Requires >= {min_cgpa}, user CGPA not provided.",
                }
            )
        elif profile.cgpa >= float(min_cgpa):
            evidence.append(
                {
                    "criterion": "Minimum CGPA",
                    "passed": True,
                    "detail": f"User CGPA {profile.cgpa}/{profile.cgpa_scale} meets minimum {min_cgpa}.",
                }
            )
        else:
            hard_fail = True
            evidence.append(
                {
                    "criterion": "Minimum CGPA",
                    "passed": False,
                    "detail": f"User CGPA {profile.cgpa} is below minimum {min_cgpa}.",
                }
            )

    # 4. Graduation year check
    allowed_years = details.get("allowed_grad_years") or []
    if allowed_years:
        if profile.graduation_year is None:
            needs_verification = True
            evidence.append(
                {
                    "criterion": "Graduation Batch",
                    "passed": None,
                    "detail": f"Batch restriction {allowed_years}, user graduation year missing.",
                }
            )
        elif profile.graduation_year in [int(y) for y in allowed_years]:
            evidence.append(
                {
                    "criterion": "Graduation Batch",
                    "passed": True,
                    "detail": f"Graduation year {profile.graduation_year} is within allowed {allowed_years}.",
                }
            )
        else:
            hard_fail = True
            evidence.append(
                {
                    "criterion": "Graduation Batch",
                    "passed": False,
                    "detail": f"Graduation year {profile.graduation_year} outside allowed {allowed_years}.",
                }
            )

    # 5. Experience check
    min_yoe = details.get("min_experience_years")
    max_yoe = details.get("max_experience_years")
    if min_yoe is not None or max_yoe is not None:
        yoe = float(profile.experience_years or 0.0)
        lo = float(min_yoe or 0.0)
        hi = float(max_yoe) if max_yoe is not None else 99.0
        if lo <= yoe <= hi:
            evidence.append(
                {
                    "criterion": "Experience",
                    "passed": True,
                    "detail": f"User experience ({yoe} yrs) fits required range ({lo}–{hi if max_yoe is not None else '+'} yrs).",
                }
            )
        elif abs(yoe - lo) <= 0.5 and yoe < lo:
            needs_verification = True
            evidence.append(
                {
                    "criterion": "Experience",
                    "passed": None,
                    "detail": f"User has {yoe} yrs vs preferred {lo} yrs (borderline; internship/project overlap may qualify).",
                }
            )
        else:
            hard_fail = True
            evidence.append(
                {
                    "criterion": "Experience",
                    "passed": False,
                    "detail": f"User experience ({yoe} yrs) outside required ({lo}–{hi if max_yoe is not None else '+'} yrs).",
                }
            )

    # 6. Age limit + Category/PwD relaxation (Govt/PSU)
    base_age_limit = details.get("age_limit")
    if base_age_limit is not None:
        age = _compute_age_years(profile.date_of_birth)
        cat = (profile.category or "GENERAL").upper()
        relaxation = AGE_RELAXATION_YEARS.get(cat, 0) + (10 if profile.pwd_status else 0)
        effective_limit = float(base_age_limit) + relaxation
        if age is None:
            needs_verification = True
            evidence.append(
                {
                    "criterion": "Age Limit",
                    "passed": None,
                    "detail": f"Max age {base_age_limit} (+{relaxation} yrs {cat}/PwD relaxation = {effective_limit}), DOB missing.",
                }
            )
        elif age <= effective_limit:
            evidence.append(
                {
                    "criterion": "Age Limit",
                    "passed": True,
                    "detail": f"Candidate age {age} yrs <= effective limit {effective_limit} yrs (base {base_age_limit} + {relaxation} relaxation).",
                }
            )
        else:
            hard_fail = True
            evidence.append(
                {
                    "criterion": "Age Limit",
                    "passed": False,
                    "detail": f"Candidate age {age} yrs exceeds effective limit {effective_limit} yrs.",
                }
            )

    # 7. Mandatory Exams (GATE, etc.)
    mandatory_exams = details.get("mandatory_exams") or []
    for exam_req in mandatory_exams:
        exam_upper = str(exam_req).upper()
        if "GATE" in exam_upper:
            gate = (profile.exam_scores or {}).get("GATE")
            if pdf_unreadable:
                needs_verification = True
                evidence.append(
                    {
                        "criterion": "Mandatory Exam",
                        "passed": None,
                        "detail": f"Notification mentions {exam_req}, but PDF needs deep verification before marking ineligible.",
                    }
                )
            elif not gate or not gate.get("qualified"):
                hard_fail = True
                evidence.append(
                    {
                        "criterion": "Mandatory Exam",
                        "passed": False,
                        "detail": f"Requires {exam_req}; no qualified GATE score in profile.",
                    }
                )
            else:
                paper = str(gate.get("paper", "")).upper()
                # Check if specific papers are listed in parentheses e.g. GATE (EC, CS)
                if "(" in exam_upper and ")" in exam_upper:
                    allowed_papers = [
                        p.strip()
                        for p in exam_upper.split("(", 1)[1].split(")", 1)[0].split(",")
                        if p.strip()
                    ]
                    if allowed_papers and paper not in allowed_papers:
                        hard_fail = True
                        evidence.append(
                            {
                                "criterion": "Mandatory Exam",
                                "passed": False,
                                "detail": f"Requires {exam_req}, user qualified in GATE {paper}.",
                            }
                        )
                        continue
                evidence.append(
                    {
                        "criterion": "Mandatory Exam",
                        "passed": True,
                        "detail": f"GATE {paper} qualified (Score: {gate.get('score')}, AIR: {gate.get('all_india_rank', 'N/A')}).",
                    }
                )

    if (
        job_data.get("sector") in {"GOVERNMENT", "PSU", "PUBLIC"}
        and not req_degrees
        and not req_branches
        and min_cgpa is None
        and base_age_limit is None
        and not mandatory_exams
        and not pdf_unreadable
    ):
        needs_verification = True
        evidence.append(
            {
                "criterion": "Notification Criteria Extraction",
                "passed": None,
                "detail": "Structured criteria missing from summary; verify or Deep-Scan official PDF.",
            }
        )

    if profile.verification_status != "verified" and not hard_fail:
        evidence.append(
            {
                "criterion": "Profile Verification",
                "passed": True,
                "detail": "Profile facts loaded from seed/documents (confirm in Profile Vault to lock).",
            }
        )

    if hard_fail:
        status = "NOT_ELIGIBLE"
    elif needs_verification:
        status = "NEEDS_VERIFICATION" if any(e["passed"] is None for e in evidence) else "LIKELY_ELIGIBLE"
    else:
        status = "ELIGIBLE"

    return {"eligibility_status": status, "eligibility_reasoning": evidence}


async def score_job_against_profile(
    session: AsyncSession,
    profile: UserProfile,
    job_data: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Combines rule-based eligibility with weighted deterministic + hybrid RAG sub-scores (0-100):
    - Skills (40)
    - Projects via hybrid pgvector + keyword retrieval (25)
    - Education (15)
    - Role Fit (12)
    - Location / Work Mode (8)
    """
    elig = evaluate_rule_based_eligibility(profile, job_data)

    details = job_data.get("structured_details") or {}
    req_skills = [str(s) for s in (details.get("required_skills") or [])]
    desc_lower = (job_data.get("description_raw") or "").lower()
    user_skills_lower = {s.lower(): s for s in (profile.skills or [])}

    if not req_skills:
        # Infer required skills from description against user & common stack
        candidate_terms = list(user_skills_lower.values()) + [
            "Python", "TypeScript", "FastAPI", "React", "PostgreSQL", "Docker", "Kubernetes",
            "PyTorch", "C++", "Embedded C", "FreeRTOS", "Verilog", "VLSI", "Signal Processing", "Redis",
        ]
        seen = set()
        for term in candidate_terms:
            if term.lower() in desc_lower and term.lower() not in seen:
                req_skills.append(term)
                seen.add(term.lower())

    matched_skills = [s for s in req_skills if s.lower() in user_skills_lower]
    missing_skills = [s for s in req_skills if s.lower() not in user_skills_lower]

    skill_ratio = (len(matched_skills) / max(1, len(req_skills))) if req_skills else 0.75
    skills_score = round(min(40.0, skill_ratio * 40.0), 1)

    # Hybrid RAG project alignment
    rag_query = f"{job_data.get('title', '')} {job_data.get('organization', '')} {' '.join(req_skills)} {job_data.get('description_raw', '')[:600]}"
    retrieved = await hybrid_search_profile_chunks(
        session=session,
        profile_id=profile.id,
        query_text=rag_query,
        top_k=4,
    )
    avg_rag = sum(r.hybrid_score for r in retrieved) / max(1, len(retrieved))
    projects_score = round(min(25.0, max(8.0, avg_rag * 36.0)), 1)

    # Education sub-score
    edu_passed = sum(
        1 for item in elig["eligibility_reasoning"]
        if item["criterion"] in {"Degree", "Branch / Discipline", "Minimum CGPA"} and item["passed"] is True
    )
    edu_total = max(
        1,
        sum(
            1 for item in elig["eligibility_reasoning"]
            if item["criterion"] in {"Degree", "Branch / Discipline", "Minimum CGPA"}
        ),
    )
    education_score = round((edu_passed / edu_total) * 15.0, 1)

    # Role Fit sub-score
    title_low = (job_data.get("title") or "").lower()
    target_roles = [r.lower() for r in (profile.target_roles or [])]
    role_overlap = any(
        any(w in title_low for w in role.split() if len(w) > 2)
        for role in target_roles
    )
    role_fit_score = 12.0 if role_overlap else 7.5

    # Location / Mode sub-score
    job_loc = (job_data.get("location") or "").lower()
    job_mode = (job_data.get("work_mode") or "HYBRID").upper()
    pref_locs = [l.lower() for l in (profile.preferred_locations or [])]
    pref_modes = [m.upper() for m in (profile.work_modes or ["ONSITE", "HYBRID", "REMOTE"])]
    loc_match = any(l in job_loc for l in pref_locs) or "india" in job_loc or job_mode == "REMOTE"
    mode_match = job_mode in pref_modes
    location_score = 8.0 if (loc_match and mode_match) else (5.0 if (loc_match or mode_match) else 2.5)

    total_score = round(min(100.0, skills_score + projects_score + education_score + role_fit_score + location_score), 1)

    # Priority score combines eligibility, match score, and deadline urgency
    elig_bonus = {"ELIGIBLE": 20.0, "LIKELY_ELIGIBLE": 12.0, "NEEDS_VERIFICATION": 5.0, "NOT_ELIGIBLE": -50.0}[
        elig["eligibility_status"]
    ]
    urgency_bonus = 0.0
    deadline_at: Optional[datetime] = job_data.get("deadline_at")
    if deadline_at:
        if deadline_at.tzinfo is None:
            deadline_at = deadline_at.replace(tzinfo=timezone.utc)
        days_left = (deadline_at - datetime.now(timezone.utc)).total_seconds() / 86400.0
        if 0 <= days_left <= 7:
            urgency_bonus = 15.0
        elif 7 < days_left <= 21:
            urgency_bonus = 8.0
    priority_score = round(total_score + elig_bonus + urgency_bonus, 1)

    return {
        "eligibility_status": elig["eligibility_status"],
        "eligibility_reasoning": elig["eligibility_reasoning"],
        "match_score": total_score,
        "score_breakdown": {
            "skills": skills_score,
            "projects": projects_score,
            "education": education_score,
            "role_fit": role_fit_score,
            "location_mode": location_score,
        },
        "priority_score": priority_score,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }


async def upsert_user_job_score(
    session: AsyncSession,
    user_id: str,
    profile: UserProfile,
    job: Job,
) -> UserJobScore:
    scored = await score_job_against_profile(
        session,
        profile,
        {
            "title": job.title,
            "organization": job.organization,
            "location": job.location,
            "work_mode": job.work_mode,
            "description_raw": job.description_raw,
            "structured_details": job.structured_details or {},
            "deadline_at": job.deadline_at,
        },
    )
    row = (
        await session.execute(
            select(UserJobScore).where(
                UserJobScore.user_id == user_id,
                UserJobScore.job_id == job.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = UserJobScore(user_id=user_id, job_id=job.id, **scored)
        session.add(row)
    else:
        for k, v in scored.items():
            setattr(row, k, v)
    return row


async def sync_user_job_scores(
    session: AsyncSession,
    user_id: str,
    profile: UserProfile,
    force_recompute: bool = False,
) -> int:
    jobs = list((await session.execute(select(Job))).scalars().all())
    existing_scores = list(
        (await session.execute(select(UserJobScore).where(UserJobScore.user_id == user_id))).scalars().all()
    )
    existing_by_job = {s.job_id: s for s in existing_scores}

    count = 0
    for job in jobs:
        if not force_recompute and job.id in existing_by_job:
            continue
        await upsert_user_job_score(session, user_id, profile, job)
        count += 1
    await session.flush()
    return count
