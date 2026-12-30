"""
Polite scraper for Ministry of Justice & HM Prison and Probation Service (HMPPS)
official live job board (https://jobs.justice.gov.uk/careers/SearchJobs/).
"""

from __future__ import annotations

import asyncio
import html as _html
import random
import re
from typing import Dict, List, Optional, Set, Tuple
import aiohttp
from bs4 import BeautifulSoup

from ._polite import is_error_shell_heading, title_matches_expected
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary
from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
from ..core.source_store import get_store
from ..core.sponsorship_filter import extract_closing_date, parse_date_to_iso

_BASE_SEARCH_URL = (
    "https://jobs.justice.gov.uk/careers/SearchJobs/"
    "?listFilterMode=1&jobRecordsPerPage=6&jobOffset={offset}"
)
_LEADING_CAMPAIGN_PREFIX_RE = re.compile(r"^\d{4,7}\s*[:\-–—]\s*")
_TOTAL_RESULTS_RE = re.compile(r"\d+\s*[-–]\s*\d+\s+of\s+(\d+)", re.IGNORECASE)
_SPACEY_GBP_RE = re.compile(r"£\s*(\d{2,3})\s*,\s*(\d{3})")
_MOJ_EMPTY_RE = re.compile(r"\b(?:0\s+results|no\s+jobs\s+found|no\s+vacancies)\b", re.IGNORECASE)


def _clean_moj_title(raw_title: str) -> str:
    t = clean_whitespace(raw_title)
    t = _LEADING_CAMPAIGN_PREFIX_RE.sub("", t).strip()
    return t or clean_whitespace(raw_title)


def _normalize_moj_salary_band(raw_sal: str) -> str:
    s = clean_whitespace(raw_sal)
    if not s:
        return ""
    s = _SPACEY_GBP_RE.sub(r"£\1,\2", s)
    nums = [int(m.replace(",", "")) for m in re.findall(r"£(\d{2,3},\d{3})", s)]
    nums = [n for n in nums if 15000 <= n <= 350000]
    if len(nums) >= 2:
        lo, hi = min(nums), max(nums)
        return f"£{lo:,} - £{hi:,}" if hi > lo else f"£{lo:,}"
    if len(nums) == 1:
        return f"£{nums[0]:,}"
    return extract_gbp_salary(s)


def _parse_search_page_with_valid(html: str) -> Tuple[List[Dict], int, bool]:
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
    cards = soup.select("article.article--result")
    for card in cards:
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
                "_source_platform": "moj",
            }
        )

    has_container = bool(cards or m_tot or _MOJ_EMPTY_RE.search(page_text))
    is_valid = bool(cards) or (has_container and not is_error_shell_heading(soup))
    return jobs, total_found, is_valid


def _parse_search_page(html: str) -> Tuple[List[Dict], int]:
    jobs, total_found, _ = _parse_search_page_with_valid(html)
    return jobs, total_found


def _parse_detail_page(html: str, job: Dict, expected_title: Optional[str] = None, is_reread: bool = False) -> bool:
    """Parse MoJ detail page onto `job`. Returns True if structurally readable."""
    soup = BeautifulSoup(html, "html.parser")
    if is_reread and is_error_shell_heading(soup):
        return False
    main = soup.find("main") or soup
    if is_reread:
        h1 = soup.find("h1")
        page_heading = clean_whitespace(h1.get_text(" ", strip=True)) if h1 else (
            clean_whitespace(soup.title.get_text(" ", strip=True)) if soup.title else ""
        )
        if not title_matches_expected(_clean_moj_title(page_heading), expected_title or job.get("title") or ""):
            return False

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

    if is_reread and not desc_sections:
        return False

    detail_loc = info_fields.get("location") or ""
    if detail_loc:
        if "uk" not in detail_loc.lower() and "united kingdom" not in detail_loc.lower():
            job["location"] = f"{detail_loc}, United Kingdom"
        else:
            job["location"] = detail_loc

    detail_close = parse_date_to_iso(info_fields.get("closing date") or "")
    if detail_close:
        job["closing_date"] = detail_close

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
    if len(full_html) < 80:
        return False
    full_html = _SPACEY_GBP_RE.sub(r"£\1,\2", full_html)
    job["description"] = full_html

    exact_sal = extract_gbp_salary(full_html)
    if exact_sal:
        job["salary"] = exact_sal

    if not job.get("closing_date"):
        job["closing_date"] = extract_closing_date(full_html) or None
    return True


async def fetch_moj_justice(
    session: aiohttp.ClientSession,
    search_terms: List[str] = None,
    reread_budget=None,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
) -> Tuple[str, List[Dict]]:
    """Fetch live UK vacancies from Ministry of Justice & HMPPS (jobs.justice.gov.uk)."""
    store = get_store()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
    }

    throttle_aborted = False
    had_listing_error = False
    last_error_status = 0

    async def polite_get(url: str, timeout: int = 15, track_listing: bool = False) -> str:
        nonlocal throttle_aborted, had_listing_error, last_error_status
        if throttle_aborted:
            return ""
        for attempt in range(2):
            try:
                async with session.get(url, headers=headers, timeout=timeout) as resp:
                    if resp.status == 200:
                        return await resp.text()
                    if resp.status in (429, 503):
                        if track_listing:
                            had_listing_error = True
                            last_error_status = resp.status
                        if attempt == 0:
                            await asyncio.sleep(random.uniform(2.5, 4.5))
                            continue
                        throttle_aborted = True
                        return ""
                    if track_listing:
                        had_listing_error = True
                        last_error_status = resp.status
                    return ""
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
                    continue
                if track_listing:
                    had_listing_error = True
                    last_error_status = 0
                return ""
        return ""

    first_html = await polite_get(_BASE_SEARCH_URL.format(offset=0), track_listing=True)
    if not first_html:
        store.note_board("portal", "jobs.justice.gov.uk", last_error_status, complete=False)
        print("[MoJ/HMPPS] Initial search page unavailable; skipping this cycle.")
        return "Ministry of Justice", []

    page0_jobs, total_found, page0_valid = _parse_search_page_with_valid(first_html)
    if not page0_valid:
        store.note_board("portal", "jobs.justice.gov.uk", 0, complete=False)
        print("[MoJ/HMPPS] Initial search page returned an unrecognised shell.")
        return "Ministry of Justice", []
    if not page0_jobs:
        store.note_board("portal", "jobs.justice.gov.uk", 200, uk_jobs=0, complete=True)
        print("[MoJ/HMPPS] No vacancy cards parsed on page 1.")
        return "Ministry of Justice", []

    page_size = len(page0_jobs)
    max_jobs = min(total_found or 450, 600)
    hit_cap = bool(total_found and total_found > 600)
    raw_jobs: List[Dict] = list(page0_jobs)
    seen_urls: Set[str] = {j["url"] for j in page0_jobs if j.get("url")}
    had_overlap = False

    offsets = list(range(page_size, max_jobs, page_size))
    page_sem = asyncio.Semaphore(5)

    async def fetch_offset(off: int) -> List[Dict]:
        nonlocal had_listing_error, last_error_status
        if throttle_aborted:
            return []
        async with page_sem:
            await asyncio.sleep(random.uniform(0.10, 0.24))
            html = await polite_get(_BASE_SEARCH_URL.format(offset=off), track_listing=True)
            if not html:
                return []
            parsed, _, is_valid = _parse_search_page_with_valid(html)
            if not is_valid:
                had_listing_error = True
                last_error_status = 0
                return []
            return parsed

    for i in range(0, len(offsets), 15):
        if throttle_aborted:
            break
        batch = offsets[i:i + 15]
        results = await asyncio.gather(*(fetch_offset(off) for off in batch))
        non_empty = 0
        for parsed in results:
            if parsed:
                non_empty += 1
                for p in parsed:
                    u = p.get("url")
                    if u in seen_urls:
                        had_overlap = True
                    elif u:
                        seen_urls.add(u)
                        raw_jobs.append(p)
        if non_empty == 0:
            break

    unique_jobs = list({j["url"]: j for j in raw_jobs if j.get("url")}.values())
    total_satisfied = (total_found == 0) or (len(unique_jobs) >= min(total_found, 600))
    is_complete = (not had_listing_error) and (not throttle_aborted) and (not hit_cap) and (not had_overlap) and total_satisfied
    store.note_board(
        "portal",
        "jobs.justice.gov.uk",
        last_error_status if (had_listing_error or throttle_aborted) else 200,
        uk_jobs=len(unique_jobs),
        extra={"capped": True} if hit_cap else None,
        complete=is_complete,
    )

    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "jobs.justice.gov.uk")
    stored_idx = stored_jobs_index or {}
    stored_set = existing_ids | set(stored_idx.keys())
    turned_down = store.rejected_ids("jobs.justice.gov.uk")

    listed_cached_ids = [
        get_job_id_from_url(j["url"])
        for j in unique_jobs
        if get_job_id_from_url(j["url"]) in existing_ids
    ]
    selected_rereads: Set[str] = (
        set(reread_budget.select_for_platform("moj", listed_cached_ids))
        if reread_budget is not None
        else set()
    )

    reread_jobs: List[Dict] = []
    jobs_to_fetch: List[Dict] = []
    cached_count = 0
    for job in unique_jobs:
        job.pop("_business_unit", None)
        job.pop("_working_pattern", None)
        jid = get_job_id_from_url(job["url"])
        is_stored = jid in stored_set
        if jid in turned_down and not is_stored:
            continue
        if jid in selected_rereads:
            job["_is_reread"] = True
            job["_already_in_db"] = True
            reread_jobs.append(job)
        elif jid in existing_ids:
            job["_already_in_db"] = True
            cached_count += 1
        else:
            jobs_to_fetch.append(job)

    print(
        f"[MoJ/HMPPS] Collected {len(unique_jobs)} live vacancies (reported total: {total_found}); "
        f"{cached_count} cached in DB, {len(reread_jobs)} re-reads + {len(jobs_to_fetch)} new roles..."
    )

    detail_sem = asyncio.Semaphore(5)

    async def enrich_detail(job: Dict) -> None:
        if throttle_aborted or not job.get("url"):
            return
        is_reread = bool(job.get("_is_reread"))
        async with detail_sem:
            await asyncio.sleep(random.uniform(0.14, 0.30))
            if is_reread:
                job["_reread_attempted"] = True
            html = await polite_get(job["url"], timeout=15, track_listing=False)
            if not html:
                return
            jid = get_job_id_from_url(job["url"])
            expected_title = (stored_idx.get(jid) or {}).get("title") or job.get("title") or ""
            ok = _parse_detail_page(html, job, expected_title=expected_title, is_reread=is_reread)
            if ok and is_reread:
                job.pop("_already_in_db", None)

    if reread_jobs:
        await asyncio.gather(*(enrich_detail(j) for j in reread_jobs))
    await asyncio.gather(*(enrich_detail(j) for j in jobs_to_fetch))
    return "Ministry of Justice", [j for j in unique_jobs if get_job_id_from_url(j["url"]) not in turned_down or get_job_id_from_url(j["url"]) in stored_set]
