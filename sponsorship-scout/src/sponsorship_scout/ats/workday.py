import asyncio
import random
import re
import time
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

# High-coverage, Cloudflare-polite ceilings across all curated UK Workday sponsors.
# Stage 1 always discovers ALL UK listings (and refreshes every cached job's last_seen_at).
# Stage 2 backfills uncached full JDs round-robin across boards, bounded cleanly by
# per-board / per-run caps AND a per-cluster wall-clock ceiling so GitHub Actions stays fast.
MAX_LISTING_PAGES_PER_BOARD = 30        # Up to 600 UK jobs/company (20 per page)
MAX_UNCACHED_DETAILS_PER_BOARD = 150    # Backfills FTSE 100 / Big 4 boards thoroughly
MAX_UNCACHED_DETAILS_PER_RUN = 1200     # Global per-run detail budget across all 5 clusters
MAX_CLUSTER_DETAIL_SECONDS = 540        # 9-minute cap per parallel cluster worker (Stage 2)

# Per-cluster Cloudflare-safe pacing & exponential 429 retry settings
BASE_LISTING_DELAY_RANGE = (1.5, 2.3)   # ~26–32 req/min max per cluster (safe under WAF burst)
BASE_DETAIL_DELAY_RANGE = (1.3, 2.0)
RETRY_429_BACKOFFS = (18.0, 40.0, 75.0) # Matches Cloudflare 15–60s sliding rate-limit windows
CLUSTER_429_CONSECUTIVE_FAIL_LIMIT = 3  # Pause a cluster only after 3 exhausted 429 sequences

WORKDAY_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


# Reject US/Canadian/non-UK city homonyms when scanning office-level `locations` facets
# (e.g. "AL-Birmingham", "Cambridge MA", "New Hampshire", "London, ON", "Rochester - High Point Dr")
_NON_UK_OFFICE_FACET_RE = re.compile(
    r"^(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\s*[-–,]"
    r"|\b(?:USA|United\s+States|Canada|Ontario|Nova\s+Scotia|New\s+Hampshire|New\s+Jersey|New\s+York|Massachusetts|Pennsylvania|California|Virginia|Ohio|Texas|Illinois|Michigan|Indiana|Alabama|Georgia|Florida|Connecticut|Maryland)\b"
    r"|\b(?:MA|NH|NY|NJ|PA|TX|CA|FL|IL|OH|VA|WA|MI|MN|MO|NC|SC|ON|BC|QC|NS)\b\s*(?:[-–,]|$)"
    r"|\b(?:High\s+Point\s+Dr|Richmond\s+Street|Binney\s+Street|Halifax,\s*NS)\b",
    re.IGNORECASE,
)


def _find_uk_facet_filter(facets) -> Tuple[Optional[str], List[str], int, bool]:
    """
    Walk Workday's nested facets tree to find the cleanest UK filter.

    Returns: (facet_param, facet_ids, est_count, is_country_faceted)
    - Tier 1 (exact): United Kingdom country UUID (`locationCountry` / `WORKDAY_UK_COUNTRY_ID`).
    - Tier 2 (fallback for tenants like Barclays, AstraZeneca, PwC that expose office-level
      `locations` only without a country facet): collects all UK office/city UUIDs cleanly,
      setting `is_country_faceted=False` so Stage 2 detail fetches also verify `country`.
    """
    best_param: Optional[str] = None
    best_id: Optional[str] = None
    best_count = 0
    office_ids: List[str] = []
    office_count = 0

    def walk(nodes, inherited_param: Optional[str] = None):
        nonlocal best_param, best_id, best_count, office_count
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
                    desc = str(v.get("descriptor") or "").strip()
                    desc_low = desc.lower()
                    cnt = int(v.get("count") or 0)
                    is_uk_country = (
                        vid == WORKDAY_UK_COUNTRY_ID
                        or desc_low in (
                            "united kingdom",
                            "uk",
                            "great britain",
                            "united kingdom of great britain and northern ireland",
                        )
                    )
                    if is_uk_country and fp and vid and cnt >= best_count:
                        best_param = fp
                        best_id = vid
                        best_count = cnt
                    elif (
                        fp == "locations"
                        and vid
                        and desc
                        and cnt > 0
                        and not _NON_UK_OFFICE_FACET_RE.search(desc)
                        and is_uk_location(desc)
                    ):
                        if vid not in office_ids:
                            office_ids.append(vid)
                            office_count += cnt

    walk(facets)
    if best_param and best_id:
        return best_param, [best_id], best_count, True
    if office_ids:
        return "locations", office_ids[:50], office_count, False
    return None, [], 0, False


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


def _build_tenant_session(tenant: str, wd: str, site: str) -> requests.Session:
    """Create a dedicated HTTP/1.1 requests.Session per Workday tenant with clean browser SPA headers."""
    origin = f"https://{tenant}.{wd}.myworkdayjobs.com"
    s = requests.Session()
    s.headers.update({
        "User-Agent": WORKDAY_USER_AGENT,
        "Accept": "application/json",
        "Accept-Language": "en-GB,en;q=0.9",
        "Content-Type": "application/json",
        "Origin": origin,
        "Referer": f"{origin}/{site}",
    })
    return s


def _parse_retry_after(resp: requests.Response, default_wait: float) -> float:
    raw = (resp.headers.get("Retry-After") or "").strip()
    if raw:
        try:
            val = float(raw)
            return max(12.0, min(90.0, val + random.uniform(1.0, 3.0)))
        except ValueError:
            pass
    return default_wait + random.uniform(1.0, 4.0)


async def fetch_workday_boards(
    session: aiohttp.ClientSession,
    boards: List[Dict],
    existing_ids: Optional[Set[str]] = None,
) -> List[Dict]:
    """
    High-coverage, cluster-parallel, Cloudflare-polite Workday CXS JSON scraper.

    Each board dict expects:
      {"tenant": "rollsroyce", "wd": "wd3", "site": "professional", "company": "Rolls-Royce"}

    Architecture:
    - Runs 1 independent paced worker per Workday cluster (wd1, wd3, wd5, wd12, wd103) in parallel.
      Each cluster gets its own rate-limit bucket, adaptive delay multiplier, and exponential 429 retry
      so 5 clusters run concurrently without ever exceeding Cloudflare's per-cluster burst threshold.
    - Stage 1 (Interleaved UK Listing Discovery): discovers UK postings across ALL boards in the cluster
      (1 page per round across tenants) and immediately emits `_already_in_db: True` touch entries for
      every cached UK job so live jobs are never dropped.
    - Stage 2 (Round-Robin Uncached Detail Backfill): pulls full JDs 1 role per board per round across
      the cluster, respecting per-board/global budgets and a clean wall-clock cap.
    """
    if not boards:
        return []

    known_ids = set(existing_ids or ())
    by_cluster: Dict[str, List[Dict]] = {}
    for b in boards:
        tenant = str(b.get("tenant") or "").strip()
        site = str(b.get("site") or "").strip()
        if not tenant or not site:
            continue
        wd = str(b.get("wd") or "wd3").strip().lower()
        by_cluster.setdefault(wd, []).append({
            "tenant": tenant,
            "wd": wd,
            "site": site,
            "company": clean_whitespace(b.get("company") or tenant),
        })

    if not by_cluster:
        return []

    global_detail_lock = asyncio.Lock()
    global_stats = {
        "details_fetched": 0,
        "cached_skipped": 0,
        "boards_with_hits": 0,
        "total_uk_discovered": 0,
    }
    cluster_paused: Set[str] = set()
    http_error_counts: Dict[int, int] = {}
    all_jobs: List[Dict] = []

    async def reserve_detail_slot() -> bool:
        async with global_detail_lock:
            if global_stats["details_fetched"] >= MAX_UNCACHED_DETAILS_PER_RUN:
                return False
            global_stats["details_fetched"] += 1
            return True

    async def release_detail_slot() -> None:
        async with global_detail_lock:
            if global_stats["details_fetched"] > 0:
                global_stats["details_fetched"] -= 1

    async def run_cluster_worker(wd: str, cluster_boards: List[Dict]) -> List[Dict]:
        """Dedicated paced worker for one Workday cluster (e.g., wd3 or wd1)."""
        delay_mult = 1.0
        consecutive_429_failures = 0
        last_req_ts = 0.0
        cluster_jobs: List[Dict] = []
        tenant_sessions: Dict[str, requests.Session] = {}

        def get_tenant_session(b: Dict) -> requests.Session:
            key = f"{b['tenant']}|{b['site']}"
            sess = tenant_sessions.get(key)
            if sess is None:
                sess = _build_tenant_session(b["tenant"], wd, b["site"])
                tenant_sessions[key] = sess
            return sess

        async def pace(base_range: Tuple[float, float]) -> None:
            nonlocal last_req_ts
            target_gap = random.uniform(base_range[0], base_range[1]) * delay_mult
            now = time.monotonic()
            wait_s = target_gap - (now - last_req_ts)
            if wait_s > 0:
                await asyncio.sleep(wait_s)
            last_req_ts = time.monotonic()

        async def request_json(
            b: Dict,
            method: str,
            url: str,
            payload: Optional[Dict] = None,
            is_detail: bool = False,
        ) -> Optional[Dict]:
            nonlocal delay_mult, consecutive_429_failures
            if wd in cluster_paused:
                return None

            base_range = BASE_DETAIL_DELAY_RANGE if is_detail else BASE_LISTING_DELAY_RANGE
            sess = get_tenant_session(b)

            def _do_req():
                if method == "POST":
                    return sess.post(url, json=payload, timeout=16)
                return sess.get(url, timeout=16)

            for attempt in range(len(RETRY_429_BACKOFFS) + 1):
                if wd in cluster_paused:
                    return None
                await pace(base_range)
                try:
                    resp = await asyncio.to_thread(_do_req)
                except Exception:
                    return None

                if resp.status_code == 200:
                    consecutive_429_failures = 0
                    delay_mult = max(1.0, delay_mult * 0.96)
                    try:
                        return resp.json()
                    except Exception:
                        return None

                http_error_counts[resp.status_code] = http_error_counts.get(resp.status_code, 0) + 1

                if resp.status_code == 429:
                    delay_mult = min(3.0, delay_mult * 1.45)
                    if attempt < len(RETRY_429_BACKOFFS):
                        wait_s = _parse_retry_after(resp, RETRY_429_BACKOFFS[attempt])
                        print(
                            f"[Workday:{wd}] Rate-limited (429) on {b['tenant']} "
                            f"(retry {attempt + 1}/{len(RETRY_429_BACKOFFS)}); cooling down {wait_s:.1f}s..."
                        )
                        await asyncio.sleep(wait_s)
                        last_req_ts = time.monotonic()
                        continue

                    # Exhausted retries for this request
                    consecutive_429_failures += 1
                    if consecutive_429_failures >= CLUSTER_429_CONSECUTIVE_FAIL_LIMIT:
                        cluster_paused.add(wd)
                        print(
                            f"[Workday:{wd}] Cluster {wd} sustained 429 after {consecutive_429_failures} "
                            f"cooldown sequences; pausing {wd} politely for this run."
                        )
                    return None

                # Non-429 error (404 / 422 / 5xx) — do not penalize cluster
                return None
            return None

        # Per-board discovery state for interleaved Stage 1 + round-robin Stage 2
        board_states: List[Dict] = []
        for b in cluster_boards:
            api_base = f"https://{b['tenant']}.{wd}.myworkdayjobs.com/wday/cxs/{b['tenant']}/{b['site']}"
            web_base = f"https://{b['tenant']}.{wd}.myworkdayjobs.com/{b['site']}"
            board_states.append({
                "board": b,
                "api_base": api_base,
                "web_base": web_base,
                "uk_faceted": False,
                "applied_facets": {},
                "search_text": "",
                "total_available": 0,
                "next_page": 1,
                "done_listing": False,
                "postings": [],
                "uncached_queue": [],
                "details_fetched": 0,
                "jobs": [],
            })

        try:
            # --- STAGE 1A: Page-0 UK facet discovery across every board in this cluster ---
            for st in board_states:
                if wd in cluster_paused:
                    break
                b = st["board"]
                first_data = await request_json(
                    b,
                    "POST",
                    f"{st['api_base']}/jobs",
                    {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""},
                    is_detail=False,
                )
                if not first_data or int(first_data.get("total") or 0) <= 0:
                    st["done_listing"] = True
                    continue

                uk_param, uk_ids, uk_count, is_country_faceted = _find_uk_facet_filter(first_data.get("facets"))
                if uk_param and uk_ids:
                    if uk_count <= 0:
                        st["done_listing"] = True
                        continue
                    st["uk_faceted"] = is_country_faceted
                    st["applied_facets"] = {uk_param: uk_ids}
                    page0 = await request_json(
                        b,
                        "POST",
                        f"{st['api_base']}/jobs",
                        {"appliedFacets": st["applied_facets"], "limit": 20, "offset": 0, "searchText": ""},
                        is_detail=False,
                    )
                    if not page0:
                        st["done_listing"] = True
                        continue
                    st["total_available"] = int(page0.get("total") or 0)
                    batch0 = page0.get("jobPostings") or []
                    st["postings"].extend(batch0)
                    if len(batch0) < 20 or len(st["postings"]) >= st["total_available"]:
                        st["done_listing"] = True
                else:
                    # No explicit country facet (e.g. UK-only board like Lloyds Banking Group)
                    p0_list = first_data.get("jobPostings") or []
                    uk_hits_p0 = sum(1 for p in p0_list if is_uk_location(str(p.get("locationsText") or "")))
                    multi_loc_p0 = sum(1 for p in p0_list if "location" in str(p.get("locationsText") or "").lower())
                    if (
                        uk_hits_p0 >= max(1, len(p0_list) // 3)
                        or (int(first_data.get("total") or 0) <= 250 and multi_loc_p0 >= max(1, len(p0_list) // 3))
                    ):
                        st["total_available"] = int(first_data.get("total") or 0)
                        st["postings"].extend(p0_list)
                        if len(p0_list) < 20 or len(st["postings"]) >= st["total_available"]:
                            st["done_listing"] = True
                    else:
                        st["search_text"] = "United Kingdom"
                        page0 = await request_json(
                            b,
                            "POST",
                            f"{st['api_base']}/jobs",
                            {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": st["search_text"]},
                            is_detail=False,
                        )
                        if not page0:
                            st["done_listing"] = True
                            continue
                        st["total_available"] = int(page0.get("total") or 0)
                        batch0 = page0.get("jobPostings") or []
                        st["postings"].extend(batch0)
                        if len(batch0) < 20 or len(st["postings"]) >= st["total_available"]:
                            st["done_listing"] = True

            # --- STAGE 1B: Interleaved pagination across boards (1 page per board per round) ---
            page_size = 20
            while wd not in cluster_paused:
                active = [
                    st for st in board_states
                    if not st["done_listing"]
                    and st["next_page"] < MAX_LISTING_PAGES_PER_BOARD
                    and (st["next_page"] * page_size) < st["total_available"]
                ]
                if not active:
                    break
                for st in active:
                    if wd in cluster_paused:
                        break
                    offset = st["next_page"] * page_size
                    st["next_page"] += 1
                    pdata = await request_json(
                        st["board"],
                        "POST",
                        f"{st['api_base']}/jobs",
                        {
                            "appliedFacets": st["applied_facets"],
                            "limit": page_size,
                            "offset": offset,
                            "searchText": st["search_text"],
                        },
                        is_detail=False,
                    )
                    if not pdata:
                        st["done_listing"] = True
                        continue
                    batch = pdata.get("jobPostings") or []
                    if not batch:
                        st["done_listing"] = True
                        continue
                    st["postings"].extend(batch)
                    if len(batch) < page_size:
                        st["done_listing"] = True

            # --- STAGE 1C: Partition discovered UK postings into cached touches + uncached detail queue ---
            for st in board_states:
                b = st["board"]
                seen_paths: Set[str] = set()
                for p in st["postings"]:
                    if not isinstance(p, dict):
                        continue
                    title = clean_whitespace(p.get("title") or "")
                    ext_path = str(p.get("externalPath") or "").strip()
                    if not title or not ext_path or ext_path in seen_paths:
                        continue
                    seen_paths.add(ext_path)

                    listing_loc = clean_whitespace(p.get("locationsText") or "")
                    if (
                        not st["uk_faceted"]
                        and listing_loc
                        and "location" not in listing_loc.lower()
                        and not is_uk_location(listing_loc)
                    ):
                        continue

                    global_stats["total_uk_discovered"] += 1
                    canonical_url = f"{st['web_base']}{ext_path}"
                    if get_job_id_from_url(canonical_url) in known_ids:
                        global_stats["cached_skipped"] += 1
                        loc_str = (
                            f"{listing_loc}, UK"
                            if listing_loc and st["uk_faceted"] and "uk" not in listing_loc.lower() and "united kingdom" not in listing_loc.lower()
                            else (listing_loc or ("United Kingdom" if st["uk_faceted"] else ""))
                        )
                        st["jobs"].append({
                            "title": title,
                            "company": b["company"],
                            "location": loc_str or "United Kingdom",
                            "url": canonical_url,
                            "salary": "",
                            "description": "",
                            "_already_in_db": True,
                        })
                    else:
                        st["uncached_queue"].append({
                            "title": title,
                            "ext_path": ext_path,
                            "listing_loc": listing_loc,
                            "canonical_url": canonical_url,
                        })

            # --- STAGE 2: Round-robin uncached detail backfill across boards in this cluster ---
            stage2_start = time.monotonic()
            while wd not in cluster_paused:
                if (time.monotonic() - stage2_start) >= MAX_CLUSTER_DETAIL_SECONDS:
                    remaining_q = sum(len(st["uncached_queue"]) for st in board_states)
                    if remaining_q > 0:
                        print(
                            f"[Workday:{wd}] Reached {MAX_CLUSTER_DETAIL_SECONDS}s Stage-2 cap; "
                            f"{remaining_q} remaining new JDs will auto-backfill on next 6h run."
                        )
                    break

                pending_boards = [
                    st for st in board_states
                    if st["uncached_queue"] and st["details_fetched"] < MAX_UNCACHED_DETAILS_PER_BOARD
                ]
                if not pending_boards:
                    break

                progressed = False
                for st in pending_boards:
                    if wd in cluster_paused or (time.monotonic() - stage2_start) >= MAX_CLUSTER_DETAIL_SECONDS:
                        break
                    if not await reserve_detail_slot():
                        progressed = False
                        break

                    item = st["uncached_queue"].pop(0)
                    b = st["board"]
                    detail = await request_json(
                        b,
                        "GET",
                        f"{st['api_base']}{item['ext_path']}",
                        is_detail=True,
                    )
                    if not detail or not isinstance(detail, dict):
                        await release_detail_slot()
                        continue

                    info = detail.get("jobPostingInfo") or {}
                    if not isinstance(info, dict):
                        await release_detail_slot()
                        continue

                    st["details_fetched"] += 1
                    progressed = True

                    loc_str = _format_workday_location(info, item["listing_loc"], st["uk_faceted"])
                    if not loc_str or not is_uk_location(loc_str):
                        continue

                    ext_url = clean_whitespace(info.get("externalUrl") or "") or item["canonical_url"]
                    raw_desc = str(info.get("jobDescription") or "")
                    clean_desc = sanitize_jd_html(raw_desc, is_full_page=False) if raw_desc else ""
                    if len(clean_desc) < 60:
                        continue

                    salary = extract_gbp_salary(clean_desc)
                    closing_date = (
                        parse_date_to_iso(str(info.get("endDate") or ""))
                        or extract_closing_date(clean_desc)
                    )
                    st["jobs"].append({
                        "title": clean_whitespace(info.get("title") or item["title"]),
                        "company": b["company"],
                        "location": loc_str,
                        "url": ext_url,
                        "salary": salary,
                        "closing_date": closing_date,
                        "description": clean_desc,
                    })

                if not progressed:
                    break

            for st in board_states:
                if st["jobs"]:
                    global_stats["boards_with_hits"] += 1
                    cluster_jobs.extend(st["jobs"])
        finally:
            for s in tenant_sessions.values():
                try:
                    s.close()
                except Exception:
                    pass

        return cluster_jobs

    # Launch all Workday clusters concurrently!
    cluster_tasks = [
        run_cluster_worker(wd, c_boards)
        for wd, c_boards in sorted(by_cluster.items())
    ]
    cluster_results = await asyncio.gather(*cluster_tasks, return_exceptions=True)
    for res in cluster_results:
        if isinstance(res, list):
            all_jobs.extend(res)

    total_boards = sum(len(v) for v in by_cluster.values())
    paused_note = f" [paused clusters: {sorted(cluster_paused)}]" if cluster_paused else ""
    err_note = f" [HTTP errors: {http_error_counts}]" if http_error_counts else ""
    print(
        f"[Phase 1c] Polite Workday scan complete: {len(all_jobs)} UK jobs returned "
        f"({global_stats['total_uk_discovered']} UK listings discovered, "
        f"{global_stats['details_fetched']} new JDs fetched, "
        f"{global_stats['cached_skipped']} cached refreshed) "
        f"across {global_stats['boards_with_hits']}/{total_boards} sponsors "
        f"({len(by_cluster)} parallel clusters){paused_note}{err_note}."
    )
    return all_jobs
