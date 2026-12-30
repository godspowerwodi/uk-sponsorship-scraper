"""Workable: one request returns every job at a company with its full advert."""
import asyncio
from typing import Dict, List, Optional, Set, Tuple

import aiohttp

from ._polite import USER_AGENT, jitter, retry_after_seconds
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.licence_gate import employer_is_licensed
from ..core.location_filter import is_uk_location
from ..core.source_store import get_store
from ..core.sponsorship_filter import excludes_visa_sponsorship, excludes_visa_sponsorship_in_form

MAX_WAIT_SECONDS = 120
MAX_FORMS_PER_RUN = 60


async def _get_json(session, url: str, state: Dict, pause: Tuple[float, float]):
    """Waits the full time Workable asks for, once. A second refusal stops Workable for this run."""
    for attempt in range(2):
        if state.get("aborted"):
            return None, 429
        await asyncio.sleep(jitter(*pause))
        try:
            async with session.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=25),
            ) as resp:
                if resp.status == 200:
                    return await resp.json(content_type=None), 200
                if resp.status != 429:
                    return None, resp.status
                wait = retry_after_seconds(resp.headers, 60)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return None, 0
        if attempt or wait > MAX_WAIT_SECONDS:
            state["aborted"] = True
            print(f"[Workable] Asked to slow down (wait {wait:.0f}s). Leaving the rest for the next run.")
            return None, 429
        print(f"[Workable] Asked to wait {wait:.0f}s. Waiting the full time.")
        await asyncio.sleep(wait)
    return None, 429


def parse_account(
    data: Dict,
    company: str,
    stored_ids: Optional[Set[str]] = None,
) -> Tuple[List[Dict], bool]:
    """Parse Workable account payload; returns (jobs, had_overlap)."""
    stored_set = set(stored_ids or ())
    jobs: List[Dict] = []
    seen_codes: Set[str] = set()
    had_overlap = False
    raw_items = data.get("jobs") if isinstance(data.get("jobs"), list) else data.get("results")
    for j in raw_items or []:
        if not isinstance(j, dict):
            continue
        code = str(j.get("shortcode") or "").strip()
        if not code:
            continue
        if code in seen_codes:
            had_overlap = True
            continue
        seen_codes.add(code)
        url = f"https://apply.workable.com/{company}/j/{code}/"
        jid = get_job_id_from_url(url)
        is_stored = jid in stored_set
        places = [p for p in j.get("locations") or [] if isinstance(p, dict)]
        uk = [p for p in places if str(p.get("countryCode") or "").upper() == "GB"]
        if not places and is_uk_location(", ".join(str(j.get(k) or "") for k in ("city", "country"))):
            uk = [j]
        if not uk and not is_stored:
            continue
        cities = "; ".join(dict.fromkeys(clean_whitespace(str(p.get("city") or "")) for p in uk if p.get("city")))
        remote = bool(j.get("telecommuting"))
        if uk:
            location = f"{cities}, UK{' (Remote)' if remote else ''}" if cities else ("Remote, UK" if remote else "United Kingdom")
        else:
            raw_loc = ", ".join(clean_whitespace(str(j.get(k) or "")) for k in ("city", "country") if j.get(k))
            location = raw_loc or "United Kingdom"
        description = sanitize_jd_html(j.get("description") or "", is_full_page=False)
        jobs.append({
            "title": clean_whitespace(j.get("title") or ""),
            "company": company,
            "location": location,
            "url": url,
            "salary": extract_gbp_salary(description),
            "posted_at": normalize_posted_at(j.get("published_on") or j.get("created_at")),
            "description": description,
            "_code": code,
            "_source_platform": "workable",
        })
    return jobs, had_overlap


async def list_workable_board(
    session: aiohttp.ClientSession,
    company: str,
    all_stored_ids: Optional[Set[str]] = None,
    state: Optional[Dict] = None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    """Phase 1: fetch Workable board listing & validate JSON shape ONCE post-parse."""
    state = state if state is not None else {}
    store = get_store()
    if state.get("aborted"):
        return company, []
    data, status = await _get_json(
        session,
        f"https://apply.workable.com/api/v1/widget/accounts/{company}?details=true",
        state,
        (2.5, 4.0),
    )
    if data is None or not isinstance(data, dict) or (
        not isinstance(data.get("jobs"), list) and not isinstance(data.get("results"), list)
    ):
        store.note_board("workable", company, 0 if data is not None else status, complete=False, discovery=discovery, reprobe=reprobe)
        return company, []

    listed, had_overlap = parse_account(data, company, stored_ids=all_stored_ids)
    has_next = bool(data.get("nextPage"))
    complete = (not had_overlap) and (not has_next)
    raw_items = data.get("jobs") if isinstance(data.get("jobs"), list) else data.get("results")
    if raw_items:
        store.note_board("workable", company, 200, uk_jobs=len(listed), complete=complete, discovery=discovery, reprobe=reprobe)
    else:
        store.note_board(
            "workable",
            company,
            200,
            uk_jobs=0 if store.get("workable", company) else None,
            complete=complete,
            discovery=discovery,
            reprobe=reprobe,
        )
    return company, listed


async def screen_workable_jobs(
    session: aiohttp.ClientSession,
    company: str,
    listed: List[Dict],
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
    reread_ids: Optional[Set[str]] = None,
    state: Optional[Dict] = None,
) -> List[Dict]:
    """Phase 2: run selected re-reads FIRST (propagating stored refusals!), then new-advert form checks."""
    state = state if state is not None else {}
    known = set(existing_ids or ())
    stored_set = known | set(all_stored_ids or ())
    reread_set = set(reread_ids or ())
    store = get_store()
    turned_down = store.rejected_ids("apply.workable.com")

    # Partition so re-reads run BEFORE new-advert form checks
    reread_items: List[Dict] = []
    other_items: List[Dict] = []
    for job in listed:
        jid = get_job_id_from_url(job["url"])
        if jid in reread_set:
            reread_items.append(job)
        else:
            other_items.append(job)

    kept: List[Dict] = []

    for job in reread_items:
        code = job.pop("_code", "")
        jid = get_job_id_from_url(job["url"])
        job["_is_reread"] = True
        if len(str(job.get("description") or "").strip()) < 80:
            job["_already_in_db"] = True
            job["_reread_attempted"] = True
            kept.append(job)
            continue
        if excludes_visa_sponsorship(job["description"], title=job["title"]):
            job["_reread_attempted"] = True
            job["_confirmed_refusal"] = True
            job["_refusal_reason"] = "advert refuses sponsorship"
            kept.append(job)
            continue
        if state.get("aborted") or state.get("forms", 0) >= MAX_FORMS_PER_RUN or not code:
            job["_already_in_db"] = True
            kept.append(job)
            continue
        state["forms"] = state.get("forms", 0) + 1
        job["_reread_attempted"] = True
        sections, form_status = await _get_json(
            session,
            f"https://apply.workable.com/api/v1/jobs/{code}/form",
            state,
            (0.8, 1.4),
        )
        if form_status not in (200, 404):
            job["_already_in_db"] = True
            kept.append(job)
            continue
        fields = (
            [f for s in sections or [] if isinstance(s, dict) for f in s.get("fields") or []]
            if isinstance(sections, list)
            else []
        )
        if excludes_visa_sponsorship_in_form(fields, title=job["title"]):
            job["_confirmed_refusal"] = True
            job["_refusal_reason"] = "application form refuses sponsorship"
            print(f"[Workable] Stored job now refuses: {company} - {job['title']} (application form)")
            kept.append(job)
            continue
        kept.append(job)

    for job in other_items:
        code = job.pop("_code", "")
        jid = get_job_id_from_url(job["url"])
        is_stored = jid in stored_set
        if jid in turned_down and not is_stored:
            continue
        if jid in known:
            job["_already_in_db"] = True
            kept.append(job)
            continue
        if excludes_visa_sponsorship(job["description"], title=job["title"]) or not employer_is_licensed(company):
            kept.append(job)
            continue
        if state.get("aborted") or state.get("forms", 0) >= MAX_FORMS_PER_RUN:
            state["waiting"] = state.get("waiting", 0) + 1
            if is_stored:
                job["_already_in_db"] = True
                kept.append(job)
            continue
        state["forms"] = state.get("forms", 0) + 1
        sections, form_status = await _get_json(
            session,
            f"https://apply.workable.com/api/v1/jobs/{code}/form",
            state,
            (0.8, 1.4),
        )
        if form_status not in (200, 404):
            state["waiting"] = state.get("waiting", 0) + 1
            if is_stored:
                job["_already_in_db"] = True
                kept.append(job)
            continue
        fields = (
            [f for s in sections or [] if isinstance(s, dict) for f in s.get("fields") or []]
            if isinstance(sections, list)
            else []
        )
        if excludes_visa_sponsorship_in_form(fields, title=job["title"]):
            if is_stored:
                job["_confirmed_refusal"] = True
                job["_refusal_reason"] = "application form refuses sponsorship"
                kept.append(job)
            else:
                store.reject(jid, job["url"], "application form refuses sponsorship")
                print(f"[Workable] Turned down {company} - {job['title']} (application form refuses sponsorship)")
            continue
        kept.append(job)
    return kept


async def fetch_workable(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    state: Optional[Dict] = None,
    all_stored_ids: Optional[Set[str]] = None,
    reread_ids: Optional[Set[str]] = None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    _, listed = await list_workable_board(
        session,
        company,
        all_stored_ids=all_stored_ids or existing_ids,
        state=state,
        discovery=discovery,
        reprobe=reprobe,
    )
    if not listed:
        return company, []
    kept = await screen_workable_jobs(
        session,
        company,
        listed,
        existing_ids=existing_ids,
        all_stored_ids=all_stored_ids,
        reread_ids=reread_ids,
        state=state,
    )
    return company, kept
