import asyncio
import os
import random
from typing import Dict, List, Tuple
import aiohttp
from .reed_api import is_recruitment_agency
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs/gb/search"

# ~36 calls per 6h run = ~144 calls/day (safely under Adzuna free tier 250 calls/day)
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


def _format_adzuna_salary(item: Dict, desc: str) -> str:
    # Skip Adzuna's AI-predicted salaries so we only show genuine employer-listed salaries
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


async def fetch_adzuna_api(session: aiohttp.ClientSession, search_terms: List[str]) -> Tuple[str, List[Dict]]:
    """
    Fetch UK job listings from the official Adzuna GB API v1.
    Requires ADZUNA_APP_ID and ADZUNA_APP_KEY env vars; skips gracefully when unset.
    Excludes third-party recruitment agencies and predicted salaries; every role is still
    strictly verified against the UK Home Office Register of Licensed Sponsors in core/engine.py.
    """
    app_id = (os.environ.get("ADZUNA_APP_ID") or "").strip()
    app_key = (os.environ.get("ADZUNA_APP_KEY") or "").strip()
    if not app_id or not app_key:
        print("[Adzuna API] ADZUNA_APP_ID / ADZUNA_APP_KEY not set — skipping Adzuna API.")
        return "Adzuna API", []

    by_url: Dict[str, Dict] = {}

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
            async with session.get(f"{ADZUNA_BASE_URL}/1", params=params, timeout=15, ssl=False) as resp:
                if resp.status in (401, 403):
                    print(f"[Adzuna API] Auth failed (HTTP {resp.status}) — check ADZUNA_APP_ID / ADZUNA_APP_KEY.")
                    return "Adzuna API", []
                if resp.status == 429:
                    print("[Adzuna API] Rate-limited (429); stopping queries for this run.")
                    break
                if resp.status != 200:
                    continue
                payload = await resp.json()
                results = payload.get("results") if isinstance(payload, dict) else []
                for item in results or []:
                    if not isinstance(item, dict):
                        continue
                    comp_obj = item.get("company") or {}
                    company = clean_whitespace(
                        comp_obj.get("display_name") if isinstance(comp_obj, dict) else str(comp_obj or "")
                    )
                    if is_recruitment_agency(company):
                        continue
                    title = clean_whitespace(item.get("title") or "")
                    # Preserve full Adzuna redirect_url (required for Adzuna click routing & API attribution),
                    # while deduplicating cleanly by Adzuna ad ID / base path.
                    raw_url = clean_whitespace(item.get("redirect_url") or "")
                    if not title or not raw_url:
                        continue
                    dedup_key = str(item.get("id") or raw_url.split("?", 1)[0]).strip()
                    if dedup_key in by_url:
                        continue
                    loc_obj = item.get("location") or {}
                    loc_display = clean_whitespace(
                        loc_obj.get("display_name") if isinstance(loc_obj, dict) else str(loc_obj or "")
                    )
                    location = f"{loc_display}, UK" if loc_display and "uk" not in loc_display.lower() else (loc_display or "United Kingdom")
                    desc = clean_whitespace(item.get("description") or "")
                    salary = _format_adzuna_salary(item, desc)
                    by_url[dedup_key] = {
                        "title": title,
                        "company": company,
                        "location": location,
                        "salary": salary,
                        "url": raw_url,
                        "posted_at": normalize_posted_at(item.get("created")),
                        "description": desc,
                    }
        except Exception:
            continue
        await asyncio.sleep(random.uniform(0.3, 0.6))

    jobs = list(by_url.values())
    print(f"[Adzuna API] Found {len(jobs)} direct-employer UK candidates.")
    return "Adzuna API", jobs
