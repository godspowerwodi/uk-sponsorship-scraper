import asyncio
import json
import random
import re
from typing import Dict, List, Tuple
import aiohttp
from bs4 import BeautifulSoup
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

BASE_URL = "https://apply.jobs.scot.nhs.uk"
LISTING_ENDPOINT = f"{BASE_URL}/Home/_JobCard"
MAX_LISTING_PAGES = 75  # ~900 live NHS Scotland jobs at 12/page (stops early via totalMatchRecords)
MAX_UNCACHED_DETAILS_PER_RUN = 250  # Polite cap per 6h run; backfills full board cleanly across runs


def _parse_job_ids_from_cards(html: str) -> Tuple[List[str], int]:
    soup = BeautifulSoup(html, "html.parser")
    total_el = soup.find(id="totalMatchRecords")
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
    return ids, total


def _extract_employer_board(soup: BeautifulSoup) -> str:
    for el in soup.find_all(["div", "p", "li", "span", "dd", "td"]):
        txt = clean_whitespace(el.get_text(" ", strip=True))
        m = re.match(r"^Employer\s*\(NHS\s+Board\)\s*:\s*(.+)$", txt, re.IGNORECASE)
        if m:
            board = clean_whitespace(m.group(1))
            if 2 <= len(board) <= 100:
                return board
    return ""


def _extract_job_from_detail_html(html: str, url: str) -> Dict:
    soup = BeautifulSoup(html, "html.parser")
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
    }


async def fetch_nhs_scotland(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    """Scrape live NHS Scotland vacancies from apply.jobs.scot.nhs.uk (JobTrain + schema.org JobPosting JSON-LD)."""
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url

    throttle_hits = 0
    throttle_aborted = False

    async def polite_get(url: str, params: Dict | None = None, headers: Dict | None = None, timeout: int = 15):
        nonlocal throttle_hits, throttle_aborted
        if throttle_aborted:
            return None
        for attempt in range(2):
            try:
                async with session.get(url, params=params, headers=headers, timeout=timeout, ssl=False) as resp:
                    if resp.status == 200:
                        throttle_hits = 0
                        return await resp.text()
                    if resp.status in (429, 503):
                        throttle_hits += 1
                        if throttle_hits >= 3:
                            throttle_aborted = True
                            return None
                        await asyncio.sleep(random.uniform(2.0, 4.0) * (attempt + 1))
                        continue
                    return None
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
                else:
                    return None
        return None

    # 1. Collect all active JobIds across paginated JobCard fragments
    all_ids: List[str] = []
    seen_ids = set()
    total_reported = 0
    ajax_headers = {"X-Requested-With": "XMLHttpRequest", "Referer": f"{BASE_URL}/Home/Job"}

    for page in range(1, MAX_LISTING_PAGES + 1):
        if throttle_aborted:
            break
        skip = (page - 1) * 12
        html = await polite_get(LISTING_ENDPOINT, params={"Skip": skip}, headers=ajax_headers, timeout=15)
        if not html:
            break
        page_ids, page_total = _parse_job_ids_from_cards(html)
        if page_total and not total_reported:
            total_reported = page_total
        if not page_ids:
            break
        added_this_page = 0
        for jid in page_ids:
            if jid not in seen_ids:
                seen_ids.add(jid)
                all_ids.append(jid)
                added_this_page += 1
        if added_this_page == 0:
            break
        if total_reported and len(all_ids) >= total_reported:
            break
        await asyncio.sleep(random.uniform(0.15, 0.35))

    if not all_ids:
        print("[NHS Scotland] Found 0 live vacancies.")
        return "NHS Scotland", []

    # 2. Skip detail downloads for jobs already stored with a JD in Supabase
    existing_ids = get_existing_job_ids_with_desc("apply.jobs.scot.nhs.uk")
    cached_jobs: List[Dict] = []
    urls_to_fetch: List[str] = []

    for jid in all_ids:
        url = f"{BASE_URL}/Job/JobDetail?JobId={jid}"
        if get_job_id_from_url(url) in existing_ids:
            cached_jobs.append({
                "title": "NHS Scotland Role",
                "company": "NHS Scotland",
                "location": "Scotland, UK",
                "salary": "",
                "url": url,
                "_already_in_db": True,
            })
        else:
            urls_to_fetch.append(url)

    # 3. Fetch full JobPosting JSON-LD detail pages politely (capped per run)
    sem = asyncio.Semaphore(5)

    async def fetch_detail(url: str):
        async with sem:
            if throttle_aborted:
                return None
            await asyncio.sleep(random.uniform(0.2, 0.5))
            html = await polite_get(url, timeout=15)
            if not html:
                return None
            job = _extract_job_from_detail_html(html, url)
            return job if job and job.get("title") else None

    fetched_jobs: List[Dict] = []
    batch = urls_to_fetch[:MAX_UNCACHED_DETAILS_PER_RUN]
    if batch:
        details = await asyncio.gather(*(fetch_detail(u) for u in batch))
        fetched_jobs = [d for d in details if d]

    combined = fetched_jobs + cached_jobs
    print(
        f"[NHS Scotland] Found {len(all_ids)} listings -> {len(fetched_jobs)} fresh JDs "
        f"(cap {MAX_UNCACHED_DETAILS_PER_RUN}) + {len(cached_jobs)} cached."
    )
    return "NHS Scotland", combined
