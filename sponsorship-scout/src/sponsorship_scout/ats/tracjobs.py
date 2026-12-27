import asyncio
import aiohttp
from typing import List, Tuple, Dict
import urllib.parse
from bs4 import BeautifulSoup
from .html_utils import sanitize_jd_html
from .salary_utils import normalize_posted_at
from ..core.sponsorship_filter import parse_date_to_iso, extract_closing_date

def _parse_tracjobs_html(text: str) -> List[Dict]:
    jobs = []
    soup = BeautifulSoup(text, 'html.parser')
    job_blocks = soup.find_all('li', attrs={'data-test': 'search-result'})
    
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
                'url': f"https://www.jobs.nhs.uk{link}" if link.startswith('/') else link
            })
            
    return jobs

async def fetch_tracjobs(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    import random
    import time
    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url

    jobs = []
    page_sem = asyncio.Semaphore(6)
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
                            print(f"[TracJobs] Rate-limit circuit breaker triggered ({resp.status}); stopping politely.")
                            return None
                        await asyncio.sleep(5 * (attempt + 1))
                        continue
                    return None
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(1.0)
        return None
    
    async def fetch_page(term: str, page: int):
        if throttle_aborted:
            return []
        if term:
            encoded_term = urllib.parse.quote(term)
            url = f"https://www.jobs.nhs.uk/candidate/search/results?keyword={encoded_term}&page={page}"
        else:
            url = f"https://www.jobs.nhs.uk/candidate/search/results?page={page}"
            
        async with page_sem:
            await asyncio.sleep(random.uniform(0.05, 0.15))
            text = await polite_get(url, timeout=15)
            if text:
                return _parse_tracjobs_html(text)
        return []

    if search_terms:
        for term in search_terms:
            tasks = [fetch_page(term, page) for page in range(1, 6)]
            results = await asyncio.gather(*tasks)
            for parsed in results:
                if parsed:
                    jobs.extend(parsed)
    else:
        # 1. Always sweep the newest 80 unfiltered pages (~800 latest NHS roles)
        latest_results = await asyncio.gather(*(fetch_page("", p) for p in range(1, 81)))
        for parsed in latest_results:
            if parsed:
                jobs.extend(parsed)

        # 2. Queue-proof 3-slice deep sweep rotating every 12 hours (~100% of all ~12,700 NHS jobs every 36h)
        deep_slices = [
            (81, 500),
            (501, 920),
            (921, 1340),
        ]
        slice_idx = int(time.time() // (12 * 3600)) % len(deep_slices)
        slice_start, slice_end = deep_slices[slice_idx]

        for batch_start in range(slice_start, slice_end + 1, 40):
            if throttle_aborted:
                break
            batch_end = min(batch_start + 39, slice_end)
            batch_results = await asyncio.gather(*(fetch_page("", p) for p in range(batch_start, batch_end + 1)))
            non_empty = 0
            for parsed in batch_results:
                if parsed:
                    jobs.extend(parsed)
                    non_empty += 1
            if non_empty == 0:
                break

        # 3. Targeted 5-page sweeps across 22 high-demand NHS clinical, allied health & tech specialties
        specialty_terms = [
            "doctor", "nurse", "carer", "healthcare assistant", "consultant",
            "surgeon", "physiotherapist", "midwife", "paramedic", "pharmacist",
            "radiographer", "biomedical", "scientist", "psychologist", "therapist",
            "dentist", "software", "data", "analyst", "engineer", "finance", "manager"
        ]
        for term in specialty_terms:
            if throttle_aborted:
                break
            results = await asyncio.gather(*(fetch_page(term, p) for p in range(1, 6)))
            for parsed in results:
                if parsed:
                    jobs.extend(parsed)

        print(f"[TracJobs] Slice {slice_idx + 1}/3 (pages 1-80 + {slice_start}-{slice_end} + 22 keywords) collected {len(jobs)} raw NHS listings.")

    # Deduplicate jobs by canonical URL
    unique_jobs = list({j['url']: j for j in jobs if j.get('url')}.values())
    final_jobs = unique_jobs[:5500]

    # Skip re-downloading HTML detail pages for NHS jobs already stored in Supabase with full descriptions
    existing_ids = await asyncio.to_thread(get_existing_job_ids_with_desc, "jobs.nhs.uk")
    jobs_to_fetch = []
    cached_count = 0
    for job in final_jobs:
        if get_job_id_from_url(job['url']) in existing_ids:
            job['_already_in_db'] = True
            cached_count += 1
        else:
            jobs_to_fetch.append(job)

    print(f"[TracJobs] {cached_count} NHS jobs already in DB (skipping HTML fetch); fetching full descriptions for {len(jobs_to_fetch)} new NHS jobs...")

    detail_sem = asyncio.Semaphore(6)
    throttle_hits = 0
    throttle_aborted = False

    async def fetch_desc(job):
        if throttle_aborted or not job.get('url'):
            return
        async with detail_sem:
            await asyncio.sleep(random.uniform(0.15, 0.35))
            html = await polite_get(job['url'], timeout=12)
            if html:
                job['description'] = sanitize_jd_html(html, is_full_page=True)

    await asyncio.gather(*(fetch_desc(job) for job in jobs_to_fetch))
    return "TracJobs", final_jobs
