import asyncio
import random
import aiohttp
from typing import List, Tuple, Dict
from .salary_utils import extract_gbp_salary, clean_whitespace, strip_html_fast


def _parse_retry_after(resp: aiohttp.ClientResponse, default_seconds: float) -> float:
    raw = (resp.headers.get("Retry-After") or "").strip()
    if raw:
        try:
            return max(2.0, min(60.0, float(raw)))
        except ValueError:
            pass
    return default_seconds


async def fetch_workable(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    """
    Scrape UK-only live jobs from Workable's single-host public API (apply.workable.com).
    Uses strict sequential pacing + Retry-After exponential backoff so Cloudflare / Workable
    per-IP rate limits (429) are respected without burst cascades.
    """
    jobs: List[Dict] = []
    seen_codes = set()
    next_page = None
    max_pages = 10  # Up to ~100-200 UK jobs per company

    try:
        for _ in range(max_pages):
            payload = {"query": "", "location": [{"countryCode": "GB"}]}
            if next_page:
                payload["token"] = next_page

            data = None
            for attempt in range(3):
                await asyncio.sleep(random.uniform(0.75, 1.25))
                async with session.post(
                    f"https://apply.workable.com/api/v3/accounts/{company}/jobs",
                    json=payload,
                    timeout=15,
                    ssl=False,
                ) as resp:
                    if resp.status == 429:
                        wait_s = _parse_retry_after(resp, 8.0 * (2 ** attempt)) + random.uniform(0.5, 1.5)
                        print(f"[Workable] Rate-limited (429) on {company} (attempt {attempt + 1}/3); backing off {wait_s:.1f}s.")
                        await asyncio.sleep(wait_s)
                        continue
                    if resp.status != 200:
                        data = None
                        break
                    data = await resp.json()
                    break

            if not data:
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

                jobs.append({
                    "title": clean_whitespace(j.get("title") or ""),
                    "location": loc_name,
                    "url": f"https://apply.workable.com/{company}/j/{sc}/",
                    "salary": "",
                    "description": "",
                    "_sc": sc,
                })

            next_page = data.get("nextPage")
            if not next_page:
                break

        if not jobs:
            return company, []

        # Fetch full job descriptions sequentially with polite pacing (never burst apply.workable.com)
        consecutive_429 = 0
        for job in jobs[:80]:
            sc = job.pop("_sc", "")
            if not sc or consecutive_429 >= 2:
                continue

            for attempt in range(2):
                await asyncio.sleep(random.uniform(0.45, 0.85))
                try:
                    async with session.get(
                        f"https://apply.workable.com/api/v2/accounts/{company}/jobs/{sc}",
                        timeout=10,
                        ssl=False,
                    ) as r:
                        if r.status == 429:
                            consecutive_429 += 1
                            wait_s = _parse_retry_after(r, 6.0 * (attempt + 1)) + random.uniform(0.5, 1.5)
                            print(f"[Workable] Detail 429 on {company}/{sc}; cooling down {wait_s:.1f}s.")
                            await asyncio.sleep(wait_s)
                            continue
                        if r.status == 200:
                            consecutive_429 = 0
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

        for j in jobs[80:]:
            j.pop("_sc", None)

        return company, jobs
    except Exception:
        pass
    return company, []
