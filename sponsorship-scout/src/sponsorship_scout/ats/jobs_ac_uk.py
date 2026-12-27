import asyncio
import json
import random
import re
import urllib.parse
from typing import Dict, List, Tuple
import aiohttp
from bs4 import BeautifulSoup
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


def _parse_search_page(html: str) -> List[Dict]:
    jobs: List[Dict] = []
    soup = BeautifulSoup(html, 'html.parser')
    for card in soup.select('.j-search-result__result'):
        link_el = card.select_one('.j-search-result__text a')
        emp_el = card.select_one('.j-search-result__employer')
        info_el = card.select_one('.j-search-result__info')
        if not link_el:
            continue
        title = clean_whitespace(link_el.get_text(' ', strip=True))
        if not title or _EXCLUDE_TITLE_RE.search(title):
            continue
        href = (link_el.get('href', '') or '').split('?', 1)[0].split('#', 1)[0].strip()
        if not href:
            continue
        url = f"https://www.jobs.ac.uk{href}" if href.startswith('/') else href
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
        })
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


async def fetch_jobs_ac_uk(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    """Scrape live UK university, research institute, STEM, IT & clinical roles from jobs.ac.uk."""
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url

    raw_jobs: List[Dict] = []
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
                        if throttle_hits >= 5:
                            throttle_aborted = True
                            print(f"[jobs.ac.uk] Rate-limit circuit breaker triggered ({resp.status}); stopping politely.")
                            return None
                        await asyncio.sleep(5 * (attempt + 1))
                        continue
                    return None
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
        return None

    page_sem = asyncio.Semaphore(6)

    async def fetch_page_limited(term: str, page_idx: int):
        if throttle_aborted:
            return []
        start_index = page_idx * 25 + 1
        encoded = urllib.parse.quote(term) if term else ''
        url = f"https://www.jobs.ac.uk/search/?keywords={encoded}&sortOrder=0&pageSize=25&startIndex={start_index}"
        async with page_sem:
            await asyncio.sleep(random.uniform(0.05, 0.15))
            html = await polite_get(url, timeout=15)
            if html:
                return _parse_search_page(html)
        return []

    if search_terms:
        tasks = [
            fetch_page_limited(term, p)
            for term in search_terms
            for p in range(6)
        ]
        results = await asyncio.gather(*tasks)
        for batch in results:
            if batch:
                raw_jobs.extend(batch)
    else:
        # Full portal sweep in polite batches of 20 pages, stopping early once pages run out (~2,450 total live jobs)
        for start_page in range(0, 120, 20):
            if throttle_aborted:
                break
            batch_results = await asyncio.gather(
                *(fetch_page_limited("", p) for p in range(start_page, start_page + 20))
            )
            non_empty = 0
            for batch in batch_results:
                if batch:
                    raw_jobs.extend(batch)
                    non_empty += 1
            if non_empty == 0:
                break

    # Deduplicate by URL and cap cleanly at 3,000 (covers ~100% of jobs.ac.uk)
    unique_jobs = list({j['url']: j for j in raw_jobs if j.get('url')}.values())[:3000]
    if not unique_jobs:
        return "jobs.ac.uk", []

    # Skip re-downloading HTML detail pages for jobs.ac.uk roles already UK-verified & stored with descriptions
    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "jobs.ac.uk")
    uk_verified_jobs: List[Dict] = []
    jobs_to_fetch: List[Dict] = []
    for job in unique_jobs:
        if get_job_id_from_url(job['url']) in existing_ids:
            job['_already_in_db'] = True
            uk_verified_jobs.append(job)
        else:
            jobs_to_fetch.append(job)

    print(f"[jobs.ac.uk] {len(uk_verified_jobs)} jobs already in DB (skipping HTML fetch); fetching full descriptions for {len(jobs_to_fetch)} new jobs...")

    detail_sem = asyncio.Semaphore(6)
    throttle_hits = 0
    throttle_aborted = False

    async def enrich_job(job: Dict):
        if throttle_aborted:
            return
        async with detail_sem:
            try:
                await asyncio.sleep(random.uniform(0.10, 0.25))
                html = await polite_get(job['url'], timeout=12)
                if not html:
                    return
                soup = BeautifulSoup(html, 'html.parser')
                ld_script = soup.find('script', type='application/ld+json')
                if ld_script and ld_script.string:
                    try:
                        ld = json.loads(ld_script.string)
                        if isinstance(ld, list):
                            ld = next((x for x in ld if isinstance(x, dict) and x.get('@type') == 'JobPosting'), {})
                        if isinstance(ld, dict):
                            loc_str, country = _extract_location_and_country(ld.get('jobLocation'))
                            # Skip international non-UK university ads on jobs.ac.uk
                            if country and not _UK_COUNTRY_RE.search(country):
                                return
                            if loc_str:
                                job['location'] = loc_str
                            org_name = clean_whitespace((ld.get('hiringOrganization') or {}).get('name') or '')
                            if org_name:
                                job['company'] = org_name
                            raw_desc = ld.get('description') or ''
                            if raw_desc:
                                job['description'] = sanitize_jd_html(raw_desc, is_full_page=False)
                            if not job.get('salary'):
                                job['salary'] = extract_gbp_salary(job['description'])
                            from ..core.sponsorship_filter import parse_date_to_iso, extract_closing_date
                            valid_through = parse_date_to_iso(ld.get('validThrough') or '')
                            job['closing_date'] = valid_through or extract_closing_date(job.get('description') or '')
                            job['posted_at'] = normalize_posted_at(ld.get('datePosted'))
                            uk_verified_jobs.append(job)
                            return
                    except Exception:
                        pass
                # Fallback if JSON-LD missing
                job['description'] = sanitize_jd_html(html, is_full_page=True, max_chars=12000)
                if not job.get('salary'):
                    job['salary'] = extract_gbp_salary(job['description'])
                from ..core.sponsorship_filter import extract_closing_date
                job['closing_date'] = extract_closing_date(job['description'])
                uk_verified_jobs.append(job)
            except Exception:
                pass

    await asyncio.gather(*(enrich_job(j) for j in jobs_to_fetch))
    return "jobs.ac.uk", uk_verified_jobs
