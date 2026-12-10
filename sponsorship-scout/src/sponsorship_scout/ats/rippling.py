import asyncio
import aiohttp
from typing import List, Tuple, Dict
from .salary_utils import extract_gbp_salary, clean_whitespace, strip_html_fast
from ..core.location_filter import is_uk_location


def _extract_rippling_salary(pay_details, desc: str) -> str:
    if isinstance(pay_details, list):
        for item in pay_details:
            if not isinstance(item, dict):
                continue
            curr = str(item.get("currency") or item.get("currencyCode") or "").upper()
            if curr == "GBP":
                lo = item.get("rangeStart") or item.get("min")
                hi = item.get("rangeEnd") or item.get("max")
                if lo and hi:
                    return f"£{int(float(lo)):,} - £{int(float(hi)):,}"
                if lo:
                    return f"£{int(float(lo)):,}"
                if hi:
                    return f"£{int(float(hi)):,}"
    return extract_gbp_salary(desc)


async def fetch_rippling(session: aiohttp.ClientSession, company: str) -> Tuple[str, List[Dict]]:
    """
    Scrape UK-located live jobs from Rippling's single-host public ATS API (api.rippling.com).
    Pre-filters to UK locations before fetching full descriptions so non-UK roles never waste requests.
    """
    try:
        async with session.get(
            f"https://api.rippling.com/platform/api/ats/v1/board/{company}/jobs",
            timeout=15,
            ssl=False,
        ) as resp:
            if resp.status != 200:
                return company, []
            data = await resp.json()
            if not isinstance(data, list) or not data:
                return company, []

            uk_jobs: List[Dict] = []
            for j in data:
                if not isinstance(j, dict):
                    continue
                wl = j.get("workLocation") or {}
                loc_label = clean_whitespace(wl.get("label") or "") if isinstance(wl, dict) else clean_whitespace(str(wl))
                if not is_uk_location(loc_label):
                    continue
                url = (j.get("url") or "").split("?", 1)[0].split("#", 1)[0].strip()
                uuid = j.get("uuid") or ""
                if not url and uuid:
                    url = f"https://ats.rippling.com/{company}/jobs/{uuid}"
                if not url:
                    continue
                uk_jobs.append({
                    "title": clean_whitespace(j.get("name") or ""),
                    "location": loc_label or "United Kingdom",
                    "url": url,
                    "salary": "",
                    "description": "",
                    "_uuid": uuid,
                })

            if not uk_jobs:
                return company, []

            sem = asyncio.Semaphore(5)

            async def fetch_detail(job: Dict):
                uuid = job.pop("_uuid", "")
                if not uuid:
                    return
                async with sem:
                    try:
                        async with session.get(
                            f"https://api.rippling.com/platform/api/ats/v1/board/{company}/jobs/{uuid}",
                            timeout=10,
                            ssl=False,
                        ) as r:
                            if r.status == 200:
                                detail = await r.json()
                                comp_name = clean_whitespace(detail.get("companyName") or "")
                                if comp_name:
                                    job["company"] = comp_name
                                raw_desc = detail.get("description")
                                parts = []
                                if isinstance(raw_desc, dict):
                                    for key in ("role", "company"):
                                        if raw_desc.get(key):
                                            parts.append(strip_html_fast(raw_desc[key]))
                                elif isinstance(raw_desc, str) and raw_desc:
                                    parts.append(strip_html_fast(raw_desc))
                                full_desc = " ".join(parts).strip()
                                if full_desc:
                                    job["description"] = full_desc
                                job["salary"] = _extract_rippling_salary(detail.get("payRangeDetails"), full_desc)
                    except Exception:
                        pass

            await asyncio.gather(*(fetch_detail(j) for j in uk_jobs[:120]))
            for j in uk_jobs[120:]:
                j.pop("_uuid", None)

            return company, uk_jobs
    except Exception:
        pass
    return company, []
