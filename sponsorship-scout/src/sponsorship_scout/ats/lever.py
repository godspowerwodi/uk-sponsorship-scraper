import aiohttp
from typing import List, Tuple, Dict
from .salary_utils import extract_gbp_salary, strip_html_fast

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

def _lever_full_description(j: Dict) -> str:
    parts = []
    main = j.get('descriptionPlain') or strip_html_fast(j.get('description') or '')
    if main and main.strip():
        parts.append(main.strip())
    for lst in (j.get('lists') or []):
        if not isinstance(lst, dict):
            continue
        heading = (lst.get('text') or '').strip()
        content = strip_html_fast(lst.get('content') or '')
        if heading and content:
            parts.append(f"{heading}\n{content}")
        elif content:
            parts.append(content)
    extra = j.get('additionalPlain') or strip_html_fast(j.get('additional') or '')
    if extra and extra.strip():
        parts.append(extra.strip())
    return "\n\n".join(parts).strip()

async def fetch_lever(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    try:
        async with session.get(f"https://api.lever.co/v0/postings/{company}", timeout=15, ssl=False) as resp:
            if resp.status == 200:
                data = await resp.json()
                jobs = []
                for j in data:
                    desc = _lever_full_description(j)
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
