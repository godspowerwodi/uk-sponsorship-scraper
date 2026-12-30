import html as _html
import aiohttp
from typing import List, Tuple, Dict
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, normalize_posted_at
from ..core.location_filter import is_uk_location
from ..core.source_store import get_store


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
    main = sanitize_jd_html(j.get('description') or j.get('descriptionPlain') or '', is_full_page=False)
    if main:
        parts.append(main)
    for lst in (j.get('lists') or []):
        if not isinstance(lst, dict):
            continue
        heading = (lst.get('text') or '').strip()
        raw_list = (lst.get('content') or '').strip()
        if raw_list and '<li' in raw_list.lower() and '<ul' not in raw_list.lower() and '<ol' not in raw_list.lower():
            raw_list = f"<ul>{raw_list}</ul>"
        content = sanitize_jd_html(raw_list, is_full_page=False)
        if heading and content:
            parts.append(f"<h3>{_html.escape(heading)}</h3>\n{content}")
        elif content:
            parts.append(content)
    extra = sanitize_jd_html(j.get('additional') or j.get('additionalPlain') or '', is_full_page=False)
    if extra:
        parts.append(extra)
    return "\n".join(parts).strip()


async def fetch_lever(
    session: aiohttp.ClientSession,
    company: str,
    store=None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    st = store if store is not None else get_store()
    try:
        async with session.get(f"https://api.lever.co/v0/postings/{company}", timeout=15) as resp:
            if resp.status != 200:
                st.note_board("lever", company, resp.status, complete=False, discovery=discovery, reprobe=reprobe)
                return company, []
            data = await resp.json(content_type=None)
            if not isinstance(data, list):
                st.note_board("lever", company, 0, complete=False, discovery=discovery, reprobe=reprobe)
                return company, []
            jobs = []
            for j in data:
                if not isinstance(j, dict):
                    continue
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
                    'posted_at': normalize_posted_at(j.get('createdAt')),
                    'description': desc,
                    '_source_platform': 'lever',
                })
            uk_count = sum(1 for j in jobs if is_uk_location(j.get('location') or '', url=j.get('url') or '', company=company))
            st.note_board(
                "lever",
                company,
                200,
                uk_jobs=uk_count if jobs else (0 if st.get("lever", company) else None),
                complete=True,
                discovery=discovery,
                reprobe=reprobe,
            )
            return company, jobs
    except Exception:
        st.note_board("lever", company, 0, complete=False, discovery=discovery, reprobe=reprobe)
        return company, []
