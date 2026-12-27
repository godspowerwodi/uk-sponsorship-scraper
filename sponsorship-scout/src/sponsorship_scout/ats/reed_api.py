import asyncio
import os
import random
import re
from typing import Dict, List, Tuple
import aiohttp
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

REED_SEARCH_URL = "https://www.reed.co.uk/api/1.0/search"
REED_DETAIL_URL = "https://www.reed.co.uk/api/1.0/jobs"

# Targeted UK Skilled Worker high-demand queries (direct employers only via postedByDirectEmployer=true)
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

# Strict third-party recruitment agency / staffing firm exclusion patterns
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


def is_recruitment_agency(employer_name: str) -> bool:
    name = clean_whitespace(employer_name)
    if not name or len(name) < 2:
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


async def fetch_reed_api(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    """
    Fetch direct-employer UK roles from the official Reed.co.uk Jobseeker API (1.0).
    Requires REED_API_KEY env var; skips gracefully when unset.
    Excludes third-party recruitment agencies; every role is still verified against the
    UK Home Office Register of Licensed Sponsors by core/engine.py.
    """
    api_key = (os.environ.get("REED_API_KEY") or "").strip()
    if not api_key:
        print("[Reed API] REED_API_KEY not set — skipping Reed API.")
        return "Reed API", []

    from ..core.db_cache import get_existing_job_ids_with_desc, get_job_id_from_url

    auth = aiohttp.BasicAuth(login=api_key, password="")
    by_id: Dict[str, Dict] = {}
    rate_limited = False

    for kw in REED_QUERIES:
        if rate_limited:
            break
        params = {
            "keywords": kw,
            "resultsToTake": 100,
            "postedByDirectEmployer": "true",
        }
        try:
            async with session.get(REED_SEARCH_URL, params=params, auth=auth, timeout=15, ssl=False) as resp:
                if resp.status in (401, 403):
                    print(f"[Reed API] Auth failed (HTTP {resp.status}) — check REED_API_KEY.")
                    return "Reed API", []
                if resp.status == 429:
                    rate_limited = True
                    print("[Reed API] Rate-limited (429); stopping search queries for this run.")
                    break
                if resp.status != 200:
                    continue
                payload = await resp.json()
                results = payload.get("results") if isinstance(payload, dict) else []
                for item in results or []:
                    if not isinstance(item, dict):
                        continue
                    jid = str(item.get("jobId") or "").strip()
                    if not jid or jid in by_id:
                        continue
                    employer = clean_whitespace(item.get("employerName") or "")
                    if is_recruitment_agency(employer):
                        continue
                    title = clean_whitespace(item.get("jobTitle") or "")
                    url = clean_whitespace(item.get("jobUrl") or "").split("?", 1)[0]
                    if not title or not url:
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
                    }
        except Exception:
            continue
        await asyncio.sleep(random.uniform(0.25, 0.5))

    if not by_id:
        print("[Reed API] Found 0 direct-employer candidates.")
        return "Reed API", []

    # Prefetch existing Reed job IDs (ID-only query = minimal Supabase egress; all new rows fetch full JD)
    existing_ids = get_existing_job_ids_with_desc("reed.co.uk")
    cached_jobs: List[Dict] = []
    to_fetch: List[Dict] = []

    for job in by_id.values():
        if get_job_id_from_url(job["url"]) in existing_ids:
            job.pop("_reed_id", None)
            job["_already_in_db"] = True
            cached_jobs.append(job)
        else:
            to_fetch.append(job)

    sem = asyncio.Semaphore(5)
    fetched_jobs: List[Dict] = []

    async def fetch_detail(job: Dict):
        rid = job.pop("_reed_id", "")
        if not rid or rate_limited:
            return
        async with sem:
            await asyncio.sleep(random.uniform(0.18, 0.38))
            try:
                async with session.get(f"{REED_DETAIL_URL}/{rid}", auth=auth, timeout=12, ssl=False) as r:
                    if r.status == 200:
                        detail = await r.json()
                        raw_desc = detail.get("jobDescription") or ""
                        clean_desc = sanitize_jd_html(raw_desc, is_full_page=False)
                        if clean_desc and len(clean_desc) >= 80:
                            job["description"] = clean_desc
                            if not job["salary"]:
                                job["salary"] = extract_gbp_salary(clean_desc)
                            fetched_jobs.append(job)
            except Exception:
                pass

    await asyncio.gather(*(fetch_detail(j) for j in to_fetch[:MAX_UNCACHED_DETAILS_PER_RUN]))

    # NEVER save un-fetched Reed roles with truncated search snippets; remaining candidates are fetched on subsequent runs
    combined = fetched_jobs + cached_jobs
    print(
        f"[Reed API] Found {len(by_id)} direct-employer roles -> "
        f"{len(fetched_jobs)} full JDs fetched (cap {MAX_UNCACHED_DETAILS_PER_RUN}) + {len(cached_jobs)} cached."
    )
    return "Reed API", combined
