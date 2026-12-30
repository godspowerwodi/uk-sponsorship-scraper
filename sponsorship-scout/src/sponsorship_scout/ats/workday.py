import asyncio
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
from ..core.source_store import get_store
from ..core.sponsorship_filter import extract_closing_date, parse_date_to_iso

WORKDAY_UK_COUNTRY_ID = "29247e57dbaf46fb855b224e03170bc7"

MAX_LISTING_PAGES_PER_BOARD = 30
MAX_UNCACHED_DETAILS_PER_RUN = 600
MAX_WORKDAY_WALL_SECONDS = 660

BASE_LISTING_DELAY_RANGE = (1.5, 2.3)
BASE_DETAIL_DELAY_RANGE = (1.3, 2.0)
_FALLBACK_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

WORKDAY_QUERY_MODE_RANK: Dict[str, int] = {
    "unfiltered": 4,
    "country": 3,
    "offices": 2,
    "text": 1,
}
WORKDAY_MODE_RESET_STREAK = 4

_NON_UK_OFFICE_FACET_RE = re.compile(
    r"^(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\s*[-–,]"
    r"|\b(?:USA|United\s+States|Canada|Ontario|Nova\s+Scotia|New\s+Hampshire|New\s+Jersey|New\s+York|Massachusetts|Pennsylvania|California|Virginia|Ohio|Texas|Illinois|Michigan|Indiana|Alabama|Georgia|Florida|Connecticut|Maryland)\b"
    r"|\b(?:MA|NH|NY|NJ|PA|TX|CA|FL|IL|OH|VA|WA|MI|MN|MO|NC|SC|ON|BC|QC|NS)\b\s*(?:[-–,]|$)"
    r"|\b(?:High\s+Point\s+Dr|Richmond\s+Street|Binney\s+Street|Halifax,\s*NS)\b",
    re.IGNORECASE,
)


def _find_uk_facet_filter(facets) -> Tuple[Optional[str], List[str], int, bool, bool]:
    """Walk Workday's nested facets tree to find the cleanest UK filter.

    Returns: (facet_param, facet_ids, est_count, is_country_faceted, offices_capped)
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
        return best_param, [best_id], best_count, True, False
    if office_ids:
        return "locations", office_ids[:50], office_count, False, len(office_ids) > 50
    return None, [], 0, False, False


def _format_workday_location(info: Dict, listing_loc: str, uk_faceted: bool) -> str:
    raw_loc = clean_whitespace(info.get("location") or listing_loc or "")
    extra_locs = info.get("additionalLocations") or []
    country_obj = info.get("country")
    country_desc = clean_whitespace(country_obj.get("descriptor") or "") if isinstance(country_obj, dict) else ""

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


def _interleave_by_cluster(boards: List[Dict]) -> List[Dict]:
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


def _is_valid_listing_page(data: Any, require_total: bool = False) -> bool:
    if not isinstance(data, dict):
        return False
    if not isinstance(data.get("jobPostings"), list):
        return False
    if require_total:
        t = data.get("total")
        if not isinstance(t, int) or isinstance(t, bool) or t < 0:
            return False
    elif "total" in data and data["total"] is not None:
        t = data.get("total")
        if not isinstance(t, int) or isinstance(t, bool) or t < 0:
            return False
    return True


def _close(sess: Any) -> None:
    try:
        sess.close()
    except Exception:
        pass


MAX_DETAILS_FIRST_VISIT = 10
MAX_WAIT_SECONDS = 45
REFUSED_BOARDS_LIMIT = 8


def board_key(b: Dict) -> str:
    return f"{b['tenant']}|{b['wd']}|{b['site']}".lower()


async def fetch_workday_boards(
    session: aiohttp.ClientSession,
    boards: List[Dict],
    existing_ids: Optional[Set[str]] = None,
    all_stored_ids: Optional[Set[str]] = None,
    reread_budget=None,
) -> List[Dict]:
    """Reads Workday boards one at a time with shape validation, 4-mode tracking,
    stored-ID pre-filter protection, and oldest-first rotating re-reads before backfill.
    """
    store = get_store()
    by_key = {board_key(b): b for b in _interleave_by_cluster(boards or [])}
    if not by_key:
        return []
    queue = [by_key[k] for k in store.oldest_first("workday", by_key)]
    known = set(existing_ids or ())
    stored_set = known | set(all_stored_ids or ())
    turned_down = store.rejected_ids("myworkdayjobs.com")
    start = time.monotonic()
    last_request = 0.0
    refused: List[str] = []
    refused_in_row = 0
    stats = {"read": 0, "listed": 0, "cached": 0, "details": 0, "requests": 0}
    all_jobs: List[Dict] = []
    later: List[Dict] = []
    reread_pool: Dict[str, Dict] = {}  # job_id -> context for oldest-first re-read selection
    stub_index_by_id: Dict[str, int] = {}

    def time_left() -> bool:
        return time.monotonic() - start < MAX_WORKDAY_WALL_SECONDS

    async def call(sess: Any, method: str, url: str, payload: Optional[Dict] = None, page: bool = False):
        nonlocal last_request
        headers = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"} if page else {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(2):
            gap = random.uniform(*(BASE_LISTING_DELAY_RANGE if method == "POST" or page else BASE_DETAIL_DELAY_RANGE))
            await asyncio.sleep(max(0.0, gap - (time.monotonic() - last_request)))
            stats["requests"] += 1
            try:
                if method == "POST":
                    resp = await asyncio.to_thread(lambda: sess.post(url, json=payload, headers=headers, timeout=16))
                else:
                    resp = await asyncio.to_thread(lambda: sess.get(url, headers=headers, timeout=16))
            except Exception:
                return None, 0
            finally:
                last_request = time.monotonic()
            if resp.status_code != 429:
                return resp, resp.status_code
            named = str((getattr(resp, "headers", None) or {}).get("Retry-After") or "").strip()
            if attempt or not named.isdigit() or int(named) > MAX_WAIT_SECONDS:
                return None, 429
            await asyncio.sleep(int(named) + 1)
        return None, 429

    def as_json(resp: Any) -> Optional[Dict]:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _make_workday_stub(b: Dict, item: Dict, faceted: bool) -> Dict:
        shown = item.get("place") or "United Kingdom"
        if faceted and not is_uk_location(shown):
            shown = f"{shown}, UK"
        return {
            "title": item["title"],
            "company": b["company"],
            "location": shown,
            "url": item["url"],
            "salary": "",
            "description": "",
            "_already_in_db": True,
            "_source_platform": "workday",
        }

    def _flush_stored_waiting(b: Dict, faceted: bool, waiting: List[Dict]) -> None:
        """Emit _already_in_db touch stubs for any stored blank-description jobs left unfetched."""
        for rem in waiting:
            if rem.get("is_stored"):
                all_jobs.append(_make_workday_stub(b, rem, faceted))

    async def read_adverts(sess: Any, b: Dict, api: str, faceted: bool, waiting: List[Dict], limit: int) -> int:
        done = 0
        while waiting and done < limit and time_left() and stats["details"] < MAX_UNCACHED_DETAILS_PER_RUN:
            item = waiting.pop(0)
            is_stored_item = bool(item.get("is_stored"))
            resp, status = await call(sess, "GET", f"{api}{item['path']}")
            done += 1
            if status in (0, 403, 429):
                if is_stored_item:
                    all_jobs.append(_make_workday_stub(b, item, faceted))
                return status
            info = ((as_json(resp) or {}) if status == 200 else {}).get("jobPostingInfo")
            if not isinstance(info, dict):
                if is_stored_item:
                    all_jobs.append(_make_workday_stub(b, item, faceted))
                continue
            stats["details"] += 1
            place = _format_workday_location(info, item["place"], faceted)
            text = sanitize_jd_html(str(info.get("jobDescription") or ""), is_full_page=False)
            if len(text) < 80:
                if is_stored_item:
                    all_jobs.append(_make_workday_stub(b, item, faceted))
                continue
            if not is_stored_item and (not place or not is_uk_location(place)):
                store.reject(get_job_id_from_url(item["url"]), item["url"], "not in the UK")
                continue
            all_jobs.append({
                "title": clean_whitespace(info.get("title") or item["title"]),
                "company": b["company"],
                "location": place or item["place"] or "United Kingdom",
                "url": item["url"],
                "salary": extract_gbp_salary(text),
                "closing_date": parse_date_to_iso(str(info.get("endDate") or "")) or extract_closing_date(text),
                "posted_at": normalize_posted_at(info.get("startDate") or item["posted"]),
                "description": text,
                "_source_platform": "workday",
            })
        return 200

    for b in queue:
        if not time_left() or refused_in_row >= REFUSED_BOARDS_LIMIT:
            break
        key, origin = board_key(b), f"https://{b['tenant']}.{b['wd']}.myworkdayjobs.com"
        web, api = f"{origin}/{b['site']}", f"{origin}/wday/cxs/{b['tenant']}/{b['site']}"
        sess = _build_tenant_session(origin, web)
        try:
            resp, status = await call(sess, "GET", web, page=True)
            if status == 200:
                token = _extract_csrf_token(sess)
                if token:
                    sess.headers["X-CALYPSO-CSRF-TOKEN"] = token

            async def listing(offset: int, facets: Dict, text: str = ""):
                r, st = await call(
                    sess, "POST", f"{api}/jobs",
                    {"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": text},
                )
                return (as_json(r) if st == 200 else None), st

            board_extra = dict(store.get("workday", key).get("extra") or {})
            saved = board_extra.get("uk_filter") or {}
            facets = dict(saved.get("facets") or {})
            faceted = bool(saved.get("country"))
            offices_capped = bool(saved.get("offices_capped"))
            query_mode = str(saved.get("mode") or ("country" if faceted else ("offices" if facets else "")))
            text = ""
            first = None

            if status != 429 and facets:
                first, status = await listing(0, facets)
                if first is not None and not _is_valid_listing_page(first, require_total=True):
                    first, status = None, 0
                elif status in (400, 422) or (first is not None and not int(first.get("total") or 0)):
                    facets, first, offices_capped, query_mode = {}, None, False, ""

            if status != 429 and first is None and not (facets and status != 200):
                probe, status = await listing(0, {})
                if probe is not None and not _is_valid_listing_page(probe, require_total=True):
                    probe, status = None, 0
                if probe is not None:
                    param, ids, count, faceted, offices_capped = _find_uk_facet_filter(probe.get("facets"))
                    rows = probe.get("jobPostings") or []
                    places = [str(p.get("locationsText") or "") for p in rows if isinstance(p, dict)]
                    third = max(1, len(rows) // 3)
                    if param and ids and count > 0:
                        facets = {param: ids}
                        query_mode = "country" if faceted else "offices"
                        first, status = await listing(0, facets)
                        if first is not None and not _is_valid_listing_page(first, require_total=True):
                            first, status = None, 0
                    elif param and ids:
                        facets = {param: ids}
                        query_mode = "country" if faceted else "offices"
                        first = {"total": 0, "jobPostings": []}
                    elif sum(map(is_uk_location, places)) >= third or (
                        int(probe.get("total") or 0) <= 250 and sum("location" in p.lower() for p in places) >= third
                    ):
                        query_mode = "unfiltered"
                        first = probe
                    else:
                        text = "United Kingdom"
                        query_mode = "text"
                        first, status = await listing(0, {}, text)
                        if first is not None and not _is_valid_listing_page(first, require_total=True):
                            first, status = None, 0

            if first is None or not _is_valid_listing_page(first, require_total=True):
                store.note_board("workday", key, status if status != 200 else 0, complete=False)
                if status in (0, 403, 429):
                    refused.append(b["tenant"])
                    refused_in_row += 1
                continue
            refused_in_row = 0

            max_total = int(first["total"])
            rows: List[Dict] = []
            seen_paths: Set[str] = set()
            had_overlap = False
            had_page_error = False
            hit_page_cap = False

            def _ingest_page(postings: List[Any]):
                nonlocal had_overlap
                for p in postings:
                    if not isinstance(p, dict):
                        continue
                    path = str(p.get("externalPath") or "").strip()
                    if not path:
                        continue
                    if path in seen_paths:
                        had_overlap = True
                        continue
                    seen_paths.add(path)
                    rows.append(p)

            _ingest_page(first.get("jobPostings") or [])
            page = 1
            while len(seen_paths) < max_total:
                if page >= MAX_LISTING_PAGES_PER_BOARD:
                    hit_page_cap = True
                    break
                if not time_left():
                    had_page_error = True
                    break
                more, status = await listing(page * 20, facets, text)
                if more is None or not _is_valid_listing_page(more, require_total=False):
                    had_page_error = True
                    if status == 200:
                        status = 0
                    break
                if isinstance(more.get("total"), int) and not isinstance(more.get("total"), bool):
                    if more["total"] > max_total:
                        max_total = more["total"]
                batch = more.get("jobPostings") or []
                if not batch:
                    break
                _ingest_page(batch)
                page += 1

            base_complete = (
                (not had_page_error)
                and (not hit_page_cap)
                and (not offices_capped)
                and (not had_overlap)
                and (len(seen_paths) >= max_total)
            )

            # 4-mode query-mode tracking & permanent-downgrade unsticking
            mode_rank = WORKDAY_QUERY_MODE_RANK.get(query_mode, 0)
            prev_query_mode = str(board_extra.get("query_mode") or "")
            best_query_mode = str(board_extra.get("best_query_mode") or "")
            best_rank = WORKDAY_QUERY_MODE_RANK.get(best_query_mode, 0)
            mode_streak = int(board_extra.get("mode_streak") or 0)
            mode_changed = bool(prev_query_mode and prev_query_mode != query_mode)

            if mode_rank == 0:
                complete = False
            elif not best_query_mode or mode_rank >= best_rank:
                best_query_mode = query_mode
                mode_streak = 0
                complete = base_complete
            else:
                # Narrower mode than best_query_mode
                if base_complete:
                    mode_streak = (mode_streak + 1) if (query_mode == prev_query_mode) else 1
                    if mode_streak >= WORKDAY_MODE_RESET_STREAK:
                        best_query_mode = query_mode
                        mode_streak = 0
                        mode_changed = True  # clear prev_ok_at so 2 fresh reads are still required
                        complete = True
                    else:
                        complete = False
                else:
                    complete = False

            waiting, uk = [], 0
            for p in rows:
                title, path = clean_whitespace(p.get("title") or ""), str(p.get("externalPath") or "").strip()
                place = clean_whitespace(p.get("locationsText") or "")
                if not title or not path:
                    continue
                url = f"{web}{path}"
                job_id = get_job_id_from_url(url)
                is_stored = job_id in stored_set
                # Check stored IDs BEFORE is_uk_location so stored UK jobs (e.g. 'Filton') are never dropped!
                if not is_stored and not faceted and place and "location" not in place.lower() and not is_uk_location(place):
                    continue
                uk += 1
                if job_id in turned_down and not is_stored:
                    continue
                if job_id in known:
                    stats["cached"] += 1
                    shown = place or "United Kingdom"
                    if faceted and not is_uk_location(shown):
                        shown = f"{shown}, UK"
                    stub = {
                        "title": title,
                        "company": b["company"],
                        "location": shown,
                        "url": url,
                        "salary": "",
                        "description": "",
                        "_already_in_db": True,
                        "_source_platform": "workday",
                    }
                    stub_index_by_id[job_id] = len(all_jobs)
                    all_jobs.append(stub)
                    reread_pool[job_id] = {
                        "b": b,
                        "origin": origin,
                        "web": web,
                        "api": api,
                        "faceted": faceted,
                        "item": {"title": title, "path": path, "place": place, "url": url,
                                 "posted": clean_whitespace(p.get("postedOn") or "")},
                    }
                else:
                    waiting.append({
                        "title": title,
                        "path": path,
                        "place": place,
                        "url": url,
                        "posted": clean_whitespace(p.get("postedOn") or ""),
                        "is_stored": is_stored,
                    })
            stats["listed"] += uk

            note_extra: Dict[str, Any] = {
                "query_mode": query_mode,
                "best_query_mode": best_query_mode,
                "mode_streak": mode_streak,
            }
            if facets:
                note_extra["uk_filter"] = {
                    "facets": facets,
                    "country": faceted,
                    "offices_capped": offices_capped,
                    "mode": query_mode,
                }
            if hit_page_cap or offices_capped:
                note_extra["capped"] = True
            if mode_changed:
                note_extra["prev_ok_at"] = None

            if complete:
                stats["read"] += 1
                store.note_board("workday", key, 200, uk_jobs=uk, extra=note_extra, complete=True)
            else:
                store.note_board(
                    "workday",
                    key,
                    status if had_page_error and status != 200 else (0 if had_page_error else 200),
                    uk_jobs=uk,
                    extra=note_extra,
                    complete=False,
                )

            if not had_page_error:
                st_adv = await read_adverts(sess, b, api, faceted, waiting, MAX_DETAILS_FIRST_VISIT)
                if st_adv == 200 and waiting:
                    later.append({"sess": sess, "b": b, "api": api, "faceted": faceted, "waiting": waiting})
                    sess = None
                elif waiting:
                    _flush_stored_waiting(b, faceted, waiting)
            elif waiting:
                _flush_stored_waiting(b, faceted, waiting)
        finally:
            if sess is not None:
                _close(sess)

    # Rotating oldest-first re-reads run BEFORE second-visit new-advert backfill!
    if reread_budget is not None and reread_pool:
        selected_rereads = reread_budget.select_for_platform("workday", list(reread_pool.keys()))
        by_board_rereads: Dict[str, List[Tuple[str, Dict]]] = {}
        for jid in selected_rereads:
            ctx = reread_pool.get(jid)
            if ctx:
                by_board_rereads.setdefault(board_key(ctx["b"]), []).append((jid, ctx))
        for bkey, items in by_board_rereads.items():
            if not time_left():
                break
            first_ctx = items[0][1]
            sess = _build_tenant_session(first_ctx["origin"], first_ctx["web"])
            try:
                for jid, ctx in items:
                    if not time_left():
                        break
                    item = ctx["item"]
                    idx_pos = stub_index_by_id.get(jid)
                    resp, st = await call(sess, "GET", f"{ctx['api']}{item['path']}")
                    # Record attempt ONLY because the HTTP request was actually initiated!
                    if idx_pos is not None:
                        all_jobs[idx_pos]["_reread_attempted"] = True
                    if st in (0, 403, 429):
                        break
                    info = ((as_json(resp) or {}) if st == 200 else {}).get("jobPostingInfo")
                    if not isinstance(info, dict):
                        continue
                    text = sanitize_jd_html(str(info.get("jobDescription") or ""), is_full_page=False)
                    if len(text) < 80:
                        continue
                    place = _format_workday_location(info, item["place"], ctx["faceted"])
                    refreshed = {
                        "title": clean_whitespace(info.get("title") or item["title"]),
                        "company": ctx["b"]["company"],
                        "location": place,
                        "url": item["url"],
                        "salary": extract_gbp_salary(text),
                        "closing_date": parse_date_to_iso(str(info.get("endDate") or "")) or extract_closing_date(text),
                        "posted_at": normalize_posted_at(info.get("startDate") or item["posted"]),
                        "description": text,
                        "_source_platform": "workday",
                        "_is_reread": True,
                        "_reread_attempted": True,
                    }
                    if idx_pos is not None:
                        all_jobs[idx_pos] = refreshed
                    else:
                        all_jobs.append(refreshed)
            finally:
                _close(sess)

    # Second visits: whatever time is left goes to boards that still have new adverts.
    while later and time_left() and stats["details"] < MAX_UNCACHED_DETAILS_PER_RUN:
        v = later.pop(0)
        ok = await read_adverts(v["sess"], v["b"], v["api"], v["faceted"], v["waiting"], MAX_DETAILS_FIRST_VISIT) == 200
        if ok and v["waiting"]:
            later.append(v)
        else:
            if v["waiting"]:
                _flush_stored_waiting(v["b"], v["faceted"], v["waiting"])
            _close(v["sess"])
    for v in later:
        if v["waiting"]:
            _flush_stored_waiting(v["b"], v["faceted"], v["waiting"])
        _close(v["sess"])

    left = sum(len(v["waiting"]) for v in later)
    print(
        f"[Workday] {stats['read']} of {len(queue)} boards read in full in {time.monotonic() - start:.0f}s, "
        f"{stats['requests']} requests. {stats['listed']} UK jobs listed, {stats['cached']} already stored, "
        f"{stats['details']} new adverts read, {left} left for next time."
    )
    if refused:
        print(f"[Workday] Refused by {len(refused)}: {', '.join(refused)}. They go first next run.")
    return all_jobs
