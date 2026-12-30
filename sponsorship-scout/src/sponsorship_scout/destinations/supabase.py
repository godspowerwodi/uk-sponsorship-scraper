import os
import time
from datetime import timedelta
from typing import Dict, List, Optional, Set
import hashlib
from supabase import create_client, Client

from ..core.db_cache import had_prefetch_failure
from ..core.licence_gate import employer_match_status
from ..core.source_store import NOW, board_from_job_url, get_store, _when

BOARD_READ_DOMAINS = ("%myworkdayjobs.com%", "%apply.workable.com%", "%teamtailor.com%", "%oraclecloud.com%")
PORTAL_DOMAINS = (
    "jobs.scot.nhs.uk",
    "jobs.ac.uk",
    "jobs.justice.gov.uk",
    "careers.dwp.gov.uk",
    "teaching-vacancies.service.gov.uk",
)
COMPANY_PLATFORMS = {"greenhouse", "lever", "ashby", "smartrecruiters", "rippling"}
CAPPED_MAX_UNSEEN_DAYS = 21

PLACEHOLDER_COMPANY_NAMES = frozenset({
    "",
    "nhs scotland",
    "nhs",
    "nhs england",
    "dwp digital",
    "civil service",
    "ministry of justice",
    "teaching vacancies",
    "uk school / college",
    "uk university",
})

_RETRY_BACKOFFS = (1.0, 2.0)


def get_job_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


def _exec_retry(fn):
    last_err = None
    for attempt in range(len(_RETRY_BACKOFFS) + 1):
        try:
            return fn()
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "pgrst204" in msg or "pgrst205" in msg or "does not exist" in msg or "could not find" in msg:
                raise
            if attempt < len(_RETRY_BACKOFFS):
                time.sleep(_RETRY_BACKOFFS[attempt])
    raise last_err


def _is_missing_reread_col_err(err: Exception) -> bool:
    msg = str(err).lower()
    return (
        ("advert_checked_at" in msg or "advert_reread_attempted_at" in msg)
        and ("pgrst204" in msg or "does not exist" in msg or "could not find" in msg or "column" in msg)
    )


def _is_missing_posted_at_err(err: Exception) -> bool:
    msg = str(err).lower()
    return "posted_at" in msg and ("pgrst204" in msg or "could not find" in msg or "column" in msg)


def _is_missing_signal_col_err(err: Exception) -> bool:
    msg = str(err).lower()
    return (
        "sponsorship_confirmed" in msg
        or "closing_date" in msg
        or "pgrst204" in msg
        or "could not find the" in msg
    )


def _is_revoked_stored_company(company: str) -> bool:
    """True ONLY when a non-empty, non-placeholder company is confirmed 'absent' from the live register."""
    c_low = (company or "").strip().lower()
    if not c_low or c_low in PLACEHOLDER_COMPANY_NAMES:
        return False
    status, _ = employer_match_status(company)
    return status == "absent"


def send_to_supabase(
    jobs: List[Dict],
    *,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
    immediate_delete_ids: Optional[Set[str]] = None,
    reread_attempted_ids: Optional[Set[str]] = None,
    route_updates: Optional[Dict[str, str]] = None,
):
    imm_deletes = set(immediate_delete_ids or ())
    if not jobs and not imm_deletes:
        return

    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")

    if not supabase_url or not supabase_key:
        print("[Supabase] Warning: SUPABASE_URL or SUPABASE_KEY not found in environment.")
        return

    try:
        supabase: Client = create_client(supabase_url, supabase_key)
    except Exception as e:
        print(f"[Supabase] Error initializing client: {e}")
        return

    def _clean_text(val, max_len=None):
        if val is None:
            return None
        s = str(val).replace("\x00", "")
        return s[:max_len] if max_len and len(s) > max_len else s

    stored_idx = stored_jobs_index or {}
    attempted_reread_set = set(reread_attempted_ids or ())
    route_repair_map = dict(route_updates or ())

    # Import D1 location guard lazily to avoid circular imports
    from ..core.engine import _normalize_stored_location_for_d1

    records_by_id: Dict[str, Dict] = {}
    touch_ids_set: Set[str] = set()
    now_dt = NOW()
    now_iso = now_dt.isoformat()
    today_iso = now_dt.strftime("%Y-%m-%d")

    for job in jobs or []:
        url = (job.get("url") or "").strip()
        job_id = get_job_id(url) if url else None
        if not job_id:
            continue
        if job.get("_reread_attempted"):
            attempted_reread_set.add(job_id)
        if job.get("_already_in_db"):
            touch_ids_set.add(job_id)
            continue

        stored_row = stored_idx.get(job_id)
        out_company = _clean_text(job.get("company"), 300) or ""
        out_routes = _clean_text(job.get("visa_routes"), 300) or ""
        out_location = _clean_text(job.get("location"), 500) or ""

        if stored_row:
            stored_company = _clean_text(stored_row.get("company"), 300) or ""
            stored_routes = _clean_text(stored_row.get("visa_routes"), 300) or ""
            stored_loc = _clean_text(stored_row.get("location"), 500) or ""
            # Never overwrite a non-empty stored visa_routes with "" or "Unknown"
            if (not out_routes or out_routes.lower() == "unknown") and stored_routes and stored_routes.lower() != "unknown":
                out_routes = stored_routes
            # Never overwrite a real stored company with blank or placeholder
            if (not out_company or out_company.lower() in PLACEHOLDER_COMPANY_NAMES) and stored_company:
                out_company = stored_company
            # Defensive D1-safe UK location preservation on stored upserts
            norm_loc, _relocated = _normalize_stored_location_for_d1(out_location, stored_loc, url, company=out_company)
            if norm_loc:
                out_location = norm_loc

        closing_val = _clean_text(job.get("closing_date"), 20)
        posted_val = _clean_text(job.get("posted_at"), 32)
        records_by_id[job_id] = {
            "id": job_id,
            "title": _clean_text(job.get("title"), 500),
            "company": out_company,
            "location": out_location,
            "url": _clean_text(url, 2000),
            "description": _clean_text(job.get("description"), 30000),
            "salary": _clean_text(job.get("salary"), 200),
            "visa_routes": out_routes or "Unknown",
            "sponsorship_confirmed": bool(job.get("sponsorship_confirmed", False)),
            "closing_date": closing_val or None,
            "posted_at": posted_val or None,
            "last_seen_at": now_iso,
            "advert_checked_at": now_iso,
            "advert_reread_attempted_at": now_iso,
        }

    # Full record wins over touch; immediate deletes never get touched or upserted
    for del_id in imm_deletes:
        records_by_id.pop(del_id, None)
        touch_ids_set.discard(del_id)

    touch_ids = [jid for jid in touch_ids_set if jid not in records_by_id]
    reread_touch_ids = [jid for jid in touch_ids if jid in attempted_reread_set]
    plain_touch_ids = [jid for jid in touch_ids if jid not in attempted_reread_set]
    records = list(records_by_id.values())

    def _strip_cols(rows: List[Dict], cols: tuple) -> List[Dict]:
        return [{k: v for k, v in r.items() if k not in cols} for r in rows]

    def batch_delete_ids(ids_to_delete: List[str], label: str):
        if not ids_to_delete:
            print(f"[Supabase] No {label} to delete.")
            return
        del_batch_size = 200
        deleted_count = 0
        for j in range(0, len(ids_to_delete), del_batch_size):
            chunk = ids_to_delete[j:j + del_batch_size]
            _exec_retry(lambda c=chunk: supabase.table("jobs").delete(returning="minimal").in_("id", c).execute())
            deleted_count += len(chunk)
        print(f"[Supabase] Cleaned up {deleted_count} {label} in batches of {del_batch_size}.")

    had_write_failure = False
    reread_cols_supported = True
    posted_at_supported = True
    signal_cols_supported = True

    try:
        batch_size = 200
        upserted_total = 0

        def _prepare_batch(raw_batch: List[Dict]) -> List[Dict]:
            b = raw_batch
            if not reread_cols_supported:
                b = _strip_cols(b, ("advert_checked_at", "advert_reread_attempted_at"))
            if not posted_at_supported:
                b = _strip_cols(b, ("posted_at",))
            if not signal_cols_supported:
                b = _strip_cols(b, ("sponsorship_confirmed", "closing_date", "posted_at"))
            return b

        for i in range(0, len(records), batch_size):
            raw_batch = records[i:i + batch_size]
            batch = _prepare_batch(raw_batch)
            try:
                _exec_retry(lambda b=batch: supabase.table("jobs").upsert(b, returning="minimal").execute())
                upserted_total += len(batch)
                continue
            except Exception as batch_err:
                # Strict precedence: check re-read columns FIRST before signal columns!
                handled = False
                for _ in range(3):
                    if reread_cols_supported and _is_missing_reread_col_err(batch_err):
                        reread_cols_supported = False
                        print("[Supabase] advert_checked_at/advert_reread_attempted_at not migrated yet — stripping re-read columns only (preserving sponsorship_confirmed & closing_date).")
                        batch = _prepare_batch(raw_batch)
                        try:
                            _exec_retry(lambda b=batch: supabase.table("jobs").upsert(b, returning="minimal").execute())
                            upserted_total += len(batch)
                            handled = True
                            break
                        except Exception as fb_err:
                            batch_err = fb_err
                            continue
                    if posted_at_supported and _is_missing_posted_at_err(batch_err):
                        posted_at_supported = False
                        print("[Supabase] posted_at column not migrated yet — falling back without posted_at.")
                        batch = _prepare_batch(raw_batch)
                        try:
                            _exec_retry(lambda b=batch: supabase.table("jobs").upsert(b, returning="minimal").execute())
                            upserted_total += len(batch)
                            handled = True
                            break
                        except Exception as fb_err:
                            batch_err = fb_err
                            continue
                    if signal_cols_supported and _is_missing_signal_col_err(batch_err):
                        signal_cols_supported = False
                        print("[Supabase] Signal columns not migrated yet — falling back to base schema for upsert.")
                        batch = _prepare_batch(raw_batch)
                        try:
                            _exec_retry(lambda b=batch: supabase.table("jobs").upsert(b, returning="minimal").execute())
                            upserted_total += len(batch)
                            handled = True
                            break
                        except Exception as fb_err:
                            batch_err = fb_err
                            continue
                    break

                if handled:
                    continue

                print(f"[Supabase] Batch {i // batch_size + 1} failed ({batch_err}); retrying in sub-batches of 25...")
                for sub_i in range(0, len(batch), 25):
                    sub = batch[sub_i:sub_i + 25]
                    try:
                        _exec_retry(lambda s=sub: supabase.table("jobs").upsert(s, returning="minimal").execute())
                        upserted_total += len(sub)
                    except Exception as sub_err:
                        had_write_failure = True
                        print(f"[Supabase] Sub-batch skipped due to error: {sub_err}")

        if records:
            print(f"[Supabase] Successfully upserted {upserted_total}/{len(records)} full jobs to Supabase in batches of {batch_size}.")

        # Touch cached jobs (split so failed/429/<80-char re-read attempts advance advert_reread_attempted_at!)
        touched_total = 0
        for i in range(0, len(plain_touch_ids), batch_size):
            chunk = plain_touch_ids[i:i + batch_size]
            try:
                _exec_retry(
                    lambda c=chunk: supabase.table("jobs").update({"last_seen_at": now_iso}, returning="minimal").in_("id", c).execute()
                )
                touched_total += len(chunk)
            except Exception as touch_err:
                had_write_failure = True
                print(f"[Supabase] Touch batch {i // batch_size + 1} failed after retries: {touch_err}")

        for i in range(0, len(reread_touch_ids), batch_size):
            chunk = reread_touch_ids[i:i + batch_size]
            payload = (
                {"last_seen_at": now_iso, "advert_reread_attempted_at": now_iso}
                if reread_cols_supported
                else {"last_seen_at": now_iso}
            )
            try:
                _exec_retry(
                    lambda c=chunk, p=payload: supabase.table("jobs").update(p, returning="minimal").in_("id", c).execute()
                )
                touched_total += len(chunk)
            except Exception as r_err:
                if reread_cols_supported and _is_missing_reread_col_err(r_err):
                    reread_cols_supported = False
                    try:
                        _exec_retry(
                            lambda c=chunk: supabase.table("jobs").update({"last_seen_at": now_iso}, returning="minimal").in_("id", c).execute()
                        )
                        touched_total += len(chunk)
                        continue
                    except Exception as fb_err:
                        r_err = fb_err
                had_write_failure = True
                print(f"[Supabase] Re-read touch batch {i // batch_size + 1} failed after retries: {r_err}")

        if touch_ids:
            print(f"[Supabase] Refreshed last_seen_at for {touched_total}/{len(touch_ids)} existing cached jobs (preserving full descriptions).")

        # Repair stale wrong visa_routes on cached 'licensed' touches (e.g. legacy Canva routes)
        if route_repair_map:
            repaired = 0
            by_route: Dict[str, List[str]] = {}
            for jid, new_routes in route_repair_map.items():
                if jid not in records_by_id and jid not in imm_deletes and new_routes and new_routes.lower() != "unknown":
                    by_route.setdefault(new_routes, []).append(jid)
            for new_routes, ids in by_route.items():
                for i in range(0, len(ids), batch_size):
                    chunk = ids[i:i + batch_size]
                    try:
                        _exec_retry(
                            lambda c=chunk, nr=new_routes: supabase.table("jobs").update({"visa_routes": nr}, returning="minimal").in_("id", c).execute()
                        )
                        repaired += len(chunk)
                    except Exception as rep_err:
                        print(f"[Supabase] Route repair batch failed: {rep_err}")
            if repaired:
                print(f"[Supabase] Repaired stale visa_routes on {repaired} cached licensed jobs.")

        # Confirmed immediate refusal / ineligible / foreign-relocation deletions (gated by refusal breaker)
        if imm_deletes:
            try:
                batch_delete_ids(sorted(imm_deletes), "confirmed refused/ineligible/relocated stored jobs")
            except Exception as e:
                print(f"[Supabase] Error removing confirmed refused jobs: {e}")

        # Skip ALL FIVE unseen-based deletion steps (1, 2a, 2b, 2c, 2d) on ANY write or prefetch failure!
        prefetch_failed = had_prefetch_failure()
        if had_write_failure or prefetch_failed:
            reason = "write failure" if had_write_failure else "prefetch failure"
            print(f"[Supabase] Skipping ALL unseen-based deletions (Steps 1, 2a, 2b, 2c, 2d) due to {reason}.")
        elif records or touch_ids:
            store = get_store()
            twenty_six_hours_ago_string = (now_dt - timedelta(hours=26)).isoformat()
            three_days_ago_string = (now_dt - timedelta(days=3)).isoformat()
            eighty_four_hours_ago_string = (now_dt - timedelta(hours=84)).isoformat()
            seven_days_ago_string = (now_dt - timedelta(days=7)).isoformat()
            twenty_one_days_ago = now_dt - timedelta(days=CAPPED_MAX_UNSEEN_DAYS)
            two_hours_ago = (now_dt - timedelta(hours=2)).isoformat()

            # 1. Global safety-net purge (>7d unseen), with bounded 21d capped-board exemption + revoked bypass
            try:
                to_delete_step1: List[str] = []
                last_id = ""
                while True:
                    q = (
                        supabase.table("jobs")
                        .select("id,url,company,last_seen_at")
                        .lt("last_seen_at", seven_days_ago_string)
                        .order("id")
                    )
                    if last_id:
                        q = q.gt("id", last_id)
                    rows = q.limit(1000).execute().data or []
                    for row in rows:
                        board = board_from_job_url(row.get("url") or "")
                        last_seen_dt = _when(row.get("last_seen_at"))
                        within_21d = last_seen_dt.year > 1970 and last_seen_dt >= twenty_one_days_ago
                        is_capped = bool(board and store.is_capped_recently(board[0], board[1], days=7))
                        is_revoked = _is_revoked_stored_company(row.get("company") or "")
                        if is_capped and within_21d and not is_revoked:
                            continue
                        to_delete_step1.append(row["id"])
                    if len(rows) < 1000:
                        break
                    last_id = rows[-1]["id"]
                batch_delete_ids(to_delete_step1, "stale jobs (last_seen_at > 7 days)")
            except Exception as e:
                print(f"[Supabase] Error purging stale jobs (last_seen_at > 7d): {e}")

            unhealthy_all = store.unhealthy()
            unhealthy_company = unhealthy_all & COMPANY_PLATFORMS
            batch_urls = " ".join((j.get("url") or "").lower() for j in (jobs or []))
            silent_portals = {d for d in PORTAL_DOMAINS if d not in batch_urls}
            silent_nhs = "www.jobs.nhs.uk" not in batch_urls and "//jobs.nhs.uk" not in batch_urls
            silent_reed = "reed.co.uk" not in batch_urls
            silent_adzuna = "adzuna.co.uk" not in batch_urls

            # 2a. Always-scanned Direct ATS (5 company platforms) & Full-Sweep Portals (>26h unseen)
            try:
                to_delete_2a: List[str] = []
                last_id = ""
                while True:
                    query = (
                        supabase.table("jobs")
                        .select("id,url,last_seen_at")
                        .lt("last_seen_at", twenty_six_hours_ago_string)
                        .filter("url", "not.ilike", "%jobs.nhs.uk%")
                        .filter("url", "not.ilike", "%reed.co.uk%")
                        .filter("url", "not.ilike", "%adzuna.co.uk%")
                    )
                    for pattern in BOARD_READ_DOMAINS:
                        query = query.filter("url", "not.ilike", pattern)
                    for domain in sorted(silent_portals):
                        query = query.filter("url", "not.ilike", f"%{domain}%")
                    query = query.order("id")
                    if last_id:
                        query = query.gt("id", last_id)
                    rows = query.limit(1000).execute().data or []
                    for row in rows:
                        board = board_from_job_url(row.get("url") or "")
                        if not board:
                            continue  # Custom-domain Greenhouse URLs expire safely via Step 1 at 7d
                        plat, slug = board
                        if plat in COMPANY_PLATFORMS:
                            if plat in unhealthy_company:
                                continue
                            if store.read_since(plat, slug, row.get("last_seen_at")) or store.is_missing(plat, slug):
                                to_delete_2a.append(row["id"])
                        elif plat == "portal":
                            if slug in silent_portals:
                                continue
                            if store.read_since("portal", slug, row.get("last_seen_at")):
                                to_delete_2a.append(row["id"])
                    if len(rows) < 1000:
                        break
                    last_id = rows[-1]["id"]
                if unhealthy_company:
                    print(f"[Supabase] Kept company-board jobs for unhealthy platforms: {', '.join(sorted(unhealthy_company))}.")
                if silent_portals:
                    print(f"[Supabase] Kept jobs from sites that returned nothing this run: {', '.join(sorted(silent_portals))}.")
                batch_delete_ids(to_delete_2a, "closed jobs (>26h unseen)")
            except Exception as e:
                print(f"[Supabase] Error removing closed jobs (>26h): {e}")

            # 2b. Workday, Workable, Teamtailor & Oracle: require TWO consecutive complete reads after last_seen_at
            for pattern in BOARD_READ_DOMAINS:
                try:
                    closed, last_id = [], ""
                    while True:
                        query = (
                            supabase.table("jobs")
                            .select("id,url,last_seen_at")
                            .filter("url", "ilike", pattern)
                            .lt("last_seen_at", two_hours_ago)
                            .order("id")
                        )
                        if last_id:
                            query = query.gt("id", last_id)
                        rows = query.limit(1000).execute().data or []
                        for row in rows:
                            board = board_from_job_url(row.get("url") or "")
                            if board and store.read_twice_since(board[0], board[1], row.get("last_seen_at")):
                                closed.append(row["id"])
                        if len(rows) < 1000:
                            break
                        last_id = rows[-1]["id"]
                    batch_delete_ids(closed, f"closed jobs from {pattern.strip('%')}")
                except Exception as e:
                    print(f"[Supabase] Error removing closed jobs from {pattern.strip('%')}: {e}")

            # 2c. NHS England (>84h unseen): ONLY when ALL 3 slices had a complete read after last_seen_at
            if not silent_nhs and "tracjobs" not in unhealthy_all:
                try:
                    to_delete_nhs: List[str] = []
                    last_id = ""
                    while True:
                        q = (
                            supabase.table("jobs")
                            .select("id,last_seen_at")
                            .lt("last_seen_at", eighty_four_hours_ago_string)
                            .filter("url", "ilike", "%jobs.nhs.uk%")
                            .order("id")
                        )
                        if last_id:
                            q = q.gt("id", last_id)
                        rows = q.limit(1000).execute().data or []
                        for row in rows:
                            ls = row.get("last_seen_at")
                            if all(store.read_since("tracjobs", f"slice_{i}", ls) for i in (0, 1, 2)):
                                to_delete_nhs.append(row["id"])
                        if len(rows) < 1000:
                            break
                        last_id = rows[-1]["id"]
                    batch_delete_ids(to_delete_nhs, "dead NHS Jobs (>84h unseen)")
                except Exception as e:
                    print(f"[Supabase] Error purging dead NHS Jobs (>84h): {e}")

            # 2d. Reed & Adzuna (>3d unseen): require non-silent, healthy, AND read_since(platform, 'api')
            for domain_pat, plat_key, is_silent, label_name in (
                ("%reed.co.uk%", "reed", silent_reed, "Reed"),
                ("%adzuna.co.uk%", "adzuna", silent_adzuna, "Adzuna"),
            ):
                if is_silent or plat_key in unhealthy_all:
                    continue
                try:
                    to_delete_api: List[str] = []
                    last_id = ""
                    while True:
                        q = (
                            supabase.table("jobs")
                            .select("id,last_seen_at")
                            .lt("last_seen_at", three_days_ago_string)
                            .filter("url", "ilike", domain_pat)
                            .order("id")
                        )
                        if last_id:
                            q = q.gt("id", last_id)
                        rows = q.limit(1000).execute().data or []
                        for row in rows:
                            if store.read_since(plat_key, "api", row.get("last_seen_at")):
                                to_delete_api.append(row["id"])
                        if len(rows) < 1000:
                            break
                        last_id = rows[-1]["id"]
                    batch_delete_ids(to_delete_api, f"dead {label_name} jobs (>3 days unseen)")
                except Exception as e:
                    print(f"[Supabase] Error purging dead {label_name} jobs (>3d): {e}")

        # 4. Purge legacy duplicate NHS rows with search/pagination query params (?page=..., ?keyword=...)
        try:
            while True:
                resp = supabase.table("jobs").select("id").filter("url", "ilike", "%jobs.nhs.uk%?%").limit(1000).execute()
                if not resp.data:
                    break
                chunk_ids = [r["id"] for r in resp.data]
                batch_delete_ids(chunk_ids, "legacy duplicate NHS query-param jobs")
                if len(chunk_ids) < 1000:
                    break
        except Exception as e:
            print(f"[Supabase] Error purging legacy duplicate NHS jobs: {e}")

        # 5. Purge jobs whose explicit application closing_date has strictly passed (UTC)
        if signal_cols_supported:
            try:
                expired_total = 0
                while True:
                    resp = supabase.table("jobs").select("id").lt("closing_date", today_iso).limit(1000).execute()
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    expired_total += len(chunk_ids)
                    batch_delete_ids(chunk_ids, f"expired closing-date jobs (< {today_iso})")
                    if len(chunk_ids) < 1000:
                        break
                if not expired_total:
                    print(f"[Supabase] Cleaned up expired closing-date jobs (0 rows with closing_date < {today_iso}).")
            except Exception as e:
                print(f"[Supabase] Skipping closing_date purge (column may not be migrated yet): {e}")

    except Exception as e:
        print(f"[Supabase] Error upserting/deleting jobs: {e}")
