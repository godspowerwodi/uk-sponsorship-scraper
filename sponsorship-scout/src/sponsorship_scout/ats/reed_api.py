import asyncio
import os
import random
import re
from typing import Dict, List, Optional, Set, Tuple
import aiohttp
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

REED_SEARCH_URL = "https://www.reed.co.uk/api/1.0/search"
REED_DETAIL_URL = "https://www.reed.co.uk/api/1.0/jobs"

REED_QUERIES = [
    "visa sponsorship",
    "skilled worker sponsorship",
    "software engineer",
    "data engineer",
    "data scientist",
    "machine learning",
    "devops engineer",
    "cloud engineer",
    "site reliability engineer",
    "solutions architect",
    "cyber security",
    "qa engineer",
    "ux designer",
    "chartered accountant",
    "financial analyst",
    "risk analyst",
    "compliance manager",
    "actuary",
    "mechanical engineer",
    "civil engineer",
    "structural engineer",
    "electrical engineer",
    "chemical engineer",
    "renewable energy engineer",
    "quantity surveyor",
    "architect",
    "pharmacist",
    "registered nurse",
    "physiotherapist",
    "radiographer",
    "occupational therapist",
    "biomedical scientist",
    "clinical trials",
    "dentist",
    "veterinary surgeon",
    "product manager",
    "project manager",
    "business analyst",
    "supply chain manager",
    "procurement manager",
    "solicitor",
    "secondary teacher",
    "social worker",
]

MAX_UNCACHED_DETAILS_PER_RUN = 450

AGENCY_NAME_RE = re.compile(
    r"\b(?:"
    r"recruitment|recruiting|recruiters?|staffing|resourcing|headhunt(?:ing|ers?)|"
    r"executive\s+search|talent\s+(?:solutions|partners?|acquisition\s+agency)|"
    r"personnel(?:\s+services)?|employment\s+agency|agency\s+staff|"
    r"hays|michael\s+page|page\s+personnel|robert\s+half|robert\s+walters|randstad|"
    r"adecco|manpower|korn\s+ferry|sthree|computer\s+futures|huxley|progressive\s+recruitment|"
    r"nigel\s+frank|jefferson\s+frank|anderson\s+frank|frank\s+recruitment|"
    r"austin\s+fraser|harvey\s+nash|la\s+fosse|oliver\s+bernard|lorien|pertemps|"
    r"brook\s+street|office\s+angels|blue\s+arrow|gi\s+group|kelly\s+services|"
    r"spectrum\s+it|oscar\s+technology|burns\s+sheehan|fruition\s+it|signify\s+technology|"
    r"client\s+server|third\s+republic|amoria\s+bond|venn\s+group|morgan\s+hunt|"
    r"sellick\s+partnership|sanctuary\s+personnel|your\s+world\s+healthcare|id\s+medical|"
    r"medacs|pulse\s+healthcare|staffline|morson|matchtech|gattaca|nes\s+fircroft|"
    r"airswift|orion\s+group|carbon60|rullion|search\s+consultancy|reed\s+specialist|"
    r"reed\s+technology|reed\s+finance|reed\s+engineering|reed\s+health|"
    r"confidential\s+employer|undisclosed\s+employer|anonymous\s+employer"
    r")\b",
    re.IGNORECASE,
)


AGGREGATOR_NAME_RE = re.compile(
    r"(?:"
    r"\b(?:"
    r"efinancialcareers|e-financialcareers|e-financial\s+careers|totaljobs(?:\s+group)?|cv[\s-]?library|"
    r"jobsite|adzuna|glassdoor|ziprecruiter|jooble|jobrapido|cwjobs|milkround|fish4jobs|"
    r"reed\.co\.uk|reed\s+online|reed\s+global|indeed\s+flex|indeed\.(?:com|co\.uk)|"
    r"monster\.(?:com|co\.uk)"
    r")\b|"
    r"^(?:reed|indeed|indeed\s+uk|monster|monster\s+uk|primary\s+care\s+careers)$"
    r")",
    re.IGNORECASE,
)


def is_job_board_aggregator(employer_name: str) -> bool:
    name = clean_whitespace(employer_name)
    if not name or len(name) < 2:
        return False
    return bool(AGGREGATOR_NAME_RE.search(name))


def is_recruitment_agency(employer_name: str) -> bool:
    name = clean_whitespace(employer_name)
    if not name or len(name) < 2:
        return True
    if is_job_board_aggregator(name):
        return True
    return bool(AGENCY_NAME_RE.search(name))


def _format_reed_salary(min_sal, max_sal, currency: str = "GBP") -> str:
    if currency and str(currency).upper() != "GBP":
        return ""
    try:
        lo = int(round(float(min_sal))) if min_sal not in (None, "") else 0
    except (TypeError, ValueError):
        lo = 0
    try:
        hi = int(round(float(max_sal))) if max_sal not in (None, "") else 0
    except (TypeError, ValueError):
        hi = 0
    if lo >= 15000 and hi >= 15000:
        return f"£{lo:,}" if lo == hi else f"£{lo:,} - £{hi:,}"
    if hi >= 15000:
        return f"£{hi:,}"
    if lo >= 15000:
        return f"£{lo:,}"
    return ""


def _parse_reed_date_ddmmyyyy(raw: str) -> str:
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", clean_whitespace(raw))
    if not m:
        return ""
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"


async def fetch_reed_api(
    session: aiohttp.ClientSession,
    search_terms: List[str],
    reread_budget=None,
    all_stored_ids: Optional[Set[str]] = None,
) -> Tuple[str, List[Dict]]:
    """Fetch direct-employer UK roles from the official Reed.co.uk Jobseeker API (1.0)."""
    api_key = (os.environ.get("REED_API_KEY") or "").strip()
    if not api_key:
        print("[Reed API] REED_API_KEY not set — skipping Reed API.")
        return "Reed API", []

    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
    from ..core.licence_gate import employer_is_licensed
    from ..core.source_store import get_store

    store = get_store()
    existing_ids = get_existing_job_ids_with_desc("reed.co.uk")
    stored_set = existing_ids | set(all_stored_ids or ())

    auth = aiohttp.BasicAuth(login=api_key, password="")
    by_id: Dict[str, Dict] = {}
    rate_limited = False
    had_listing_error = False
    last_error_status = 0

    for kw in REED_QUERIES:
        if rate_limited:
            break
        params = {
            "keywords": kw,
            "resultsToTake": 100,
            "postedByDirectEmployer": "true",
        }
        try:
            async with session.get(REED_SEARCH_URL, params=params, auth=auth, timeout=15) as resp:
                if resp.status in (401, 403):
                    store.note_board("reed", "api", resp.status, complete=False)
                    print(f"[Reed API] Auth failed (HTTP {resp.status}) — check REED_API_KEY.")
                    return "Reed API", []
                if resp.status == 429:
                    rate_limited = True
                    had_listing_error = True
                    last_error_status = 429
                    print("[Reed API] Rate-limited (429); stopping search queries for this run.")
                    break
                if resp.status != 200:
                    had_listing_error = True
                    last_error_status = resp.status
                    continue
                payload = await resp.json(content_type=None)
                if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                    had_listing_error = True
                    last_error_status = 0
                    continue
                for item in payload["results"]:
                    if not isinstance(item, dict):
                        continue
                    jid = str(item.get("jobId") or "").strip()
                    if not jid or jid in by_id:
                        continue
                    url = clean_whitespace(item.get("jobUrl") or "").split("?", 1)[0]
                    title = clean_whitespace(item.get("jobTitle") or "")
                    if not title or not url:
                        continue
                    hashed = get_job_id_from_url(url)
                    is_stored = hashed in stored_set
                    employer = clean_whitespace(item.get("employerName") or "")
                    if is_job_board_aggregator(employer) or (not is_stored and is_recruitment_agency(employer)):
                        continue
                    loc = clean_whitespace(item.get("locationName") or "")
                    location = f"{loc}, UK" if loc and "uk" not in loc.lower() else (loc or "United Kingdom")
                    salary = _format_reed_salary(item.get("minimumSalary"), item.get("maximumSalary"), item.get("currency"))
                    closing = _parse_reed_date_ddmmyyyy(item.get("expirationDate") or "")
                    posted_at = normalize_posted_at(item.get("date"))
                    by_id[jid] = {
                        "title": title,
                        "company": employer,
                        "location": location,
                        "salary": salary,
                        "url": url,
                        "description": "",
                        "closing_date": closing,
                        "posted_at": posted_at,
                        "_reed_id": jid,
                        "_source_platform": "reed",
                    }
        except Exception:
            had_listing_error = True
            last_error_status = 0
            continue
        await asyncio.sleep(random.uniform(0.25, 0.5))

    is_complete = (not had_listing_error) and (not rate_limited)
    store.note_board(
        "reed",
        "api",
        last_error_status if not is_complete else 200,
        uk_jobs=len(by_id),
        complete=is_complete,
    )

    if not by_id:
        print("[Reed API] Found 0 direct-employer candidates.")
        return "Reed API", []

    turned_down = store.rejected_ids("reed.co.uk")
    listed_cached_ids = [
        get_job_id_from_url(j["url"])
        for j in by_id.values()
        if get_job_id_from_url(j["url"]) in existing_ids
    ]
    selected_rereads: Set[str] = (
        set(reread_budget.select_for_platform("reed", listed_cached_ids))
        if reread_budget is not None
        else set()
    )

    cached_jobs: List[Dict] = []
    reread_jobs: List[Dict] = []
    to_fetch: List[Dict] = []
    unlicensed = remembered = 0

    for job in by_id.values():
        hashed = get_job_id_from_url(job["url"])
        is_stored = hashed in stored_set
        if hashed in turned_down and not is_stored:
            remembered += 1
            continue
        if hashed in selected_rereads:
            job["_is_reread"] = True
            reread_jobs.append(job)
            continue
        if hashed in existing_ids:
            job.pop("_reed_id", None)
            job["_already_in_db"] = True
            cached_jobs.append(job)
            continue
        if is_stored:
            job["_is_stored_blank"] = True
            to_fetch.append(job)
            continue
        if not employer_is_licensed(job["company"]):
            unlicensed += 1
            continue
        to_fetch.append(job)

    sem = asyncio.Semaphore(5)
    fetched_jobs: List[Dict] = []

    async def fetch_detail(job: Dict):
        rid = job.pop("_reed_id", "")
        is_reread = bool(job.get("_is_reread"))
        is_stored_blank = bool(job.pop("_is_stored_blank", False))
        if not rid or rate_limited:
            if is_reread or is_stored_blank:
                job["_already_in_db"] = True
                cached_jobs.append(job)
            return
        async with sem:
            await asyncio.sleep(random.uniform(0.18, 0.38))
            if is_reread:
                job["_reread_attempted"] = True
            try:
                async with session.get(f"{REED_DETAIL_URL}/{rid}", auth=auth, timeout=12) as r:
                    if r.status == 200:
                        detail = await r.json(content_type=None)
                        if isinstance(detail, dict):
                            raw_desc = detail.get("jobDescription") or ""
                            clean_desc = sanitize_jd_html(raw_desc, is_full_page=False)
                            if clean_desc and len(clean_desc) >= 80:
                                job["description"] = clean_desc
                                if not job["salary"]:
                                    job["salary"] = extract_gbp_salary(clean_desc)
                                fetched_jobs.append(job)
                                return
            except Exception:
                pass
            if is_reread or is_stored_blank:
                job["_already_in_db"] = True
                cached_jobs.append(job)

    if reread_jobs:
        await asyncio.gather(*(fetch_detail(j) for j in reread_jobs))
    await asyncio.gather(*(fetch_detail(j) for j in to_fetch[:MAX_UNCACHED_DETAILS_PER_RUN]))
    for rem in to_fetch[MAX_UNCACHED_DETAILS_PER_RUN:]:
        if rem.pop("_is_stored_blank", False):
            rem.pop("_reed_id", None)
            rem["_already_in_db"] = True
            cached_jobs.append(rem)

    combined = fetched_jobs + cached_jobs
    print(
        f"[Reed API] Found {len(by_id)} direct-employer roles: {unlicensed} without a licence and {remembered} turned down before -> "
        f"{len(fetched_jobs)} full JDs fetched (cap {MAX_UNCACHED_DETAILS_PER_RUN}) + {len(cached_jobs)} cached."
    )
    return "Reed API", combined
