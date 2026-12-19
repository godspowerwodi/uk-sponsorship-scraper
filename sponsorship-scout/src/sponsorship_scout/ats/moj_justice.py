"""
Polite scraper for Ministry of Justice & HM Prison and Probation Service (HMPPS)
official live job board (https://jobs.justice.gov.uk/careers/SearchJobs/).

Covers ~400+ live UK vacancies including Prison Officers (SOC 3314 HC 791 concession),
Probation Officers, Psychologists, Legal, Policy, and MoJ Digital & Technology roles.
Uses DB-cache skipping so already-ingested jobs avoid redundant detail-page fetches,
and sanitizes all descriptions into clean, link-free semantic HTML.
"""

from __future__ import annotations

import asyncio
import html as _html
import random
import re
from typing import Dict, List, Tuple
import aiohttp
from bs4 import BeautifulSoup

from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary
from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
from ..core.sponsorship_filter import extract_closing_date, parse_date_to_iso

_BASE_SEARCH_URL = (
    "https://jobs.justice.gov.uk/careers/SearchJobs/"
    "?listFilterMode=1&jobRecordsPerPage=6&jobOffset={offset}"
)
_LEADING_CAMPAIGN_PREFIX_RE = re.compile(r"^\d{4,7}\s*[:\-–—]\s*")
_TOTAL_RESULTS_RE = re.compile(r"\d+\s*[-–]\s*\d+\s+of\s+(\d+)", re.IGNORECASE)
_SPACEY_GBP_RE = re.compile(r"£\s*(\d{2,3})\s*,\s*(\d{3})")


def _clean_moj_title(raw_title: str) -> str:
    t = clean_whitespace(raw_title)
    t = _LEADING_CAMPAIGN_PREFIX_RE.sub("", t).strip()
    return t or clean_whitespace(raw_title)


def _normalize_moj_salary_band(raw_sal: str) -> str:
    s = clean_whitespace(raw_sal)
    if not s:
        return ""
    s = _SPACEY_GBP_RE.sub(r"£\1,\2", s)
    # If multiple overlapping bands are comma-joined (e.g. "£20,001 to £30,000, £30,001 to £40,000"),
    # pick clean min - max across all parsed annual GBP amounts.
    nums = [int(m.replace(",", "")) for m in re.findall(r"£(\d{2,3},\d{3})", s)]
    nums = [n for n in nums if 15000 <= n <= 350000]
    if len(nums) >= 2:
        lo, hi = min(nums), max(nums)
        return f"£{lo:,} - £{hi:,}" if hi > lo else f"£{lo:,}"
    if len(nums) == 1:
        return f"£{nums[0]:,}"
    return extract_gbp_salary(s)


def _parse_search_page(html: str) -> Tuple[List[Dict], int]:
    soup = BeautifulSoup(html, "html.parser")
    total_found = 0
    page_text = " ".join(soup.get_text(" ", strip=True).split())
    m_tot = _TOTAL_RESULTS_RE.search(page_text)
    if m_tot:
        try:
            total_found = int(m_tot.group(1))
        except ValueError:
            total_found = 0

    jobs: List[Dict] = []
    for card in soup.select("article.article--result"):
        a = card.select_one("h3.article__header__text__title a[href*='/JobDetail/']")
        if not a or not a.get("href"):
            continue
        url = a["href"].split("?", 1)[0].split("#", 1)[0].strip()
        if url.startswith("/"):
            url = "https://jobs.justice.gov.uk" + url
        title = _clean_moj_title(a.get_text(" ", strip=True))
        if not title or not url:
            continue

        meta: Dict[str, str] = {}
        for info in card.select(".article__content--info"):
            lbl_el = info.select_one(".article__content--label")
            val_el = info.select_one(".paragraph")
            if lbl_el and val_el:
                k = clean_whitespace(lbl_el.get_text(" ", strip=True)).rstrip(":").lower()
                v = clean_whitespace(val_el.get_text(" ", strip=True))
                if k and v:
                    meta[k] = v

        business_unit = meta.get("business unit") or ""
        loc = f"{business_unit}, United Kingdom" if business_unit else "United Kingdom"
        salary = _normalize_moj_salary_band(meta.get("salary") or "")
        closing_iso = parse_date_to_iso(meta.get("closing date") or "")

        jobs.append(
            {
                "title": title,
                "company": "Ministry of Justice",
                "location": loc,
                "url": url,
                "salary": salary,
                "closing_date": closing_iso or None,
                "description": "",
                "_business_unit": business_unit,
                "_working_pattern": meta.get("working pattern") or "",
            }
        )

    return jobs, total_found


def _parse_detail_page(html: str, job: Dict) -> None:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main") or soup

    info_fields: Dict[str, str] = {}
    desc_sections: List[str] = []

    for art in main.find_all("article"):
        classes = " ".join(art.get("class") or []).lower()
        if any(skip in classes for skip in ("article--actions", "article--maps", "attachments-upload", "view-more")):
            continue

        heading_el = art.find(["h2", "h3"])
        heading = clean_whitespace(heading_el.get_text(" ", strip=True)) if heading_el else ""
        h_low = heading.lower()

        if "general information" in h_low:
            for field in art.select(".article__content__view__field"):
                lbl_el = field.select_one(".article__content__view__field__label")
                val_el = field.select_one(".article__content__view__field__value")
                if lbl_el and val_el:
                    k = clean_whitespace(lbl_el.get_text(" ", strip=True)).rstrip(":").lower()
                    v = clean_whitespace(val_el.get_text(" ", strip=True))
                    if k and v:
                        info_fields[k] = v
        elif "descriptions & requirements" in h_low or "job description" in h_low:
            if "attachment" in h_low:
                continue
            cleaned_sec = sanitize_jd_html(str(art), is_full_page=False, max_chars=22000)
            if cleaned_sec:
                desc_sections.append(cleaned_sec)

    # Enrich location, closing date, and exact GBP salary from detail fields + full JD
    detail_loc = info_fields.get("location") or ""
    if detail_loc:
        if "uk" not in detail_loc.lower() and "united kingdom" not in detail_loc.lower():
            job["location"] = f"{detail_loc}, United Kingdom"
        else:
            job["location"] = detail_loc

    detail_close = parse_date_to_iso(info_fields.get("closing date") or "")
    if detail_close:
        job["closing_date"] = detail_close

    # Build concise Role Summary header list from General Information + full sanitized JD
    summary_items = []
    for k, label in (
        ("business unit", "Business unit"),
        ("civil service grade", "Grade"),
        ("working time", "Working pattern"),
        ("location", "Location"),
    ):
        val = info_fields.get(k)
        if val:
            summary_items.append(f"<li><strong>{label}:</strong> {_html.escape(val)}</li>")

    full_parts = []
    if summary_items:
        full_parts.append("<h3>Role details</h3>\n<ul>" + "".join(summary_items) + "</ul>")
    if desc_sections:
        full_parts.extend(desc_sections)

    full_html = "\n".join(full_parts).strip()
    if full_html:
        # Normalize spaced GBP figures like "£ 38 , 316" -> "£38,316" inside JD HTML
        full_html = _SPACEY_GBP_RE.sub(r"£\1,\2", full_html)
        job["description"] = full_html

        exact_sal = extract_gbp_salary(full_html)
        if exact_sal:
            job["salary"] = exact_sal

        if not job.get("closing_date"):
            job["closing_date"] = extract_closing_date(full_html) or None


async def fetch_moj_justice(
    session: aiohttp.ClientSession, search_terms: List[str] = None
) -> Tuple[str, List[Dict]]:
    """Fetch live UK vacancies from Ministry of Justice & HMPPS (jobs.justice.gov.uk)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
    }

    throttle_aborted = False

    async def polite_get(url: str, timeout: int = 15) -> str:
        nonlocal throttle_aborted
        if throttle_aborted:
            return ""
        for attempt in range(2):
            try:
                async with session.get(url, headers=headers, timeout=timeout, ssl=False) as resp:
                    if resp.status == 200:
                        return await resp.text()
                    if resp.status in (429, 503):
                        if attempt == 0:
                            await asyncio.sleep(random.uniform(2.5, 4.5))
                            continue
                        throttle_aborted = True
                        return ""
                    return ""
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
                    continue
                return ""
        return ""

    # 1. Fetch page 0 first to determine live total vacancy count
    first_html = await polite_get(_BASE_SEARCH_URL.format(offset=0))
    if not first_html:
        print("[MoJ/HMPPS] Initial search page unavailable; skipping this cycle.")
        return "Ministry of Justice", []

    page0_jobs, total_found = _parse_search_page(first_html)
    if not page0_jobs:
        print("[MoJ/HMPPS] No vacancy cards parsed on page 1.")
        return "Ministry of Justice", []

    page_size = len(page0_jobs)  # Typically 6 per Avature page
    max_jobs = min(total_found or 450, 600)
    raw_jobs: List[Dict] = list(page0_jobs)

    # 2. Fetch remaining pagination offsets politely in small batches
    offsets = list(range(page_size, max_jobs, page_size))
    page_sem = asyncio.Semaphore(5)

    async def fetch_offset(off: int) -> List[Dict]:
        if throttle_aborted:
            return []
        async with page_sem:
            await asyncio.sleep(random.uniform(0.10, 0.24))
            html = await polite_get(_BASE_SEARCH_URL.format(offset=off))
            if not html:
                return []
            parsed, _ = _parse_search_page(html)
            return parsed

    for i in range(0, len(offsets), 15):
        if throttle_aborted:
            break
        batch = offsets[i : i + 15]
        results = await asyncio.gather(*(fetch_offset(off) for off in batch))
        non_empty = 0
        for parsed in results:
            if parsed:
                raw_jobs.extend(parsed)
                non_empty += 1
        if non_empty == 0:
            break

    # Deduplicate by canonical URL
    unique_jobs = list({j["url"]: j for j in raw_jobs if j.get("url")}.values())

    # 3. Skip re-downloading detail pages for MoJ/HMPPS jobs already stored in Supabase
    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "jobs.justice.gov.uk")
    jobs_to_fetch: List[Dict] = []
    cached_count = 0
    for job in unique_jobs:
        job.pop("_business_unit", None)
        job.pop("_working_pattern", None)
        if get_job_id_from_url(job["url"]) in existing_ids:
            job["_already_in_db"] = True
            cached_count += 1
        else:
            jobs_to_fetch.append(job)

    print(
        f"[MoJ/HMPPS] Collected {len(unique_jobs)} live vacancies (reported total: {total_found}); "
        f"{cached_count} cached in DB, fetching full descriptions for {len(jobs_to_fetch)} new roles..."
    )

    detail_sem = asyncio.Semaphore(5)

    async def enrich_detail(job: Dict) -> None:
        if throttle_aborted or not job.get("url"):
            return
        async with detail_sem:
            await asyncio.sleep(random.uniform(0.14, 0.30))
            html = await polite_get(job["url"], timeout=15)
            if html:
                _parse_detail_page(html, job)

    await asyncio.gather(*(enrich_detail(j) for j in jobs_to_fetch))
    return "Ministry of Justice", unique_jobs
