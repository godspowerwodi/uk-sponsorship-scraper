import asyncio
import random
import aiohttp
from typing import List, Tuple, Dict, Optional, Set
from .html_utils import sanitize_jd_html
from .salary_utils import extract_gbp_salary, clean_whitespace, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.sponsorship_filter import excludes_visa_sponsorship, excludes_visa_sponsorship_in_form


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
    application-form sponsorship screening for brand-new roles, Retry-After backoff, and a
    shared circuit-breaker when Workable's per-IP window fills.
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
                    "posted_at": normalize_posted_at(j.get("published") or j.get("published_on")),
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

        # Fetch full JD + application form questions sequentially ONLY for brand-new jobs not yet in Supabase
        consecutive_detail_429 = 0
        detail_budget = 20  # Preserve Workable's per-IP window across sponsors
        fetched_details = 0
        kept_jobs: List[Dict] = []
        for job in jobs:
            sc = job.pop("_sc", "")
            if not sc or fetched_details >= detail_budget or consecutive_detail_429 >= 2 or (state and state.get("aborted")):
                kept_jobs.append(job)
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
                            if not job.get("posted_at"):
                                job["posted_at"] = normalize_posted_at(
                                    detail.get("published_on") or detail.get("published")
                                )
                            parts = []
                            for field, label in (("description", ""), ("requirements", "Requirements"), ("benefits", "Benefits")):
                                val = detail.get(field)
                                if val:
                                    sec_html = sanitize_jd_html(val, is_full_page=False)
                                    if sec_html:
                                        if label and not sec_html.lstrip().lower().startswith(('<h2', '<h3', '<h4')):
                                            parts.append(f"<h3>{label}</h3>\n{sec_html}")
                                        else:
                                            parts.append(sec_html)
                            full_desc = "\n".join(parts).strip()
                            if full_desc:
                                job["description"] = full_desc
                                job["salary"] = extract_gbp_salary(full_desc)
                        break
                except Exception:
                    break

            # If JD already explicitly excludes sponsorship, drop immediately without a /form request
            if excludes_visa_sponsorship(job.get("description") or "", title=job.get("title") or ""):
                continue

            # Check application form questions for hidden no-sponsorship disclaimers (e.g. "unable to offer visa sponsorship")
            excluded_by_form = False
            if consecutive_detail_429 < 2 and not (state and state.get("aborted")):
                for attempt in range(2):
                    await asyncio.sleep(random.uniform(0.4, 0.7))
                    try:
                        async with session.get(
                            f"https://apply.workable.com/api/v1/jobs/{sc}/form",
                            timeout=10,
                            ssl=False,
                        ) as rf:
                            if rf.status == 429:
                                consecutive_detail_429 += 1
                                wait_s = _parse_retry_after(rf, 6.0 * (attempt + 1)) + random.uniform(0.5, 1.5)
                                print(f"[Workable] Form 429 on {company}/{sc}; cooling down {wait_s:.1f}s.")
                                await asyncio.sleep(wait_s)
                                continue
                            if rf.status == 200:
                                consecutive_detail_429 = 0
                                form_sections = await rf.json()
                                form_fields = []
                                if isinstance(form_sections, list):
                                    for sec in form_sections:
                                        if isinstance(sec, dict) and isinstance(sec.get("fields"), list):
                                            form_fields.extend(sec["fields"])
                                if excludes_visa_sponsorship_in_form(form_fields, title=job.get("title") or ""):
                                    excluded_by_form = True
                                    print(f"[Workable] Excluded {company} - {job.get('title')} (application form excludes visa sponsorship)")
                            break
                    except Exception:
                        break

            if not excluded_by_form:
                kept_jobs.append(job)

        return company, kept_jobs
    except Exception:
        pass
    return company, []
