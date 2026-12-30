"""Oracle Recruiting: the public job list behind an employer's own careers site (M&S and many councils)."""
import asyncio
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import aiohttp

from ._polite import USER_AGENT, jitter, retry_after_seconds
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.location_filter import is_uk_location
from ..core.sponsorship_filter import parse_date_to_iso
from ..core.source_store import get_store

PAGE_SIZE = 25
MAX_PAGES = 40
MAX_NEW_DETAILS_PER_SITE = 60
MAX_WAIT_SECONDS = 120


def job_page_url(host: str, site: str, job_id: str) -> str:
    return f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{job_id}"


def is_uk_posting(row: Dict) -> bool:
    country = str(row.get("PrimaryLocationCountry") or "").upper()
    if country == "GB":
        return True
    others = row.get("secondaryLocations") or []
    if any(str(o.get("CountryCode") or "").upper() == "GB" for o in others if isinstance(o, dict)):
        return True
    return not country and is_uk_location(str(row.get("PrimaryLocation") or ""))


def job_from_detail(detail: Dict, url: str, company: str, listing_row: Optional[Dict] = None) -> Optional[Dict]:
    """Builds the job, or returns None when the advert has no usable text."""
    if not isinstance(detail, dict):
        return None
    parts = []
    for field, heading in (
        ("ExternalDescriptionStr", ""),
        ("ExternalResponsibilitiesStr", "Responsibilities"),
        ("ExternalQualificationsStr", "Requirements"),
    ):
        text = sanitize_jd_html(str(detail.get(field) or ""), is_full_page=False)
        if text:
            parts.append(f"<h3>{heading}</h3>\n{text}" if heading else text)
    description = "\n".join(parts).strip()
    if len(description) < 80:
        return None

    row_fallback = listing_row if isinstance(listing_row, dict) else {}
    primary_place = clean_whitespace(str(detail.get("PrimaryLocation") or row_fallback.get("PrimaryLocation") or ""))
    primary_country = str(
        detail.get("PrimaryLocationCountry") or row_fallback.get("PrimaryLocationCountry") or ""
    ).strip().upper()
    primary_is_uk = primary_country == "GB" or (not primary_country and is_uk_location(primary_place))

    work_locs = list(detail.get("workLocation") or []) + list(row_fallback.get("workLocation") or [])
    gb_office = next(
        (o for o in work_locs if isinstance(o, dict) and str(o.get("Country") or "").strip().upper() == "GB"),
        {},
    )
    gb_town = clean_whitespace(
        str(gb_office.get("TownOrCity") or gb_office.get("LocationName") or gb_office.get("Name") or "")
    )

    sec_locs = (
        list(detail.get("secondaryLocations") or [])
        + list(detail.get("SecondaryLocations") or [])
        + list(row_fallback.get("secondaryLocations") or [])
        + list(row_fallback.get("SecondaryLocations") or [])
    )
    gb_secondary = next(
        (
            o for o in sec_locs
            if isinstance(o, dict) and str(o.get("CountryCode") or o.get("Country") or "").strip().upper() == "GB"
        ),
        {},
    )
    gb_sec_name = clean_whitespace(
        str(gb_secondary.get("Name") or gb_secondary.get("LocationName") or gb_secondary.get("TownOrCity") or "")
    )

    if primary_is_uk:
        place = gb_town if primary_place.lower() in ("", "united kingdom", "uk") and gb_town else primary_place
        if "united kingdom" not in place.lower() and not re.search(r"\buk\b", place, re.I):
            place = f"{place}, UK" if place else "United Kingdom"
    elif gb_secondary or gb_office:
        place = gb_sec_name or gb_town or "United Kingdom"
        if "united kingdom" not in place.lower() and not re.search(r"\buk\b", place, re.I):
            place = f"{place}, UK"
    else:
        # No UK evidence -> pass foreign location through unchanged (NEVER append ', UK'!)
        place = primary_place

    if str(detail.get("WorkplaceTypeCode") or "").upper() == "ORA_REMOTE":
        place = f"{place} (Remote)" if place else "Remote"
    return {
        "title": clean_whitespace(str(detail.get("Title") or "")),
        "company": company,
        "location": place,
        "url": url,
        "salary": extract_gbp_salary(description),
        "closing_date": parse_date_to_iso(str(detail.get("ExternalPostedEndDate") or "")[:10]) or "",
        "posted_at": normalize_posted_at(detail.get("ExternalPostedStartDate")),
        "description": description,
        "_source_platform": "oracle",
    }


async def _get_json(session, url: str, state: Dict) -> Tuple[Optional[Dict], int]:
    for attempt in range(2):
        await asyncio.sleep(jitter(0.9, 1.5))
        try:
            async with session.get(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status == 200:
                    return await resp.json(content_type=None), 200
                if resp.status != 429:
                    return None, resp.status
                wait = retry_after_seconds(resp.headers, 30)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return None, 0
        if attempt or wait > MAX_WAIT_SECONDS:
            state["stopped"] = True
            return None, 429
        await asyncio.sleep(wait)
    return None, 429


async def list_oracle_board(
    session: aiohttp.ClientSession,
    board: str,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
) -> Optional[Dict]:
    """Phase 1: list all UK/stored requisitions on one Oracle board without fetching details."""
    host, _, site = board.partition("|")
    if not re.fullmatch(r"[a-z0-9.-]+\.oraclecloud\.com", host, re.I) or not re.fullmatch(r"[A-Za-z0-9_-]+", site):
        print(f"[Oracle] Skipping {board!r}: expected host|site.")
        return None
    store = get_store()
    state: Dict = {}
    known = set(existing_ids or ())
    stored_set = known | set(all_stored_ids or ())
    key = f"{host}|{site}".lower()
    api = f"https://{host}/hcmRestApi/resources/latest"

    rows: Dict[str, Dict] = {}
    max_total = 0
    had_error = False
    had_overlap = False
    hit_cap = False
    final_status = 200

    for page in range(MAX_PAGES):
        data, status = await _get_json(
            session,
            f"{api}/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations"
            f"&finder=findReqs;siteNumber={site},limit={PAGE_SIZE},offset={page * PAGE_SIZE},sortBy=POSTING_DATES_DESC",
            state,
        )
        if data is None or not isinstance(data, dict) or not isinstance(data.get("items"), list) or not data["items"]:
            final_status = 0 if data is not None else status
            had_error = True
            break
        result = data["items"][0]
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("requisitionList"), list)
            or not isinstance(result.get("TotalJobsCount"), int)
            or isinstance(result.get("TotalJobsCount"), bool)
            or result["TotalJobsCount"] < 0
        ):
            final_status = 0
            had_error = True
            break
        total_jobs = result["TotalJobsCount"]
        if total_jobs > max_total:
            max_total = total_jobs
        batch = result["requisitionList"]
        for row in batch:
            if not isinstance(row, dict) or not row.get("Id"):
                continue
            rid = str(row["Id"])
            if rid in rows:
                had_overlap = True
                continue
            rows[rid] = row
        if not batch or len(rows) >= max_total:
            break
    else:
        if len(rows) < max_total:
            hit_cap = True

    complete = (not had_error) and (not hit_cap) and (not had_overlap) and (len(rows) >= max_total)

    # Check stored IDs BEFORE is_uk_posting so stored UK jobs are never dropped!
    uk_rows: Dict[str, Dict] = {}
    listed_cached_ids: List[str] = []
    for req_id, row in rows.items():
        url = job_page_url(host, site, req_id)
        hashed = get_job_id_from_url(url)
        if hashed in stored_set or is_uk_posting(row):
            uk_rows[req_id] = row
            if hashed in known:
                listed_cached_ids.append(hashed)

    extra: Dict = {"company": company}
    if hit_cap:
        extra["capped"] = True
    store.note_board(
        "oracle",
        key,
        final_status if had_error else 200,
        uk_jobs=len(uk_rows),
        extra=extra,
        complete=complete,
    )
    return {
        "host": host,
        "site": site,
        "api": api,
        "company": company,
        "state": state,
        "uk_rows": uk_rows,
        "listed_cached_ids": listed_cached_ids,
    }


async def fetch_oracle_details(
    session: aiohttp.ClientSession,
    listed_board: Dict,
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
    reread_ids: Optional[Set[str]] = None,
) -> Tuple[str, List[Dict]]:
    """Phase 2: execute platform-budgeted re-reads + new-advert detail fetches for one listed Oracle board."""
    host = listed_board["host"]
    site = listed_board["site"]
    api = listed_board["api"]
    company = listed_board["company"]
    state = listed_board["state"]
    uk_rows = listed_board["uk_rows"]
    store = get_store()

    known = set(existing_ids or ())
    stored_set = known | set(all_stored_ids or ())
    reread_set = set(reread_ids or ())
    turned_down = store.rejected_ids(host)
    jobs: List[Dict] = []
    fetched = 0

    reread_items: List[Tuple[str, Dict, str]] = []
    new_items: List[Tuple[str, Dict, str]] = []

    for req_id, row in uk_rows.items():
        url = job_page_url(host, site, req_id)
        hashed = get_job_id_from_url(url)
        is_stored = hashed in stored_set
        if hashed in turned_down and not is_stored:
            continue
        if hashed in reread_set:
            reread_items.append((req_id, row, url))
            continue
        if hashed in known:
            jobs.append({
                "title": clean_whitespace(str(row.get("Title") or "")),
                "company": company,
                "location": "United Kingdom",
                "url": url,
                "salary": "",
                "description": "",
                "_already_in_db": True,
                "_source_platform": "oracle",
            })
            continue
        new_items.append((req_id, row, url))

    # Execute re-reads BEFORE new-advert backfill
    for req_id, row, url in reread_items:
        if state.get("stopped"):
            jobs.append({
                "title": clean_whitespace(str(row.get("Title") or "")),
                "company": company,
                "location": "United Kingdom",
                "url": url,
                "salary": "",
                "description": "",
                "_already_in_db": True,
                "_source_platform": "oracle",
            })
            continue
        enc_id = quote(str(req_id), safe="")
        data, _ = await _get_json(
            session,
            f"{api}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
            f"&finder=ById;Id=%22{enc_id}%22,siteNumber={site}",
            state,
        )
        items = (data or {}).get("items") or []
        job = job_from_detail(items[0], url, company, listing_row=row) if items else None
        if job and job["title"]:
            job["_is_reread"] = True
            job["_reread_attempted"] = True
            jobs.append(job)
        else:
            jobs.append({
                "title": clean_whitespace(str(row.get("Title") or "")),
                "company": company,
                "location": "United Kingdom",
                "url": url,
                "salary": "",
                "description": "",
                "_already_in_db": True,
                "_reread_attempted": True,
                "_source_platform": "oracle",
            })

    for req_id, row, url in new_items:
        is_stored_item = get_job_id_from_url(url) in stored_set
        if fetched >= MAX_NEW_DETAILS_PER_SITE or state.get("stopped"):
            if is_stored_item:
                jobs.append({
                    "title": clean_whitespace(str(row.get("Title") or "")),
                    "company": company,
                    "location": "United Kingdom",
                    "url": url,
                    "salary": "",
                    "description": "",
                    "_already_in_db": True,
                    "_source_platform": "oracle",
                })
            continue
        fetched += 1
        enc_id = quote(str(req_id), safe="")
        data, _ = await _get_json(
            session,
            f"{api}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
            f"&finder=ById;Id=%22{enc_id}%22,siteNumber={site}",
            state,
        )
        items = (data or {}).get("items") or []
        job = job_from_detail(items[0], url, company, listing_row=row) if items else None
        if job and job["title"]:
            jobs.append(job)
        elif is_stored_item:
            jobs.append({
                "title": clean_whitespace(str(row.get("Title") or "")),
                "company": company,
                "location": "United Kingdom",
                "url": url,
                "salary": "",
                "description": "",
                "_already_in_db": True,
                "_source_platform": "oracle",
            })

    print(f"[Oracle] {company}: {len(uk_rows)} UK jobs listed, {fetched} new adverts read.")
    return company, jobs


async def fetch_oracle(
    session: aiohttp.ClientSession,
    board: str,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
    reread_ids: Optional[Set[str]] = None,
) -> Tuple[str, List[Dict]]:
    """board is `host|site`, for example fa-eqid-saasfaprod1.fa.ocs.oraclecloud.com|CX_1."""
    listed = await list_oracle_board(
        session, board, company, existing_ids=existing_ids, all_stored_ids=all_stored_ids
    )
    if not listed:
        return company, []
    return await fetch_oracle_details(
        session, listed, existing_ids=existing_ids, all_stored_ids=all_stored_ids, reread_ids=reread_ids
    )
