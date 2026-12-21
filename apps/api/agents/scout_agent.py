from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set
from urllib.parse import quote_plus, urljoin

import httpx
from bs4 import BeautifulSoup
from sqlalchemy.ext.asyncio import AsyncSession

from agents.discovery_layers import (
    load_watchlist_config,
    normalize_canonical_url,
    run_rss_radar,
    run_watchlist_monitor,
    run_web_search_scout,
)
from core.config import get_settings
from core.security import compute_content_hash, sanitize_untrusted_text
from db.models import UserProfile
from services.pdf_parser import parse_govt_psu_pdf_bytes, parse_govt_psu_pdf_text


def _future_iso(days: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days)


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    if "<" not in raw:
        return sanitize_untrusted_text(raw)
    soup = BeautifulSoup(raw, "html.parser")
    return sanitize_untrusted_text(soup.get_text("\n", strip=True))


async def fetch_greenhouse_board(board: str) -> List[Dict[str, Any]]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
    items: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                return []
            data = resp.json()
            for j in data.get("jobs", [])[:6]:
                raw_desc = _strip_html(j.get("content", ""))
                loc = (j.get("location") or {}).get("name") or "Remote"
                items.append(
                    {
                        "title": j.get("title", "Software Engineer"),
                        "organization": board.capitalize(),
                        "sector": "PRIVATE_MNC" if board in {"stripe", "anthropic", "databricks", "cloudflare"} else "PRIVATE_STARTUP",
                        "source_platform": "Greenhouse",
                        "apply_url": j.get("absolute_url", f"https://boards.greenhouse.io/{board}"),
                        "official_pdf_url": None,
                        "location": loc,
                        "work_mode": "REMOTE" if "remote" in loc.lower() else "HYBRID",
                        "compensation_text": "Competitive + Equity",
                        "description_raw": raw_desc or f"{j.get('title')} role at {board.capitalize()}.",
                        "deadline_at": _future_iso(21),
                        "structured_details": {
                            "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                            "required_branches": [],
                            "min_experience_years": 0,
                            "max_experience_years": 3,
                            "selection_process": ["Resume Screen", "Technical Phone", "Virtual Onsite"],
                        },
                    }
                )
    except Exception:
        return []
    return items


async def fetch_lever_company(company: str) -> List[Dict[str, Any]]:
    url = f"https://api.lever.co/v0/postings/{company}?mode=json"
    items: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                return []
            for j in resp.json()[:5]:
                cats = j.get("categories") or {}
                loc = cats.get("location") or "Hybrid"
                raw_desc = sanitize_untrusted_text(j.get("descriptionPlain", ""))
                items.append(
                    {
                        "title": j.get("text", "Product Engineer"),
                        "organization": company.capitalize(),
                        "sector": "PRIVATE_MNC" if company in {"palantir"} else "PRIVATE_STARTUP",
                        "source_platform": "Lever",
                        "apply_url": j.get("hostedUrl", f"https://jobs.lever.co/{company}"),
                        "official_pdf_url": None,
                        "location": loc,
                        "work_mode": "REMOTE" if "remote" in loc.lower() else "HYBRID",
                        "compensation_text": "Competitive Base + Equity",
                        "description_raw": raw_desc or f"{j.get('text')} at {company.capitalize()}.",
                        "deadline_at": _future_iso(18),
                        "structured_details": {
                            "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                            "required_branches": [],
                            "min_experience_years": 0,
                            "max_experience_years": 3,
                            "selection_process": ["Application Review", "Coding Round", "System Design", "Culture Fit"],
                        },
                    }
                )
    except Exception:
        return []
    return items


async def fetch_ashby_company(company: str) -> List[Dict[str, Any]]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{company}"
    items: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                return []
            data = resp.json()
            for j in data.get("jobs", [])[:5]:
                loc = j.get("location") or "Remote"
                items.append(
                    {
                        "title": j.get("title", "Software Engineer"),
                        "organization": company.capitalize(),
                        "sector": "PRIVATE_STARTUP",
                        "source_platform": "Ashby",
                        "apply_url": j.get("jobUrl", f"https://jobs.ashbyhq.com/{company}"),
                        "official_pdf_url": None,
                        "location": loc,
                        "work_mode": "REMOTE" if j.get("isRemote") else "HYBRID",
                        "compensation_text": "Startup Base + Equity",
                        "description_raw": sanitize_untrusted_text(j.get("descriptionPlain", ""))
                        or f"{j.get('title')} role at {company.capitalize()}.",
                        "deadline_at": _future_iso(16),
                        "structured_details": {
                            "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                            "required_branches": [],
                            "min_experience_years": 0,
                            "max_experience_years": 4,
                            "selection_process": ["Take-Home / OA", "Technical Deep Dive", "Founder Chat"],
                        },
                    }
                )
    except Exception:
        return []
    return items


async def fetch_unstop_opportunities() -> List[Dict[str, Any]]:
    """Fetches public engineering jobs & hiring challenges from Unstop public API."""
    url = "https://unstop.com/api/public/opportunity/search-result?opportunity=jobs&per_page=8&oppstatus=open"
    items: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": "CareerOS-AI/1.0"}) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                return []
            rows = (resp.json().get("data") or {}).get("data") or []
            for row in rows[:8]:
                title = row.get("title") or "Software / Engineering Role"
                org = (row.get("organisation") or {}).get("name") or "Unstop Employer"
                slug = row.get("public_url") or ""
                apply_url = f"https://unstop.com/{slug.lstrip('/')}" if slug else "https://unstop.com/jobs"
                desc = _strip_html(row.get("details") or row.get("seo_details", {}).get("description", ""))
                items.append(
                    {
                        "title": title,
                        "organization": org,
                        "sector": "PRIVATE_STARTUP",
                        "source_platform": "Unstop",
                        "apply_url": apply_url,
                        "official_pdf_url": None,
                        "location": "India",
                        "work_mode": "HYBRID",
                        "compensation_text": "See Unstop Listing",
                        "description_raw": desc or f"{title} at {org} via Unstop.",
                        "deadline_at": _future_iso(14),
                        "structured_details": {
                            "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                            "required_branches": [],
                            "min_experience_years": 0,
                            "max_experience_years": 3,
                            "selection_process": ["Unstop Assessment", "Technical Interview"],
                        },
                    }
                )
    except Exception:
        return []
    return items


async def fetch_public_startup_feeds() -> List[Dict[str, Any]]:
    """Fetches live startup & remote engineering roles from Remotive and Arbeitnow public JSON APIs."""
    items: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            rem_resp = await client.get("https://remotive.com/api/remote-jobs?category=software-dev&limit=6")
            if rem_resp.status_code == 200:
                for j in rem_resp.json().get("jobs", [])[:6]:
                    items.append(
                        {
                            "title": j.get("title", "Software Engineer"),
                            "organization": j.get("company_name", "Remote Startup"),
                            "sector": "PRIVATE_STARTUP",
                            "source_platform": "Remotive / Remote",
                            "apply_url": j.get("url", "https://remotive.com"),
                            "official_pdf_url": None,
                            "location": j.get("candidate_required_location") or "Remote",
                            "work_mode": "REMOTE",
                            "compensation_text": j.get("salary") or "Competitive Remote",
                            "description_raw": _strip_html(j.get("description", ""))[:4000],
                            "deadline_at": _future_iso(20),
                            "structured_details": {
                                "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                                "required_branches": [],
                                "min_experience_years": 0,
                                "max_experience_years": 4,
                                "selection_process": ["Resume Screen", "Technical Interview"],
                            },
                        }
                    )
    except Exception:
        pass
    return items


async def fetch_live_govt_psu_portals() -> List[Dict[str, Any]]:
    """
    Polls official Govt & PSU career pages (ISRO, DRDO RAC, BEL, C-DAC) for live recruitment
    announcements and PDF circulars, running PyMuPDF extraction on discovered PDFs.
    """
    portals = [
        ("ISRO", "GOVERNMENT", "https://www.isro.gov.in/Careers.html"),
        ("DRDO (RAC)", "GOVERNMENT", "https://rac.gov.in/"),
        ("Bharat Electronics Limited (BEL)", "PSU", "https://bel-india.in/careers/"),
        ("C-DAC", "PUBLIC", "https://www.cdac.in/index.aspx?id=CurrentOpportunities"),
    ]
    keywords = ("recruit", "scientist", "engineer", "trainee", "advt", "notification", "project", "gate")
    items: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True, headers={"User-Agent": "CareerOS-AI/1.0"}) as client:
        for org, sector, page_url in portals:
            try:
                resp = await client.get(page_url)
                if resp.status_code != 200:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                seen_hrefs = set()
                for a in soup.find_all("a", href=True):
                    text = sanitize_untrusted_text(a.get_text(" ", strip=True), max_chars=240)
                    href = a["href"].strip()
                    if not text or len(text) < 12:
                        continue
                    combined = f"{text} {href}".lower()
                    if not any(k in combined for k in keywords):
                        continue
                    full_url = urljoin(page_url, href)
                    if full_url in seen_hrefs:
                        continue
                    seen_hrefs.add(full_url)

                    is_pdf = full_url.lower().endswith(".pdf")
                    parsed_details: Dict[str, Any] = {
                        "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                        "required_branches": [],
                        "selection_process": ["Official Notification Review", "Exam / Interview"],
                    }
                    desc_raw = f"Official {org} notice: {text}. Source: {full_url}"

                    if is_pdf:
                        try:
                            pdf_resp = await client.get(full_url)
                            if pdf_resp.status_code == 200 and len(pdf_resp.content) < 6_000_000:
                                parsed_details = await parse_govt_psu_pdf_bytes(
                                    pdf_resp.content, official_pdf_url=full_url
                                )
                                desc_raw = parsed_details.get("extracted_text_preview") or desc_raw
                        except Exception:
                            pass

                    items.append(
                        {
                            "title": parsed_details.get("post") or text[:180],
                            "organization": org,
                            "sector": sector,
                            "source_platform": f"{org} Official Portal",
                            "apply_url": page_url,
                            "official_pdf_url": full_url if is_pdf else None,
                            "location": "India",
                            "work_mode": "ONSITE",
                            "compensation_text": parsed_details.get("pay_level") or "Govt / PSU Pay Scale",
                            "description_raw": desc_raw,
                            "deadline_at": _future_iso(21),
                            "structured_details": parsed_details,
                        }
                    )
                    if len([x for x in items if x["organization"] == org]) >= 2:
                        break
            except Exception:
                continue
    return items


async def fetch_google_govt_psu_vacancies() -> List[Dict[str, Any]]:
    """
    Discovers Government, PSU, and Public sector vacancies via:
    1) Google Custom Search JSON API (when GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX are set)
    2) Google News RSS search feed for official Indian Govt/PSU engineering recruitments
    """
    settings = get_settings()
    items: List[Dict[str, Any]] = []

    if settings.GOOGLE_CSE_API_KEY and settings.GOOGLE_CSE_CX:
        queries = [
            "site:isro.gov.in OR site:rac.gov.in OR site:bel-india.in OR site:cdac.in recruitment notification 2026",
            "site:ongcindia.com OR site:ntpc.co.in OR site:ncs.gov.in engineer trainee recruitment 2026",
        ]
        async with httpx.AsyncClient(timeout=10.0) as client:
            for q in queries:
                try:
                    resp = await client.get(
                        "https://www.googleapis.com/customsearch/v1",
                        params={"key": settings.GOOGLE_CSE_API_KEY, "cx": settings.GOOGLE_CSE_CX, "q": q, "num": 5},
                    )
                    if resp.status_code != 200:
                        continue
                    for r in resp.json().get("items", []):
                        link = r.get("link", "")
                        title = sanitize_untrusted_text(r.get("title", "Govt/PSU Vacancy"), max_chars=200)
                        snippet = sanitize_untrusted_text(r.get("snippet", ""), max_chars=1000)
                        items.append(
                            {
                                "title": title,
                                "organization": r.get("displayLink", "Govt / PSU"),
                                "sector": "PSU" if any(p in link.lower() for p in ["bel", "ntpc", "ongc", "bhel", "iocl"]) else "GOVERNMENT",
                                "source_platform": "Google Search (Govt/PSU)",
                                "apply_url": link,
                                "official_pdf_url": link if link.lower().endswith(".pdf") else None,
                                "location": "India",
                                "work_mode": "ONSITE",
                                "compensation_text": "Govt / PSU Pay Matrix",
                                "description_raw": snippet or title,
                                "deadline_at": _future_iso(20),
                                "structured_details": {
                                    "required_degrees": ["B.Tech", "B.E."],
                                    "required_branches": [],
                                    "selection_process": ["Check Official Circular"],
                                },
                            }
                        )
                except Exception:
                    continue

    elif settings.SERPAPI_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://serpapi.com/search.json",
                    params={
                        "engine": "google",
                        "q": "site:isro.gov.in OR site:rac.gov.in OR site:bel-india.in OR site:cdac.in OR site:ncs.gov.in recruitment notification 2026",
                        "gl": "in",
                        "num": 6,
                        "api_key": settings.SERPAPI_API_KEY,
                    },
                )
                if resp.status_code == 200:
                    for r in resp.json().get("organic_results", []):
                        link = r.get("link", "")
                        title = sanitize_untrusted_text(r.get("title", "Govt/PSU Vacancy"), max_chars=200)
                        snippet = sanitize_untrusted_text(r.get("snippet", ""), max_chars=1000)
                        items.append(
                            {
                                "title": title,
                                "organization": r.get("displayed_link", "Govt / PSU").split("/")[0],
                                "sector": "PSU" if any(p in link.lower() for p in ["bel", "ntpc", "ongc", "bhel", "iocl"]) else "GOVERNMENT",
                                "source_platform": "Google Search (Govt/PSU)",
                                "apply_url": link,
                                "official_pdf_url": link if link.lower().endswith(".pdf") else None,
                                "location": "India",
                                "work_mode": "ONSITE",
                                "compensation_text": "Govt / PSU Pay Matrix",
                                "description_raw": snippet or title,
                                "deadline_at": _future_iso(20),
                                "structured_details": {
                                    "required_degrees": ["B.Tech", "B.E."],
                                    "required_branches": [],
                                    "selection_process": ["Check Official Circular"],
                                },
                            }
                        )
        except Exception:
            pass

    # Always supplement with Google News RSS for Govt/PSU/Public recruitment alerts
    rss_query = quote_plus(
        "(ISRO OR DRDO OR BEL OR ONGC OR NTPC OR C-DAC OR BHEL OR NCS) (recruitment OR vacancy) 2026 engineer"
    )
    rss_url = f"https://news.google.com/rss/search?q={rss_query}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(rss_url)
            if resp.status_code == 200:
                root = ET.fromstring(resp.text)
                for item in root.findall("./channel/item")[:5]:
                    title = sanitize_untrusted_text(item.findtext("title") or "", max_chars=200)
                    link = (item.findtext("link") or "").strip()
                    source_el = item.find("source")
                    org = source_el.text if source_el is not None and source_el.text else "Public Sector Alert"
                    if not title or not link:
                        continue
                    items.append(
                        {
                            "title": title,
                            "organization": org,
                            "sector": "PUBLIC",
                            "source_platform": "Google News Govt/PSU RSS",
                            "apply_url": link,
                            "official_pdf_url": None,
                            "location": "India",
                            "work_mode": "ONSITE",
                            "compensation_text": "See Official Notice",
                            "description_raw": f"Google Vacancy Discovery Alert: {title}",
                            "deadline_at": _future_iso(18),
                            "structured_details": {
                                "required_degrees": ["B.Tech", "B.E."],
                                "required_branches": [],
                                "selection_process": ["Verify Official Portal"],
                            },
                        }
                    )
    except Exception:
        pass
    return items


async def fetch_aggregator_portals() -> List[Dict[str, Any]]:
    """
    Sanctioned API connectors aggregating LinkedIn, Naukri, Indeed, Wellfound, and Unstop
    when SERPAPI_API_KEY or ADZUNA_APP_ID/ADZUNA_APP_KEY are configured in .env.
    """
    settings = get_settings()
    items: List[Dict[str, Any]] = []

    if settings.SERPAPI_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.get(
                    "https://serpapi.com/search.json",
                    params={
                        "engine": "google_jobs",
                        "q": "Software AI Embedded Engineer India",
                        "location": "India",
                        "api_key": settings.SERPAPI_API_KEY,
                    },
                )
                if resp.status_code == 200:
                    for j in resp.json().get("jobs_results", [])[:10]:
                        via = (j.get("via") or "Google Jobs").replace("via ", "")
                        apply_opts = j.get("apply_options") or []
                        apply_link = apply_opts[0].get("link") if apply_opts else "https://www.google.com/search?q=jobs"
                        items.append(
                            {
                                "title": j.get("title", "Software Engineer"),
                                "organization": j.get("company_name", "Company"),
                                "sector": "PRIVATE_MNC",
                                "source_platform": via,
                                "apply_url": apply_link,
                                "official_pdf_url": None,
                                "location": j.get("location", "India"),
                                "work_mode": "REMOTE" if "remote" in (j.get("location") or "").lower() else "HYBRID",
                                "compensation_text": "See Portal Listing",
                                "description_raw": sanitize_untrusted_text(j.get("description", ""))[:5000],
                                "deadline_at": _future_iso(15),
                                "structured_details": {
                                    "required_degrees": ["B.Tech", "B.E."],
                                    "required_branches": [],
                                    "min_experience_years": 0,
                                    "max_experience_years": 4,
                                    "selection_process": ["Portal Application", "Technical Interview"],
                                },
                            }
                        )
        except Exception:
            pass

    if settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://api.adzuna.com/v1/api/jobs/in/search/1",
                    params={
                        "app_id": settings.ADZUNA_APP_ID,
                        "app_key": settings.ADZUNA_APP_KEY,
                        "what": "software embedded ai engineer",
                        "results_per_page": 8,
                    },
                )
                if resp.status_code == 200:
                    for j in resp.json().get("results", []):
                        items.append(
                            {
                                "title": j.get("title", "Engineer"),
                                "organization": (j.get("company") or {}).get("display_name", "Employer"),
                                "sector": "PRIVATE_MNC",
                                "source_platform": "Adzuna (Indeed/Naukri/LinkedIn)",
                                "apply_url": j.get("redirect_url", "https://www.adzuna.in"),
                                "official_pdf_url": None,
                                "location": (j.get("location") or {}).get("display_name", "India"),
                                "work_mode": "HYBRID",
                                "compensation_text": "Competitive",
                                "description_raw": sanitize_untrusted_text(j.get("description", "")),
                                "deadline_at": _future_iso(16),
                                "structured_details": {
                                    "required_degrees": ["B.Tech", "B.E."],
                                    "required_branches": [],
                                    "min_experience_years": 0,
                                    "max_experience_years": 4,
                                    "selection_process": ["Application Review", "Technical Interview"],
                                },
                            }
                        )
        except Exception:
            pass

    return items


def get_multi_sector_curated_feed() -> List[Dict[str, Any]]:
    """
    Curated baseline multi-sector opportunities across Private MNCs, Startups (YC/Wellfound),
    PSUs (ISRO, DRDO, BEL, BHEL, NTPC, C-DAC), and Government notifications.
    """
    isro_pdf_text = (
        "Advt. No. ISRO:ICRB:02(EMC):2026\n"
        "Post Name: Scientist/Engineer 'SC' (Electronics)\n"
        "Pay Level: Level 10 (Rs. 56,100 - 1,77,500) + DA + HRA\n"
        "Electronics: 92 vacancies\n"
        "Upper Age Limit: 28 years\n"
        "Qualification: B.E./B.Tech in Electronics and Communication Engineering with minimum 65% or 6.84 CGPA.\n"
        "GATE 2024/2025/2026 (EC) qualified candidates eligible.\n"
        "Selection Process: Written Test / GATE Shortlisting followed by Personal Interview\n"
        "Application Fee: Rs. 250\n"
        "Opening Date: 01-12-2026\n"
        "Closing Date: 28-12-2026\n"
    )
    isro_parsed = parse_govt_psu_pdf_text(
        isro_pdf_text,
        official_pdf_url="https://www.isro.gov.in/media_isro/pdf/ICRB_02_2026.pdf",
    )
    isro_parsed.update(
        {
            "required_skills": ["Embedded C", "Signal Processing", "RTOS", "Verilog", "C++"],
            "min_experience_years": 0,
            "max_experience_years": 5,
            "allowed_grad_years": [2022, 2023, 2024, 2025, 2026],
            "selection_process": ["GATE EC / Written Exam", "Document Verification", "Technical Interview"],
        }
    )

    bel_pdf_text = (
        "Advt. No. BEL/CO/PE/2026-27\n"
        "Post Name: Probationary Engineer (Electronics & Software)\n"
        "Pay Level: E-II Grade Rs. 40,000 - 1,40,000 (CTC ~12.5 LPA)\n"
        "ECE: 45 vacancies, Computer Science: 30 vacancies\n"
        "Upper Age Limit: 25 years\n"
        "Qualification: B.E./B.Tech in ECE or CSE with minimum 6.5 CGPA.\n"
        "Selection Process: Computer Based Test (CBT) + Interview\n"
        "Application Fee: Rs. 1,180\n"
        "Opening Date: 03-12-2026\n"
        "Closing Date: 24-12-2026\n"
    )
    bel_parsed = parse_govt_psu_pdf_text(
        bel_pdf_text,
        official_pdf_url="https://bel-india.in/wp-content/uploads/BEL_PE_2026.pdf",
    )
    bel_parsed.update(
        {
            "required_skills": ["C++", "Embedded C", "Python", "RTOS", "Signal Processing"],
            "min_experience_years": 0,
            "max_experience_years": 3,
            "selection_process": ["Computer Based Test (CBT)", "Technical & HR Interview"],
        }
    )

    drdo_pdf_text = (
        "Advt. No. RAC/DRDO/148/2026\n"
        "Post Name: Scientist 'B' (Electronics & Communication)\n"
        "Pay Level: Level 10 (7th CPC) Rs. 56,100 basic\n"
        "Electronics: 64 vacancies\n"
        "Upper Age Limit: 28 years\n"
        "Qualification: First Class B.E./B.Tech in Electronics and Communication Engineering with valid GATE (EC) score.\n"
        "Selection Process: GATE Score Shortlisting + Personal Interview at RAC Delhi\n"
        "Application Fee: Rs. 100\n"
        "Opening Date: 05-12-2026\n"
        "Closing Date: 02-01-2027\n"
    )
    drdo_parsed = parse_govt_psu_pdf_text(
        drdo_pdf_text,
        official_pdf_url="https://rac.gov.in/download/advt_148.pdf",
    )
    drdo_parsed.update(
        {
            "required_skills": ["Signal Processing", "VLSI", "Verilog", "Embedded C", "Python"],
            "min_experience_years": 0,
            "max_experience_years": 5,
            "selection_process": ["GATE EC Shortlist", "Descriptive Exam", "RAC Interview"],
        }
    )

    cdac_pdf_text = (
        "Advt. No. CDAC/BLR/PE-AI/2026\n"
        "Post Name: Project Engineer - AI Systems & Backend\n"
        "Pay Level: Consolidated Rs. 8.4 - 11.2 LPA\n"
        "Computer Science: 18 vacancies, Electronics: 12 vacancies\n"
        "Upper Age Limit: 35 years\n"
        "Qualification: B.Tech/B.E. in CSE/ECE with minimum 60% or 6.0 CGPA.\n"
        "Selection Process: Online Coding Assessment + Technical Interview\n"
        "Application Fee: Nil\n"
        "Opening Date: 02-12-2026\n"
        "Closing Date: 21-12-2026\n"
    )
    cdac_parsed = parse_govt_psu_pdf_text(
        cdac_pdf_text,
        official_pdf_url="https://www.cdac.in/index.aspx?id=ca_blr_pe_2026",
    )
    cdac_parsed.update(
        {
            "required_skills": ["Python", "FastAPI", "PostgreSQL", "PyTorch", "Docker", "Linux"],
            "min_experience_years": 0,
            "max_experience_years": 4,
            "selection_process": ["Online Assessment", "Technical Interview"],
        }
    )

    return [
        {
            "title": "Software Engineer - AI Retrieval & Infrastructure",
            "organization": "Linear",
            "sector": "PRIVATE_STARTUP",
            "source_platform": "Ashby",
            "apply_url": "https://linear.app/careers",
            "official_pdf_url": None,
            "location": "Remote (Global / India Overlap)",
            "work_mode": "REMOTE",
            "compensation_text": "$140k - $175k + Equity",
            "description_raw": (
                "Build low-latency sync engines, hybrid RAG indexing pipelines, and crisp TypeScript/React "
                "interfaces backed by PostgreSQL, pgvector, Python, and Redis. 0-3 years experience."
            ),
            "deadline_at": _future_iso(14),
            "structured_details": {
                "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                "required_branches": ["Computer Science", "CSE", "Electronics", "ECE", "IT"],
                "required_skills": ["TypeScript", "React", "Python", "PostgreSQL", "pgvector", "Redis"],
                "min_experience_years": 0,
                "max_experience_years": 4,
                "min_cgpa": 7.0,
                "selection_process": ["Portfolio & GitHub Review", "Systems Pairing", "Product Architecture", "Founder Chat"],
            },
        },
        {
            "title": "Backend Engineer - Distributed Ledger & Payments",
            "organization": "Stripe",
            "sector": "PRIVATE_MNC",
            "source_platform": "Greenhouse",
            "apply_url": "https://boards.greenhouse.io/stripe",
            "official_pdf_url": None,
            "location": "Bengaluru, India",
            "work_mode": "HYBRID",
            "compensation_text": "₹28 - ₹36 LPA + RSU",
            "description_raw": (
                "Design fault-tolerant payment APIs and idempotent event pipelines using Python, FastAPI, "
                "PostgreSQL, Redis, Docker, and REST APIs. Strong fundamentals in DSA and system design."
            ),
            "deadline_at": _future_iso(19),
            "structured_details": {
                "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                "required_branches": ["Computer Science", "CSE", "ECE", "Electronics", "IT"],
                "required_skills": ["Python", "FastAPI", "PostgreSQL", "Redis", "Docker", "REST APIs"],
                "min_experience_years": 0,
                "max_experience_years": 3,
                "min_cgpa": 7.5,
                "allowed_grad_years": [2023, 2024, 2025],
                "selection_process": ["Online Coding Assessment", "Bug Squash & Integration", "System Design", "Manager Chat"],
            },
        },
        {
            "title": "AI Systems Engineer (YC W24)",
            "organization": "VectraFlow AI",
            "sector": "PRIVATE_STARTUP",
            "source_platform": "YC Work at a Startup",
            "apply_url": "https://www.workatastartup.com/jobs",
            "official_pdf_url": None,
            "location": "Bengaluru / Remote",
            "work_mode": "HYBRID",
            "compensation_text": "₹20 - ₹28 LPA + 0.35% Equity",
            "description_raw": (
                "Own multi-agent LangGraph orchestration, pgvector hybrid search, PyTorch rerankers, "
                "FastAPI backend services, and React/TypeScript operator console."
            ),
            "deadline_at": _future_iso(9),
            "structured_details": {
                "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                "required_branches": [],
                "required_skills": ["Python", "FastAPI", "PostgreSQL", "pgvector", "PyTorch", "React", "TypeScript"],
                "min_experience_years": 0,
                "max_experience_years": 3,
                "selection_process": ["Founder Intro", "2h Practical RAG Build", "Team Deep Dive"],
            },
        },
        {
            "title": "Embedded Firmware & Edge AI Engineer",
            "organization": "Qualcomm India",
            "sector": "PRIVATE_MNC",
            "source_platform": "Workday",
            "apply_url": "https://qualcomm.wd5.myworkdayjobs.com/External",
            "official_pdf_url": None,
            "location": "Hyderabad, India",
            "work_mode": "ONSITE",
            "compensation_text": "₹22 - ₹29 LPA",
            "description_raw": (
                "Develop low-level Embedded C, C++, FreeRTOS firmware, and DSP signal processing kernels "
                "for Snapdragon edge telemetry SoCs. B.Tech/M.Tech in ECE/CSE."
            ),
            "deadline_at": _future_iso(12),
            "structured_details": {
                "required_degrees": ["B.Tech", "B.E.", "M.Tech"],
                "required_branches": ["ECE", "Electronics and Communication", "CSE", "Computer Science"],
                "required_skills": ["Embedded C", "C++", "RTOS", "Signal Processing", "Python"],
                "min_experience_years": 0,
                "max_experience_years": 3,
                "min_cgpa": 7.5,
                "selection_process": ["HackerRank OA", "2x Embedded C/RTOS Rounds", "Hardware-Software Co-design"],
            },
        },
        {
            "title": "Scientist/Engineer 'SC' - Electronics (ICRB)",
            "organization": "ISRO",
            "sector": "GOVERNMENT",
            "source_platform": "ISRO ICRB Official PDF",
            "apply_url": "https://www.isro.gov.in/Careers.html",
            "official_pdf_url": "https://www.isro.gov.in/media_isro/pdf/ICRB_02_2026.pdf",
            "location": "Bengaluru / Thiruvananthapuram",
            "work_mode": "ONSITE",
            "compensation_text": "Pay Level 10 (₹56,100 Basic + Allowances)",
            "description_raw": isro_pdf_text,
            "deadline_at": _future_iso(19),
            "structured_details": isro_parsed,
        },
        {
            "title": "Probationary Engineer (Electronics & Software)",
            "organization": "Bharat Electronics Limited (BEL)",
            "sector": "PSU",
            "source_platform": "BEL Careers PDF",
            "apply_url": "https://bel-india.in/careers/",
            "official_pdf_url": "https://bel-india.in/wp-content/uploads/BEL_PE_2026.pdf",
            "location": "Bengaluru / Ghaziabad",
            "work_mode": "ONSITE",
            "compensation_text": "E-II Grade (~₹12.5 LPA + PSU Perks)",
            "description_raw": bel_pdf_text,
            "deadline_at": _future_iso(15),
            "structured_details": bel_parsed,
        },
        {
            "title": "Scientist 'B' (Electronics & Communication)",
            "organization": "DRDO (RAC)",
            "sector": "GOVERNMENT",
            "source_platform": "RAC DRDO Official PDF",
            "apply_url": "https://rac.gov.in/",
            "official_pdf_url": "https://rac.gov.in/download/advt_148.pdf",
            "location": "Delhi NCR / Bengaluru / Hyderabad",
            "work_mode": "ONSITE",
            "compensation_text": "Pay Level 10 (₹56,100 Basic + DRDO Allowances)",
            "description_raw": drdo_pdf_text,
            "deadline_at": _future_iso(24),
            "structured_details": drdo_parsed,
        },
        {
            "title": "Project Engineer - AI Systems & Backend",
            "organization": "C-DAC Bengaluru",
            "sector": "PUBLIC",
            "source_platform": "C-DAC / NCS Portal",
            "apply_url": "https://www.cdac.in/index.aspx?id=CurrentOpportunities",
            "official_pdf_url": "https://www.cdac.in/index.aspx?id=ca_blr_pe_2026",
            "location": "Bengaluru, India",
            "work_mode": "ONSITE",
            "compensation_text": "₹8.4 - ₹11.2 LPA",
            "description_raw": cdac_pdf_text,
            "deadline_at": _future_iso(12),
            "structured_details": cdac_parsed,
        },
        {
            "title": "Graduate Engineer Trainee (GET) - Instrumentation & Controls",
            "organization": "NTPC Limited",
            "sector": "PSU",
            "source_platform": "NTPC Careers",
            "apply_url": "https://careers.ntpc.co.in/",
            "official_pdf_url": "https://careers.ntpc.co.in/pdf/NTPC_GET_2026.pdf",
            "location": "Pan India",
            "work_mode": "ONSITE",
            "compensation_text": "E-1 Grade ₹40,000 - 1,40,000 (~₹14.5 LPA)",
            "description_raw": (
                "Advt. No. NTPC/GET/2026. Recruitment of Engineering Executive Trainees via GATE 2024/2025/2026 (EC/EE/CS). "
                "Upper Age Limit: 27 years. Minimum 65% / 6.5 CGPA in B.Tech/B.E."
            ),
            "deadline_at": _future_iso(10),
            "structured_details": {
                "advertisement_no": "NTPC/GET/2026",
                "post": "Engineering Executive Trainee",
                "pay_level": "E-1 Grade Rs. 40,000 - 1,40,000",
                "age_limit": 27,
                "required_degrees": ["B.Tech", "B.E."],
                "required_branches": ["ECE", "Electronics", "Electrical", "Computer Science"],
                "min_cgpa": 6.5,
                "mandatory_exams": ["GATE (EC, EE, CS)"],
                "required_skills": ["Signal Processing", "Embedded C", "Python"],
                "application_fee": "Rs. 300",
                "selection_process": ["GATE Score Shortlisting", "Document Verification", "Interview"],
            },
        },
        {
            "title": "Senior Staff ML Infrastructure Architect (Filtered Audit Sample)",
            "organization": "CloudScale Corp",
            "sector": "PRIVATE_MNC",
            "source_platform": "LinkedIn",
            "apply_url": "https://www.linkedin.com/jobs",
            "official_pdf_url": None,
            "location": "Mumbai, India",
            "work_mode": "ONSITE",
            "compensation_text": "₹65 - ₹85 LPA",
            "description_raw": (
                "Requires 7+ years of production distributed ML infrastructure experience leading Kubernetes GPU clusters. "
                "M.Tech or Ph.D preferred."
            ),
            "deadline_at": _future_iso(17),
            "structured_details": {
                "required_degrees": ["M.Tech", "Ph.D"],
                "required_branches": ["Computer Science"],
                "required_skills": ["Kubernetes", "PyTorch", "Go", "AWS"],
                "min_experience_years": 7,
                "max_experience_years": 12,
                "selection_process": ["System Design", "Architecture Panel"],
            },
        },
        {
            "title": "Mechanical CAD Design Engineer (Filtered Audit Sample)",
            "organization": "BHEL Bhopal",
            "sector": "PSU",
            "source_platform": "BHEL Careers",
            "apply_url": "https://careers.bhel.in/",
            "official_pdf_url": "https://careers.bhel.in/pdf/BHEL_ME_2026.pdf",
            "location": "Bhopal, India",
            "work_mode": "ONSITE",
            "compensation_text": "E-1 Grade (~₹13 LPA)",
            "description_raw": "Engineer Trainee (Mechanical) requiring B.Tech Mechanical Engineering and GATE ME score.",
            "deadline_at": _future_iso(20),
            "structured_details": {
                "advertisement_no": "BHEL/ET/ME/2026",
                "required_degrees": ["B.Tech", "B.E."],
                "required_branches": ["Mechanical Engineering"],
                "mandatory_exams": ["GATE (ME)"],
                "age_limit": 27,
                "min_cgpa": 6.5,
                "selection_process": ["GATE ME Score", "Personal Interview"],
            },
        },
    ]


async def run_scout_connectors(
    include_live_ats: bool = True,
    tier: str = "all",
    session: Optional[AsyncSession] = None,
    profile: Optional[UserProfile] = None,
    known_urls: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    settings = get_settings()
    discovered: List[Dict[str, Any]] = []
    seen_urls: Set[str] = set(known_urls or set())
    tier_norm = (tier or "all").strip().lower()

    if include_live_ats:
        tasks = []
        cfg = load_watchlist_config()
        ats_cfg = cfg.get("ats_feeds") or {}

        greenhouse_boards = list(dict.fromkeys(list(settings.GREENHOUSE_BOARDS) + list(ats_cfg.get("greenhouse") or [])))
        lever_companies = list(dict.fromkeys(list(settings.LEVER_COMPANIES) + list(ats_cfg.get("lever") or [])))
        ashby_companies = list(dict.fromkeys(list(settings.ASHBY_COMPANIES) + list(ats_cfg.get("ashby") or [])))

        if tier_norm in {"all", "ats", "watchlist"}:
            for board in greenhouse_boards:
                tasks.append(fetch_greenhouse_board(board))
            for company in lever_companies:
                tasks.append(fetch_lever_company(company))
            for company in ashby_companies:
                tasks.append(fetch_ashby_company(company))

        if tier_norm in {"all", "rss"} and settings.ENABLE_GOVT_PSU_SCRAPERS:
            tasks.append(run_rss_radar(session, profile, seen_urls))

        if tier_norm in {"all", "search"}:
            tasks.append(run_web_search_scout(profile, seen_urls))
            if settings.ENABLE_GOVT_PSU_SCRAPERS:
                tasks.append(fetch_google_govt_psu_vacancies())
            if settings.ENABLE_PUBLIC_PORTAL_FEEDS:
                tasks.append(fetch_aggregator_portals())

        if tier_norm in {"all", "watchlist"} and settings.ENABLE_GOVT_PSU_SCRAPERS:
            tasks.append(run_watchlist_monitor(session, seen_urls))
            tasks.append(fetch_live_govt_psu_portals())

        if tier_norm == "all" and settings.ENABLE_PUBLIC_PORTAL_FEEDS:
            tasks.append(fetch_unstop_opportunities())
            tasks.append(fetch_public_startup_feeds())

        results = await asyncio.gather(*tasks, return_exceptions=True)
        for res in results:
            if isinstance(res, list):
                discovered.extend(res)

    if tier_norm == "all":
        discovered.extend(get_multi_sector_curated_feed())

    # Attach canonical_url, discovery_tier, and deterministic external_hash for deduplication
    for job in discovered:
        job["description_raw"] = sanitize_untrusted_text(job.get("description_raw", ""))
        if not job.get("canonical_url"):
            job["canonical_url"] = normalize_canonical_url(job.get("official_pdf_url") or job.get("apply_url"))
        if not job.get("discovery_tier"):
            job["discovery_tier"] = tier_norm if tier_norm != "all" else "curated_or_ats"
        job["external_hash"] = compute_content_hash(
            job.get("organization", ""),
            job.get("title", ""),
            job.get("source_platform", ""),
            job.get("description_raw", "")[:400],
        )
    return discovered
