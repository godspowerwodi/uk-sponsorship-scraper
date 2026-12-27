import asyncio
import html as _html
import aiohttp
from typing import List, Tuple, Dict, Optional, Set
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, clean_whitespace, normalize_posted_at
from ..core.db_cache import get_job_id_from_url

_EXISTING_SR_IDS: Set[str] = set()
MAX_UNCACHED_DETAILS_PER_COMPANY = 200


def set_existing_smartrecruiters_ids(ids: Optional[Set[str]]) -> None:
    global _EXISTING_SR_IDS
    _EXISTING_SR_IDS = set(ids or ())


async def fetch_smartrecruiters(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
) -> Tuple[str, List[Dict]]:
    known_ids = existing_ids if existing_ids is not None else _EXISTING_SR_IDS
    jobs: List[Dict] = []
    limit = 100
    max_pages = 10  # Up to 1,000 UK jobs per company (stops early via totalFound)
    try:
        for page in range(max_pages):
            offset = page * limit
            url = f"https://api.smartrecruiters.com/v1/companies/{company}/postings?country=gb&limit={limit}&offset={offset}"
            async with session.get(url, timeout=15, ssl=False) as resp:
                if resp.status != 200:
                    break
                data = await resp.json()
                content = data.get('content', [])
                if not content:
                    break
                for j in content:
                    if j.get('active') is False:
                        continue
                    loc = j.get('location') or {}
                    city = clean_whitespace(loc.get('city') or '')
                    is_remote = bool(loc.get('remote'))
                    if city:
                        loc_name = f"{city}, UK (Remote)" if is_remote else f"{city}, UK"
                    else:
                        loc_name = "Remote, UK" if is_remote else "United Kingdom"
                    posting_id = j.get('id') or ''
                    job_url = f"https://jobs.smartrecruiters.com/{company}/{posting_id}" if posting_id else ''
                    already_cached = bool(job_url and get_job_id_from_url(job_url) in known_ids)
                    comp_obj = j.get('company')
                    comp_display = clean_whitespace(comp_obj.get('name') or '') if isinstance(comp_obj, dict) else ''
                    entry = {
                        'title': clean_whitespace(j.get('name') or ''),
                        'location': loc_name,
                        'url': job_url,
                        'salary': '',
                        'posted_at': normalize_posted_at(j.get('releasedDate')),
                        'description': '',
                        '_ref': '' if already_cached else (j.get('ref') or ''),
                    }
                    if len(comp_display) >= 2:
                        entry['company'] = comp_display
                    if already_cached:
                        entry['_already_in_db'] = True
                    jobs.append(entry)
                total_found = int(data.get('totalFound') or 0)
                if offset + len(content) >= total_found or len(content) < limit:
                    break

        if not jobs:
            return company, []

        # Fetch full JD text & parse GBP salary for up to 200 uncached UK postings per company per run.
        # Jobs already stored with a JD in Supabase are skipped via _already_in_db, so large sponsors
        # (e.g. 500-1,000+ UK roles) backfill cleanly across runs without hammering the API.
        sem = asyncio.Semaphore(5)
        async def fetch_detail(job: Dict):
            ref = job.pop('_ref', '')
            if not ref:
                return
            async with sem:
                try:
                    async with session.get(ref, timeout=10, ssl=False) as r:
                        if r.status in (404, 410):
                            job['_inactive'] = True
                            return
                        if r.status == 200:
                            detail = await r.json()
                            if detail.get('active') is False:
                                job['_inactive'] = True
                                return
                            sections = detail.get('jobAd', {}).get('sections', {})
                            parts = []
                            for key in ('jobDescription', 'qualifications', 'additionalInformation', 'companyDescription'):
                                sec = sections.get(key)
                                if isinstance(sec, dict) and sec.get('text'):
                                    sec_html = sanitize_jd_html(sec['text'], is_full_page=False)
                                    if sec_html:
                                        sec_title = clean_whitespace(sec.get('title') or '')
                                        if sec_title and not sec_html.lstrip().lower().startswith(('<h2', '<h3', '<h4')):
                                            parts.append(f"<h3>{_html.escape(sec_title)}</h3>\n{sec_html}")
                                        else:
                                            parts.append(sec_html)
                            full_desc = '\n'.join(parts).strip()
                            if full_desc:
                                job['description'] = full_desc
                                job['salary'] = extract_gbp_salary(full_desc)
                except Exception:
                    pass

        to_fetch = [j for j in jobs if j.get('_ref')]
        await asyncio.gather(*(fetch_detail(j) for j in to_fetch[:MAX_UNCACHED_DETAILS_PER_COMPANY]))
        for j in jobs:
            j.pop('_ref', None)

        jobs = [j for j in jobs if not j.pop('_inactive', False)]
        return company, jobs
    except Exception:
        pass
    return company, []
