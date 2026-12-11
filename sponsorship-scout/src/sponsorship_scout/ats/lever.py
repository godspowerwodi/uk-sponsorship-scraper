import aiohttp
from typing import List, Tuple, Dict
from .salary_utils import extract_gbp_salary

def _lever_salary(job_json: Dict, desc: str) -> str:
    sr = job_json.get('salaryRange')
    if isinstance(sr, dict) and str(sr.get('currency') or '').upper() == 'GBP':
        lo = sr.get('min')
        hi = sr.get('max')
        if lo and hi:
            return f"£{int(lo):,} - £{int(hi):,}"
        if lo:
            return f"£{int(lo):,}"
        if hi:
            return f"£{int(hi):,}"
    return extract_gbp_salary(desc)

async def fetch_lever(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    try:
        async with session.get(f"https://api.lever.co/v0/postings/{company}", timeout=15, ssl=False) as resp:
            if resp.status == 200:
                data = await resp.json()
                jobs = []
                for j in data:
                    desc = j.get('descriptionPlain') or j.get('description') or ''
                    cats = j.get('categories') or {}
                    locs = []
                    primary_loc = (cats.get('location') or '').strip()
                    if primary_loc:
                        locs.append(primary_loc)
                    for extra_loc in (cats.get('allLocations') or []):
                        if isinstance(extra_loc, str) and extra_loc.strip() and extra_loc.strip() not in locs:
                            locs.append(extra_loc.strip())
                    jobs.append({
                        'title': j.get('text') or '',
                        'location': "; ".join(locs),
                        'url': j.get('hostedUrl') or '',
                        'salary': _lever_salary(j, desc),
                        'description': desc
                    })
                return company, jobs
    except: pass
    return company, []
