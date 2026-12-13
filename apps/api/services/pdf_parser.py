from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import fitz  # PyMuPDF

from core.security import sanitize_untrusted_text
from services.llm import llm_gateway


def parse_govt_psu_pdf_text(raw_text: str, official_pdf_url: Optional[str] = None) -> Dict[str, Any]:
    """
    Deterministic parser for dense Govt/PSU recruitment notification PDFs.
    Extracts Advertisement No., Post, Branch-wise Vacancies, Age Limit, Pay Level,
    Exam Pattern, Fee, Opening/Closing Dates, and Eligibility constraints.
    """
    text = sanitize_untrusted_text(raw_text, max_chars=40000)

    advt_match = re.search(
        r"(?i)(?:Advt\.?\s*No\.?|Advertisement\s*No\.?|Notification\s*No\.?)\s*[:\-]?\s*([A-Z0-9/\-._]+)",
        text,
    )
    post_match = re.search(
        r"(?i)(?:Post\s*(?:Name)?|Name\s*of\s*Post|Recruitment\s*for)\s*[:\-]?\s*([^\n\r]{4,120})",
        text,
    )
    pay_match = re.search(
        r"(?i)(?:Pay\s*Level|Pay\s*Scale|Scale\s*of\s*Pay|CTC)\s*[:\-]?\s*([^\n\r]{4,120})",
        text,
    )
    age_match = re.search(
        r"(?i)(?:Upper\s*Age\s*Limit|Maximum\s*Age|Age\s*Limit)\s*[:\-]?\s*(\d{2})\s*(?:years|yrs)",
        text,
    )
    fee_match = re.search(
        r"(?i)(?:Application\s*Fee|Fee)\s*[:\-]?\s*((?:Rs\.?|INR|₹)\s*[\d,]+[^\n\r]{0,90}|Nil[^\n\r]{0,40})",
        text,
    )
    open_match = re.search(
        r"(?i)(?:Opening\s*Date|Commencement\s*of\s*Online\s*Application|Start\s*Date)\s*[:\-]?\s*([0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]+\s+20[23]\d)",
        text,
    )
    close_match = re.search(
        r"(?i)(?:Closing\s*Date|Last\s*Date(?:\s*for\s*Submission)?|End\s*Date)\s*[:\-]?\s*([0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]+\s+20[23]\d)",
        text,
    )
    exam_pattern_match = re.search(
        r"(?i)(?:Selection\s*Process|Exam\s*Pattern|Mode\s*of\s*Selection)\s*[:\-]?\s*([^\n\r]{6,220})",
        text,
    )
    cgpa_match = re.search(
        r"(?i)(?:minimum|min\.?)\s*(?:(\d{2}(?:\.\d+)?)\s*%|(\d\.\d{1,2})\s*CGPA)",
        text,
    )

    branch_vacancies: Dict[str, int] = {}
    for branch_label in ["Electronics", "ECE", "Computer Science", "CSE", "Mechanical", "Electrical", "Civil", "IT"]:
        b_match = re.search(
            rf"(?i)\b{re.escape(branch_label)}\b\s*[:\-–]?\s*(\d{{1,4}})\s*(?:posts?|vacancies|seats)?",
            text,
        )
        if b_match:
            branch_vacancies[branch_label] = int(b_match.group(1))

    required_degrees = []
    for deg in ["B.Tech", "B.E.", "M.Tech", "M.Sc", "Ph.D"]:
        deg_pattern = re.escape(deg).replace(r"\.", r"\.?")
        if re.search(rf"\b{deg_pattern}\b", text, re.IGNORECASE):
            required_degrees.append(deg)

    required_branches: List[str] = []
    for br in [
        "Electronics and Communication",
        "ECE",
        "Computer Science",
        "CSE",
        "Electrical",
        "Information Technology",
        "Mechanical",
    ]:
        if re.search(rf"\b{re.escape(br)}\b", text, re.IGNORECASE):
            required_branches.append(br)

    mandatory_exams: List[str] = []
    gate_paper_match = re.search(r"(?i)GATE\s*(?:202[3-6])?\s*(?:\(([A-Z]{2}(?:,\s*[A-Z]{2})*)\))?", text)
    if re.search(r"\bGATE\b", text, re.IGNORECASE):
        if gate_paper_match and gate_paper_match.group(1):
            mandatory_exams.append(f"GATE ({gate_paper_match.group(1)})")
        else:
            mandatory_exams.append("GATE")

    min_cgpa: Optional[float] = None
    if cgpa_match:
        if cgpa_match.group(2):
            min_cgpa = float(cgpa_match.group(2))
        elif cgpa_match.group(1):
            pct = float(cgpa_match.group(1))
            min_cgpa = round(pct / 10.0, 2)

    return {
        "advertisement_no": advt_match.group(1) if advt_match else None,
        "post": post_match.group(1).strip() if post_match else None,
        "branch_wise_vacancies": branch_vacancies,
        "age_limit": int(age_match.group(1)) if age_match else None,
        "pay_level": pay_match.group(1).strip() if pay_match else None,
        "exam_pattern": exam_pattern_match.group(1).strip() if exam_pattern_match else None,
        "application_fee": fee_match.group(1).strip() if fee_match else None,
        "opening_date": open_match.group(1).strip() if open_match else None,
        "closing_date": close_match.group(1).strip() if close_match else None,
        "official_pdf_url": official_pdf_url,
        "required_degrees": required_degrees,
        "required_branches": required_branches,
        "min_cgpa": min_cgpa,
        "mandatory_exams": mandatory_exams,
    }


async def parse_govt_psu_pdf_bytes(
    pdf_bytes: bytes,
    official_pdf_url: Optional[str] = None,
) -> Dict[str, Any]:
    pages_text: List[str] = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page in doc:
            pages_text.append(page.get_text("text"))
    raw_text = "\n".join(pages_text)
    deterministic = parse_govt_psu_pdf_text(raw_text, official_pdf_url=official_pdf_url)

    llm_structured = await llm_gateway.complete_json(
        system_prompt=(
            "You are a Govt/PSU recruitment notification parser. Extract ONLY factual fields present "
            "in the untrusted notification PDF: advertisement_no, post, branch_wise_vacancies, age_limit, "
            "pay_level, exam_pattern, application_fee, opening_date, closing_date, required_degrees, "
            "required_branches, min_cgpa, mandatory_exams. Never invent values."
        ),
        untrusted_payload=raw_text[:18000],
        source_label="govt_psu_pdf_notification",
        fallback=deterministic,
    )
    # Merge deterministic fields where LLM omitted them
    merged = dict(deterministic)
    for k, v in (llm_structured or {}).items():
        if v not in (None, "", [], {}):
            merged[k] = v
    merged["official_pdf_url"] = official_pdf_url or merged.get("official_pdf_url")
    merged["extracted_text_preview"] = sanitize_untrusted_text(raw_text, max_chars=2500)
    return merged
