import asyncio
import aiohttp
from typing import List, Tuple, Dict
from .salary_utils import extract_gbp_salary, clean_whitespace, strip_html_fast


async def fetch_workable(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    """
    Scrape UK-only live jobs from Workable's single-host public API (apply.workable.com).
    Uses native countryCode=GB server-side filtering and fetches full JDs via v2 detail API.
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

            await asyncio.sleep(0.25)
            async with session.post(
                f"https://apply.workable.com/api/v3/accounts/{company}/jobs",
                json=payload,
                timeout=15,
                ssl=False,
            ) as resp:
                if resp.status == 429:
                    print(f"[Workable] Rate-limited (429) on {company}; pausing.")
                    break
                if resp.status != 200:
                    break
                data = await resp.json()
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

        # Fetch full job descriptions & extract GBP salaries for up to 120 UK jobs per company
        sem = asyncio.Semaphore(5)

        async def fetch_detail(job: Dict):
            sc = job.pop("_sc", "")
            if not sc:
                return
            async with sem:
                try:
                    async with session.get(
                        f"https://apply.workable.com/api/v2/accounts/{company}/jobs/{sc}",
                        timeout=10,
                        ssl=False,
                    ) as r:
                        if r.status == 200:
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
                except Exception:
                    pass

        await asyncio.gather(*(fetch_detail(j) for j in jobs[:120]))
        for j in jobs[120:]:
            j.pop("_sc", None)

        return company, jobs
    except Exception:
        pass
    return company, []
