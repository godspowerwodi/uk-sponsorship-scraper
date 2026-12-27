import aiohttp
from typing import List, Tuple, Dict
import asyncio
import random
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, clean_whitespace, normalize_posted_at

def _ashby_salary(job_json: Dict) -> str:
    comp = job_json.get('compensation')
    if isinstance(comp, dict):
        summary = clean_whitespace(comp.get('compensationTierSummary') or '')
        if summary and ('£' in summary or 'GBP' in summary.upper()):
            parsed = extract_gbp_salary(summary)
            return parsed or summary
    return ''

def _ashby_location(job_json: Dict) -> str:
    locs = []
    primary = clean_whitespace(job_json.get('location') or '')
    if primary:
        locs.append(primary)
    for sec in (job_json.get('secondaryLocations') or []):
        if isinstance(sec, dict):
            sec_loc = clean_whitespace(sec.get('location') or '')
            if sec_loc and sec_loc not in locs:
                locs.append(sec_loc)
        elif isinstance(sec, str) and sec.strip():
            sec_loc = clean_whitespace(sec)
            if sec_loc not in locs:
                locs.append(sec_loc)
    return "; ".join(locs)


async def fetch_ashby(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    try:
        async with session.get(f"https://api.ashbyhq.com/posting-api/job-board/{company}?includeCompensation=true", timeout=30, ssl=False) as resp:
            if resp.status == 200:
                data = await resp.json()
                jobs = [{
                    'title': j.get('title') or '',
                    'location': _ashby_location(j),
                    'url': j.get('jobUrl') or '',
                    'salary': _ashby_salary(j),
                    'posted_at': normalize_posted_at(j.get('publishedAt') or j.get('publishedDate')),
                    'description': j.get('descriptionHtml') or j.get('descriptionPlain') or ''
                } for j in data.get('jobs', [])]

                sem = asyncio.Semaphore(5)
                async def fetch_desc(job):
                    async with sem:
                        if job.get('description'):
                            job['description'] = sanitize_jd_html(job['description'], is_full_page=False)
                        elif job['url']:
                            try:
                                await asyncio.sleep(random.uniform(0.1, 0.4))
                                async with session.get(job['url'], timeout=10, ssl=False) as r:
                                    if r.status == 200:
                                        html = await r.text()
                                        job['description'] = sanitize_jd_html(html, is_full_page=True)
                            except: pass
                        if not job.get('salary') and job.get('description'):
                            job['salary'] = extract_gbp_salary(job['description'])

                await asyncio.gather(*(fetch_desc(job) for job in jobs))
                return company, jobs
    except: pass
    return company, []
