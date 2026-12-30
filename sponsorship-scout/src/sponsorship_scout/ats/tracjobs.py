import asyncio
import re
import aiohttp
from typing import Dict, List, Optional, Set, Tuple
import urllib.parse
from bs4 import BeautifulSoup
from ._polite import is_error_shell_heading, title_matches_expected
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, normalize_posted_at
from ..core.sponsorship_filter import parse_date_to_iso, extract_closing_date

MAX_NHS_JOBS = 9000
NHS_DEEP_PAGE_CEILING = 1340
NHS_CEILING_JOBS = NHS_DEEP_PAGE_CEILING * 10
NHS_CEILING_WARN_JOBS = 11500

_NHS_TOTAL_RE = re.compile(r"(\d[\d,]*)\s+(?:jobs?|results?)\s+found", re.IGNORECASE)
_NHS_EMPTY_MARKER_RE = re.compile(r"\b(?:0\s+(?:jobs?|results?)|no\s+(?:jobs?|results?)\s+found)\b", re.IGNORECASE)


def _parse_tracjobs_page(text: str) -> Tuple[List[Dict], bool, int]:
    """Parse one NHS Jobs search page. Returns (jobs, is_valid_page, reported_total)."""
    soup = BeautifulSoup(text, 'html.parser')
    jobs = []
    job_blocks = soup.find_all('li', attrs={'data-test': 'search-result'})

    page_text = " ".join(soup.get_text(" ", strip=True).split())
    reported_total = 0
    m_tot = _NHS_TOTAL_RE.search(page_text)
    if m_tot:
        try:
            reported_total = int(m_tot.group(1).replace(",", ""))
        except ValueError:
            reported_total = 0

    for block in job_blocks:
        title_elem = block.find('a', attrs={'data-test': 'search-result-job-title'})
        loc_block = block.find('div', attrs={'data-test': 'search-result-location'})
        salary_elem = block.find('li', attrs={'data-test': 'search-result-salary'})
        closing_elem = block.find('li', attrs={'data-test': 'search-result-closingDate'})
        posted_elem = block.find('li', attrs={'data-test': 'search-result-publicationDate'})

        if title_elem and loc_block:
            title = title_elem.get_text(strip=True)
            link = (title_elem.get('href', '') or '').split('?', 1)[0].split('#', 1)[0].strip()

            h3_elem = loc_block.find('h3')
            company = ''
            location = ''
            if h3_elem:
                company = "".join(h3_elem.find_all(string=True, recursive=False)).strip()
                loc_elem = h3_elem.find('div', class_='location-font-size')
                if loc_elem:
                    location = loc_elem.get_text(strip=True)

            salary = ''
            if salary_elem:
                strong = salary_elem.find('strong')
                if strong:
                    salary = " ".join(strong.get_text(" ", strip=True).split())

            closing_date = ''
            if closing_elem:
                c_strong = closing_elem.find('strong')
                if c_strong:
                    closing_date = parse_date_to_iso(c_strong.get_text(" ", strip=True))
                if not closing_date:
                    closing_date = extract_closing_date(closing_elem.get_text(" ", strip=True))

            posted_at = ''
            if posted_elem:
                p_strong = posted_elem.find('strong')
                raw_p = p_strong.get_text(" ", strip=True) if p_strong else posted_elem.get_text(" ", strip=True)
                posted_at = normalize_posted_at(raw_p)

            jobs.append({
                'title': title,
                'company': company or "NHS",
                'location': location or 'UK',
                'salary': salary,
                'closing_date': closing_date,
                'posted_at': posted_at,
                'url': f"https://www.jobs.nhs.uk{link}" if link.startswith('/') else link,
                '_source_platform': 'tracjobs',
            })

    has_container = bool(
        job_blocks
        or soup.find(attrs={'data-test': 'search-result-heading'})
        or soup.find(class_=re.compile(r"nhsuk-pagination|search-results", re.I))
        or _NHS_EMPTY_MARKER_RE.search(page_text)
    )
    is_valid = bool(job_blocks) or (has_container and not is_error_shell_heading(soup))
    return jobs, is_valid, reported_total


def _parse_tracjobs_html(text: str) -> List[Dict]:
    jobs, _, _ = _parse_tracjobs_page(text)
    return jobs


def _extract_valid_nhs_detail(html: str, expected_title: str) -> Optional[str]:
    """Structural readability check for NHS England detail pages (used on re-reads)."""
    soup = BeautifulSoup(html, 'html.parser')
    if is_error_shell_heading(soup):
        return None
    container = (
        soup.find(id=re.compile(r"job_overview|job_summary|maincontent", re.I))
        or soup.find(class_=re.compile(r"nhsuk-main-wrapper|job-advert|vacancy-details", re.I))
        or soup.find("main")
    )
    if container is None:
        return None
    h1 = soup.find("h1")
    page_heading = clean_whitespace(h1.get_text(" ", strip=True)) if h1 else (
        clean_whitespace(soup.title.get_text(" ", strip=True)) if soup.title else ""
    )
    if not title_matches_expected(page_heading, expected_title):
        return None
    cleaned = sanitize_jd_html(str(container), is_full_page=True)
    if len(cleaned.strip()) < 80:
        return None
    return cleaned


async def fetch_tracjobs(
    session: aiohttp.ClientSession,
    search_terms: List[str],
    reread_budget=None,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
) -> Tuple[str, List[Dict]]:
    import random
    import time
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
    from ..core.source_store import get_store

    store = get_store()
    jobs: List[Dict] = []
    page_sem = asyncio.Semaphore(6)
    throttle_hits = 0
    throttle_aborted = False
    had_listing_error = False
    last_error_status = 0
    max_reported_total = 0
    hit_ceiling = False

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
                            print(f"[TracJobs] Rate-limit circuit breaker triggered ({resp.status}); stopping politely.")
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

    async def fetch_page(term: str, page: int):
        nonlocal had_listing_error, last_error_status, max_reported_total
        if throttle_aborted:
            return []
        if term:
            encoded_term = urllib.parse.quote(term)
            url = f"https://www.jobs.nhs.uk/candidate/search/results?keyword={encoded_term}&page={page}"
        else:
            url = f"https://www.jobs.nhs.uk/candidate/search/results?page={page}"

        async with page_sem:
            await asyncio.sleep(random.uniform(0.05, 0.15))
            text = await polite_get(url, timeout=15, track_listing=True)
            if not text:
                return []
            parsed, is_valid, rep_total = _parse_tracjobs_page(text)
            if rep_total > max_reported_total:
                max_reported_total = rep_total
            if not is_valid:
                had_listing_error = True
                last_error_status = 0
                return []
            return parsed

    deep_slices = [
        (81, 500),
        (501, 920),
        (921, NHS_DEEP_PAGE_CEILING),
    ]
    slice_idx = int(time.time() // (12 * 3600)) % len(deep_slices)

    if search_terms:
        for term in search_terms:
            tasks = [fetch_page(term, page) for page in range(1, 6)]
            results = await asyncio.gather(*tasks)
            for parsed in results:
                if parsed:
                    jobs.extend(parsed)
    else:
        latest_results = await asyncio.gather(*(fetch_page("", p) for p in range(1, 81)))
        for parsed in latest_results:
            if parsed:
                jobs.extend(parsed)

        slice_start, slice_end = deep_slices[slice_idx]
        for batch_start in range(slice_start, slice_end + 1, 40):
            if throttle_aborted:
                break
            batch_end = min(batch_start + 39, slice_end)
            batch_results = await asyncio.gather(*(fetch_page("", p) for p in range(batch_start, batch_end + 1)))
            non_empty = 0
            for idx_in_batch, parsed in enumerate(batch_results):
                if parsed:
                    jobs.extend(parsed)
                    non_empty += 1
                    if batch_start + idx_in_batch == NHS_DEEP_PAGE_CEILING:
                        hit_ceiling = True
            if non_empty == 0:
                break

        specialty_terms = [
            "doctor", "nurse", "carer", "healthcare assistant", "consultant",
            "surgeon", "physiotherapist", "midwife", "paramedic", "pharmacist",
            "radiographer", "biomedical", "scientist", "psychologist", "therapist",
            "dentist", "software", "data", "analyst", "engineer", "finance", "manager",
        ]
        for term in specialty_terms:
            if throttle_aborted:
                break
            results = await asyncio.gather(*(fetch_page(term, p) for p in range(1, 6)))
            for parsed in results:
                if parsed:
                    jobs.extend(parsed)

        print(f"[TracJobs] Slice {slice_idx + 1}/3 (pages 1-80 + {slice_start}-{slice_end} + 22 keywords) collected {len(jobs)} raw NHS listings.")

    if max_reported_total > NHS_CEILING_JOBS:
        hit_ceiling = True
    elif max_reported_total >= NHS_CEILING_WARN_JOBS:
        print(f"[TracJobs] WARNING: reported total {max_reported_total} is approaching the {NHS_CEILING_JOBS} deep-sweep page ceiling.")

    unique_jobs = list({j['url']: j for j in jobs if j.get('url')}.values())
    hit_cap = len(unique_jobs) > MAX_NHS_JOBS
    final_jobs = unique_jobs[:MAX_NHS_JOBS]
    if hit_cap:
        print(f"[TracJobs] {len(unique_jobs) - MAX_NHS_JOBS} listings over the {MAX_NHS_JOBS} limit were not read.")

    capped = hit_ceiling or hit_cap
    is_complete = (not had_listing_error) and (not throttle_aborted) and (not capped)
    slice_status = (last_error_status if (had_listing_error or throttle_aborted) else 200)
    store.note_board(
        "tracjobs",
        f"slice_{slice_idx}",
        slice_status,
        uk_jobs=len(unique_jobs),
        extra={"slice": slice_idx, "throttled": bool(had_listing_error or throttle_aborted), "capped": capped},
        complete=is_complete,
    )
    if capped:
        store.note_board("tracjobs", "nhs_england", 200, uk_jobs=len(unique_jobs), extra={"capped": True}, count=False, complete=False)

    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "jobs.nhs.uk")
    stored_idx = stored_jobs_index or {}
    stored_set = existing_ids | set(stored_idx.keys())
    turned_down = store.rejected_ids("jobs.nhs.uk")

    listed_cached_ids = [
        get_job_id_from_url(j['url'])
        for j in final_jobs
        if get_job_id_from_url(j['url']) in existing_ids
    ]
    selected_rereads: Set[str] = (
        set(reread_budget.select_for_platform("tracjobs", listed_cached_ids))
        if reread_budget is not None
        else set()
    )

    reread_jobs: List[Dict] = []
    jobs_to_fetch: List[Dict] = []
    cached_count = 0
    for job in final_jobs:
        jid = get_job_id_from_url(job['url'])
        is_stored = jid in stored_set
        if jid in turned_down and not is_stored:
            continue
        if jid in selected_rereads:
            job['_is_reread'] = True
            job['_already_in_db'] = True
            reread_jobs.append(job)
        elif jid in existing_ids:
            job['_already_in_db'] = True
            cached_count += 1
        else:
            jobs_to_fetch.append(job)

    print(
        f"[TracJobs] {cached_count} NHS jobs already in DB (skipping HTML fetch); "
        f"{len(reread_jobs)} rotating re-reads + {len(jobs_to_fetch)} new NHS jobs..."
    )

    detail_sem = asyncio.Semaphore(6)
    throttle_hits = 0
    throttle_aborted = False

    async def fetch_desc(job: Dict):
        if throttle_aborted or not job.get('url'):
            return
        is_reread = bool(job.get('_is_reread'))
        async with detail_sem:
            await asyncio.sleep(random.uniform(0.15, 0.35))
            if is_reread:
                job['_reread_attempted'] = True
            html = await polite_get(job['url'], timeout=12, track_listing=False)
            if not html:
                return
            if is_reread:
                jid = get_job_id_from_url(job['url'])
                expected_title = (stored_idx.get(jid) or {}).get('title') or job.get('title') or ''
                valid_desc = _extract_valid_nhs_detail(html, expected_title)
                if valid_desc:
                    job['description'] = valid_desc
                    job.pop('_already_in_db', None)
            else:
                job['description'] = sanitize_jd_html(html, is_full_page=True)

    # Run rotating re-reads BEFORE new-advert backfill
    if reread_jobs:
        await asyncio.gather(*(fetch_desc(job) for job in reread_jobs))
    await asyncio.gather(*(fetch_desc(job) for job in jobs_to_fetch))
    return "TracJobs", [j for j in final_jobs if get_job_id_from_url(j['url']) not in turned_down or get_job_id_from_url(j['url']) in stored_set]
