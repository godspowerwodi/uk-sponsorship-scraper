import aiohttp
from typing import List, Tuple, Dict, Optional
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, normalize_posted_at
from ..core.location_filter import is_uk_location
from ..core.source_store import get_store


def _greenhouse_location(job_json: Dict) -> str:
    primary = (job_json.get('location') or {}).get('name') or ''
    primary = primary.strip()
    offices = [
        (o.get('name') or '').strip()
        for o in (job_json.get('offices') or [])
        if isinstance(o, dict) and (o.get('name') or '').strip()
    ]
    if not offices:
        return primary
    primary_lower = primary.lower()
    generic_modes = {"hybrid", "in-office", "in office", "distributed", "remote", "distributed; hybrid", "hybrid; in-office"}
    office_str = "; ".join(dict.fromkeys(offices))
    if not primary or primary_lower in generic_modes:
        return f"{office_str} ({primary})" if primary else office_str
    extra = [o for o in dict.fromkeys(offices) if o.lower() not in primary_lower]
    return f"{primary}; {'; '.join(extra)}" if extra else primary


async def fetch_greenhouse(
    session: aiohttp.ClientSession,
    company: str,
    store=None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    st = store if store is not None else get_store()
    status = 0
    try:
        async with session.get(f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true", timeout=30) as resp:
            status = resp.status
            if status != 200:
                st.note_board("greenhouse", company, status, complete=False, discovery=discovery, reprobe=reprobe)
                return company, []
            data = await resp.json(content_type=None)
            if not isinstance(data, dict) or not isinstance(data.get('jobs'), list):
                st.note_board("greenhouse", company, 0, complete=False, discovery=discovery, reprobe=reprobe)
                return company, []
            jobs = []
            for j in data.get('jobs', []):
                if not isinstance(j, dict):
                    continue
                desc = sanitize_jd_html(j.get('content', ''), is_full_page=False)
                jobs.append({
                    'title': j.get('title') or '',
                    'location': _greenhouse_location(j),
                    'url': j.get('absolute_url') or '',
                    'salary': extract_gbp_salary(desc),
                    'posted_at': normalize_posted_at(j.get('first_published') or j.get('updated_at')),
                    'description': desc,
                    '_gh_board': company,
                    '_gh_id': str(j.get('id') or ''),
                    '_source_platform': 'greenhouse',
                })
            uk_count = sum(1 for j in jobs if is_uk_location(j.get('location') or '', url=j.get('url') or '', company=company))
            st.note_board(
                "greenhouse",
                company,
                200,
                uk_jobs=uk_count if jobs else (0 if st.get("greenhouse", company) else None),
                complete=True,
                discovery=discovery,
                reprobe=reprobe,
            )
            return company, jobs
    except Exception:
        st.note_board("greenhouse", company, 0, complete=False, discovery=discovery, reprobe=reprobe)
        return company, []
