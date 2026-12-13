import asyncio
import random
import aiohttp
from typing import List, Tuple, Dict, Optional, Set
from .salary_utils import extract_gbp_salary, clean_whitespace, strip_html_fast
from ..core.db_cache import get_job_id_from_url


def _parse_retry_after(resp: aiohttp.ClientResponse, default_seconds: float) -> float:
    raw = (resp.headers.get("Retry-After") or "").strip()
    if raw:
        try:
            return max(2.0, min(30.0, float(raw)))
        except ValueError:
            pass
    return default_seconds


async def fetch_workable(
    session: aiohttp.ClientSession,
    company: str,
    existing_ids: Optional[Set[str]] = None,
    state: Optional[Dict] = None,
) -> Tuple[str, List[Dict]]:
    """
    Scrape UK-only live jobs from Workable's single-host public API (apply.workable.com).
    Uses strict sequential pacing, DB-cached detail skipping (reduces Workable requests ~85%),
    Retry-After backoff, and a shared circuit-breaker when Workable's per-IP window fills.
    """
    if state and state.get("aborted"):
        return company, []

    known_ids = existing_ids or set()
    jobs: List[Dict] = []
    seen_codes = set()
    next_page = None
    max_pages = 8

    try:
        hit_429_on_company = False
        for _ in range(max_pages):
            if state and state.get("aborted"):
                break

            payload = {"query": "", "location": [{"countryCode": "GB"}]}
            if next_page:
                payload["token"] = next_page

            data = None
            for attempt in range(2):
                await asyncio.sleep(random.uniform(0.7, 1.15))
                async with session.post(
                    f"https://apply.workable.com/api/v3/accounts/{company}/jobs",
                    json=payload,
                    timeout=15,
                    ssl=False,
                ) as resp:
                    if resp.status == 429:
                        hit_429_on_company = True
                        wait_s = _parse_retry_after(resp, 8.0 * (attempt + 1)) + random.uniform(0.5, 1.5)
                        print(f"[Workable] Rate-limited (429) on {company} (attempt {attempt + 1}/2); backing off {wait_s:.1f}s.")
                        await asyncio.sleep(wait_s)
                        continue
                    if resp.status != 200:
                        data = None
                        break
                    hit_429_on_company = False
                    if state is not None:
                        state["consecutive_429_companies"] = 0
                    data = await resp.json()
                    break

            if not data:
                if hit_429_on_company and state is not None:
                    state["consecutive_429_companies"] = state.get("consecutive_429_companies", 0) + 1
                    if state["consecutive_429_companies"] >= 2:
                        state["aborted"] = True
                        print("[Workable] Circuit breaker tripped (2 consecutive rate-limited companies); pausing Workable for this run.")
                break

            results = data.get("results") or []
            if not results:
                break

            for j in results:
                sc = j.get("shortcode") or ""
                if not sc or sc in seen_codes:
                    continue
                seen_codes.add(sc)

                loc = j.get("location") or {}
                city = clean_whitespace(loc.get("city") or "")
                is_remote = bool(j.get("remote")) or str(j.get("workplace") or "").lower() == "remote"
                if city:
                    loc_name = f"{city}, UK (Remote)" if is_remote else f"{city}, UK"
                else:
                    loc_name = "Remote, UK" if is_remote else "United Kingdom"

                url = f"https://apply.workable.com/{company}/j/{sc}/"
                already_cached = get_job_id_from_url(url) in known_ids
                job_entry = {
                    "title": clean_whitespace(j.get("title") or ""),
                    "location": loc_name,
                    "url": url,
                    "salary": "",
                    "description": "",
                    "_sc": "" if already_cached else sc,
                }
                if already_cached:
                    job_entry["_already_in_db"] = True
                jobs.append(job_entry)

            next_page = data.get("nextPage")
            if not next_page:
                break

        if not jobs:
            return company, []

        # Fetch full job descriptions sequentially ONLY for brand-new jobs not yet in Supabase
        consecutive_detail_429 = 0
        detail_budget = 25  # Preserve Workable's per-IP window across sponsors
        fetched_details = 0
        for job in jobs:
            sc = job.pop("_sc", "")
            if not sc or fetched_details >= detail_budget or consecutive_detail_429 >= 2 or (state and state.get("aborted")):
                continue

            fetched_details += 1
            for attempt in range(2):
                await asyncio.sleep(random.uniform(0.45, 0.8))
                try:
                    async with session.get(
                        f"https://apply.workable.com/api/v2/accounts/{company}/jobs/{sc}",
                        timeout=10,
                        ssl=False,
                    ) as r:
                        if r.status == 429:
                            consecutive_detail_429 += 1
                            wait_s = _parse_retry_after(r, 6.0 * (attempt + 1)) + random.uniform(0.5, 1.5)
                            print(f"[Workable] Detail 429 on {company}/{sc}; cooling down {wait_s:.1f}s.")
                            await asyncio.sleep(wait_s)
                            continue
                        if r.status == 200:
                            consecutive_detail_429 = 0
                            detail = await r.json()
                            parts = []
                            for field in ("description", "requirements", "benefits"):
                                val = detail.get(field)
                                if val:
                                    parts.append(strip_html_fast(val))
                            full_desc = " ".join(parts).strip()
                            if full_desc:
                                job["description"] = full_desc
                                job["salary"] = extract_gbp_salary(full_desc)
                        break
                except Exception:
                    break

        return company, jobs
    except Exception:
        pass
    return company, []
