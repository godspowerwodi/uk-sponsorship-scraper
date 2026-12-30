import asyncio
import html as _html
import aiohttp
from typing import List, Tuple, Dict, Optional, Set
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, clean_whitespace, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.source_store import get_store

_EXISTING_SR_IDS: Set[str] = set()
MAX_UNCACHED_DETAILS_PER_COMPANY = 200
MAX_LISTING_PAGES = 10


def set_existing_smartrecruiters_ids(ids: Optional[Set[str]]) -> None:
    global _EXISTING_SR_IDS
    _EXISTING_SR_IDS = set(ids or ())


async def list_smartrecruiters_board(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    store=None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    """Phase 1: read all SmartRecruiters listing pages and record board completeness ONCE post-parse."""
    st = store if store is not None else get_store()
    known_ids = existing_ids if existing_ids is not None else _EXISTING_SR_IDS
    jobs: List[Dict] = []
    seen_ids: Set[str] = set()
    limit = 100
    max_total = 0
    had_error = False
    had_overlap = False
    hit_cap = False
    final_status = 200

    try:
        for page in range(MAX_LISTING_PAGES):
            offset = page * limit
            url = f"https://api.smartrecruiters.com/v1/companies/{company}/postings?country=gb&limit={limit}&offset={offset}"
            async with session.get(url, timeout=15) as resp:
                if resp.status != 200:
                    final_status = resp.status
                    had_error = True
                    break
                data = await resp.json(content_type=None)
                if (
                    not isinstance(data, dict)
                    or not isinstance(data.get("content"), list)
                    or not isinstance(data.get("totalFound"), int)
                    or isinstance(data.get("totalFound"), bool)
                    or data["totalFound"] < 0
                ):
                    final_status = 0
                    had_error = True
                    break
                total_found = data["totalFound"]
                if total_found > max_total:
                    max_total = total_found
                content = data["content"]
                if not content:
                    break
                for j in content:
                    if not isinstance(j, dict):
                        continue
                    posting_id = str(j.get("id") or "").strip()
                    if not posting_id:
                        continue
                    if posting_id in seen_ids:
                        had_overlap = True
                        continue
                    seen_ids.add(posting_id)
                    if j.get("active") is False:
                        continue
                    loc = j.get("location") or {}
                    city = clean_whitespace(loc.get("city") or "") if isinstance(loc, dict) else ""
                    is_remote = bool(loc.get("remote")) if isinstance(loc, dict) else False
                    if city:
                        loc_name = f"{city}, UK (Remote)" if is_remote else f"{city}, UK"
                    else:
                        loc_name = "Remote, UK" if is_remote else "United Kingdom"
                    job_url = f"https://jobs.smartrecruiters.com/{company}/{posting_id}"
                    jid = get_job_id_from_url(job_url)
                    already_cached = jid in known_ids
                    comp_obj = j.get("company")
                    comp_display = clean_whitespace(comp_obj.get("name") or "") if isinstance(comp_obj, dict) else ""
                    entry = {
                        "title": clean_whitespace(j.get("name") or ""),
                        "location": loc_name,
                        "url": job_url,
                        "salary": "",
                        "posted_at": normalize_posted_at(j.get("releasedDate")),
                        "description": "",
                        "_ref": j.get("ref") or "",
                        "_source_platform": "smartrecruiters",
                    }
                    if len(comp_display) >= 2:
                        entry["company"] = comp_display
                    if already_cached:
                        entry["_already_in_db"] = True
                    jobs.append(entry)
                if len(seen_ids) >= max_total or len(content) < limit:
                    break
        else:
            if len(seen_ids) < max_total:
                hit_cap = True
    except Exception:
        final_status = 0
        had_error = True

    complete = (not had_error) and (not hit_cap) and (not had_overlap) and (len(seen_ids) >= max_total)
    extra = {"capped": True} if hit_cap else None
    uk_val = len(jobs) if (jobs or st.get("smartrecruiters", company)) else None
    st.note_board(
        "smartrecruiters",
        company,
        final_status if had_error else 200,
        uk_jobs=uk_val,
        extra=extra,
        complete=complete,
        discovery=discovery,
        reprobe=reprobe,
    )
    return company, jobs


async def fetch_smartrecruiters_details(
    session: aiohttp.ClientSession,
    jobs: List[Dict],
    reread_ids: Optional[Set[str]] = None,
) -> List[Dict]:
    """Phase 2: fetch detail payloads for selected re-reads FIRST, then uncached new jobs."""
    if not jobs:
        return []
    reread_set = set(reread_ids or ())
    reread_jobs: List[Dict] = []
    new_jobs: List[Dict] = []
    for job in jobs:
        jid = get_job_id_from_url(job.get("url") or "")
        if jid in reread_set and job.get("_ref"):
            job["_is_reread"] = True
            reread_jobs.append(job)
        elif not job.get("_already_in_db") and job.get("_ref"):
            new_jobs.append(job)

    sem = asyncio.Semaphore(5)

    async def fetch_detail(job: Dict):
        ref = job.pop("_ref", "")
        is_reread = bool(job.get("_is_reread"))
        if not ref:
            return
        async with sem:
            if is_reread:
                job["_reread_attempted"] = True
            try:
                async with session.get(ref, timeout=10) as r:
                    if r.status in (404, 410):
                        if is_reread:
                            job["_already_in_db"] = True
                        else:
                            job["_inactive"] = True
                        return
                    if r.status == 200:
                        detail = await r.json(content_type=None)
                        if not isinstance(detail, dict):
                            if is_reread:
                                job["_already_in_db"] = True
                            return
                        if detail.get("active") is False:
                            if is_reread:
                                job["_already_in_db"] = True
                            else:
                                job["_inactive"] = True
                            return
                        sections = (detail.get("jobAd") or {}).get("sections") or {}
                        parts = []
                        for key in ("jobDescription", "qualifications", "additionalInformation", "companyDescription"):
                            sec = sections.get(key)
                            if isinstance(sec, dict) and sec.get("text"):
                                sec_html = sanitize_jd_html(sec["text"], is_full_page=False)
                                if sec_html:
                                    sec_title = clean_whitespace(sec.get("title") or "")
                                    if sec_title and not sec_html.lstrip().lower().startswith(("<h2", "<h3", "<h4")):
                                        parts.append(f"<h3>{_html.escape(sec_title)}</h3>\n{sec_html}")
                                    else:
                                        parts.append(sec_html)
                        full_desc = "\n".join(parts).strip()
                        if len(full_desc) >= 80:
                            job["description"] = full_desc
                            job["salary"] = extract_gbp_salary(full_desc)
                            job.pop("_already_in_db", None)
                            return
            except Exception:
                pass
            if is_reread:
                job["_already_in_db"] = True

    # Run re-reads BEFORE new-advert backfill
    await asyncio.gather(*(fetch_detail(j) for j in reread_jobs))
    await asyncio.gather(*(fetch_detail(j) for j in new_jobs[:MAX_UNCACHED_DETAILS_PER_COMPANY]))
    for j in jobs:
        j.pop("_ref", None)
    return [j for j in jobs if not j.pop("_inactive", False)]


async def fetch_smartrecruiters(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    store=None,
    reread_ids: Optional[Set[str]] = None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    _, jobs = await list_smartrecruiters_board(
        session, company, existing_ids=existing_ids, store=store, discovery=discovery, reprobe=reprobe
    )
    if not jobs:
        return company, []
    jobs = await fetch_smartrecruiters_details(session, jobs, reread_ids=reread_ids)
    return company, jobs
