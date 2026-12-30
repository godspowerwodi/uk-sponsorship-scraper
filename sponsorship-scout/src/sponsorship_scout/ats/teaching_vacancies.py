import asyncio
import json
import random
import re
from typing import Dict, List, Optional, Set, Tuple
import aiohttp
from bs4 import BeautifulSoup
from ._polite import is_error_shell_heading, title_matches_expected
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

BASE_URL = "https://teaching-vacancies.service.gov.uk"
MAX_LISTING_PAGES = 25

_TV_TOTAL_RE = re.compile(r"(\d[\d,]*)\s+jobs?\s+found|showing\s+\d+\s+to\s+\d+\s+of\s+(\d[\d,]*)", re.IGNORECASE)
_TV_EMPTY_RE = re.compile(r"\b(?:0\s+jobs|no\s+jobs\s+found|0\s+results)\b", re.IGNORECASE)


def _parse_listing_page(html: str) -> Tuple[List[str], bool, int]:
    """Returns (urls, is_valid_page, reported_total)."""
    soup = BeautifulSoup(html, "html.parser")
    seen = set()
    urls: List[str] = []
    for a in soup.select('a[href^="/jobs/"]'):
        href = (a.get("href") or "").split("?", 1)[0].split("#", 1)[0].strip()
        if not href or href.count("/") != 2 or len(href) <= 10:
            continue
        if href.endswith("/apply"):
            continue
        full = f"{BASE_URL}{href}"
        if full not in seen:
            seen.add(full)
            urls.append(full)

    page_text = " ".join(soup.get_text(" ", strip=True).split())
    reported_total = 0
    m_tot = _TV_TOTAL_RE.search(page_text)
    if m_tot:
        raw_t = (m_tot.group(1) or m_tot.group(2) or "").replace(",", "")
        if raw_t.isdigit():
            reported_total = int(raw_t)

    has_container = bool(
        urls
        or (soup.find("main") and (_TV_EMPTY_RE.search(page_text) or soup.select_one(".search-results, .vacancies, [data-controller*='search']")))
    )
    is_valid = bool(urls) or (has_container and not is_error_shell_heading(soup))
    return urls, is_valid, reported_total


def _parse_listing_urls(html: str) -> List[str]:
    urls, _, _ = _parse_listing_page(html)
    return urls


def _extract_job_from_detail_html(html: str, url: str, expected_title: Optional[str] = None, is_reread: bool = False) -> Dict:
    soup = BeautifulSoup(html, "html.parser")
    if is_reread and is_error_shell_heading(soup):
        return {}
    ld_obj = None
    for sc in soup.select('script[type="application/ld+json"]'):
        raw = sc.string or sc.get_text()
        if not raw:
            continue
        try:
            parsed = json.loads(raw.strip())
        except Exception:
            continue
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                ld_obj = item
                break
        if ld_obj:
            break

    if not ld_obj:
        return {}

    title = clean_whitespace(ld_obj.get("title") or "")
    if not title:
        return {}
    if is_reread and not title_matches_expected(title, expected_title):
        return {}

    org = ld_obj.get("hiringOrganization") or {}
    company = clean_whitespace(org.get("name") if isinstance(org, dict) else str(org or ""))
    if not company:
        company = "UK School / College"

    loc_raw = ld_obj.get("jobLocation")
    if isinstance(loc_raw, list) and loc_raw:
        loc_raw = loc_raw[0]
    addr = loc_raw.get("address") if isinstance(loc_raw, dict) else {}
    if not isinstance(addr, dict):
        addr = {}
    loc_parts = [
        clean_whitespace(addr.get("addressLocality") or ""),
        clean_whitespace(addr.get("addressRegion") or ""),
    ]
    loc_parts = [p for p in loc_parts if p]
    location = ", ".join(dict.fromkeys(loc_parts)) + ", UK" if loc_parts else "United Kingdom"

    salary = ""
    base_sal = ld_obj.get("baseSalary")
    if isinstance(base_sal, dict):
        val_obj = base_sal.get("value")
        if isinstance(val_obj, dict):
            raw_sal = clean_whitespace(str(val_obj.get("value") or ""))
            if not raw_sal and val_obj.get("minValue") and val_obj.get("maxValue"):
                raw_sal = f"£{val_obj['minValue']} - £{val_obj['maxValue']}"
            salary = extract_gbp_salary(raw_sal) or raw_sal[:120]
        elif val_obj:
            salary = extract_gbp_salary(str(val_obj)) or clean_whitespace(str(val_obj))[:120]

    raw_desc = str(ld_obj.get("description") or "")
    clean_desc = sanitize_jd_html(raw_desc)
    if is_reread and len(clean_desc.strip()) < 80:
        return {}
    if not salary and clean_desc:
        salary = extract_gbp_salary(clean_desc)

    valid_through = clean_whitespace(str(ld_obj.get("validThrough") or ""))
    closing_date = ""
    m_date = re.match(r"^(\d{4}-\d{2}-\d{2})", valid_through)
    if m_date:
        closing_date = m_date.group(1)

    return {
        "title": title,
        "company": company,
        "location": location,
        "salary": salary,
        "url": url,
        "description": clean_desc,
        "closing_date": closing_date,
        "posted_at": normalize_posted_at(ld_obj.get("datePosted")),
        "sponsorship_confirmed": True,
        "_source_platform": "teaching_vacancies",
    }


async def fetch_teaching_vacancies(
    session: aiohttp.ClientSession,
    search_terms: List[str],
    reread_budget=None,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
) -> Tuple[str, List[Dict]]:
    """Scrape UK schools & colleges explicitly offering visa sponsorship on DfE Teaching Vacancies (GOV.UK)."""
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
    from ..core.source_store import get_store

    store = get_store()
    throttle_hits = 0
    throttle_aborted = False
    had_listing_error = False
    last_error_status = 0

    async def polite_get(url: str, timeout: int = 15, track_listing: bool = False):
        nonlocal throttle_hits, throttle_aborted, had_listing_error, last_error_status
        if throttle_aborted:
            return None
        for attempt in range(2):
            try:
                async with session.get(url, timeout=timeout) as resp:
                    if resp.status == 200:
                        throttle_hits = 0
                        return await resp.text()
                    if resp.status in (429, 503):
                        if track_listing:
                            had_listing_error = True
                            last_error_status = resp.status
                        throttle_hits += 1
                        if throttle_hits >= 4:
                            throttle_aborted = True
                            print(f"[TeachingVacancies] Rate-limit circuit breaker triggered ({resp.status}); stopping politely.")
                            return None
                        await asyncio.sleep(4 * (attempt + 1))
                        continue
                    if track_listing:
                        had_listing_error = True
                        last_error_status = resp.status
                    return None
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
                elif track_listing:
                    had_listing_error = True
                    last_error_status = 0
        return None

    listing_urls: List[str] = []
    seen_urls: Set[str] = set()
    max_reported_total = 0
    hit_cap = False

    for page in range(1, MAX_LISTING_PAGES + 1):
        if throttle_aborted:
            break
        page_url = f"{BASE_URL}/jobs?visa_sponsorship_availability%5B%5D=true&page={page}"
        await asyncio.sleep(random.uniform(0.08, 0.2))
        html = await polite_get(page_url, timeout=15, track_listing=True)
        if not html:
            had_listing_error = True
            break
        found, is_valid, rep_total = _parse_listing_page(html)
        if not is_valid:
            had_listing_error = True
            last_error_status = 0
            break
        if rep_total > max_reported_total:
            max_reported_total = rep_total
        new_on_page = [u for u in found if u not in seen_urls]
        if not new_on_page:
            break
        for u in new_on_page:
            seen_urls.add(u)
            listing_urls.append(u)
    else:
        if max_reported_total == 0 or len(listing_urls) < max_reported_total:
            hit_cap = True

    total_satisfied = (max_reported_total == 0) or (len(listing_urls) >= max_reported_total)
    is_complete = (not had_listing_error) and (not throttle_aborted) and (not hit_cap) and total_satisfied
    store.note_board(
        "portal",
        "teaching-vacancies.service.gov.uk",
        last_error_status if (had_listing_error or throttle_aborted) else 200,
        uk_jobs=len(listing_urls),
        extra={"capped": True} if hit_cap else None,
        complete=is_complete,
    )

    if not listing_urls:
        return "DfE Teaching Vacancies", []

    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "teaching-vacancies.service.gov.uk")
    stored_idx = stored_jobs_index or {}
    stored_set = existing_ids | set(stored_idx.keys())
    turned_down = store.rejected_ids("teaching-vacancies.service.gov.uk")

    listed_cached_ids = [
        get_job_id_from_url(u)
        for u in listing_urls
        if get_job_id_from_url(u) in existing_ids
    ]
    selected_rereads: Set[str] = (
        set(reread_budget.select_for_platform("teaching_vacancies", listed_cached_ids))
        if reread_budget is not None
        else set()
    )

    jobs: List[Dict] = []
    reread_urls: List[str] = []
    urls_to_fetch: List[str] = []

    for u in listing_urls:
        hashed = get_job_id_from_url(u)
        is_stored = hashed in stored_set
        if hashed in turned_down and not is_stored:
            continue
        if hashed in selected_rereads:
            reread_urls.append(u)
        elif hashed in existing_ids:
            jobs.append({
                "title": "",
                "company": "UK School / College",
                "location": "United Kingdom",
                "url": u,
                "_already_in_db": True,
                "_source_platform": "teaching_vacancies",
            })
        else:
            urls_to_fetch.append(u)

    detail_sem = asyncio.Semaphore(5)

    async def fetch_detail(url: str, is_reread: bool = False):
        if throttle_aborted:
            if is_reread:
                return {
                    "title": "",
                    "company": "UK School / College",
                    "location": "United Kingdom",
                    "url": url,
                    "_already_in_db": True,
                    "_source_platform": "teaching_vacancies",
                }
            return None
        async with detail_sem:
            await asyncio.sleep(random.uniform(0.08, 0.2))
            html = await polite_get(url, timeout=15, track_listing=False)
            if not html:
                if is_reread:
                    return {
                        "title": "",
                        "company": "UK School / College",
                        "location": "United Kingdom",
                        "url": url,
                        "_already_in_db": True,
                        "_reread_attempted": True,
                        "_source_platform": "teaching_vacancies",
                    }
                return None
            hashed = get_job_id_from_url(url)
            expected_title = (stored_idx.get(hashed) or {}).get("title") or ""
            item = _extract_job_from_detail_html(html, url, expected_title=expected_title, is_reread=is_reread)
            if item and item.get("title"):
                if is_reread:
                    item["_is_reread"] = True
                    item["_reread_attempted"] = True
                return item
            if is_reread:
                return {
                    "title": "",
                    "company": "UK School / College",
                    "location": "United Kingdom",
                    "url": url,
                    "_already_in_db": True,
                    "_reread_attempted": True,
                    "_source_platform": "teaching_vacancies",
                }
            return None

    if reread_urls:
        rr = await asyncio.gather(*(fetch_detail(u, is_reread=True) for u in reread_urls))
        for item in rr:
            if item:
                jobs.append(item)

    if urls_to_fetch:
        details = await asyncio.gather(*(fetch_detail(u, is_reread=False) for u in urls_to_fetch))
        for item in details:
            if item and item.get("title"):
                jobs.append(item)

    print(
        f"[TeachingVacancies] Found {len(listing_urls)} visa-sponsored GOV.UK roles "
        f"({len(reread_urls)} re-reads, {len(urls_to_fetch)} fetched fresh, {len(listing_urls) - len(urls_to_fetch) - len(reread_urls)} cached)."
    )
    return "DfE Teaching Vacancies", jobs
