import asyncio
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import aiohttp
import requests
try:
    from curl_cffi import requests as cffi_requests
    _HAS_CURL_CFFI = True
except ImportError:
    cffi_requests = None
    _HAS_CURL_CFFI = False
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.location_filter import is_uk_location
from ..core.sponsorship_filter import extract_closing_date, parse_date_to_iso

# Workday's global standard UUID for United Kingdom across CXS tenants
WORKDAY_UK_COUNTRY_ID = "29247e57dbaf46fb855b224e03170bc7"

# High-coverage, Cloudflare-polite ceilings across all curated UK Workday sponsors.
# Stage 1 always discovers ALL UK listings (and refreshes every cached job's last_seen_at).
# Stage 2 backfills uncached full JDs round-robin across all boards, bounded cleanly by
# per-board / per-run caps AND a global wall-clock ceiling so GitHub Actions stays fast.
MAX_LISTING_PAGES_PER_BOARD = 30        # Up to 600 UK jobs/company (20 per page)
MAX_UNCACHED_DETAILS_PER_BOARD = 120    # Backfills FTSE 100 / Big 4 boards thoroughly
MAX_UNCACHED_DETAILS_PER_RUN = 600      # Global per-run detail budget (auto-backfills across 6h runs)
MAX_STAGE1_WALL_SECONDS = 420           # 7-minute safety cap for Stage 1 discovery
MAX_WORKDAY_WALL_SECONDS = 660          # 11-minute total cap for Phase 1c on GitHub Actions

# Single global IP-paced coordinator settings.
# Cloudflare's Workday WAF enforces a shared per-IP rate-limit bucket AND TLS/header bot checks
# across *.myworkdayjobs.com clusters (wd1/wd3/wd5/wd12/wd103) on datacenter IPs (GitHub Actions).
# We combine:
#   1. curl_cffi Chrome TLS/HTTP2 impersonation (no JA3/User-Agent mismatch, never python-requests UA)
#   2. Per-tenant session warmup GET to obtain real PLAY_SESSION / CALYPSO_CSRF_TOKEN cookies
#   3. Deterministic 2-slice rotation (15 boards/run, every board scanned every 12h — 4x inside 48h TTL)
#   4. 1 request in flight at a time, interleaved across clusters, with true global 429 cooldowns.
BASE_LISTING_DELAY_RANGE = (1.5, 2.3)
BASE_DETAIL_DELAY_RANGE = (1.3, 2.0)
RETRY_429_BACKOFFS = (30.0, 65.0)       # Quiet global IP pause matching Cloudflare sliding windows
GLOBAL_429_CONSECUTIVE_FAIL_LIMIT = 3   # Pause Workday cleanly after 3 exhausted 429 sequences
WORKDAY_SLICE_COUNT = 2                 # Rotate 15 boards per 6h run (override with WORKDAY_FULL_SCAN=1)
_FALLBACK_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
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


def _build_tenant_session(origin: str, referer: str) -> Any:
    """
    Create a dedicated browser-impersonating session per Workday tenant.
    Uses curl_cffi(impersonate='chrome') so BoringSSL TLS JA3/JA4, HTTP/2 frames, and User-Agent
    all match a genuine Chrome browser (avoiding both bare python-requests WAF blocks and Python
    OpenSSL/Chrome UA fingerprint mismatches on GitHub Actions datacenter IPs).
    """
    if _HAS_CURL_CFFI and cffi_requests is not None:
        s = cffi_requests.Session(impersonate="chrome")
        s.headers.update({
            "Accept-Language": "en-GB,en;q=0.9",
            "Origin": origin,
            "Referer": referer,
        })
        return s

    s = requests.Session()
    s.headers.update({
        "User-Agent": _FALLBACK_BROWSER_UA,
        "Accept-Language": "en-GB,en;q=0.9",
        "Origin": origin,
        "Referer": referer,
    })
    return s


def _extract_csrf_token(sess: Any) -> str:
    try:
        cookies = getattr(sess, "cookies", None)
        if cookies is None:
            return ""
        tok = cookies.get("CALYPSO_CSRF_TOKEN")
        if tok:
            return str(tok).strip()
        for c in cookies:
            name = getattr(c, "name", None) or (c if isinstance(c, str) else "")
            if str(name).upper() == "CALYPSO_CSRF_TOKEN":
                val = getattr(c, "value", None) or cookies.get(name)
                if val:
                    return str(val).strip()
    except Exception:
        pass
    return ""


def _format_429_diagnostics(resp: Any) -> str:
    hdrs = getattr(resp, "headers", None) or {}
    parts = []
    server = hdrs.get("Server") or hdrs.get("server")
    cf_ray = hdrs.get("CF-Ray") or hdrs.get("cf-ray")
    retry_after = hdrs.get("Retry-After") or hdrs.get("retry-after")
    if server:
        parts.append(f"server={server}")
    if cf_ray:
        parts.append(f"cf-ray={cf_ray}")
    if retry_after:
        parts.append(f"retry-after={retry_after}")
    parts.append(f"transport={'curl_cffi' if _HAS_CURL_CFFI else 'requests'}")
    return ", ".join(parts)


def _interleave_by_cluster(boards: List[Dict]) -> List[Dict]:
    """
    Order Workday boards round-robin across clusters (wd3, wd1, wd5, wd12, wd103) so consecutive
    requests always hit different clusters AND different tenants.
    """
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

    # Order clusters largest-first so the biggest cluster (wd3) stays evenly interleaved throughout
    buckets = [items for _, items in sorted(by_cluster.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    ordered: List[Dict] = []
    idx = 0
    while True:
        added = False
        for bucket in buckets:
            if idx < len(bucket):
                ordered.append(bucket[idx])
                added = True
        if not added:
            break
        idx += 1
    return ordered


def _parse_retry_after(resp: Any, default_wait: float) -> float:
    raw = (resp.headers.get("Retry-After") or "").strip()
    if raw:
        try:
            val = float(raw)
            return max(15.0, min(90.0, val + random.uniform(1.0, 3.0)))
        except ValueError:
            pass
    return default_wait + random.uniform(1.0, 4.0)


async def fetch_workday_boards(
    session: aiohttp.ClientSession,
    boards: List[Dict],
    existing_ids: Optional[Set[str]] = None,
) -> List[Dict]:
    """
    High-coverage, Cloudflare-polite Workday CXS JSON scraper.

    Each board dict expects:
      {"tenant": "rollsroyce", "wd": "wd3", "site": "professional", "company": "Rolls-Royce"}

    Architecture (designed specifically for GitHub Actions datacenter IPs):
    - Single Global IP-Paced Coordinator: keeps strictly 1 request in flight at a time,
      interleaved round-robin across clusters (wd3, wd1, wd5, wd12, wd103) and tenants so
      consecutive requests never burst the same cluster or Cloudflare's shared per-IP bucket.
    - True Global Quiet Cooldown: if any 429 occurs, ALL Workday requests pause together for
      the backoff window (25s -> 55s) so Cloudflare's sliding rate-limit window actually resets.
    - Stage 1 (Interleaved UK Listing Discovery):
      1A-probe -> 1A-page0 -> 1B interleaved pagination (1 page per board per round), then
      immediately emits `_already_in_db: True` touch entries for every cached UK job.
    - Stage 2 (Round-Robin Uncached Detail Backfill): pulls full JDs 1 role per board per round
      across all 30 sponsors within per-board, per-run, and global wall-clock budgets.
    """
    if not boards:
        return []

    known_ids = set(existing_ids or ())
    ordered_all = _interleave_by_cluster(boards)
    if not ordered_all:
        return []

    full_scan = os.environ.get("WORKDAY_FULL_SCAN", "").strip().lower() in ("1", "true", "yes")
    if not full_scan and len(ordered_all) > 15 and WORKDAY_SLICE_COUNT > 1:
        slice_idx = int(time.time() // 21600) % WORKDAY_SLICE_COUNT
        ordered_boards = [b for idx, b in enumerate(ordered_all) if idx % WORKDAY_SLICE_COUNT == slice_idx]
        slice_note = f"slice {slice_idx + 1}/{WORKDAY_SLICE_COUNT}"
    else:
        ordered_boards = ordered_all
        slice_note = "full"

    distinct_clusters = sorted({b["wd"] for b in ordered_boards})
    transport_label = "curl_cffi:chrome" if _HAS_CURL_CFFI else "requests:fallback"
    print(
        f"[Workday] Running {slice_note} ({len(ordered_boards)}/{len(ordered_all)} boards across "
        f"{len(distinct_clusters)} clusters, transport={transport_label})."
    )
    run_start = time.monotonic()
    delay_mult = 1.0
    last_req_ts = 0.0
    consecutive_429_failures = 0
    global_paused = False
    http_error_counts: Dict[int, int] = {}
    tenant_sessions: Dict[str, Any] = {}
    warmed_tenants: Set[str] = set()

    stats = {
        "details_fetched": 0,
        "cached_skipped": 0,
        "boards_with_hits": 0,
        "total_uk_discovered": 0,
    }

    def get_tenant_session(b: Dict) -> Tuple[str, Any]:
        key = f"{b['tenant']}|{b['wd']}|{b['site']}"
        sess = tenant_sessions.get(key)
        if sess is None:
            origin = f"https://{b['tenant']}.{b['wd']}.myworkdayjobs.com"
            referer = f"{origin}/{b['site']}"
            sess = _build_tenant_session(origin, referer)
            tenant_sessions[key] = sess
        return key, sess

    async def pace(base_range: Tuple[float, float]) -> None:
        nonlocal last_req_ts
        target_gap = random.uniform(base_range[0], base_range[1]) * delay_mult
        now = time.monotonic()
        wait_s = target_gap - (now - last_req_ts)
        if wait_s > 0:
            await asyncio.sleep(wait_s)
        last_req_ts = time.monotonic()

    async def ensure_tenant_warmed(b: Dict, web_base: str) -> bool:
        """
        Perform one lightweight browser GET to the tenant's career page so Workday/Cloudflare
        issues real session cookies (PLAY_SESSION, wday_vps_cookie, CALYPSO_CSRF_TOKEN) before
        any /wday/cxs/ JSON API call. Returns False if global 429 circuit breaker tripped.
        """
        nonlocal delay_mult, consecutive_429_failures, global_paused, last_req_ts
        key, sess = get_tenant_session(b)
        if key in warmed_tenants:
            return not global_paused
        if global_paused:
            return False

        def _do_warmup():
            return sess.get(
                web_base,
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Sec-Fetch-Dest": "document",
                    "Sec-Fetch-Mode": "navigate",
                    "Sec-Fetch-Site": "none",
                },
                timeout=16,
            )

        for attempt in range(len(RETRY_429_BACKOFFS) + 1):
            if global_paused:
                return False
            await pace(BASE_LISTING_DELAY_RANGE)
            try:
                resp = await asyncio.to_thread(_do_warmup)
            except Exception:
                warmed_tenants.add(key)
                return True

            if resp.status_code == 200:
                consecutive_429_failures = 0
                csrf = _extract_csrf_token(sess)
                if csrf:
                    sess.headers["X-CALYPSO-CSRF-TOKEN"] = csrf
                warmed_tenants.add(key)
                return True

            if resp.status_code == 429:
                http_error_counts[429] = http_error_counts.get(429, 0) + 1
                delay_mult = min(3.0, delay_mult * 1.4)
                diag = _format_429_diagnostics(resp)
                if attempt < len(RETRY_429_BACKOFFS):
                    wait_s = _parse_retry_after(resp, RETRY_429_BACKOFFS[attempt])
                    print(
                        f"[Workday:{b['wd']}] Rate-limited (429) on {b['tenant']} warmup "
                        f"(retry {attempt + 1}/{len(RETRY_429_BACKOFFS)}, {diag}); pausing {wait_s:.1f}s..."
                    )
                    await asyncio.sleep(wait_s)
                    last_req_ts = time.monotonic()
                    continue
                consecutive_429_failures += 1
                if consecutive_429_failures >= GLOBAL_429_CONSECUTIVE_FAIL_LIMIT:
                    global_paused = True
                    print(
                        f"[Workday] Circuit breaker tripped after {consecutive_429_failures} exhausted 429 "
                        f"cooldown sequences ({diag}); pausing Workday politely for this run."
                    )
                return False

            # Non-429 warmup status (e.g. redirect/404): mark warmed and let CXS call decide
            warmed_tenants.add(key)
            return True

        return False

    async def request_json(
        b: Dict,
        method: str,
        url: str,
        payload: Optional[Dict] = None,
        is_detail: bool = False,
    ) -> Tuple[Optional[Dict], bool]:
        """Returns (json_data, rate_limited_exhausted)."""
        nonlocal delay_mult, consecutive_429_failures, global_paused, last_req_ts
        if global_paused:
            return None, True

        base_range = BASE_DETAIL_DELAY_RANGE if is_detail else BASE_LISTING_DELAY_RANGE
        _, sess = get_tenant_session(b)
        req_headers = {
            "Accept": "application/json",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }
        if method == "POST":
            req_headers["Content-Type"] = "application/json"

        def _do_req():
            if method == "POST":
                return sess.post(url, json=payload, headers=req_headers, timeout=16)
            return sess.get(url, headers=req_headers, timeout=16)

        for attempt in range(len(RETRY_429_BACKOFFS) + 1):
            if global_paused:
                return None, True
            await pace(base_range)
            try:
                resp = await asyncio.to_thread(_do_req)
            except Exception:
                return None, False

            if resp.status_code == 200:
                consecutive_429_failures = 0
                delay_mult = max(1.0, delay_mult * 0.96)
                csrf = _extract_csrf_token(sess)
                if csrf:
                    sess.headers["X-CALYPSO-CSRF-TOKEN"] = csrf
                try:
                    return resp.json(), False
                except Exception:
                    return None, False

            http_error_counts[resp.status_code] = http_error_counts.get(resp.status_code, 0) + 1

            if resp.status_code == 429:
                delay_mult = min(3.0, delay_mult * 1.4)
                diag = _format_429_diagnostics(resp)
                if attempt < len(RETRY_429_BACKOFFS):
                    wait_s = _parse_retry_after(resp, RETRY_429_BACKOFFS[attempt])
                    print(
                        f"[Workday:{b['wd']}] Rate-limited (429) on {b['tenant']} "
                        f"(retry {attempt + 1}/{len(RETRY_429_BACKOFFS)}, {diag}); pausing all Workday traffic {wait_s:.1f}s..."
                    )
                    await asyncio.sleep(wait_s)
                    last_req_ts = time.monotonic()
                    continue

                consecutive_429_failures += 1
                if consecutive_429_failures >= GLOBAL_429_CONSECUTIVE_FAIL_LIMIT:
                    global_paused = True
                    print(
                        f"[Workday] Circuit breaker tripped after {consecutive_429_failures} exhausted 429 "
                        f"cooldown sequences ({diag}); pausing Workday politely for this run."
                    )
                return None, True

            # Non-429 HTTP error (404 / 422 / 5xx) — skip board cleanly without penalizing IP pacing
            return None, False

        return None, False

    board_states: List[Dict] = []
    for b in ordered_boards:
        wd = b["wd"]
        api_base = f"https://{b['tenant']}.{wd}.myworkdayjobs.com/wday/cxs/{b['tenant']}/{b['site']}"
        web_base = f"https://{b['tenant']}.{wd}.myworkdayjobs.com/{b['site']}"
        board_states.append({
            "board": b,
            "api_base": api_base,
            "web_base": web_base,
            "uk_faceted": False,
            "applied_facets": {},
            "search_text": "",
            "needs_page0": False,
            "total_available": 0,
            "next_page": 1,
            "done_listing": False,
            "postings": [],
            "uncached_queue": [],
            "details_fetched": 0,
            "jobs": [],
        })

    all_jobs: List[Dict] = []
    try:
        # --- STAGE 1A (Pass 0): Warm up session cookies across interleaved boards (1 GET/board) ---
        for st in board_states:
            if global_paused or (time.monotonic() - run_start) >= MAX_STAGE1_WALL_SECONDS:
                break
            warmed_ok = await ensure_tenant_warmed(st["board"], st["web_base"])
            if not warmed_ok:
                st["done_listing"] = True

        # --- STAGE 1A (Pass 1): Probe facets across all interleaved boards (1 req/board) ---
        for st in board_states:
            if global_paused or (time.monotonic() - run_start) >= MAX_STAGE1_WALL_SECONDS:
                break
            if st["done_listing"]:
                continue
            b = st["board"]
            first_data, _ = await request_json(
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
                st["needs_page0"] = True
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
                    st["needs_page0"] = True

        # --- STAGE 1A (Pass 2): Fetch UK-filtered page 0 across interleaved boards (no back-to-back tenant hits) ---
        for st in board_states:
            if global_paused or (time.monotonic() - run_start) >= MAX_STAGE1_WALL_SECONDS:
                break
            if st["done_listing"] or not st["needs_page0"]:
                continue
            page0, _ = await request_json(
                st["board"],
                "POST",
                f"{st['api_base']}/jobs",
                {
                    "appliedFacets": st["applied_facets"],
                    "limit": 20,
                    "offset": 0,
                    "searchText": st["search_text"],
                },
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

        # --- STAGE 1B: Interleaved pagination across all boards (1 page per board per round) ---
        page_size = 20
        while not global_paused and (time.monotonic() - run_start) < MAX_STAGE1_WALL_SECONDS:
            active = [
                st for st in board_states
                if not st["done_listing"]
                and st["next_page"] < MAX_LISTING_PAGES_PER_BOARD
                and (st["next_page"] * page_size) < st["total_available"]
            ]
            if not active:
                break
            for st in active:
                if global_paused or (time.monotonic() - run_start) >= MAX_STAGE1_WALL_SECONDS:
                    break
                offset = st["next_page"] * page_size
                st["next_page"] += 1
                pdata, _ = await request_json(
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

                stats["total_uk_discovered"] += 1
                canonical_url = f"{st['web_base']}{ext_path}"
                if get_job_id_from_url(canonical_url) in known_ids:
                    stats["cached_skipped"] += 1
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
                        "posted_on": clean_whitespace(p.get("postedOn") or ""),
                    })

        # --- STAGE 2: Round-robin uncached detail backfill across all 30 interleaved boards ---
        while not global_paused:
            if (time.monotonic() - run_start) >= MAX_WORKDAY_WALL_SECONDS:
                remaining_q = sum(len(st["uncached_queue"]) for st in board_states)
                if remaining_q > 0:
                    print(
                        f"[Workday] Reached {MAX_WORKDAY_WALL_SECONDS}s wall-clock cap; "
                        f"{remaining_q} remaining new JDs will auto-backfill on next 6h run."
                    )
                break

            if stats["details_fetched"] >= MAX_UNCACHED_DETAILS_PER_RUN:
                break

            pending_boards = [
                st for st in board_states
                if st["uncached_queue"] and st["details_fetched"] < MAX_UNCACHED_DETAILS_PER_BOARD
            ]
            if not pending_boards:
                break

            progressed = False
            for st in pending_boards:
                if (
                    global_paused
                    or (time.monotonic() - run_start) >= MAX_WORKDAY_WALL_SECONDS
                    or stats["details_fetched"] >= MAX_UNCACHED_DETAILS_PER_RUN
                ):
                    break

                item = st["uncached_queue"].pop(0)
                b = st["board"]
                detail, rl_exhausted = await request_json(
                    b,
                    "GET",
                    f"{st['api_base']}{item['ext_path']}",
                    is_detail=True,
                )
                if rl_exhausted:
                    # Stop spending detail retries on this board if it exhausted 429 cooldowns
                    st["uncached_queue"].clear()
                    continue
                if not detail or not isinstance(detail, dict):
                    continue

                info = detail.get("jobPostingInfo") or {}
                if not isinstance(info, dict):
                    continue

                stats["details_fetched"] += 1
                st["details_fetched"] += 1
                progressed = True

                loc_str = _format_workday_location(info, item["listing_loc"], st["uk_faceted"])
                if not loc_str or not is_uk_location(loc_str):
                    continue

                # Always store canonical_url so Stage 1C cache-refresh hashes match 100%
                # even when Workday's externalUrl uses different site casing (e.g. LBG_Careers vs lbg_careers).
                ext_url = item["canonical_url"]
                raw_desc = str(info.get("jobDescription") or "")
                clean_desc = sanitize_jd_html(raw_desc, is_full_page=False) if raw_desc else ""
                if len(clean_desc) < 60:
                    continue

                salary = extract_gbp_salary(clean_desc)
                closing_date = (
                    parse_date_to_iso(str(info.get("endDate") or ""))
                    or extract_closing_date(clean_desc)
                )
                posted_at = normalize_posted_at(info.get("startDate") or item.get("posted_on"))
                st["jobs"].append({
                    "title": clean_whitespace(info.get("title") or item["title"]),
                    "company": b["company"],
                    "location": loc_str,
                    "url": ext_url,
                    "salary": salary,
                    "closing_date": closing_date,
                    "posted_at": posted_at,
                    "description": clean_desc,
                })

            if not progressed:
                break

        for st in board_states:
            if st["jobs"]:
                stats["boards_with_hits"] += 1
                all_jobs.extend(st["jobs"])
    finally:
        for s in tenant_sessions.values():
            try:
                s.close()
            except Exception:
                pass

    elapsed_s = time.monotonic() - run_start
    paused_note = " [paused early by 429 circuit breaker]" if global_paused else ""
    err_note = f" [HTTP errors: {http_error_counts}]" if http_error_counts else ""
    print(
        f"[Phase 1c] Polite Workday scan complete in {elapsed_s:.0f}s: {len(all_jobs)} UK jobs returned "
        f"({stats['total_uk_discovered']} UK listings discovered, "
        f"{stats['details_fetched']} new JDs fetched, "
        f"{stats['cached_skipped']} cached refreshed) "
        f"across {stats['boards_with_hits']}/{len(ordered_boards)} sponsors "
        f"(interleaved across {len(distinct_clusters)} clusters){paused_note}{err_note}."
    )
    return all_jobs
