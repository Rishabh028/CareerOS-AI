from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF
from docx import Document as DocxDocument
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth import hash_password
from core.config import get_settings
from core.security import compute_content_hash, sanitize_untrusted_text
from db.models import ProfileChunk, ProfileDocument, User, UserProfile
from services.llm import llm_gateway

KNOWN_SKILLS = [
    "Python", "TypeScript", "JavaScript", "FastAPI", "React", "Next.js",
    "PostgreSQL", "pgvector", "Docker", "Kubernetes", "PyTorch", "TensorFlow",
    "C++", "C", "Embedded C", "FreeRTOS", "RTOS", "Verilog", "VHDL", "VLSI",
    "Signal Processing", "DSP", "STM32", "ARM", "Linux", "Redis", "Celery",
    "LangGraph", "LangChain", "SQL", "AWS", "GCP", "Go", "Rust", "Java",
    "REST APIs", "GraphQL", "Tailwind CSS", "System Design", "DSA",
]


def extract_pages_from_bytes(filename: str, content: bytes) -> List[Tuple[int, str]]:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        pages: List[Tuple[int, str]] = []
        with fitz.open(stream=content, filetype="pdf") as doc:
            for idx, page in enumerate(doc, start=1):
                txt = sanitize_untrusted_text(page.get_text("text"))
                if txt:
                    pages.append((idx, txt))
        return pages or [(1, "")]
    if lower.endswith(".docx"):
        from io import BytesIO
        docx = DocxDocument(BytesIO(content))
        lines = [p.text.strip() for p in docx.paragraphs if p.text.strip()]
        for table in docx.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        joined = sanitize_untrusted_text("\n".join(lines))
        return [(1, joined)]
    # Fallback plain text / markdown
    return [(1, sanitize_untrusted_text(content.decode("utf-8", errors="ignore")))]


def extract_structured_facts_from_pages(
    pages: List[Tuple[int, str]], filename: str
) -> Dict[str, Any]:
    """
    Deterministic regex + provenance extractor for resumes, transcripts, and certificates.
    Every extracted fact carries document + page provenance.
    """
    full_text = "\n".join(text for _, text in pages)
    facts: Dict[str, Any] = {
        "skills": [],
        "cgpa": None,
        "graduation_year": None,
        "degree": None,
        "branch": None,
        "gate_score": None,
        "provenance": {},
    }

    for page_num, text in pages:
        for skill in KNOWN_SKILLS:
            pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(skill)}(?![A-Za-z0-9])", re.IGNORECASE)
            if pattern.search(text) and skill not in facts["skills"]:
                facts["skills"].append(skill)
                facts["provenance"][f"skill:{skill}"] = {"doc": filename, "page": page_num}

        if facts["cgpa"] is None:
            m_cgpa = re.search(r"(?i)(?:cgpa|gpa)\s*[:\-]?\s*(\d\.\d{1,2})(?:\s*/\s*10(?:\.0)?)?", text)
            if m_cgpa:
                facts["cgpa"] = float(m_cgpa.group(1))
                facts["provenance"]["cgpa"] = {"doc": filename, "page": page_num}

        if facts["graduation_year"] is None:
            m_grad = re.search(r"(?i)(?:graduat(?:ion|ed)|batch|class of|202\d)\D*(20[12]\d)", text)
            if m_grad:
                facts["graduation_year"] = int(m_grad.group(1))
                facts["provenance"]["graduation_year"] = {"doc": filename, "page": page_num}

        if facts["degree"] is None:
            m_deg = re.search(r"\b(B\.?Tech|B\.?E\.?|M\.?Tech|M\.?S\.?|B\.?Sc|Ph\.?D)\b", text)
            if m_deg:
                facts["degree"] = m_deg.group(1).replace("..", ".")
                facts["provenance"]["degree"] = {"doc": filename, "page": page_num}

        if facts["branch"] is None:
            m_branch = re.search(
                r"(?i)(Electronics and Communication Engineering|Computer Science(?: and Engineering)?|Electrical Engineering|Information Technology|Mechanical Engineering)",
                text,
            )
            if m_branch:
                facts["branch"] = m_branch.group(1)
                facts["provenance"]["branch"] = {"doc": filename, "page": page_num}

        if facts["gate_score"] is None:
            m_gate = re.search(r"(?i)GATE(?:\s*\(?([A-Z]{2})\)?)?\s*(?:score|marks)?\s*[:\-]?\s*(\d{3,4})", text)
            if m_gate:
                facts["gate_score"] = {
                    "paper": m_gate.group(1) or "EC",
                    "score": int(m_gate.group(2)),
                    "qualified": True,
                }
                facts["provenance"]["gate_score"] = {"doc": filename, "page": page_num}

    if not facts["skills"] and full_text:
        facts["provenance"]["raw_document"] = {"doc": filename, "page": 1}
    return facts


def chunk_page_text(text: str, max_chars: int = 750) -> List[str]:
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    if not paragraphs:
        paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
    chunks: List[str] = []
    buf = ""
    for para in paragraphs:
        if len(buf) + len(para) + 1 <= max_chars:
            buf = f"{buf}\n{para}".strip()
        else:
            if buf:
                chunks.append(buf)
            buf = para[:max_chars]
    if buf:
        chunks.append(buf)
    return chunks or ([text[:max_chars]] if text else [])


async def rebuild_profile_chunks(session: AsyncSession, profile: UserProfile) -> int:
    """Re-indexes structured profile projects, resume variants, skills, and Q&A bank into pgvector chunks."""
    await session.execute(
        delete(ProfileChunk).where(
            ProfileChunk.profile_id == profile.id,
            ProfileChunk.chunk_type.in_(["profile_summary", "project", "qa", "resume_variant"]),
        )
    )

    items: List[Dict[str, Any]] = []
    verified_flag = profile.verification_status == "verified"

    edu_text = (
        f"Candidate: {profile.full_name}. Education: {profile.degree} in {profile.branch} "
        f"({profile.institution}), CGPA {profile.cgpa}/{profile.cgpa_scale}, "
        f"Graduation Year: {profile.graduation_year}. Experience: {profile.experience_years} years. "
        f"Skills: {', '.join(profile.skills or [])}. "
        f"Exam Scores: {json.dumps(profile.exam_scores or {})}."
    )
    items.append(
        {
            "chunk_type": "profile_summary",
            "title": "Core Candidate Profile & Education",
            "content": edu_text,
            "source_doc": "user_profile",
            "page_number": 1,
            "verified": verified_flag,
            "metadata_json": {"section": "education_and_skills"},
        }
    )

    for variant in profile.resume_variants or []:
        items.append(
            {
                "chunk_type": "resume_variant",
                "title": f"Resume Variant: {variant.get('label', variant.get('key', 'general'))}",
                "content": variant.get("summary", ""),
                "source_doc": "user_profile",
                "page_number": 1,
                "verified": verified_flag,
                "metadata_json": {"variant_key": variant.get("key")},
            }
        )

    for proj in profile.projects or []:
        content = (
            f"Project: {proj.get('title')} ({proj.get('role', 'Developer')}). "
            f"Tech stack: {', '.join(proj.get('tech_stack', []))}. "
            f"Details: {proj.get('description', '')} "
            f"Verified Metrics: {proj.get('metrics', '')}"
        )
        items.append(
            {
                "chunk_type": "project",
                "title": proj.get("title", "Project"),
                "content": content,
                "source_doc": proj.get("source_doc", "user_profile"),
                "page_number": int(proj.get("page_number", 1)),
                "verified": verified_flag,
                "metadata_json": {"tech_stack": proj.get("tech_stack", [])},
            }
        )

    for qa in profile.qa_bank or []:
        items.append(
            {
                "chunk_type": "qa",
                "title": qa.get("question", "Screening Q&A"),
                "content": f"Q: {qa.get('question', '')}\nA: {qa.get('answer', '')}",
                "source_doc": "qa_bank",
                "page_number": 1,
                "verified": verified_flag,
                "metadata_json": {"question": qa.get("question", "")},
            }
        )

    for item in items:
        emb = await llm_gateway.embed_text(f"{item['title']}\n{item['content']}")
        session.add(
            ProfileChunk(
                profile_id=profile.id,
                chunk_type=item["chunk_type"],
                title=item["title"],
                content=item["content"],
                source_doc=item["source_doc"],
                page_number=item["page_number"],
                verified=item["verified"],
                metadata_json=item["metadata_json"],
                embedding=emb,
            )
        )

    await session.flush()
    return len(items)


async def ingest_uploaded_document(
    session: AsyncSession,
    profile: UserProfile,
    filename: str,
    doc_type: str,
    content: bytes,
) -> Dict[str, Any]:
    settings = get_settings()
    storage_dir = Path(settings.LOCAL_STORAGE_DIR) / "uploads"
    storage_dir.mkdir(parents=True, exist_ok=True)
    file_hash = compute_content_hash(filename, str(len(content)), content[:4096].hex())
    target_path = storage_dir / f"{file_hash[:16]}_{Path(filename).name}"
    target_path.write_bytes(content)

    pages = extract_pages_from_bytes(filename, content)
    facts = extract_structured_facts_from_pages(pages, filename)

    doc_row = ProfileDocument(
        profile_id=profile.id,
        filename=filename,
        doc_type=doc_type,
        content_hash=file_hash,
        storage_path=str(target_path),
        page_count=len(pages),
        extracted_facts=facts,
    )
    session.add(doc_row)

    # Create RAG chunks with document + page provenance
    chunk_count = 0
    for page_num, page_text in pages:
        for idx, chunk_text in enumerate(chunk_page_text(page_text), start=1):
            emb = await llm_gateway.embed_text(chunk_text)
            session.add(
                ProfileChunk(
                    profile_id=profile.id,
                    chunk_type=doc_type,
                    title=f"{filename} (p.{page_num} #{idx})",
                    content=chunk_text,
                    source_doc=filename,
                    page_number=page_num,
                    verified=False,
                    metadata_json={"document_id": doc_row.id, "page": page_num},
                    embedding=emb,
                )
            )
            chunk_count += 1

    # Never silently overwrite verified user facts; only append new skills or fill missing unverified fields
    is_verified = profile.verification_status == "verified"
    provenance = dict(profile.fact_provenance or {})
    existing_skills = list(profile.skills or [])
    added_skills: List[str] = []
    for sk in facts.get("skills", []):
        if sk not in existing_skills:
            existing_skills.append(sk)
            added_skills.append(sk)
            provenance[f"skill:{sk}"] = facts["provenance"].get(f"skill:{sk}", {"doc": filename, "page": 1})
    profile.skills = existing_skills

    if not is_verified:
        if profile.cgpa is None and facts.get("cgpa") is not None:
            profile.cgpa = facts["cgpa"]
            provenance["cgpa"] = facts["provenance"].get("cgpa")
        if profile.graduation_year is None and facts.get("graduation_year") is not None:
            profile.graduation_year = facts["graduation_year"]
            provenance["graduation_year"] = facts["provenance"].get("graduation_year")
        if not profile.degree and facts.get("degree"):
            profile.degree = facts["degree"]
            provenance["degree"] = facts["provenance"].get("degree")
        if not profile.branch and facts.get("branch"):
            profile.branch = facts["branch"]
            provenance["branch"] = facts["provenance"].get("branch")

    profile.fact_provenance = provenance
    await session.flush()

    return {
        "document_id": doc_row.id,
        "filename": filename,
        "page_count": len(pages),
        "chunks_created": chunk_count,
        "extracted_facts": facts,
        "added_skills": added_skills,
        "protected_verified_facts": is_verified,
    }


async def get_or_create_user_profile(session: AsyncSession, user: User) -> UserProfile:
    result = await session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    existing = result.scalar_one_or_none()
    if existing is not None:
        return existing

    profile = UserProfile(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        nationality="Indian",
        category="GENERAL",
        pwd_status=False,
        cgpa_scale=10.0,
        experience_years=0.0,
        skills=[],
        target_roles=[],
        preferred_locations=["Bengaluru", "Hyderabad", "Pune", "Delhi NCR", "Remote"],
        work_modes=["ONSITE", "HYBRID", "REMOTE"],
        resume_variants=[
            {"key": "software_ai", "label": "Software & AI Systems", "summary": ""},
            {"key": "fullstack", "label": "Full-Stack Product", "summary": ""},
            {"key": "core_embedded", "label": "Core Electronics & Embedded", "summary": ""},
            {"key": "govt_psu", "label": "Govt & PSU Engineering", "summary": ""},
        ],
        projects=[],
        qa_bank=[],
        verification_status="unverified",
        fact_provenance={"account": {"doc": "registration", "page": 1, "verified": False}},
    )
    session.add(profile)
    await session.flush()
    await rebuild_profile_chunks(session, profile)
    return profile


async def ensure_seed_profile(session: AsyncSession) -> UserProfile:
    result = await session.execute(select(UserProfile).order_by(UserProfile.created_at.asc()).limit(1))
    existing = result.scalar_one_or_none()
    if existing is not None:
        if existing.user_id is None:
            user = (await session.execute(select(User).limit(1))).scalar_one_or_none()
            if user is None:
                user = User(
                    email=existing.email,
                    full_name=existing.full_name,
                    password_hash=hash_password("careeros-local-demo"),
                    role="admin",
                )
                session.add(user)
                await session.flush()
            existing.user_id = user.id
            await session.flush()
        return existing

    settings = get_settings()
    seed_path = Path(settings.SEED_PROFILE_PATH)
    if seed_path.exists():
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
    else:
        seed = {
            "full_name": "CareerOS Candidate",
            "email": "candidate@example.com",
            "category": "GENERAL",
            "education": {"degree": "B.Tech", "branch": "Computer Science", "cgpa": 8.0, "graduation_year": 2024},
            "skills": ["Python", "FastAPI", "React", "PostgreSQL"],
        }

    seed_email = seed.get("email", "candidate@example.com")
    seed_user = (await session.execute(select(User).where(User.email == seed_email))).scalar_one_or_none()
    if seed_user is None:
        seed_user = User(
            email=seed_email,
            full_name=seed.get("full_name", "Candidate"),
            password_hash=hash_password("careeros-local-demo"),
            role="admin",
        )
        session.add(seed_user)
        await session.flush()

    edu = seed.get("education", {})
    profile = UserProfile(
        user_id=seed_user.id,
        full_name=seed.get("full_name", "Candidate"),
        email=seed.get("email", "candidate@example.com"),
        phone=seed.get("phone"),
        location=seed.get("location"),
        date_of_birth=seed.get("date_of_birth"),
        nationality=seed.get("nationality", "Indian"),
        category=seed.get("category", "GENERAL"),
        pwd_status=bool(seed.get("pwd_status", False)),
        degree=edu.get("degree"),
        branch=edu.get("branch"),
        branch_aliases=edu.get("branch_aliases", []),
        institution=edu.get("institution"),
        cgpa=edu.get("cgpa"),
        cgpa_scale=float(edu.get("cgpa_scale", 10.0)),
        graduation_year=edu.get("graduation_year"),
        experience_years=float(seed.get("experience_years", 0.0)),
        exam_scores=seed.get("exam_scores", {}),
        skills=seed.get("skills", []),
        target_roles=seed.get("target_roles", []),
        preferred_locations=seed.get("preferred_locations", []),
        work_modes=seed.get("work_modes", ["ONSITE", "HYBRID", "REMOTE"]),
        expected_ctc_lpa=seed.get("expected_ctc_lpa"),
        portal_links=seed.get("portal_links", {}),
        resume_variants=seed.get("resume_variants", []),
        projects=seed.get("projects", []),
        qa_bank=seed.get("qa_bank", []),
        verification_status="unverified",
        fact_provenance={"seed": {"doc": "profile.seed.json", "page": 1, "verified": False}},
    )
    session.add(profile)
    await session.flush()
    await rebuild_profile_chunks(session, profile)
    return profile
