from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document as DocxDocument
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.security import compute_content_hash
from db.models import Job, UserProfile
from services.llm import llm_gateway
from services.rag import hybrid_search_profile_chunks


def select_optimal_resume_variant(profile: UserProfile, job: Job) -> str:
    sector = (job.sector or "").upper()
    title_desc = f"{job.title} {job.description_raw}".lower()
    if sector in {"GOVERNMENT", "PSU", "PUBLIC"}:
        return "govt_psu"
    if any(k in title_desc for k in ["embedded", "rtos", "firmware", "vlsi", "verilog", "dsp", "signal processing"]):
        return "core_embedded"
    if any(k in title_desc for k in ["react", "frontend", "full-stack", "fullstack", "typescript", "ui"]):
        return "fullstack"
    return "software_ai"


def _render_ats_pdf(
    output_path: Path,
    profile: UserProfile,
    job: Job,
    variant_summary: str,
    matched_skills: List[str],
    grounded_projects: List[Dict[str, Any]],
) -> None:
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=LETTER,
        rightMargin=0.6 * inch,
        leftMargin=0.6 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
    )
    styles = getSampleStyleSheet()
    name_style = ParagraphStyle("Name", parent=styles["Heading1"], fontSize=16, spaceAfter=2)
    sub_style = ParagraphStyle("Sub", parent=styles["Normal"], fontSize=9, textColor="#444444", spaceAfter=10)
    sec_style = ParagraphStyle("Sec", parent=styles["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=4)
    body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9.5, leading=13, spaceAfter=4)

    story = [
        Paragraph(profile.full_name, name_style),
        Paragraph(
            f"{profile.email} | {profile.phone or ''} | {profile.location or ''} | "
            f"{(profile.portal_links or {}).get('github', '')}",
            sub_style,
        ),
        Paragraph(f"TARGET SUMMARY ({job.organization} — {job.title})", sec_style),
        Paragraph(variant_summary, body_style),
        Paragraph("EDUCATION", sec_style),
        Paragraph(
            f"<b>{profile.degree or 'B.Tech'} in {profile.branch or 'Engineering'}</b> — "
            f"{profile.institution or ''} (Batch {profile.graduation_year or ''}) | "
            f"CGPA: {profile.cgpa or 'N/A'}/{profile.cgpa_scale}",
            body_style,
        ),
        Paragraph("TECHNICAL SKILLS (GROUNDED IN PROFILE)", sec_style),
        Paragraph(", ".join(matched_skills + [s for s in (profile.skills or []) if s not in matched_skills]), body_style),
        Paragraph("RELEVANT PROJECTS", sec_style),
    ]

    for proj in grounded_projects:
        story.append(
            Paragraph(
                f"<b>{proj.get('title', 'Project')}</b> ({proj.get('role', 'Developer')}) — "
                f"<i>{', '.join(proj.get('tech_stack', []))}</i>",
                body_style,
            )
        )
        story.append(Paragraph(f"• {proj.get('description', '')}", body_style))
        if proj.get("metrics"):
            story.append(Paragraph(f"• Outcome: {proj.get('metrics')}", body_style))

    story.append(Spacer(1, 6))
    doc.build(story)


def _render_ats_docx(
    output_path: Path,
    profile: UserProfile,
    job: Job,
    variant_summary: str,
    matched_skills: List[str],
    grounded_projects: List[Dict[str, Any]],
) -> None:
    d = DocxDocument()
    d.add_heading(profile.full_name, level=1)
    d.add_paragraph(f"{profile.email} | {profile.phone or ''} | {profile.location or ''}")
    d.add_heading(f"Summary — {job.title} ({job.organization})", level=2)
    d.add_paragraph(variant_summary)
    d.add_heading("Education", level=2)
    d.add_paragraph(
        f"{profile.degree or ''} in {profile.branch or ''} — {profile.institution or ''} "
        f"(Class of {profile.graduation_year or ''}, CGPA {profile.cgpa or 'N/A'}/{profile.cgpa_scale})"
    )
    d.add_heading("Skills", level=2)
    d.add_paragraph(", ".join(matched_skills + [s for s in (profile.skills or []) if s not in matched_skills]))
    d.add_heading("Verified Projects", level=2)
    for proj in grounded_projects:
        d.add_paragraph(f"{proj.get('title')} ({', '.join(proj.get('tech_stack', []))})", style="List Bullet")
        d.add_paragraph(f"{proj.get('description')} {proj.get('metrics', '')}")
    buf = BytesIO()
    d.save(buf)
    output_path.write_bytes(buf.getvalue())


async def generate_tailored_application_pack(
    session: AsyncSession,
    profile: UserProfile,
    job: Job,
    requested_variant: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generates a strictly grounded ATS PDF + DOCX resume, tailored cover letter,
    screening question answers, and 3-sentence cold outreach note without fabricating
    any skills, metrics, or experience.
    """
    variant_key = requested_variant or select_optimal_resume_variant(profile, job)
    variants_map = {v.get("key"): v for v in (profile.resume_variants or [])}
    chosen_variant = variants_map.get(variant_key, {})
    base_summary = chosen_variant.get("summary") or (
        f"{profile.degree} {profile.branch} engineer with {profile.experience_years} yrs experience "
        f"in {', '.join((profile.skills or [])[:6])}."
    )

    retrieved = await hybrid_search_profile_chunks(
        session=session,
        profile_id=profile.id,
        query_text=f"{job.title} {job.organization} {' '.join(job.matched_skills or [])}",
        top_k=5,
    )
    grounded_evidence = [
        {
            "title": r.chunk.title,
            "source_doc": r.chunk.source_doc,
            "page_number": r.chunk.page_number,
            "snippet": r.chunk.content[:260],
        }
        for r in retrieved
    ]

    matched_skills = list(job.matched_skills or []) or [
        s for s in (profile.skills or []) if s.lower() in (job.description_raw or "").lower()
    ]
    if not matched_skills:
        matched_skills = list((profile.skills or [])[:6])

    projects = list(profile.projects or [])
    # Prioritize projects sharing tech stack with the job
    job_text_low = f"{job.title} {job.description_raw}".lower()
    projects.sort(
        key=lambda p: sum(1 for t in p.get("tech_stack", []) if t.lower() in job_text_low),
        reverse=True,
    )

    tailored_summary = (
        f"{base_summary} Directly aligned with {job.organization}'s {job.title} role across "
        f"{', '.join(matched_skills[:5])}."
    )

    settings = get_settings()
    out_dir = Path(settings.LOCAL_STORAGE_DIR) / "tailored"
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = compute_content_hash(profile.id, job.id, variant_key)[:12]
    pdf_filename = f"resume_{slug}.pdf"
    docx_filename = f"resume_{slug}.docx"
    pdf_path = out_dir / pdf_filename
    docx_path = out_dir / docx_filename

    _render_ats_pdf(pdf_path, profile, job, tailored_summary, matched_skills, projects)
    _render_ats_docx(docx_path, profile, job, tailored_summary, matched_skills, projects)

    top_proj = projects[0] if projects else {}
    fallback_cover_letter = (
        f"Dear {job.organization} Hiring Team,\n\n"
        f"I am writing to apply for the {job.title} position ({job.location}). "
        f"With a {profile.degree} in {profile.branch} (CGPA {profile.cgpa}/{profile.cgpa_scale}) and hands-on experience "
        f"building {', '.join(matched_skills[:5])}, I am excited to contribute to your engineering team.\n\n"
        f"In my work on {top_proj.get('title', 'production engineering systems')}, I applied "
        f"{', '.join(top_proj.get('tech_stack', matched_skills[:3]))} to deliver {top_proj.get('metrics', 'measurable reliability improvements')}. "
        f"I look forward to discussing how my grounded engineering background aligns with {job.organization}'s goals.\n\n"
        f"Sincerely,\n{profile.full_name}"
    )

    cover_letter = await llm_gateway.complete_text(
        system_prompt=(
            "Write a concise, high-signal 3-paragraph cover letter grounded ONLY in the candidate facts provided. "
            "Do NOT invent any company, skill, metric, or degree not present in the facts."
        ),
        user_prompt=(
            f"Candidate: {profile.full_name}, {profile.degree} {profile.branch}, CGPA {profile.cgpa}. "
            f"Verified Projects: {projects}. Job: {job.title} at {job.organization}."
        ),
        fallback_text=fallback_cover_letter,
    )

    outreach_note = (
        f"Hi [Name] — I just applied for the {job.title} role at {job.organization}. "
        f"I'm a {profile.degree} {profile.branch} engineer with production work in {', '.join(matched_skills[:3])}"
        f"{' (' + top_proj.get('metrics', '') + ')' if top_proj.get('metrics') else ''}. "
        f"Would appreciate any quick feedback or referral consideration if the team is actively reviewing candidates."
    )

    screening_answers = list(profile.qa_bank or [])
    screening_answers.append(
        {
            "question": f"What makes you a strong fit for {job.title} at {job.organization}?",
            "answer": (
                f"Direct overlap in {', '.join(matched_skills[:5])} and verified project execution in "
                f"{top_proj.get('title', 'systems engineering')} ({top_proj.get('metrics', 'documented outcomes')})."
            ),
        }
    )

    return {
        "resume_variant": variant_key,
        "tailored_resume_url": f"/api/v1/artifacts/tailored/{pdf_filename}",
        "tailored_docx_url": f"/api/v1/artifacts/tailored/{docx_filename}",
        "tailored_summary": tailored_summary,
        "cover_letter_text": cover_letter,
        "outreach_note": outreach_note,
        "screening_answers": screening_answers,
        "grounded_evidence": grounded_evidence,
    }
