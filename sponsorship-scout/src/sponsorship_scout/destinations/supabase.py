import os
from typing import List, Dict
from supabase import create_client, Client
import hashlib
from datetime import datetime, timedelta

def get_job_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()

def send_to_supabase(jobs: List[Dict]):
    if not jobs:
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

    records_by_id = {}
    touch_ids_set = set()
    now_iso = datetime.utcnow().isoformat()
    today_iso = datetime.utcnow().strftime("%Y-%m-%d")
    for job in jobs:
        url = (job.get('url') or '').strip()
        job_id = get_job_id(url) if url else None
        if not job_id:
            continue
        if job.get('_already_in_db'):
            touch_ids_set.add(job_id)
            continue
        closing_val = _clean_text(job.get('closing_date'), 20)
        posted_val = _clean_text(job.get('posted_at'), 32)
        records_by_id[job_id] = {
            "id": job_id,
            "title": _clean_text(job.get('title'), 500),
            "company": _clean_text(job.get('company'), 300),
            "location": _clean_text(job.get('location'), 500),
            "url": _clean_text(url, 2000),
            "description": _clean_text(job.get('description'), 30000),
            "salary": _clean_text(job.get('salary'), 200),
            "visa_routes": _clean_text(job.get('visa_routes') or "Unknown", 300),
            "sponsorship_confirmed": bool(job.get('sponsorship_confirmed', False)),
            "closing_date": closing_val or None,
            "posted_at": posted_val or None,
            "last_seen_at": now_iso
        }
    # If a job appeared both as full record and cached touch, full record wins
    touch_ids = [jid for jid in touch_ids_set if jid not in records_by_id]
    records = list(records_by_id.values())

    def _strip_cols(rows: List[Dict], cols: tuple) -> List[Dict]:
        return [
            {k: v for k, v in r.items() if k not in cols}
            for r in rows
        ]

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
        
    if records or touch_ids:
        try:
            batch_size = 200
            upserted_total = 0
            posted_at_supported = True
            signal_cols_supported = True
            for i in range(0, len(records), batch_size):
                raw_batch = records[i:i + batch_size]
                batch = raw_batch
                if not posted_at_supported:
                    batch = _strip_cols(batch, ("posted_at",))
                if not signal_cols_supported:
                    batch = _strip_cols(batch, ("sponsorship_confirmed", "closing_date", "posted_at"))
                try:
                    supabase.table("jobs").upsert(batch, returning="minimal").execute()
                    upserted_total += len(batch)
                except Exception as batch_err:
                    if posted_at_supported and _is_missing_posted_at_err(batch_err):
                        posted_at_supported = False
                        print("[Supabase] posted_at column not migrated yet — falling back without posted_at (sponsorship_confirmed & closing_date preserved).")
                        fallback_batch = _strip_cols(raw_batch, ("posted_at",))
                        try:
                            supabase.table("jobs").upsert(fallback_batch, returning="minimal").execute()
                            upserted_total += len(fallback_batch)
                            continue
                        except Exception as fb_err:
                            batch_err = fb_err
                            batch = fallback_batch
                    if signal_cols_supported and _is_missing_signal_col_err(batch_err):
                        signal_cols_supported = False
                        print("[Supabase] Signal columns (sponsorship_confirmed / closing_date) not migrated yet — falling back to base schema for upsert.")
                        fallback_batch = _strip_cols(raw_batch, ("sponsorship_confirmed", "closing_date", "posted_at"))
                        try:
                            supabase.table("jobs").upsert(fallback_batch, returning="minimal").execute()
                            upserted_total += len(fallback_batch)
                            continue
                        except Exception as fb_err:
                            batch_err = fb_err
                            batch = fallback_batch
                    print(f"[Supabase] Batch {i//batch_size + 1} failed ({batch_err}); retrying in sub-batches of 25...")
                    for sub_i in range(0, len(batch), 25):
                        sub = batch[sub_i:sub_i + 25]
                        try:
                            supabase.table("jobs").upsert(sub, returning="minimal").execute()
                            upserted_total += len(sub)
                        except Exception as sub_err:
                            print(f"[Supabase] Sub-batch skipped due to error: {sub_err}")
            print(f"[Supabase] Successfully upserted {upserted_total}/{len(records)} full jobs to Supabase in batches of {batch_size}.")

            if touch_ids:
                touched_total = 0
                for i in range(0, len(touch_ids), batch_size):
                    chunk = touch_ids[i:i + batch_size]
                    try:
                        supabase.table("jobs").update({"last_seen_at": now_iso}, returning="minimal").in_("id", chunk).execute()
                        touched_total += len(chunk)
                    except Exception as touch_err:
                        print(f"[Supabase] Touch batch {i//batch_size + 1} failed: {touch_err}")
                print(f"[Supabase] Refreshed last_seen_at for {touched_total}/{len(touch_ids)} existing cached jobs (preserving full descriptions).")
            
            twenty_six_hours_ago_string = (datetime.utcnow() - timedelta(hours=26)).isoformat()
            forty_eight_hours_ago_string = (datetime.utcnow() - timedelta(hours=48)).isoformat()
            three_days_ago_string = (datetime.utcnow() - timedelta(days=3)).isoformat()
            eighty_four_hours_ago_string = (datetime.utcnow() - timedelta(hours=84)).isoformat()
            seven_days_ago_string = (datetime.utcnow() - timedelta(days=7)).isoformat()
            twenty_eight_days_ago_string = (datetime.utcnow() - timedelta(days=28)).isoformat()
            
            def batch_delete_ids(ids_to_delete: List[str], label: str):
                if not ids_to_delete:
                    print(f"[Supabase] No {label} to delete.")
                    return
                del_batch_size = 200
                deleted_count = 0
                for j in range(0, len(ids_to_delete), del_batch_size):
                    chunk = ids_to_delete[j:j + del_batch_size]
                    supabase.table("jobs").delete(returning="minimal").in_("id", chunk).execute()
                    deleted_count += len(chunk)
                print(f"[Supabase] Cleaned up {deleted_count} {label} in batches of {del_batch_size}.")

            # 1. Global safety-net purge: jobs unseen for > 7 days (applies to ALL jobs)
            try:
                stale_ids = []
                while True:
                    resp = supabase.table("jobs").select("id").lt("last_seen_at", seven_days_ago_string).limit(1000).execute()
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    stale_ids.extend(chunk_ids)
                    batch_delete_ids(chunk_ids, "stale jobs (last_seen_at > 7 days)")
                    if len(chunk_ids) < 1000:
                        break
                if not stale_ids:
                    print("[Supabase] Cleaned up stale jobs (0 rows with last_seen_at > 7 days).")
            except Exception as e:
                print(f"[Supabase] Error purging stale jobs (last_seen_at > 7d): {e}")

            # 2a. Purge Dead Always-Scanned Direct ATS & Full-Sweep Portal Jobs (unseen > 26h = ~4 missed
            #     6-hour runs, buffering GitHub Actions cron delays/drops while still ~2x tighter than 48h —
            #     excludes rotating NHS England / Workable, cluster-paced Workday, and sliding-window Reed/Adzuna)
            try:
                while True:
                    resp = (
                        supabase.table("jobs")
                        .select("id")
                        .lt("last_seen_at", twenty_six_hours_ago_string)
                        .filter("url", "not.ilike", "%jobs.nhs.uk%")
                        .filter("url", "not.ilike", "%apply.workable.com%")
                        .filter("url", "not.ilike", "%myworkdayjobs.com%")
                        .filter("url", "not.ilike", "%reed.co.uk%")
                        .filter("url", "not.ilike", "%adzuna.co.uk%")
                        .limit(1000)
                        .execute()
                    )
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    batch_delete_ids(chunk_ids, "dead ATS jobs (>26h unseen)")
                    if len(chunk_ids) < 1000:
                        break
                print("[Supabase] Cleaned up dead always-scanned ATS jobs (>26h unseen).")
            except Exception as e:
                print(f"[Supabase] Error purging dead ATS jobs (>26h): {e}")

            # 2b. Purge Dead Workday Jobs (unseen > 48h = 8 missed runs, safe for per-cluster 429 cooldowns & backfill)
            try:
                while True:
                    resp = (
                        supabase.table("jobs")
                        .select("id")
                        .lt("last_seen_at", forty_eight_hours_ago_string)
                        .filter("url", "ilike", "%myworkdayjobs.com%")
                        .limit(1000)
                        .execute()
                    )
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    batch_delete_ids(chunk_ids, "dead Workday jobs (>48h unseen)")
                    if len(chunk_ids) < 1000:
                        break
                print("[Supabase] Cleaned up dead Workday jobs (>48h unseen).")
            except Exception as e:
                print(f"[Supabase] Error purging dead Workday jobs (>48h): {e}")

            # 2c. Purge Dead NHS England Jobs (unseen > 84h = 2 full 36h rotating sweep cycles + 12h
            #     GitHub Actions cron-jitter buffer, catching early-closed NHS roles 4x faster than 14d)
            try:
                while True:
                    resp = (
                        supabase.table("jobs")
                        .select("id")
                        .lt("last_seen_at", eighty_four_hours_ago_string)
                        .filter("url", "ilike", "%jobs.nhs.uk%")
                        .limit(1000)
                        .execute()
                    )
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    batch_delete_ids(chunk_ids, "dead NHS Jobs (>84h unseen)")
                    if len(chunk_ids) < 1000:
                        break
                print("[Supabase] Cleaned up dead NHS Jobs (>84h unseen).")
            except Exception as e:
                print(f"[Supabase] Error purging dead NHS Jobs (>84h): {e}")

            # 2d. Purge Dead Workable & Sliding-Window API (Reed/Adzuna) Jobs (unseen > 3 days;
            #     Reed roles with an explicit closing_date also purge immediately in step 5)
            for domain_pat, label_name in (
                ("%apply.workable.com%", "Workable"),
                ("%reed.co.uk%", "Reed"),
                ("%adzuna.co.uk%", "Adzuna"),
            ):
                try:
                    while True:
                        resp = (
                            supabase.table("jobs")
                            .select("id")
                            .lt("last_seen_at", three_days_ago_string)
                            .filter("url", "ilike", domain_pat)
                            .limit(1000)
                            .execute()
                        )
                        if not resp.data:
                            break
                        chunk_ids = [r["id"] for r in resp.data]
                        batch_delete_ids(chunk_ids, f"dead {label_name} jobs (>3 days unseen)")
                        if len(chunk_ids) < 1000:
                            break
                    print(f"[Supabase] Cleaned up dead {label_name} jobs (>3 days unseen).")
                except Exception as e:
                    print(f"[Supabase] Error purging dead {label_name} jobs (>3d): {e}")

            # 3. Purge Ghost Jobs (created_at > 28 days ago)
            try:
                while True:
                    resp = supabase.table("jobs").select("id").lt("created_at", twenty_eight_days_ago_string).limit(1000).execute()
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    batch_delete_ids(chunk_ids, "ghost jobs (created_at > 28 days)")
                    if len(chunk_ids) < 1000:
                        break
                print("[Supabase] Cleaned up ghost jobs (>28 days old).")
            except Exception as e:
                print(f"[Supabase] Error purging ghost jobs: {e}")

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

            # Note: Non-UK locations and explicit "no visa sponsorship" JDs are filtered strictly
            # in engine.py prior to insert (legacy rows were purged). Avoiding full-table description
            # scans here saves ~10 GB/month of Supabase egress and prevents Postgres Nano RAM spikes.
                
        except Exception as e:
            print(f"[Supabase] Error upserting/deleting jobs: {e}")
