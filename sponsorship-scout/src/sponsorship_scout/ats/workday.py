import asyncio
import random
from typing import Dict, List, Optional, Set, Tuple
import aiohttp
import requests
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary
from ..core.db_cache import get_job_id_from_url
from ..core.location_filter import is_uk_location
from ..core.sponsorship_filter import extract_closing_date, parse_date_to_iso

# Workday's global standard UUID for United Kingdom across CXS tenants
WORKDAY_UK_COUNTRY_ID = "29247e57dbaf46fb855b224e03170bc7"

# Polite per-run ceilings so Workday's per-cluster WAF never rate-limits the runner IP
MAX_LISTING_PAGES_PER_BOARD = 12       # Up to 240 UK jobs/company/run (20 per page)
MAX_UNCACHED_DETAILS_PER_BOARD = 40    # Backfills large boards across 6h runs cleanly
MAX_UNCACHED_DETAILS_PER_RUN = 240     # Global per-run detail ceiling across all Workday boards
CLUSTER_429_STRIKE_LIMIT = 2           # Pause only the throttled cluster (wd1/wd3/wd5/etc.)


def _find_uk_country_facet(facets) -> Tuple[Optional[str], Optional[str], int]:
    """Walk Workday's nested facets tree to find the United Kingdom country facet parameter & ID."""
    best_param: Optional[str] = None
    best_id: Optional[str] = None
    best_count = 0

    def walk(nodes, inherited_param: Optional[str] = None):
        nonlocal best_param, best_id, best_count
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            fp = node.get("facetParameter") or inherited_param
            vals = node.get("values")
            if isinstance(vals, list):
                for v in vals:
                    if not isinstance(v, dict):
                        continue
                    if isinstance(v.get("values"), list):
                        walk([v], fp)
                    vid = str(v.get("id") or "").strip()
                    desc = str(v.get("descriptor") or "").strip().lower()
                    cnt = int(v.get("count") or 0)
                    is_uk = (
                        vid == WORKDAY_UK_COUNTRY_ID
                        or desc in ("united kingdom", "uk", "great britain", "united kingdom of great britain and northern ireland")
                    )
                    if is_uk and fp and vid and cnt >= best_count:
                        best_param = fp
                        best_id = vid
                        best_count = cnt

    walk(facets)
    return best_param, best_id, best_count


def _format_workday_location(info: Dict, listing_loc: str, uk_faceted: bool) -> str:
    raw_loc = clean_whitespace(info.get("location") or listing_loc or "")
    extra_locs = info.get("additionalLocations") or []
    country_obj = info.get("country")
    country_desc = clean_whitespace(country_obj.get("descriptor") or "") if isinstance(country_obj, dict) else ""

    # Prefer a UK location string when additionalLocations includes UK offices
    candidates = [raw_loc] + [clean_whitespace(x) for x in extra_locs if isinstance(x, str)]
    uk_candidates = [c for c in candidates if c and is_uk_location(c)]
    if uk_candidates:
        chosen = uk_candidates[0]
        return chosen if ("uk" in chosen.lower() or "united kingdom" in chosen.lower()) else f"{chosen}, UK"

    if raw_loc and "locations" not in raw_loc.lower():
        if uk_faceted or "united kingdom" in country_desc.lower():
            return f"{raw_loc}, UK" if "uk" not in raw_loc.lower() else raw_loc
        return raw_loc

    if uk_faceted or "united kingdom" in country_desc.lower():
        return "United Kingdom"
    return raw_loc or country_desc or ""


def _interleave_by_cluster(boards: List[Dict]) -> List[Dict]:
    """Round-robin boards across Workday clusters (wd1, wd3, wd5, wd12, wd103) to spread load politely."""
    by_cluster: Dict[str, List[Dict]] = {}
    for b in boards:
        wd = str(b.get("wd") or "wd3").strip().lower()
        by_cluster.setdefault(wd, []).append(b)
    ordered: List[Dict] = []
    keys = sorted(by_cluster.keys())
    while any(by_cluster[k] for k in keys):
        for k in keys:
            if by_cluster[k]:
                ordered.append(by_cluster[k].pop(0))
    return ordered


async def fetch_workday_boards(
    session: aiohttp.ClientSession,
    boards: List[Dict],
    existing_ids: Optional[Set[str]] = None,
) -> List[Dict]:
    """
    Polite, cluster-aware Workday CXS JSON scraper.

    Each board dict expects:
      {"tenant": "rollsroyce", "wd": "wd3", "site": "professional", "company": "Rolls-Royce"}

    Features:
    - Auto-detects each tenant's United Kingdom country facet to fetch ONLY UK roles.
    - Interleaves requests across wd1/wd3/wd5/wd12/wd103 with polite jitter.
    - Per-cluster 429 circuit breaker (pauses only a throttled cluster without aborting others).
    - Supabase DB-cache skips detail requests for already-ingested roles (~90% fewer requests).
    """
    if not boards:
        return []

    known_ids = set(existing_ids or ())
    ordered_boards = _interleave_by_cluster(boards)
    cluster_429: Dict[str, int] = {}
    cluster_paused: Set[str] = set()
    http_error_counts: Dict[int, int] = {}
    all_jobs: List[Dict] = []
    total_details_fetched = 0
    total_cached_skipped = 0
    boards_with_hits = 0

    # Use standard requests.Session (urllib3 HTTP/1.1 + default TLS verification) instead of aiohttp:
    # Cloudflare-fronted Workday clusters (wd1/wd3/wd5/wd103) return immediate 429 HTML to aiohttp
    # while responding cleanly (200 JSON) to standard requests.Session.
    req_session = requests.Session()
    req_session.headers.update({
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Accept-Language": "en-GB,en;q=0.9",
    })

    def _sync_post(url: str, payload: Dict):
        return req_session.post(url, json=payload, timeout=14)

    def _sync_get(url: str):
        return req_session.get(url, timeout=14)

    async def post_jobs(api_base: str, wd: str, payload: Dict) -> Optional[Dict]:
        if wd in cluster_paused:
            return None
        await asyncio.sleep(random.uniform(0.45, 0.85))
        try:
            resp = await asyncio.to_thread(_sync_post, f"{api_base}/jobs", payload)
            if resp.status_code == 200:
                cluster_429[wd] = 0
                return resp.json()
            http_error_counts[resp.status_code] = http_error_counts.get(resp.status_code, 0) + 1
            if resp.status_code == 429:
                cluster_429[wd] = cluster_429.get(wd, 0) + 1
                if cluster_429[wd] >= CLUSTER_429_STRIKE_LIMIT:
                    cluster_paused.add(wd)
                    print(f"[Workday] Cluster {wd} rate-limited (429); pausing {wd} politely for this run.")
                else:
                    await asyncio.sleep(3.5)
            return None
        except Exception:
            return None

    async def get_detail(api_base: str, wd: str, ext_path: str) -> Optional[Dict]:
        if wd in cluster_paused or not ext_path:
            return None
        await asyncio.sleep(random.uniform(0.35, 0.70))
        try:
            resp = await asyncio.to_thread(_sync_get, f"{api_base}{ext_path}")
            if resp.status_code == 200:
                cluster_429[wd] = 0
                return resp.json()
            http_error_counts[resp.status_code] = http_error_counts.get(resp.status_code, 0) + 1
            if resp.status_code == 429:
                cluster_429[wd] = cluster_429.get(wd, 0) + 1
                if cluster_429[wd] >= CLUSTER_429_STRIKE_LIMIT:
                    cluster_paused.add(wd)
                    print(f"[Workday] Cluster {wd} rate-limited (429) on detail fetch; pausing {wd}.")
            return None
        except Exception:
            return None

    try:
        for board in ordered_boards:
            tenant = str(board.get("tenant") or "").strip()
            wd = str(board.get("wd") or "wd3").strip().lower()
            site = str(board.get("site") or "").strip()
            company_name = clean_whitespace(board.get("company") or tenant)
            if not tenant or not site or wd in cluster_paused:
                continue

            api_base = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
            web_base = f"https://{tenant}.{wd}.myworkdayjobs.com/{site}"

            # Page 0 discovery: detect UK country facet cleanly
            first_data = await post_jobs(
                api_base,
                wd,
                {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""},
            )
            if not first_data or int(first_data.get("total") or 0) <= 0:
                continue

            uk_param, uk_id, uk_count = _find_uk_country_facet(first_data.get("facets"))
            uk_faceted = False
            applied_facets: Dict[str, List[str]] = {}
            search_text = ""
            postings: List[Dict] = []
            total_available = 0

            if uk_param and uk_id:
                if uk_count <= 0:
                    continue
                uk_faceted = True
                applied_facets = {uk_param: [uk_id]}
                page0 = await post_jobs(
                    api_base,
                    wd,
                    {"appliedFacets": applied_facets, "limit": 20, "offset": 0, "searchText": ""},
                )
                if not page0:
                    continue
                total_available = int(page0.get("total") or 0)
                postings.extend(page0.get("jobPostings") or [])
            else:
                # No country facet (e.g. UK-only boards like Lloyds Banking Group, or custom boards).
                # Check if page-0 listings are already UK-heavy; otherwise probe searchText="United Kingdom".
                p0_list = first_data.get("jobPostings") or []
                uk_hits_p0 = sum(1 for p in p0_list if is_uk_location(str(p.get("locationsText") or "")))
                multi_loc_p0 = sum(1 for p in p0_list if "location" in str(p.get("locationsText") or "").lower())
                if uk_hits_p0 >= max(1, len(p0_list) // 3) or (int(first_data.get("total") or 0) <= 250 and multi_loc_p0 >= max(1, len(p0_list) // 3)):
                    total_available = int(first_data.get("total") or 0)
                    postings.extend(p0_list)
                else:
                    search_text = "United Kingdom"
                    page0 = await post_jobs(
                        api_base,
                        wd,
                        {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": search_text},
                    )
                    if not page0:
                        continue
                    total_available = int(page0.get("total") or 0)
                    postings.extend(page0.get("jobPostings") or [])

            # Paginate remaining pages up to MAX_LISTING_PAGES_PER_BOARD
            page_size = 20
            for page_idx in range(1, MAX_LISTING_PAGES_PER_BOARD):
                offset = page_idx * page_size
                if offset >= total_available or wd in cluster_paused:
                    break
                pdata = await post_jobs(
                    api_base,
                    wd,
                    {
                        "appliedFacets": applied_facets,
                        "limit": page_size,
                        "offset": offset,
                        "searchText": search_text,
                    },
                )
                if not pdata:
                    break
                batch = pdata.get("jobPostings") or []
                if not batch:
                    break
                postings.extend(batch)
                if len(batch) < page_size:
                    break

            if not postings:
                continue

            board_jobs: List[Dict] = []
            board_details_fetched = 0
            seen_paths: Set[str] = set()

            for p in postings:
                if not isinstance(p, dict):
                    continue
                title = clean_whitespace(p.get("title") or "")
                ext_path = str(p.get("externalPath") or "").strip()
                if not title or not ext_path or ext_path in seen_paths:
                    continue
                seen_paths.add(ext_path)

                listing_loc = clean_whitespace(p.get("locationsText") or "")
                canonical_url = f"{web_base}{ext_path}"
                already_cached = get_job_id_from_url(canonical_url) in known_ids

                # Skip clearly non-UK single-location rows when board wasn't UK-faceted
                if not uk_faceted and listing_loc and "location" not in listing_loc.lower() and not is_uk_location(listing_loc):
                    continue

                if already_cached:
                    total_cached_skipped += 1
                    loc_str = (
                        f"{listing_loc}, UK"
                        if listing_loc and uk_faceted and "uk" not in listing_loc.lower() and "united kingdom" not in listing_loc.lower()
                        else (listing_loc or ("United Kingdom" if uk_faceted else ""))
                    )
                    board_jobs.append({
                        "title": title,
                        "company": company_name,
                        "location": loc_str or "United Kingdom",
                        "url": canonical_url,
                        "salary": "",
                        "description": "",
                        "_already_in_db": True,
                    })
                    continue

                if (
                    wd in cluster_paused
                    or board_details_fetched >= MAX_UNCACHED_DETAILS_PER_BOARD
                    or total_details_fetched >= MAX_UNCACHED_DETAILS_PER_RUN
                ):
                    continue

                detail = await get_detail(api_base, wd, ext_path)
                if not detail or not isinstance(detail, dict):
                    continue
                info = detail.get("jobPostingInfo") or {}
                if not isinstance(info, dict):
                    continue

                board_details_fetched += 1
                total_details_fetched += 1

                loc_str = _format_workday_location(info, listing_loc, uk_faceted)
                if not loc_str or not is_uk_location(loc_str):
                    continue

                ext_url = clean_whitespace(info.get("externalUrl") or "") or canonical_url
                raw_desc = str(info.get("jobDescription") or "")
                clean_desc = sanitize_jd_html(raw_desc, is_full_page=False) if raw_desc else ""
                if len(clean_desc) < 60:
                    continue

                salary = extract_gbp_salary(clean_desc)
                closing_date = (
                    parse_date_to_iso(str(info.get("endDate") or ""))
                    or extract_closing_date(clean_desc)
                )
                board_jobs.append({
                    "title": clean_whitespace(info.get("title") or title),
                    "company": company_name,
                    "location": loc_str,
                    "url": ext_url,
                    "salary": salary,
                    "closing_date": closing_date,
                    "description": clean_desc,
                })

            if board_jobs:
                boards_with_hits += 1
                all_jobs.extend(board_jobs)
    finally:
        req_session.close()

    paused_note = f" [paused clusters: {sorted(cluster_paused)}]" if cluster_paused else ""
    err_note = f" [HTTP errors: {http_error_counts}]" if http_error_counts else ""
    print(
        f"[Phase 1c] Polite Workday scan complete: {len(all_jobs)} UK jobs "
        f"({total_details_fetched} new JDs fetched, {total_cached_skipped} cached skipped) "
        f"across {boards_with_hits}/{len(ordered_boards)} sponsors{paused_note}{err_note}."
    )
    return all_jobs
