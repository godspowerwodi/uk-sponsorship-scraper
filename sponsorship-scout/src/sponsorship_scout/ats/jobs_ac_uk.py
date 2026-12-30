import asyncio
import json
import random
import re
import urllib.parse
from typing import Dict, List, Optional, Set, Tuple
import aiohttp
from bs4 import BeautifulSoup
from ._polite import is_error_shell_heading, title_matches_expected
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

_EXCLUDE_TITLE_RE = re.compile(
    r'\b(studentship|phd\s+opportunity|doctoral\s+training|bursary|unpaid|volunteer)\b',
    re.IGNORECASE,
)

_UK_COUNTRY_RE = re.compile(
    r'\b(united kingdom|uk|gb|great britain|england|scotland|wales|northern ireland)\b',
    re.IGNORECASE,
)

_JOBS_AC_TOTAL_RE = re.compile(r"(?:of\s+)?(\d[\d,]*)\s+(?:jobs?|results?)\s+found|\bshowing\s+\d+\s*[-–]\s*\d+\s+of\s+(\d[\d,]*)", re.IGNORECASE)
_JOBS_AC_EMPTY_RE = re.compile(r"\b(?:no\s+jobs?\s+found|0\s+jobs?\s+found|no\s+matching\s+jobs)\b", re.IGNORECASE)


def _parse_search_page_with_meta(
    html: str,
    stored_ids: Optional[Set[str]] = None,
) -> Tuple[List[Dict], List[str], bool, int]:
    """Parse one jobs.ac.uk listing page.

    Returns: (kept_jobs, raw_card_urls, is_valid_page, reported_total).
    Raw card URLs are counted BEFORE studentship filtering so reported_total comparisons stay accurate.
    """
    from ..core.db_cache import get_job_id_from_url

    soup = BeautifulSoup(html, 'html.parser')
    stored_set = set(stored_ids or ())
    jobs: List[Dict] = []
    raw_urls: List[str] = []
    cards = soup.select('.j-search-result__result')

    page_text = " ".join(soup.get_text(" ", strip=True).split())
    reported_total = 0
    m_tot = _JOBS_AC_TOTAL_RE.search(page_text)
    if m_tot:
        raw_t = (m_tot.group(1) or m_tot.group(2) or "").replace(",", "")
        if raw_t.isdigit():
            reported_total = int(raw_t)

    for card in cards:
        link_el = card.select_one('.j-search-result__text a')
        emp_el = card.select_one('.j-search-result__employer')
        info_el = card.select_one('.j-search-result__info')
        if not link_el:
            continue
        href = (link_el.get('href', '') or '').split('?', 1)[0].split('#', 1)[0].strip()
        if not href:
            continue
        url = f"https://www.jobs.ac.uk{href}" if href.startswith('/') else href
        raw_urls.append(url)
        title = clean_whitespace(link_el.get_text(' ', strip=True))
        if not title:
            continue
        is_stored = get_job_id_from_url(url) in stored_set
        if not is_stored and _EXCLUDE_TITLE_RE.search(title):
            continue
        company = clean_whitespace(emp_el.get_text(' ', strip=True)) if emp_el else 'UK University'

        salary = ''
        if info_el:
            raw_info = clean_whitespace(info_el.get_text(' ', strip=True))
            salary = extract_gbp_salary(raw_info)

        jobs.append({
            'title': title,
            'company': company,
            'location': 'United Kingdom',
            'salary': salary,
            'url': url,
            'description': '',
            '_source_platform': 'jobs_ac_uk',
        })

    has_container = bool(
        cards
        or soup.select_one('.j-search-results, .j-search-content, #search-results')
        or _JOBS_AC_EMPTY_RE.search(page_text)
    )
    is_valid = bool(cards) or (has_container and not is_error_shell_heading(soup))
    return jobs, raw_urls, is_valid, reported_total


def _parse_search_page(html: str) -> List[Dict]:
    jobs, _, _, _ = _parse_search_page_with_meta(html)
    return jobs


def _extract_location_and_country(job_loc) -> Tuple[str, str]:
    loc_obj = job_loc[0] if isinstance(job_loc, list) and job_loc else job_loc
    if not isinstance(loc_obj, dict):
        return '', ''
    addr = loc_obj.get('address') or {}
    if not isinstance(addr, dict):
        return '', ''
    locality = clean_whitespace(addr.get('addressLocality') or '')
    region = clean_whitespace(addr.get('addressRegion') or '')
    country = clean_whitespace(addr.get('addressCountry') or '')
    if locality and country:
        return f"{locality}, UK" if _UK_COUNTRY_RE.search(country) else f"{locality}, {country}", country
    if locality:
        return f"{locality}, UK", country
    if region:
        return f"{region}, UK", country
    return 'United Kingdom', country


async def fetch_jobs_ac_uk(
    session: aiohttp.ClientSession,
    search_terms: List[str],
    reread_budget=None,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
) -> Tuple[str, List[Dict]]:
    """Scrape live UK university, research institute, STEM, IT & clinical roles from jobs.ac.uk."""
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
    from ..core.source_store import get_store

    store = get_store()
    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "jobs.ac.uk")
    stored_idx = stored_jobs_index or {}
    stored_set = existing_ids | set(stored_idx.keys())

    raw_jobs: List[Dict] = []
    raw_card_urls: Set[str] = set()
    throttle_hits = 0
    throttle_aborted = False
    had_listing_error = False
    last_error_status = 0
    max_reported_total = 0
    hit_page_cap = False
    had_overlap = False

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
                        if throttle_hits >= 5:
                            throttle_aborted = True
                            print(f"[jobs.ac.uk] Rate-limit circuit breaker triggered ({resp.status}); stopping politely.")
                            return None
                        await asyncio.sleep(5 * (attempt + 1))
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

    page_sem = asyncio.Semaphore(6)

    async def fetch_page_limited(term: str, page_idx: int):
        nonlocal had_listing_error, last_error_status, max_reported_total
        if throttle_aborted:
            return [], []
        start_index = page_idx * 25 + 1
        encoded = urllib.parse.quote(term) if term else ''
        url = f"https://www.jobs.ac.uk/search/?keywords={encoded}&sortOrder=0&pageSize=25&startIndex={start_index}"
        async with page_sem:
            await asyncio.sleep(random.uniform(0.05, 0.15))
            html = await polite_get(url, timeout=15, track_listing=True)
            if not html:
                return [], []
            parsed, card_urls, is_valid, rep_total = _parse_search_page_with_meta(html, stored_ids=stored_set)
            if rep_total > max_reported_total:
                max_reported_total = rep_total
            if not is_valid:
                had_listing_error = True
                last_error_status = 0
                return [], []
            return parsed, card_urls

    if search_terms:
        tasks = [fetch_page_limited(term, p) for term in search_terms for p in range(6)]
        results = await asyncio.gather(*tasks)
        for batch, c_urls in results:
            if batch:
                raw_jobs.extend(batch)
            raw_card_urls.update(c_urls)
    else:
        for start_page in range(0, 120, 20):
            if throttle_aborted:
                break
            batch_results = await asyncio.gather(
                *(fetch_page_limited("", p) for p in range(start_page, start_page + 20))
            )
            non_empty = 0
            for batch, c_urls in batch_results:
                if c_urls:
                    non_empty += 1
                    if any(u in raw_card_urls for u in c_urls):
                        had_overlap = True
                    raw_card_urls.update(c_urls)
                if batch:
                    raw_jobs.extend(batch)
            if non_empty == 0:
                break
            if start_page + 20 >= 120 and non_empty == 20:
                hit_page_cap = True

    all_unique = list({j['url']: j for j in raw_jobs if j.get('url')}.values())
    capped = hit_page_cap or (len(all_unique) > 3000)
    unique_jobs = all_unique[:3000]

    total_satisfied = (
        (max_reported_total == 0)
        if not raw_card_urls
        else (max_reported_total > 0 and len(raw_card_urls) >= max_reported_total)
    )
    is_complete = (
        (not had_listing_error)
        and (not throttle_aborted)
        and (not capped)
        and (not had_overlap)
        and total_satisfied
    )
    store.note_board(
        "portal",
        "jobs.ac.uk",
        last_error_status if (had_listing_error or throttle_aborted) else 200,
        uk_jobs=len(unique_jobs),
        extra={"capped": True} if capped else None,
        complete=is_complete,
    )

    if not unique_jobs:
        return "jobs.ac.uk", []

    turned_down = store.rejected_ids("jobs.ac.uk")
    listed_cached_ids = [
        get_job_id_from_url(j['url'])
        for j in unique_jobs
        if get_job_id_from_url(j['url']) in existing_ids
    ]
    selected_rereads: Set[str] = (
        set(reread_budget.select_for_platform("jobs_ac_uk", listed_cached_ids))
        if reread_budget is not None
        else set()
    )

    uk_verified_jobs: List[Dict] = []
    reread_jobs: List[Dict] = []
    jobs_to_fetch: List[Dict] = []
    for job in unique_jobs:
        jid = get_job_id_from_url(job['url'])
        is_stored = jid in stored_set
        if jid in turned_down and not is_stored:
            continue
        if jid in selected_rereads:
            job['_is_reread'] = True
            reread_jobs.append(job)
        elif jid in existing_ids:
            job['_already_in_db'] = True
            uk_verified_jobs.append(job)
        else:
            jobs_to_fetch.append(job)

    print(
        f"[jobs.ac.uk] {len(uk_verified_jobs)} jobs already in DB (skipping HTML fetch); "
        f"{len(reread_jobs)} rotating re-reads + {len(jobs_to_fetch)} new jobs..."
    )

    detail_sem = asyncio.Semaphore(6)
    throttle_hits = 0
    throttle_aborted = False

    async def enrich_job(job: Dict):
        is_reread = bool(job.get('_is_reread'))
        jid = get_job_id_from_url(job['url'])
        is_stored_blank = (not is_reread) and (jid in stored_set)
        if throttle_aborted:
            if is_reread or is_stored_blank:
                job['_already_in_db'] = True
                uk_verified_jobs.append(job)
            return
        async with detail_sem:
            try:
                await asyncio.sleep(random.uniform(0.10, 0.25))
                if is_reread:
                    job['_reread_attempted'] = True
                html = await polite_get(job['url'], timeout=12, track_listing=False)
                if not html:
                    if is_reread or is_stored_blank:
                        job['_already_in_db'] = True
                        uk_verified_jobs.append(job)
                    return
                soup = BeautifulSoup(html, 'html.parser')
                if is_reread and is_error_shell_heading(soup):
                    job['_already_in_db'] = True
                    uk_verified_jobs.append(job)
                    return
                ld_obj = None
                for ld_script in soup.find_all('script', type='application/ld+json'):
                    raw_ld = ld_script.string or ld_script.get_text()
                    if not raw_ld:
                        continue
                    try:
                        ld = json.loads(raw_ld)
                        items = ld if isinstance(ld, list) else [ld]
                        found = next((x for x in items if isinstance(x, dict) and x.get('@type') == 'JobPosting'), None)
                        if found:
                            ld_obj = found
                            break
                    except Exception:
                        continue

                if isinstance(ld_obj, dict):
                    ld_title = clean_whitespace(ld_obj.get('title') or '')
                    raw_desc = ld_obj.get('description') or ''
                    clean_desc = sanitize_jd_html(raw_desc, is_full_page=False) if raw_desc else ''
                    if is_reread:
                        expected_title = (stored_idx.get(jid) or {}).get('title') or job.get('title') or ''
                        if len(clean_desc.strip()) < 80 or not title_matches_expected(ld_title, expected_title):
                            job['_already_in_db'] = True
                            uk_verified_jobs.append(job)
                            return
                    loc_str, country = _extract_location_and_country(ld_obj.get('jobLocation'))
                    if not is_reread and not is_stored_blank and country and not _UK_COUNTRY_RE.search(country):
                        return
                    if loc_str:
                        job['location'] = loc_str
                    if ld_title:
                        job['title'] = ld_title
                    org_name = clean_whitespace((ld_obj.get('hiringOrganization') or {}).get('name') or '')
                    if org_name:
                        job['company'] = org_name
                    if clean_desc:
                        job['description'] = clean_desc
                    if not job.get('salary'):
                        job['salary'] = extract_gbp_salary(job['description'])
                    from ..core.sponsorship_filter import parse_date_to_iso, extract_closing_date
                    valid_through = parse_date_to_iso(ld_obj.get('validThrough') or '')
                    job['closing_date'] = valid_through or extract_closing_date(job.get('description') or '')
                    job['posted_at'] = normalize_posted_at(ld_obj.get('datePosted'))
                    uk_verified_jobs.append(job)
                    return

                # On a re-read, NEVER fall back to full-page HTML when JSON-LD JobPosting is missing!
                if is_reread:
                    job['_already_in_db'] = True
                    uk_verified_jobs.append(job)
                    return

                job['description'] = sanitize_jd_html(html, is_full_page=True, max_chars=12000)
                if not job.get('salary'):
                    job['salary'] = extract_gbp_salary(job['description'])
                from ..core.sponsorship_filter import extract_closing_date
                job['closing_date'] = extract_closing_date(job['description'])
                uk_verified_jobs.append(job)
            except Exception:
                if is_reread or is_stored_blank:
                    job['_already_in_db'] = True
                    uk_verified_jobs.append(job)

    if reread_jobs:
        await asyncio.gather(*(enrich_job(j) for j in reread_jobs))
    await asyncio.gather(*(enrich_job(j) for j in jobs_to_fetch))
    return "jobs.ac.uk", uk_verified_jobs
