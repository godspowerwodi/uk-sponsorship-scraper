import aiohttp
from typing import List, Tuple, Dict
from .salary_utils import extract_gbp_salary, strip_html_fast

async def fetch_greenhouse(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    try:
        async with session.get(f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true", timeout=30, ssl=False) as resp:
            if resp.status == 200:
                data = await resp.json()
                jobs = []
                for j in data.get('jobs', []):
                    desc = strip_html_fast(j.get('content', ''))
                    jobs.append({
                        'title': j.get('title') or '',
                        'location': j.get('location',{}).get('name') or '',
                        'url': j.get('absolute_url') or '',
                        'salary': extract_gbp_salary(desc),
                        'description': desc
                    })
                return company, jobs
    except: pass
    return company, []
