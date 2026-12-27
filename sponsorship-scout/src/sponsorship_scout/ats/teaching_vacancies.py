import asyncio
import json
import random
import re
from typing import Dict, List, Tuple
import aiohttp
from bs4 import BeautifulSoup
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

BASE_URL = "https://teaching-vacancies.service.gov.uk"


def _parse_listing_urls(html: str) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    seen = set()
    urls: List[str] = []
    for a in soup.select('a[href^="/jobs/"]'):
        href = (a.get("href") or "").split("?", 1)[0].split("#", 1)[0].strip()
        if not href or href.count("/") != 2 or len(href) <= 10:
            continue
        if href.endswith("/apply") or href.startswith("/jobs/"):
            if href.endswith("/apply"):
                continue
            full = f"{BASE_URL}{href}"
            if full not in seen:
                seen.add(full)
                urls.append(full)
    return urls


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
        # Filtered natively via ?visa_sponsorship_availability[]=true on GOV.UK DfE Teaching Vacancies
        "sponsorship_confirmed": True,
    }


async def fetch_teaching_vacancies(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    """Scrape UK schools & colleges explicitly offering visa sponsorship on DfE Teaching Vacancies (GOV.UK)."""
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url

    throttle_hits = 0
    throttle_aborted = False

    async def polite_get(url: str, timeout: int = 15):
        nonlocal throttle_hits, throttle_aborted
        if throttle_aborted:
            return None
        for attempt in range(2):
            try:
                async with session.get(url, timeout=timeout, ssl=False) as resp:
                    if resp.status == 200:
                        throttle_hits = 0
                        return await resp.text()
                    if resp.status in (429, 503):
                        throttle_hits += 1
                        if throttle_hits >= 4:
                            throttle_aborted = True
                            print(f"[TeachingVacancies] Rate-limit circuit breaker triggered ({resp.status}); stopping politely.")
                            return None
                        await asyncio.sleep(4 * (attempt + 1))
                        continue
                    return None
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
        return None

    # Sweep paginated results where schools explicitly selected "Visa sponsorship available"
    listing_urls: List[str] = []
    seen_urls = set()
    for page in range(1, 26):
        if throttle_aborted:
            break
        page_url = f"{BASE_URL}/jobs?visa_sponsorship_availability%5B%5D=true&page={page}"
        await asyncio.sleep(random.uniform(0.08, 0.2))
        html = await polite_get(page_url, timeout=15)
        if not html:
            break
        found = _parse_listing_urls(html)
        new_on_page = [u for u in found if u not in seen_urls]
        if not new_on_page:
            break
        for u in new_on_page:
            seen_urls.add(u)
            listing_urls.append(u)

    if not listing_urls:
        return "DfE Teaching Vacancies", []

    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "teaching-vacancies.service.gov.uk")
    jobs: List[Dict] = []
    urls_to_fetch: List[str] = []

    for u in listing_urls:
        if get_job_id_from_url(u) in existing_ids:
            jobs.append({
                "title": "",
                "company": "UK School / College",
                "location": "United Kingdom",
                "url": u,
                "_already_in_db": True,
            })
        else:
            urls_to_fetch.append(u)

    detail_sem = asyncio.Semaphore(5)

    async def fetch_detail(url: str):
        if throttle_aborted:
            return None
        async with detail_sem:
            await asyncio.sleep(random.uniform(0.08, 0.2))
            html = await polite_get(url, timeout=15)
            if not html:
                return None
            return _extract_job_from_detail_html(html, url)

    if urls_to_fetch:
        details = await asyncio.gather(*(fetch_detail(u) for u in urls_to_fetch))
        for item in details:
            if item and item.get("title"):
                jobs.append(item)

    print(
        f"[TeachingVacancies] Found {len(listing_urls)} visa-sponsored GOV.UK roles "
        f"({len(urls_to_fetch)} fetched fresh, {len(listing_urls) - len(urls_to_fetch)} cached)."
    )
    return "DfE Teaching Vacancies", jobs
