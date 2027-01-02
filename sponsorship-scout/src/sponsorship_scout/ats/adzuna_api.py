import asyncio
import os
import random
import re
from typing import Dict, List, Optional, Tuple
import aiohttp
from .reed_api import is_job_board_aggregator, is_recruitment_agency
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs/gb/search"

ADZUNA_QUERIES = [
    "visa sponsorship",
    "skilled worker visa",
    "software engineer",
    "data engineer",
    "data scientist",
    "machine learning engineer",
    "devops engineer",
    "cloud engineer",
    "solutions architect",
    "cyber security",
    "qa engineer",
    "ux designer",
    "chartered accountant",
    "financial analyst",
    "risk analyst",
    "compliance",
    "actuary",
    "mechanical engineer",
    "civil engineer",
    "structural engineer",
    "electrical engineer",
    "quantity surveyor",
    "renewable energy",
    "pharmacist",
    "registered nurse",
    "physiotherapist",
    "radiographer",
    "biomedical scientist",
    "clinical trials",
    "dentist",
    "veterinary surgeon",
    "product manager",
    "project manager",
    "business analyst",
    "supply chain",
    "solicitor",
]

_ADZUNA_AD_ID_RE = re.compile(r"/(?:ad|details|land/ad)/(\d+)", re.IGNORECASE)


def extract_adzuna_ad_id(url: str, item_id: Optional[str] = None) -> str:
    """Extract Adzuna's stable numeric advert ID from API id or redirect/details URL."""
    if item_id is not None and str(item_id).strip():
        raw_id = str(item_id).strip()
        if raw_id.isdigit():
            return raw_id
    m = _ADZUNA_AD_ID_RE.search(url or "")
    if m:
        return m.group(1)
    return str(item_id or "").strip()


def _format_adzuna_salary(item: Dict, desc: str) -> str:
    if str(item.get("salary_is_predicted") or "0") == "1":
        return extract_gbp_salary(desc)
    try:
        lo = int(round(float(item.get("salary_min") or 0)))
    except (TypeError, ValueError):
        lo = 0
    try:
        hi = int(round(float(item.get("salary_max") or 0)))
    except (TypeError, ValueError):
        hi = 0
    if lo >= 15000 and hi >= 15000:
        return f"£{lo:,}" if lo == hi else f"£{lo:,} - £{hi:,}"
    if hi >= 15000:
        return f"£{hi:,}"
    if lo >= 15000:
        return f"£{lo:,}"
    return extract_gbp_salary(desc)


async def fetch_adzuna_api(
    session: aiohttp.ClientSession,
    search_terms: List[str],
    stored_adzuna_by_ad_id: Optional[Dict[str, str]] = None,
) -> Tuple[str, List[Dict]]:
    """Fetch UK job listings from the official Adzuna GB API v1.

    Reuses stored canonical URLs by Adzuna ad_id so changing redirect_url tracking
    query params never rotate job_id or churn created_at.
    """
    app_id = (os.environ.get("ADZUNA_APP_ID") or "").strip()
    app_key = (os.environ.get("ADZUNA_APP_KEY") or "").strip()
    if not app_id or not app_key:
        print("[Adzuna API] ADZUNA_APP_ID / ADZUNA_APP_KEY not set — skipping Adzuna API.")
        return "Adzuna API", []

    from ..core.source_store import get_store

    store = get_store()
    stored_by_ad = stored_adzuna_by_ad_id or {}
    by_ad: Dict[str, Dict] = {}
    had_listing_error = False
    last_error_status = 0

    for kw in ADZUNA_QUERIES:
        params = {
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": 50,
            "what": kw,
            "max_days_old": 14,
            "sort_by": "date",
            "content-type": "application/json",
        }
        try:
            async with session.get(f"{ADZUNA_BASE_URL}/1", params=params, timeout=15) as resp:
                if resp.status in (401, 403):
                    store.note_board("adzuna", "api", resp.status, complete=False)
                    print(f"[Adzuna API] Auth failed (HTTP {resp.status}) — check ADZUNA_APP_ID / ADZUNA_APP_KEY.")
                    return "Adzuna API", []
                if resp.status == 429:
                    had_listing_error = True
                    last_error_status = 429
                    print("[Adzuna API] Rate-limited (429); stopping queries for this run.")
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
                    raw_url = clean_whitespace(item.get("redirect_url") or "")
                    title = clean_whitespace(item.get("title") or "")
                    if not title or not raw_url:
                        continue
                    ad_id = extract_adzuna_ad_id(raw_url, item.get("id"))
                    dedup_key = ad_id or raw_url.split("?", 1)[0]
                    if dedup_key in by_ad:
                        continue
                    # Reuse stored URL for existing ad_id so job_id & /job/<id> never rotate!
                    stable_url = stored_by_ad.get(ad_id) if ad_id else None
                    is_stored = bool(stable_url)
                    comp_obj = item.get("company") or {}
                    company = clean_whitespace(
                        comp_obj.get("display_name") if isinstance(comp_obj, dict) else str(comp_obj or "")
                    )
                    if is_job_board_aggregator(company) or (not is_stored and is_recruitment_agency(company)):
                        continue
                    loc_obj = item.get("location") or {}
                    loc_display = clean_whitespace(
                        loc_obj.get("display_name") if isinstance(loc_obj, dict) else str(loc_obj or "")
                    )
                    location = f"{loc_display}, UK" if loc_display and "uk" not in loc_display.lower() else (loc_display or "United Kingdom")
                    desc = clean_whitespace(item.get("description") or "")
                    salary = _format_adzuna_salary(item, desc)
                    by_ad[dedup_key] = {
                        "title": title,
                        "company": company,
                        "location": location,
                        "salary": salary,
                        "url": stable_url or raw_url,
                        "posted_at": normalize_posted_at(item.get("created")),
                        "description": desc,
                        "_source_platform": "adzuna",
                        "_adzuna_ad_id": ad_id,
                    }
        except Exception:
            had_listing_error = True
            last_error_status = 0
            continue
        await asyncio.sleep(random.uniform(0.3, 0.6))

    jobs = list(by_ad.values())
    is_complete = not had_listing_error
    store.note_board(
        "adzuna",
        "api",
        last_error_status if not is_complete else 200,
        uk_jobs=len(jobs),
        complete=is_complete,
    )
    print(f"[Adzuna API] Found {len(jobs)} direct-employer UK candidates.")
    return "Adzuna API", jobs
