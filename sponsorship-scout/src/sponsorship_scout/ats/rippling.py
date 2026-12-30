import asyncio
import aiohttp
from typing import List, Tuple, Dict, Optional, Set
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, clean_whitespace, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.location_filter import is_uk_location
from ..core.source_store import get_store

_EXISTING_RIPPLING_IDS: Set[str] = set()
MAX_UNCACHED_DETAILS_PER_COMPANY = 200


def set_existing_rippling_ids(ids: Optional[Set[str]]) -> None:
    global _EXISTING_RIPPLING_IDS
    _EXISTING_RIPPLING_IDS = set(ids or ())


def _extract_rippling_salary(pay_details, desc: str) -> str:
    if isinstance(pay_details, list):
        for item in pay_details:
            if not isinstance(item, dict):
                continue
            curr = str(item.get("currency") or item.get("currencyCode") or "").upper()
            if curr == "GBP":
                lo = item.get("rangeStart") or item.get("min")
                hi = item.get("rangeEnd") or item.get("max")
                if lo and hi:
                    return f"£{int(float(lo)):,} - £{int(float(hi)):,}"
                if lo:
                    return f"£{int(float(lo)):,}"
                if hi:
                    return f"£{int(float(hi)):,}"
    return extract_gbp_salary(desc)


async def list_rippling_board(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
    store=None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    """Phase 1: read Rippling board listing, check stored IDs BEFORE location filter, note completeness ONCE."""
    st = store if store is not None else get_store()
    known_ids = existing_ids if existing_ids is not None else _EXISTING_RIPPLING_IDS
    stored_set = known_ids | set(all_stored_ids or ())

    try:
        async with session.get(
            f"https://api.rippling.com/platform/api/ats/v1/board/{company}/jobs",
            timeout=15,
        ) as resp:
            if resp.status != 200:
                st.note_board("rippling", company, resp.status, complete=False, discovery=discovery, reprobe=reprobe)
                return company, []
            data = await resp.json(content_type=None)
            if not isinstance(data, list):
                st.note_board("rippling", company, 0, complete=False, discovery=discovery, reprobe=reprobe)
                return company, []

            uk_jobs: List[Dict] = []
            for j in data:
                if not isinstance(j, dict):
                    continue
                url = (j.get("url") or "").split("?", 1)[0].split("#", 1)[0].strip()
                uuid = j.get("uuid") or ""
                if not url and uuid:
                    url = f"https://ats.rippling.com/{company}/jobs/{uuid}"
                if not url:
                    continue
                jid = get_job_id_from_url(url)
                already_cached = jid in known_ids
                is_stored = jid in stored_set
                wl = j.get("workLocation") or {}
                loc_label = clean_whitespace(wl.get("label") or "") if isinstance(wl, dict) else clean_whitespace(str(wl))
                # Check stored IDs BEFORE is_uk_location so edited stored labels (e.g. 'Hybrid'/'Harwell') survive!
                if not is_stored and not is_uk_location(loc_label):
                    continue
                entry = {
                    "title": clean_whitespace(j.get("name") or ""),
                    "location": loc_label or "United Kingdom",
                    "url": url,
                    "salary": "",
                    "posted_at": normalize_posted_at(j.get("createdAt") or j.get("publishedAt")),
                    "description": "",
                    "_uuid": uuid,
                    "_company_slug": company,
                    "_source_platform": "rippling",
                }
                if already_cached:
                    entry["_already_in_db"] = True
                uk_jobs.append(entry)

            uk_val = len(uk_jobs) if (uk_jobs or st.get("rippling", company)) else None
            st.note_board(
                "rippling",
                company,
                200,
                uk_jobs=uk_val,
                complete=True,
                discovery=discovery,
                reprobe=reprobe,
            )
            return company, uk_jobs
    except Exception:
        st.note_board("rippling", company, 0, complete=False, discovery=discovery, reprobe=reprobe)
        return company, []


async def fetch_rippling_details(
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
        if jid in reread_set and job.get("_uuid"):
            job["_is_reread"] = True
            reread_jobs.append(job)
        elif not job.get("_already_in_db") and job.get("_uuid"):
            new_jobs.append(job)

    sem = asyncio.Semaphore(5)

    async def fetch_detail(job: Dict):
        uuid = job.pop("_uuid", "")
        company = job.get("_company_slug") or ""
        is_reread = bool(job.get("_is_reread"))
        if not uuid or not company:
            return
        async with sem:
            if is_reread:
                job["_reread_attempted"] = True
            try:
                async with session.get(
                    f"https://api.rippling.com/platform/api/ats/v1/board/{company}/jobs/{uuid}",
                    timeout=10,
                ) as r:
                    if r.status == 200:
                        detail = await r.json(content_type=None)
                        if not isinstance(detail, dict):
                            if is_reread:
                                job["_already_in_db"] = True
                            return
                        if not job.get("posted_at"):
                            job["posted_at"] = normalize_posted_at(
                                detail.get("createdAt") or detail.get("publishedAt")
                            )
                        comp_name = clean_whitespace(detail.get("companyName") or "")
                        if comp_name:
                            job["company"] = comp_name
                        raw_desc = detail.get("description")
                        parts = []
                        if isinstance(raw_desc, dict):
                            for key in ("role", "company"):
                                if raw_desc.get(key):
                                    sec_html = sanitize_jd_html(raw_desc[key], is_full_page=False)
                                    if sec_html:
                                        parts.append(sec_html)
                        elif isinstance(raw_desc, str) and raw_desc:
                            sec_html = sanitize_jd_html(raw_desc, is_full_page=False)
                            if sec_html:
                                parts.append(sec_html)
                        full_desc = "\n".join(parts).strip()
                        if len(full_desc) >= 80:
                            job["description"] = full_desc
                            job["salary"] = _extract_rippling_salary(detail.get("payRangeDetails"), full_desc)
                            job.pop("_already_in_db", None)
                            return
            except Exception:
                pass
            if is_reread:
                job["_already_in_db"] = True

    await asyncio.gather(*(fetch_detail(j) for j in reread_jobs))
    await asyncio.gather(*(fetch_detail(j) for j in new_jobs[:MAX_UNCACHED_DETAILS_PER_COMPANY]))
    for j in jobs:
        j.pop("_uuid", None)
        j.pop("_company_slug", None)
    return jobs


async def fetch_rippling(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
    store=None,
    reread_ids: Optional[Set[str]] = None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    _, jobs = await list_rippling_board(
        session,
        company,
        existing_ids=existing_ids,
        all_stored_ids=all_stored_ids,
        store=store,
        discovery=discovery,
        reprobe=reprobe,
    )
    if not jobs:
        return company, []
    jobs = await fetch_rippling_details(session, jobs, reread_ids=reread_ids)
    return company, jobs
