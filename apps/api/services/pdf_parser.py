from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import fitz  # PyMuPDF
import httpx

from core.security import sanitize_untrusted_text
from services.llm import llm_gateway


def parse_govt_psu_pdf_text(
    raw_text: str,
    official_pdf_url: Optional[str] = None,
    apply_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Deterministic parser for dense Govt/PSU recruitment notification PDFs.
    Extracts Advertisement No., Post, Vacancies, Qualification, Age Limit, Pay Scale,
    Selection Process, Application Fee, Opening/Closing Dates, and Eligibility constraints.
    """
    text = sanitize_untrusted_text(raw_text, max_chars=45000)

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
    qual_match = re.search(
        r"(?i)(?:Essential\s*Qualification|Educational\s*Qualification|Qualification)\s*[:\-]?\s*([^\n\r]{6,220})",
        text,
    )
    total_vac_match = re.search(
        r"(?i)(?:Total\s*(?:No\.?\s*of\s*)?(?:Vacancies|Posts)|Vacancies)\s*[:\-]?\s*(\d{1,5})",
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

    vacancies_total: Optional[int] = int(total_vac_match.group(1)) if total_vac_match else None
    if vacancies_total is None and branch_vacancies:
        vacancies_total = sum(branch_vacancies.values())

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
        "Civil",
    ]:
        if re.search(rf"\b{re.escape(br)}\b", text, re.IGNORECASE):
            required_branches.append(br)

    mandatory_exams: List[str] = []
    gate_paper_match = re.search(r"(?i)GATE\s*(?:202[3-7])?\s*(?:\(([A-Z]{2}(?:,\s*[A-Z]{2})*)\))?", text)
    if re.search(r"\bGATE\b", text, re.IGNORECASE):
        # Treat GATE as strictly mandatory only when notification confirms GATE requirement,
        # not when phrasing like "GATE optional / not required / written test or GATE" appears.
        gate_optional = bool(
            re.search(
                r"(?i)(?:without\s+gate|gate\s*(?:not\s+required|optional)|written\s+test\s*/\s*gate|gate\s*/\s*written)",
                text,
            )
        )
        if not gate_optional:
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

    post_name = post_match.group(1).strip() if post_match else None
    pay_scale = pay_match.group(1).strip() if pay_match else None
    exam_pattern = exam_pattern_match.group(1).strip() if exam_pattern_match else None
    selection_steps = (
        [part.strip() for part in re.split(r"\+|followed by|->|,", exam_pattern) if part.strip()]
        if exam_pattern
        else []
    )
    pdf_unreadable = len(text.strip()) < 120

    return {
        "advertisement_no": advt_match.group(1) if advt_match else None,
        "post": post_name,
        "post_name": post_name,
        "vacancies_total": vacancies_total,
        "branch_vacancies": branch_vacancies,
        "branch_wise_vacancies": branch_vacancies,
        "qualification": qual_match.group(1).strip() if qual_match else None,
        "age_limit": int(age_match.group(1)) if age_match else None,
        "pay_level": pay_scale,
        "pay_scale": pay_scale,
        "exam_pattern": exam_pattern,
        "selection_process": selection_steps,
        "application_fee": fee_match.group(1).strip() if fee_match else None,
        "opening_date": open_match.group(1).strip() if open_match else None,
        "closing_date": close_match.group(1).strip() if close_match else None,
        "official_pdf_url": official_pdf_url,
        "apply_url": apply_url,
        "required_degrees": required_degrees,
        "required_branches": required_branches,
        "min_cgpa": min_cgpa,
        "mandatory_exams": mandatory_exams,
        "pdf_unreadable": pdf_unreadable,
        "pdf_needs_deep_scan": pdf_unreadable,
    }


async def parse_govt_psu_pdf_bytes(
    pdf_bytes: bytes,
    official_pdf_url: Optional[str] = None,
    apply_url: Optional[str] = None,
) -> Dict[str, Any]:
    pages_text: List[str] = []
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            for page in doc[:25]:
                pages_text.append(page.get_text("text"))
    except Exception as exc:
        return {
            "official_pdf_url": official_pdf_url,
            "apply_url": apply_url,
            "pdf_unreadable": True,
            "pdf_needs_deep_scan": True,
            "parse_error": str(exc)[:240],
            "extracted_text_preview": "",
        }

    raw_text = "\n".join(pages_text)
    deterministic = parse_govt_psu_pdf_text(
        raw_text,
        official_pdf_url=official_pdf_url,
        apply_url=apply_url,
    )

    if len(raw_text.strip()) < 120:
        deterministic["pdf_unreadable"] = True
        deterministic["pdf_needs_deep_scan"] = True
        deterministic["extracted_text_preview"] = sanitize_untrusted_text(raw_text, max_chars=2500)
        return deterministic

    llm_structured = await llm_gateway.complete_json(
        system_prompt=(
            "You are a Govt/PSU recruitment notification parser. Extract ONLY factual fields present "
            "in the untrusted notification PDF: advertisement_no, post_name, vacancies_total, "
            "branch_vacancies, qualification, age_limit, pay_scale, selection_process, application_fee, "
            "opening_date, closing_date, required_degrees, required_branches, min_cgpa, mandatory_exams. "
            "Never invent values."
        ),
        untrusted_payload=raw_text[:20000],
        source_label="govt_psu_pdf_notification",
        fallback=deterministic,
    )
    merged = dict(deterministic)
    for k, v in (llm_structured or {}).items():
        if v not in (None, "", [], {}):
            merged[k] = v
    if merged.get("post_name") and not merged.get("post"):
        merged["post"] = merged["post_name"]
    if merged.get("pay_scale") and not merged.get("pay_level"):
        merged["pay_level"] = merged["pay_scale"]
    if merged.get("branch_vacancies") and not merged.get("branch_wise_vacancies"):
        merged["branch_wise_vacancies"] = merged["branch_vacancies"]
    merged["official_pdf_url"] = official_pdf_url or merged.get("official_pdf_url")
    merged["apply_url"] = apply_url or merged.get("apply_url")
    merged["pdf_unreadable"] = False
    merged["pdf_needs_deep_scan"] = False
    merged["extracted_text_preview"] = sanitize_untrusted_text(raw_text, max_chars=3000)
    return merged


async def download_and_parse_pdf_url(
    pdf_url: str,
    apply_url: Optional[str] = None,
    timeout_seconds: float = 12.0,
) -> Dict[str, Any]:
    """Downloads an official notification PDF and runs full text + LLM extraction safely."""
    try:
        async with httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": "CareerOS-AI/1.0"},
        ) as client:
            resp = await client.get(pdf_url)
            if resp.status_code != 200 or not resp.content:
                return {
                    "official_pdf_url": pdf_url,
                    "apply_url": apply_url or pdf_url,
                    "pdf_unreadable": True,
                    "pdf_needs_deep_scan": True,
                    "parse_error": f"HTTP {resp.status_code}",
                }
            # Cap oversized files at 12 MB
            if len(resp.content) > 12 * 1024 * 1024:
                return {
                    "official_pdf_url": pdf_url,
                    "apply_url": apply_url or pdf_url,
                    "pdf_unreadable": True,
                    "pdf_needs_deep_scan": True,
                    "parse_error": "PDF exceeds 12MB safety cap",
                }
            return await parse_govt_psu_pdf_bytes(
                resp.content,
                official_pdf_url=pdf_url,
                apply_url=apply_url or pdf_url,
            )
    except Exception as exc:
        return {
            "official_pdf_url": pdf_url,
            "apply_url": apply_url or pdf_url,
            "pdf_unreadable": True,
            "pdf_needs_deep_scan": True,
            "parse_error": str(exc)[:240],
        }
