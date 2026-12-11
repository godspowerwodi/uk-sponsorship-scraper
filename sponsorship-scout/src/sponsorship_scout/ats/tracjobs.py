import asyncio
import aiohttp
from typing import List, Tuple, Dict
import urllib.parse
from bs4 import BeautifulSoup

def _parse_tracjobs_html(text: str) -> List[Dict]:
    jobs = []
    soup = BeautifulSoup(text, 'html.parser')
    job_blocks = soup.find_all('li', attrs={'data-test': 'search-result'})
    
    for block in job_blocks:
        title_elem = block.find('a', attrs={'data-test': 'search-result-job-title'})
        loc_block = block.find('div', attrs={'data-test': 'search-result-location'})
        salary_elem = block.find('li', attrs={'data-test': 'search-result-salary'})
        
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
            
            jobs.append({
                'title': title,
                'company': company or "NHS",
                'location': location or 'UK',
                'salary': salary,
                'url': f"https://www.jobs.nhs.uk{link}" if link.startswith('/') else link
            })
            
    return jobs

async def fetch_tracjobs(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    jobs = []
    page_sem = asyncio.Semaphore(10)
    
    async def fetch_page(term: str, page: int):
        if term:
            encoded_term = urllib.parse.quote(term)
            url = f"https://www.jobs.nhs.uk/candidate/search/results?keyword={encoded_term}&page={page}"
        else:
            url = f"https://www.jobs.nhs.uk/candidate/search/results?page={page}"
            
        async with page_sem:
            try:
                async with session.get(url, timeout=15, ssl=False) as resp:
                    if resp.status == 200:
                        text = await resp.text()
                        return _parse_tracjobs_html(text)
            except Exception:
                pass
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
        import time
        deep_slices = [
            (81, 500),
            (501, 920),
            (921, 1340),
        ]
        slice_idx = int(time.time() // (12 * 3600)) % len(deep_slices)
        slice_start, slice_end = deep_slices[slice_idx]

        for batch_start in range(slice_start, slice_end + 1, 40):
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
            results = await asyncio.gather(*(fetch_page(term, p) for p in range(1, 6)))
            for parsed in results:
                if parsed:
                    jobs.extend(parsed)

        print(f"[TracJobs] Slice {slice_idx + 1}/3 (pages 1-80 + {slice_start}-{slice_end} + 22 keywords) collected {len(jobs)} raw NHS listings.")

    # Deduplicate jobs by canonical URL
    unique_jobs = list({j['url']: j for j in jobs if j.get('url')}.values())
    final_jobs = unique_jobs[:5500]
    print(f"[TracJobs] Fetching full descriptions for {len(final_jobs)} unique NHS jobs...")
    
    sem = asyncio.Semaphore(10)
    import random
    async def fetch_desc(job):
        async with sem:
            if job.get('url'):
                try:
                    await asyncio.sleep(random.uniform(0.05, 0.25))
                    async with session.get(job['url'], timeout=10, ssl=False) as r:
                        if r.status == 200:
                            html = await r.text()
                            job['description'] = BeautifulSoup(html, 'html.parser').get_text(separator=' ', strip=True)
                except: pass
            
    await asyncio.gather(*(fetch_desc(job) for job in final_jobs))
    return "TracJobs", final_jobs
