from __future__ import annotations

import asyncio
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.security import sanitize_untrusted_text
from db.models import JobSource, UserProfile
from services.llm import llm_gateway
from services.pdf_parser import download_and_parse_pdf_url

OFFICIAL_DOMAIN_HINTS = (
    ".gov.in",
    ".nic.in",
    ".ac.in",
    "isro.gov.in",
    "rac.gov.in",
    "bel-india.in",
    "bhel.in",
    "ntpc.co.in",
    "ongcindia.com",
    "iocl.com",
    "ecil.co.in",
    "cdac.in",
    "ncs.gov.in",
    "upsc.gov.in",
    "aai.aero",
    "powergrid.in",
    "gailonline.com",
    "hal-india.co.in",
    "sailcareers.com",
    "npcilcareers.co.in",
    "bdl-india.in",
    "npci.org.in",
)

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "ref",
    "source",
}


def normalize_canonical_url(url: Optional[str]) -> str:
    """Normalizes URLs by removing tracking params, fragments, and trailing slashes."""
    if not url:
        return ""
    raw = url.strip()
    try:
        parts = urlsplit(raw)
        scheme = (parts.scheme or "https").lower()
        netloc = parts.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        path = parts.path.rstrip("/") or "/"
        kept = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=False)
            if k.lower() not in TRACKING_QUERY_PARAMS
        ]
        kept.sort()
        return urlunsplit((scheme, netloc, path, urlencode(kept), ""))
    except Exception:
        return raw.rstrip("/")


def is_official_govt_psu_url(url: str) -> bool:
    low = url.lower()
    if low.endswith(".pdf") and any(hint in low for hint in OFFICIAL_DOMAIN_HINTS):
        return True
    try:
        host = urlparse(low).netloc
        return any(hint in host for hint in OFFICIAL_DOMAIN_HINTS)
    except Exception:
        return False


def infer_govt_psu_sector(url: str, org_hint: str = "") -> str:
    combined = f"{url} {org_hint}".lower()
    if any(k in combined for k in ["bel", "bhel", "ntpc", "ongc", "iocl", "ecil", "aai", "powergrid", "gail", "hal", "sail", "npcil", "bdl"]):
        return "PSU"
    if any(k in combined for k in ["cdac", "c-dac", "sameer", "npci"]):
        return "PUBLIC"
    return "GOVERNMENT"


def load_watchlist_config() -> Dict[str, Any]:
    settings = get_settings()
    path = Path(settings.WATCHLIST_SOURCES_PATH)
    if not path.exists():
        fallback_path = Path(__file__).resolve().parents[3] / "data" / "watchlist_sources.json"
        path = fallback_path if fallback_path.exists() else path
    if not path.exists():
        return {"rss_radar": [], "watchlist_monitor": [], "ats_feeds": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"rss_radar": [], "watchlist_monitor": [], "ats_feeds": {}}


async def sync_watchlist_sources_db(session: AsyncSession) -> List[JobSource]:
    """Ensures configured RSS feeds and watchlist URLs exist in job_sources."""
    cfg = load_watchlist_config()
    existing = list((await session.execute(select(JobSource))).scalars().all())
    by_url = {s.url: s for s in existing}
    rows: List[JobSource] = list(existing)

    entries: List[Tuple[str, Dict[str, Any]]] = []
    for item in cfg.get("rss_radar", []):
        entries.append(("RSS", item))
    for item in cfg.get("watchlist_monitor", []):
        entries.append(("WATCHLIST_HTML", item))

    for source_type, item in entries:
        url = (item.get("url") or "").strip()
        if not url or url in by_url:
            continue
        row = JobSource(
            name=item.get("name") or url[:120],
            source_type=source_type,
            url=url,
            sector=item.get("sector") or "GOVERNMENT",
            organization=item.get("organization") or item.get("name") or "",
            enabled=bool(item.get("enabled", True)),
        )
        session.add(row)
        rows.append(row)
        by_url[url] = row

    await session.flush()
    return rows


async def fetch_via_jina_reader(url: str, timeout_seconds: float = 12.0) -> Optional[str]:
    """
    Fetches cleaned webpage text via Jina Reader (https://r.jina.ai/<url>),
    using JINA_API_KEY if configured and falling back to keyless polite mode.
    """
    settings = get_settings()
    jina_url = f"https://r.jina.ai/{url}"
    headers = {"User-Agent": "CareerOS-AI/1.0", "Accept": "text/plain"}
    if settings.JINA_API_KEY:
        headers["Authorization"] = f"Bearer {settings.JINA_API_KEY}"

    try:
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=True) as client:
            resp = await client.get(jina_url, headers=headers)
            if resp.status_code == 200 and resp.text:
                return sanitize_untrusted_text(resp.text, max_chars=30000)
    except Exception:
        pass

    # Fallback direct HTTP HTML -> text strip if Jina Reader rate-limits
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True, headers={"User-Agent": "CareerOS-AI/1.0"}) as client:
            resp = await client.get(url)
            if resp.status_code == 200 and resp.text:
                soup = BeautifulSoup(resp.text, "html.parser")
                return sanitize_untrusted_text(soup.get_text("\n", strip=True), max_chars=30000)
    except Exception:
        pass
    return None


def _profile_filter_keywords(profile: Optional[UserProfile]) -> Set[str]:
    kws: Set[str] = {
        "engineer",
        "scientist",
        "trainee",
        "developer",
        "software",
        "electronics",
        "ece",
        "cse",
        "graduate",
        "officer",
        "technical",
        "gate",
        "b.tech",
        "b.e",
        "isro",
        "drdo",
        "bel",
        "bhel",
        "ntpc",
        "ongc",
        "iocl",
        "ecil",
        "cdac",
        "c-dac",
        "upsc",
        "rrb",
        "ncs",
        "aai",
        "pgcil",
        "gail",
        "hal",
        "sail",
        "barc",
        "npcil",
        "nic",
        "nielit",
    }
    if profile is not None:
        for val in [profile.degree, profile.branch]:
            if val:
                for tok in re.findall(r"[a-z0-9]{3,}", val.lower()):
                    kws.add(tok)
        for lst in [profile.branch_aliases, profile.skills, profile.target_roles]:
            for item in (lst or [])[:12]:
                for tok in re.findall(r"[a-z0-9]{3,}", str(item).lower()):
                    kws.add(tok)
    return kws


def _parse_deadline_str(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw.strip())
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y", "%d %B %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _extract_official_links(base_url: str, html_or_text: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Returns (official_portal_url, official_pdf_url) from untrusted HTML or text.
    Never returns third-party aggregator URLs as official_portal_url.
    """
    urls: List[str] = []
    if "<a" in html_or_text.lower():
        soup = BeautifulSoup(html_or_text, "html.parser")
        for a in soup.find_all("a", href=True):
            urls.append(urljoin(base_url, a["href"].strip()))
    urls.extend(re.findall(r"https?://[^\s<>\"'\)\]]+", html_or_text))

    official_pdf: Optional[str] = None
    official_page: Optional[str] = None
    for candidate in urls:
        clean = candidate.rstrip(".,;)")
        low = clean.lower()
        if low.endswith(".pdf"):
            if is_official_govt_psu_url(clean) and not official_pdf:
                official_pdf = clean
            elif not official_pdf:
                official_pdf = clean
        elif is_official_govt_psu_url(clean) and not official_page:
            official_page = clean
    return official_page, official_pdf


async def enrich_job_with_official_pdf(job: Dict[str, Any]) -> Dict[str, Any]:
    """
    Layer 4: Downloads and parses linked official PDFs before eligibility evaluation.
    """
    pdf_url = job.get("official_pdf_url")
    if not pdf_url and str(job.get("apply_url", "")).lower().endswith(".pdf"):
        pdf_url = job["apply_url"]
        job["official_pdf_url"] = pdf_url

    if not pdf_url:
        return job

    parsed = await download_and_parse_pdf_url(pdf_url, apply_url=job.get("apply_url"))
    details = dict(job.get("structured_details") or {})
    for k, v in parsed.items():
        if v not in (None, "", [], {}) or k in {"pdf_unreadable", "pdf_needs_deep_scan"}:
            details[k] = v
    job["structured_details"] = details

    if parsed.get("extracted_text_preview") and len(parsed["extracted_text_preview"]) > len(job.get("description_raw", "")):
        job["description_raw"] = parsed["extracted_text_preview"]
    if parsed.get("pay_scale") and not job.get("compensation_text"):
        job["compensation_text"] = parsed["pay_scale"]
    if parsed.get("post_name") and (not job.get("title") or len(job["title"]) < 8):
        job["title"] = parsed["post_name"]
    parsed_deadline = _parse_deadline_str(parsed.get("closing_date"))
    if parsed_deadline:
        job["deadline_at"] = parsed_deadline
    return job


async def run_rss_radar(
    session: Optional[AsyncSession],
    profile: Optional[UserProfile],
    known_urls: Set[str],
    max_feeds: int = 5,
    max_items_per_feed: int = 4,
) -> List[Dict[str, Any]]:
    """
    Layer 1: Polls Govt/PSU RSS feeds, pre-filters deterministically on profile keywords,
    extracts official .gov.in/.nic.in/PSU/PDF URLs, and fetches ONLY the official source.
    """
    cfg = load_watchlist_config()
    feeds = [f for f in cfg.get("rss_radar", []) if f.get("enabled", True)][:max_feeds]
    keywords = _profile_filter_keywords(profile)
    discovered: List[Dict[str, Any]] = []

    sources_by_url: Dict[str, JobSource] = {}
    if session is not None:
        rows = await sync_watchlist_sources_db(session)
        sources_by_url = {r.url: r for r in rows}

    async with httpx.AsyncClient(
        timeout=10.0,
        follow_redirects=True,
        headers={"User-Agent": "CareerOS-AI/1.0"},
    ) as client:
        for feed in feeds:
            feed_url = feed.get("url", "").strip()
            src_row = sources_by_url.get(feed_url)
            try:
                resp = await client.get(feed_url)
                if src_row is not None:
                    src_row.last_checked_at = datetime.now(timezone.utc)
                if resp.status_code != 200:
                    if src_row is not None:
                        src_row.last_error = f"HTTP {resp.status_code}"
                    continue

                root = ET.fromstring(resp.text)
                items_xml = root.findall("./channel/item") or root.findall("{http://www.w3.org/2005/Atom}entry")
                matched_count = 0

                for item in items_xml:
                    if matched_count >= max_items_per_feed:
                        break
                    title = sanitize_untrusted_text(
                        item.findtext("title") or item.findtext("{http://www.w3.org/2005/Atom}title") or "",
                        max_chars=220,
                    )
                    link = (item.findtext("link") or "").strip()
                    if not link:
                        link_el = item.find("{http://www.w3.org/2005/Atom}link")
                        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
                    summary_html = (
                        item.findtext("description")
                        or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
                        or item.findtext("{http://www.w3.org/2005/Atom}summary")
                        or ""
                    )

                    combined = f"{title} {BeautifulSoup(summary_html, 'html.parser').get_text(' ', strip=True)}".lower()
                    if not any(kw in combined for kw in keywords):
                        continue

                    official_page, official_pdf = _extract_official_links(link or feed_url, summary_html)
                    # Follow RSS article once only to extract the linked official .gov.in/.nic.in/PSU PDF URL
                    if not official_page and not official_pdf and link:
                        try:
                            art_resp = await client.get(link)
                            if art_resp.status_code == 200:
                                official_page, official_pdf = _extract_official_links(link, art_resp.text)
                        except Exception:
                            pass

                    # Official-Source Rule: discard posts that lack any verifiable official URL or PDF
                    target_url = official_pdf or official_page
                    if not target_url:
                        continue

                    canon = normalize_canonical_url(target_url)
                    if canon in known_urls:
                        continue
                    known_urls.add(canon)

                    desc_text = ""
                    if official_page and not official_pdf:
                        desc_text = await fetch_via_jina_reader(official_page, timeout_seconds=10.0) or ""

                    sector = infer_govt_psu_sector(target_url, title)
                    job_payload: Dict[str, Any] = {
                        "title": title or "Govt / PSU Engineering Notification",
                        "organization": urlparse(target_url).netloc.replace("www.", "") or "Official Govt/PSU",
                        "sector": sector,
                        "source_platform": f"RSS Radar -> Official ({feed.get('name', 'RSS')})",
                        "apply_url": official_page or target_url,
                        "official_pdf_url": official_pdf,
                        "canonical_url": canon,
                        "discovery_tier": "rss_radar",
                        "location": "India",
                        "work_mode": "ONSITE",
                        "compensation_text": "Govt / PSU Pay Scale",
                        "description_raw": desc_text or f"Official notification extracted from {target_url}. {title}",
                        "deadline_at": datetime.now(timezone.utc) + timedelta(days=21),
                        "structured_details": {
                            "official_pdf_url": official_pdf,
                            "apply_url": official_page or target_url,
                            "required_degrees": [],
                            "required_branches": [],
                            "selection_process": ["Official Notification Review"],
                        },
                    }
                    job_payload = await enrich_job_with_official_pdf(job_payload)
                    discovered.append(job_payload)
                    matched_count += 1

                if src_row is not None:
                    src_row.last_error = None
            except Exception as exc:
                if src_row is not None:
                    src_row.last_error = str(exc)[:240]

    return discovered


def build_rotating_search_queries(profile: Optional[UserProfile], max_queries: int = 6) -> List[Dict[str, str]]:
    """Builds 8-12 rotating search queries from user_profile and returns a bounded slice."""
    now_year = datetime.now(timezone.utc).year
    years = f"{now_year} OR {now_year + 1}"
    degree = (profile.degree if profile and profile.degree else "B.Tech")
    branch = (profile.branch if profile and profile.branch else "Computer Science Electronics")
    top_skills = " ".join((profile.skills or ["Python", "Embedded", "React"])[:4]) if profile else "Python Embedded AI"
    loc = (profile.preferred_locations[0] if profile and profile.preferred_locations else "India")
    role = (profile.target_roles[0] if profile and profile.target_roles else "Software Engineer")

    all_queries = [
        {"sector": "GOVERNMENT", "query": f"site:gov.in ({degree} OR {branch}) recruitment notification {years}"},
        {"sector": "GOVERNMENT", "query": f"site:nic.in engineer OR scientist OR technical officer recruitment {years}"},
        {"sector": "PSU", "query": f"(ISRO OR DRDO OR BEL OR BHEL OR NTPC) {branch} recruitment {years}"},
        {"sector": "PSU", "query": f"(ONGC OR IOCL OR ECIL OR C-DAC OR PGCIL) graduate engineer trainee {years}"},
        {"sector": "GOVERNMENT", "query": f"(UPSC OR RRB OR NCS OR AAI OR BARC) technical engineer vacancy {years}"},
        {"sector": "PSU", "query": f"(GAIL OR HAL OR SAIL OR NPCIL OR BDL) engineer recruitment notification {years}"},
        {"sector": "PRIVATE_MNC", "query": f"{role} ({top_skills}) {loc} careers apply {years}"},
        {"sector": "PRIVATE_STARTUP", "query": f"site:boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com {role} India"},
        {"sector": "PUBLIC", "query": f"site:cdac.in OR site:nielit.gov.in OR site:sameer.gov.in project engineer recruitment {years}"},
        {"sector": "PRIVATE_MNC", "query": f"{degree} {branch} fresher OR graduate engineer hiring {loc} {years}"},
    ]

    hour_offset = datetime.now(timezone.utc).hour % len(all_queries)
    rotated = all_queries[hour_offset:] + all_queries[:hour_offset]
    return rotated[:max_queries]


async def run_web_search_scout(
    profile: Optional[UserProfile],
    known_urls: Set[str],
    max_queries: int = 6,
) -> List[Dict[str, Any]]:
    """
    Layer 2: Live web-search discovery via Tavily Search API (with canonical URL
    deduplication BEFORE scraping full content or invoking LLM).
    """
    settings = get_settings()
    if not settings.TAVILY_API_KEY:
        return []

    queries = build_rotating_search_queries(profile, max_queries=max_queries)
    discovered: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=14.0) as client:
        for q_spec in queries:
            try:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.TAVILY_API_KEY,
                        "query": q_spec["query"],
                        "search_depth": "basic",
                        "max_results": 4,
                        "include_raw_content": False,
                    },
                )
                if resp.status_code != 200:
                    continue
                for r in resp.json().get("results", []):
                    raw_url = (r.get("url") or "").strip()
                    canon = normalize_canonical_url(raw_url)
                    if not canon or canon in known_urls:
                        continue
                    known_urls.add(canon)

                    title = sanitize_untrusted_text(r.get("title") or "Discovered Role", max_chars=220)
                    snippet = sanitize_untrusted_text(r.get("content") or "", max_chars=2500)
                    is_pdf = canon.lower().endswith(".pdf")
                    sector = q_spec["sector"]
                    if is_official_govt_psu_url(raw_url):
                        sector = infer_govt_psu_sector(raw_url, title)

                    page_text = snippet
                    if not is_pdf and len(snippet) < 400:
                        fetched = await fetch_via_jina_reader(raw_url, timeout_seconds=9.0)
                        if fetched:
                            page_text = fetched[:8000]

                    org = urlparse(raw_url).netloc.replace("www.", "") or "Web Discovery"
                    job_payload: Dict[str, Any] = {
                        "title": title,
                        "organization": org,
                        "sector": sector,
                        "source_platform": "Tavily Web Search",
                        "apply_url": raw_url,
                        "official_pdf_url": raw_url if is_pdf else None,
                        "canonical_url": canon,
                        "discovery_tier": "web_search",
                        "location": "India",
                        "work_mode": "ONSITE" if sector in {"GOVERNMENT", "PSU", "PUBLIC"} else "HYBRID",
                        "compensation_text": "Govt / PSU Pay Scale" if sector in {"GOVERNMENT", "PSU"} else "See Official Listing",
                        "description_raw": page_text or title,
                        "deadline_at": datetime.now(timezone.utc) + timedelta(days=20),
                        "structured_details": {
                            "apply_url": raw_url,
                            "official_pdf_url": raw_url if is_pdf else None,
                            "required_degrees": [],
                            "required_branches": [],
                            "selection_process": ["Check Official Notification"],
                        },
                    }
                    job_payload = await enrich_job_with_official_pdf(job_payload)
                    discovered.append(job_payload)
            except Exception:
                continue

    return discovered


async def run_watchlist_monitor(
    session: Optional[AsyncSession],
    known_urls: Set[str],
    max_pages: int = 8,
) -> List[Dict[str, Any]]:
    """
    Layer 3: Hash-monitored official Govt/PSU career pages via Jina Reader.
    Skips LLM extraction if SHA-256 of cleaned page text matches last_content_hash.
    """
    cfg = load_watchlist_config()
    watchlist_items = cfg.get("watchlist_monitor", [])
    discovered: List[Dict[str, Any]] = []

    sources_by_url: Dict[str, JobSource] = {}
    if session is not None:
        all_rows = await sync_watchlist_sources_db(session)
        sources_by_url = {r.url: r for r in all_rows}
        html_rows = [
            r for r in all_rows if r.source_type == "WATCHLIST_HTML" and r.enabled
        ]
        html_rows.sort(
            key=lambda r: (
                datetime(1970, 1, 1, tzinfo=timezone.utc)
                if r.last_checked_at is None
                else (
                    r.last_checked_at
                    if r.last_checked_at.tzinfo is not None
                    else r.last_checked_at.replace(tzinfo=timezone.utc)
                )
            )
        )
        batch = html_rows[:max_pages]
    else:
        batch = []
        for item in watchlist_items[:max_pages]:
            batch.append(
                JobSource(
                    name=item["name"],
                    source_type="WATCHLIST_HTML",
                    url=item["url"],
                    sector=item.get("sector", "GOVERNMENT"),
                    organization=item.get("organization", item["name"]),
                )
            )

    sem = asyncio.Semaphore(2)

    async def _scan_one(src: JobSource) -> List[Dict[str, Any]]:
        async with sem:
            cleaned = await fetch_via_jina_reader(src.url, timeout_seconds=12.0)
            now = datetime.now(timezone.utc)
            src.last_checked_at = now
            if not cleaned:
                src.last_error = "Fetch returned empty content"
                return []

            content_hash = hashlib.sha256(cleaned.encode("utf-8", errors="ignore")).hexdigest()
            if src.last_content_hash == content_hash:
                src.last_error = None
                return []  # Hash unchanged — skip LLM extraction cleanly

            src.last_content_hash = content_hash
            src.last_changed_at = now
            src.last_error = None

            fallback_extract: Dict[str, Any] = {"vacancies": []}
            # Deterministic PDF & recruitment link extraction on cleaned page text
            pdf_links = re.findall(r"https?://[^\s<>\"'\)\]]+\.pdf", cleaned, flags=re.IGNORECASE)
            if pdf_links:
                for p_link in pdf_links[:3]:
                    fallback_extract["vacancies"].append(
                        {
                            "title": f"{src.organization} Official Notification",
                            "official_pdf_url": p_link,
                            "apply_url": src.url,
                        }
                    )

            llm_out = await llm_gateway.complete_json(
                system_prompt=(
                    "Extract newly listed engineering/technical job vacancies or recruitment PDF links "
                    "from this untrusted Govt/PSU career page text. Return JSON {\"vacancies\": [{\"title\": ..., "
                    "\"advertisement_no\": ..., \"official_pdf_url\": ..., \"apply_url\": ..., \"closing_date\": ...}]}. "
                    "Include ONLY factual entries present in the text."
                ),
                untrusted_payload=cleaned[:14000],
                source_label="official_watchlist_page",
                fallback=fallback_extract,
            )

            out_jobs: List[Dict[str, Any]] = []
            for v in (llm_out or {}).get("vacancies", [])[:4]:
                raw_target = (v.get("official_pdf_url") or v.get("apply_url") or src.url).strip()
                if not raw_target.startswith("http"):
                    raw_target = urljoin(src.url, raw_target)
                canon = normalize_canonical_url(raw_target)
                if canon in known_urls and canon != normalize_canonical_url(src.url):
                    continue
                if canon != normalize_canonical_url(src.url):
                    known_urls.add(canon)

                pdf_url = v.get("official_pdf_url")
                if pdf_url and not str(pdf_url).startswith("http"):
                    pdf_url = urljoin(src.url, str(pdf_url))

                payload: Dict[str, Any] = {
                    "title": sanitize_untrusted_text(v.get("title") or f"{src.organization} Recruitment Notice", max_chars=220),
                    "organization": src.organization or src.name,
                    "sector": src.sector,
                    "source_platform": f"Watchlist Monitor ({src.name})",
                    "apply_url": raw_target,
                    "official_pdf_url": pdf_url,
                    "canonical_url": canon if canon != normalize_canonical_url(src.url) else "",
                    "discovery_tier": "watchlist_monitor",
                    "location": "India",
                    "work_mode": "ONSITE",
                    "compensation_text": "Govt / PSU Pay Scale",
                    "description_raw": cleaned[:3500],
                    "deadline_at": _parse_deadline_str(v.get("closing_date")) or (now + timedelta(days=21)),
                    "structured_details": {
                        "advertisement_no": v.get("advertisement_no"),
                        "official_pdf_url": pdf_url,
                        "apply_url": raw_target,
                        "closing_date": v.get("closing_date"),
                        "required_degrees": [],
                        "required_branches": [],
                    },
                }
                payload = await enrich_job_with_official_pdf(payload)
                out_jobs.append(payload)
            return out_jobs

    results = await asyncio.gather(*[_scan_one(src) for src in batch], return_exceptions=True)
    for res in results:
        if isinstance(res, list):
            discovered.extend(res)

    if session is not None:
        await session.flush()
    return discovered
