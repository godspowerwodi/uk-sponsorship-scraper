import asyncio
import html as _html
import aiohttp
from typing import List, Tuple, Dict
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, clean_whitespace

async def fetch_smartrecruiters(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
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
                    jobs.append({
                        'title': clean_whitespace(j.get('name') or ''),
                        'location': loc_name,
                        'url': f"https://jobs.smartrecruiters.com/{company}/{posting_id}" if posting_id else '',
                        'salary': '',
                        'description': '',
                        '_ref': j.get('ref') or ''
                    })
                total_found = int(data.get('totalFound') or 0)
                if offset + len(content) >= total_found or len(content) < limit:
                    break

        if not jobs:
            return company, []

        # Fetch full JD text & parse GBP salary for up to 120 UK postings per company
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

        await asyncio.gather(*(fetch_detail(j) for j in jobs[:120]))
        for j in jobs[120:]:
            j.pop('_ref', None)

        jobs = [j for j in jobs if not j.pop('_inactive', False)]
        return company, jobs
    except Exception:
        pass
    return company, []
