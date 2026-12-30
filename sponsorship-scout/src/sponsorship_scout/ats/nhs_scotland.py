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

BASE_URL = "https://apply.jobs.scot.nhs.uk"
LISTING_ENDPOINT = f"{BASE_URL}/Home/_JobCard"
MAX_LISTING_PAGES = 75
MAX_UNCACHED_DETAILS_PER_RUN = 250


def _parse_job_ids_from_cards(html: str) -> Tuple[List[str], int, bool]:
    """Returns (job_ids, total_match_records, is_valid_page)."""
    soup = BeautifulSoup(html, "html.parser")
    total_el = soup.find(id="totalMatchRecords")
    has_total_el = total_el is not None
    total = 0
    if total_el and total_el.get("value"):
        try:
            total = int(str(total_el.get("value")).strip())
        except ValueError:
            total = 0

    ids: List[str] = []
    seen = set()
    for a in soup.select('a[href*="JobDetail"]'):
        href = a.get("href") or ""
        m = re.search(r"JobId=(\d+)", href, re.IGNORECASE)
        if m:
            jid = m.group(1)
            if jid not in seen:
                seen.add(jid)
                ids.append(jid)
    is_valid = bool(ids) or (has_total_el and not is_error_shell_heading(soup))
    return ids, total, is_valid


def _extract_employer_board(soup: BeautifulSoup) -> str:
    for el in soup.find_all(["div", "p", "li", "span", "dd", "td"]):
        txt = clean_whitespace(el.get_text(" ", strip=True))
        m = re.match(r"^Employer\s*\(NHS\s+Board\)\s*:\s*(.+)$", txt, re.IGNORECASE)
        if m:
            board = clean_whitespace(m.group(1))
            if 2 <= len(board) <= 100:
                return board
    return ""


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

    board_name = _extract_employer_board(soup)
    org = ld_obj.get("hiringOrganization") or {}
    org_name = clean_whitespace(org.get("name") if isinstance(org, dict) else str(org or ""))
    company = board_name or org_name or "NHS Scotland"

    loc_raw = ld_obj.get("jobLocation")
    if isinstance(loc_raw, list) and loc_raw:
        loc_raw = loc_raw[0]
    addr = loc_raw.get("address") if isinstance(loc_raw, dict) else {}
    if not isinstance(addr, dict):
        addr = {}
    loc_parts = [
        clean_whitespace(addr.get("addressLocality") or ""),
        clean_whitespace(addr.get("postalCode") or ""),
    ]
    loc_parts = [p for p in loc_parts if p]
    location = f"{', '.join(dict.fromkeys(loc_parts))}, Scotland, UK" if loc_parts else "Scotland, UK"

    raw_desc = str(ld_obj.get("description") or "")
    clean_desc = sanitize_jd_html(raw_desc, is_full_page=False)
    if is_reread and len(clean_desc.strip()) < 80:
        return {}

    salary = ""
    base_sal = ld_obj.get("baseSalary")
    if isinstance(base_sal, dict):
        val_obj = base_sal.get("value")
        if isinstance(val_obj, dict):
            raw_sal = clean_whitespace(str(val_obj.get("value") or ""))
            if not raw_sal and val_obj.get("minValue") and val_obj.get("maxValue"):
                raw_sal = f"£{val_obj['minValue']} - £{val_obj['maxValue']}"
            salary = extract_gbp_salary(raw_sal) or ""
        elif val_obj:
            salary = extract_gbp_salary(str(val_obj)) or ""
    elif isinstance(base_sal, str) and base_sal:
        salary = extract_gbp_salary(base_sal) or ""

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
        "_source_platform": "nhs_scotland",
    }


async def fetch_nhs_scotland(
    session: aiohttp.ClientSession,
    search_terms: List[str],
    reread_budget=None,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
) -> Tuple[str, List[Dict]]:
    """Scrape live NHS Scotland vacancies from apply.jobs.scot.nhs.uk."""
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
    from ..core.source_store import get_store

    store = get_store()
    throttle_hits = 0
    throttle_aborted = False
    had_listing_error = False
    last_error_status = 0

    async def polite_get(url: str, params: Dict | None = None, headers: Dict | None = None, timeout: int = 15, track_listing: bool = False):
        nonlocal throttle_hits, throttle_aborted, had_listing_error, last_error_status
        if throttle_aborted:
            return None
        for attempt in range(2):
            try:
                async with session.get(url, params=params, headers=headers, timeout=timeout) as resp:
                    if resp.status == 200:
                        throttle_hits = 0
                        return await resp.text()
                    if resp.status in (429, 503):
                        if track_listing:
                            had_listing_error = True
                            last_error_status = resp.status
                        throttle_hits += 1
                        if throttle_hits >= 3:
                            throttle_aborted = True
                            return None
                        await asyncio.sleep(random.uniform(2.0, 4.0) * (attempt + 1))
                        continue
                    if track_listing:
                        had_listing_error = True
                        last_error_status = resp.status
                    return None
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
                else:
                    if track_listing:
                        had_listing_error = True
                        last_error_status = 0
                    return None
        return None

    all_ids: List[str] = []
    seen_ids: Set[str] = set()
    total_reported = 0
    had_overlap = False
    hit_cap = False
    ajax_headers = {"X-Requested-With": "XMLHttpRequest", "Referer": f"{BASE_URL}/Home/Job"}

    for page in range(1, MAX_LISTING_PAGES + 1):
        if throttle_aborted:
            break
        skip = (page - 1) * 12
        html = await polite_get(LISTING_ENDPOINT, params={"Skip": skip}, headers=ajax_headers, timeout=15, track_listing=True)
        if not html:
            had_listing_error = True
            break
        page_ids, page_total, is_valid = _parse_job_ids_from_cards(html)
        if not is_valid:
            had_listing_error = True
            last_error_status = 0
            break
        if page_total and page_total > total_reported:
            total_reported = page_total
        if not page_ids:
            break
        added_this_page = 0
        for jid in page_ids:
            if jid in seen_ids:
                had_overlap = True
            else:
                seen_ids.add(jid)
                all_ids.append(jid)
                added_this_page += 1
        if added_this_page == 0:
            break
        if total_reported and len(all_ids) >= total_reported:
            break
        await asyncio.sleep(random.uniform(0.15, 0.35))
    else:
        if total_reported == 0 or len(all_ids) < total_reported:
            hit_cap = True

    total_satisfied = (total_reported == 0) or (len(all_ids) >= total_reported)
    is_complete = (not had_listing_error) and (not throttle_aborted) and (not hit_cap) and (not had_overlap) and total_satisfied
    store.note_board(
        "portal",
        "jobs.scot.nhs.uk",
        last_error_status if (had_listing_error or throttle_aborted) else 200,
        uk_jobs=len(all_ids),
        extra={"capped": True} if hit_cap else None,
        complete=is_complete,
    )

    if not all_ids:
        print("[NHS Scotland] Found 0 live vacancies.")
        return "NHS Scotland", []

    existing_ids = get_existing_job_ids_with_desc("apply.jobs.scot.nhs.uk")
    stored_idx = stored_jobs_index or {}
    stored_set = existing_ids | set(stored_idx.keys())
    turned_down = store.rejected_ids("apply.jobs.scot.nhs.uk")

    listed_cached_ids = [
        get_job_id_from_url(f"{BASE_URL}/Job/JobDetail?JobId={jid}")
        for jid in all_ids
        if get_job_id_from_url(f"{BASE_URL}/Job/JobDetail?JobId={jid}") in existing_ids
    ]
    selected_rereads: Set[str] = (
        set(reread_budget.select_for_platform("nhs_scotland", listed_cached_ids))
        if reread_budget is not None
        else set()
    )

    cached_jobs: List[Dict] = []
    reread_urls: List[str] = []
    urls_to_fetch: List[str] = []

    for jid in all_ids:
        url = f"{BASE_URL}/Job/JobDetail?JobId={jid}"
        hashed = get_job_id_from_url(url)
        is_stored = hashed in stored_set
        if hashed in turned_down and not is_stored:
            continue
        if hashed in selected_rereads:
            reread_urls.append(url)
        elif hashed in existing_ids:
            cached_jobs.append({
                "title": "NHS Scotland Role",
                "company": "NHS Scotland",
                "location": "Scotland, UK",
                "salary": "",
                "url": url,
                "_already_in_db": True,
                "_source_platform": "nhs_scotland",
            })
        else:
            urls_to_fetch.append(url)

    sem = asyncio.Semaphore(5)

    async def fetch_detail(url: str, is_reread: bool = False):
        async with sem:
            if throttle_aborted:
                if is_reread:
                    return {
                        "title": "NHS Scotland Role",
                        "company": "NHS Scotland",
                        "location": "Scotland, UK",
                        "salary": "",
                        "url": url,
                        "_already_in_db": True,
                        "_source_platform": "nhs_scotland",
                    }
                return None
            await asyncio.sleep(random.uniform(0.2, 0.5))
            html = await polite_get(url, timeout=15, track_listing=False)
            if not html:
                if is_reread:
                    return {
                        "title": "NHS Scotland Role",
                        "company": "NHS Scotland",
                        "location": "Scotland, UK",
                        "salary": "",
                        "url": url,
                        "_already_in_db": True,
                        "_reread_attempted": True,
                        "_source_platform": "nhs_scotland",
                    }
                return None
            hashed = get_job_id_from_url(url)
            expected_title = (stored_idx.get(hashed) or {}).get("title") or ""
            job = _extract_job_from_detail_html(html, url, expected_title=expected_title, is_reread=is_reread)
            if job and job.get("title"):
                if is_reread:
                    job["_is_reread"] = True
                    job["_reread_attempted"] = True
                return job
            if is_reread:
                return {
                    "title": "NHS Scotland Role",
                    "company": "NHS Scotland",
                    "location": "Scotland, UK",
                    "salary": "",
                    "url": url,
                    "_already_in_db": True,
                    "_reread_attempted": True,
                    "_source_platform": "nhs_scotland",
                }
            return None

    reread_results: List[Dict] = []
    if reread_urls:
        rr = await asyncio.gather(*(fetch_detail(u, is_reread=True) for u in reread_urls))
        reread_results = [d for d in rr if d]

    fetched_jobs: List[Dict] = []
    batch = urls_to_fetch[:MAX_UNCACHED_DETAILS_PER_RUN]
    if batch:
        details = await asyncio.gather(*(fetch_detail(u, is_reread=False) for u in batch))
        fetched_jobs = [d for d in details if d]

    combined = reread_results + fetched_jobs + cached_jobs
    print(
        f"[NHS Scotland] Found {len(all_ids)} listings -> {len(reread_results)} re-reads + "
        f"{len(fetched_jobs)} fresh JDs (cap {MAX_UNCACHED_DETAILS_PER_RUN}) + {len(cached_jobs)} cached."
    )
    return "NHS Scotland", combined
