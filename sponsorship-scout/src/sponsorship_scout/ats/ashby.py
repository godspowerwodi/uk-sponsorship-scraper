import aiohttp
from typing import List, Tuple, Dict
import asyncio
import random
from bs4 import BeautifulSoup
from .salary_utils import extract_gbp_salary, clean_whitespace

def _ashby_salary(job_json: Dict) -> str:
    comp = job_json.get('compensation')
    if isinstance(comp, dict):
        summary = clean_whitespace(comp.get('compensationTierSummary') or '')
        if summary and ('£' in summary or 'GBP' in summary.upper()):
            parsed = extract_gbp_salary(summary)
            return parsed or summary
    return ''

async def fetch_ashby(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    try:
        async with session.get(f"https://api.ashbyhq.com/posting-api/job-board/{company}?includeCompensation=true", timeout=15, ssl=False) as resp:
            if resp.status == 200:
                data = await resp.json()
                jobs = [{
                    'title': j.get('title') or '',
                    'location': j.get('location') or '',
                    'url': j.get('jobUrl') or '',
                    'salary': _ashby_salary(j),
                    'description': j.get('descriptionPlain') or j.get('descriptionHtml') or ''
                } for j in data.get('jobs', [])]

                sem = asyncio.Semaphore(5)
                async def fetch_desc(job):
                    async with sem:
                        if job.get('description'):
                            job['description'] = BeautifulSoup(job['description'], 'html.parser').get_text(separator=' ', strip=True)
                        elif job['url']:
                            try:
                                await asyncio.sleep(random.uniform(0.1, 0.4))
                                async with session.get(job['url'], timeout=10, ssl=False) as r:
                                    if r.status == 200:
                                        html = await r.text()
                                        job['description'] = BeautifulSoup(html, 'html.parser').get_text(separator=' ', strip=True)
                            except: pass
                        if not job.get('salary') and job.get('description'):
                            job['salary'] = extract_gbp_salary(job['description'])

                await asyncio.gather(*(fetch_desc(job) for job in jobs))
                return company, jobs
    except: pass
    return company, []
