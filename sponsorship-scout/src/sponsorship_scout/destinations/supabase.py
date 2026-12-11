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
    for job in jobs:
        url = (job.get('url') or '').strip()
        job_id = get_job_id(url) if url else None
        if not job_id:
            continue
        if job.get('_already_in_db'):
            touch_ids_set.add(job_id)
            continue
        records_by_id[job_id] = {
            "id": job_id,
            "title": _clean_text(job.get('title'), 500),
            "company": _clean_text(job.get('company'), 300),
            "location": _clean_text(job.get('location'), 500),
            "url": _clean_text(url, 2000),
            "description": _clean_text(job.get('description'), 30000),
            "salary": _clean_text(job.get('salary'), 200),
            "visa_routes": _clean_text(job.get('visa_routes') or "Unknown", 300),
            "last_seen_at": now_iso
        }
    # If a job appeared both as full record and cached touch, full record wins
    touch_ids = [jid for jid in touch_ids_set if jid not in records_by_id]
    records = list(records_by_id.values())
        
    if records or touch_ids:
        try:
            batch_size = 200
            upserted_total = 0
            for i in range(0, len(records), batch_size):
                batch = records[i:i + batch_size]
                try:
                    supabase.table("jobs").upsert(batch).execute()
                    upserted_total += len(batch)
                except Exception as batch_err:
                    print(f"[Supabase] Batch {i//batch_size + 1} failed ({batch_err}); retrying in sub-batches of 25...")
                    for sub_i in range(0, len(batch), 25):
                        sub = batch[sub_i:sub_i + 25]
                        try:
                            supabase.table("jobs").upsert(sub).execute()
                            upserted_total += len(sub)
                        except Exception as sub_err:
                            print(f"[Supabase] Sub-batch skipped due to error: {sub_err}")
            print(f"[Supabase] Successfully upserted {upserted_total}/{len(records)} full jobs to Supabase in batches of {batch_size}.")

            if touch_ids:
                touched_total = 0
                for i in range(0, len(touch_ids), batch_size):
                    chunk = touch_ids[i:i + batch_size]
                    try:
                        supabase.table("jobs").update({"last_seen_at": now_iso}).in_("id", chunk).execute()
                        touched_total += len(chunk)
                    except Exception as touch_err:
                        print(f"[Supabase] Touch batch {i//batch_size + 1} failed: {touch_err}")
                print(f"[Supabase] Refreshed last_seen_at for {touched_total}/{len(touch_ids)} existing cached jobs (preserving full descriptions).")
            
            three_days_ago_string = (datetime.utcnow() - timedelta(days=3)).isoformat()
            fourteen_days_ago_string = (datetime.utcnow() - timedelta(days=14)).isoformat()
            twenty_eight_days_ago_string = (datetime.utcnow() - timedelta(days=28)).isoformat()
            
            def batch_delete_ids(ids_to_delete: List[str], label: str):
                if not ids_to_delete:
                    print(f"[Supabase] No {label} to delete.")
                    return
                del_batch_size = 200
                deleted_count = 0
                for j in range(0, len(ids_to_delete), del_batch_size):
                    chunk = ids_to_delete[j:j + del_batch_size]
                    supabase.table("jobs").delete().in_("id", chunk).execute()
                    deleted_count += len(chunk)
                print(f"[Supabase] Cleaned up {deleted_count} {label} in batches of {del_batch_size}.")

            # 1. Purge jobs unseen for > 14 days (applies to ALL jobs, including NHS)
            try:
                stale_ids = []
                while True:
                    resp = supabase.table("jobs").select("id").lt("last_seen_at", fourteen_days_ago_string).limit(1000).execute()
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    stale_ids.extend(chunk_ids)
                    batch_delete_ids(chunk_ids, "stale jobs (last_seen_at > 14 days)")
                    if len(chunk_ids) < 1000:
                        break
                if not stale_ids:
                    print("[Supabase] Cleaned up stale jobs (0 rows with last_seen_at > 14 days).")
            except Exception as e:
                print(f"[Supabase] Error purging stale jobs (last_seen_at > 14d): {e}")

            # 2. Purge Dead ATS Jobs (unseen > 3 days for non-NHS APIs)
            try:
                while True:
                    resp = supabase.table("jobs").select("id").lt("last_seen_at", three_days_ago_string).filter("url", "not.ilike", "%jobs.nhs.uk%").limit(1000).execute()
                    if not resp.data:
                        break
                    chunk_ids = [r["id"] for r in resp.data]
                    batch_delete_ids(chunk_ids, "dead ATS jobs (>3 days unseen)")
                    if len(chunk_ids) < 1000:
                        break
                print("[Supabase] Cleaned up dead ATS jobs (>3 days unseen).")
            except Exception as e:
                print(f"[Supabase] Error purging dead ATS jobs: {e}")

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

            # 5. Purge non-UK jobs (e.g. Nigeria/Lagos/Abuja, USA, mainland Europe, Asia, bare Remote)
            try:
                from ..core.location_filter import is_uk_location
                non_uk_ids = []
                scan_offset = 0
                scan_page_size = 1000
                while True:
                    resp = supabase.table("jobs").select("id, location, url, company").range(scan_offset, scan_offset + scan_page_size - 1).execute()
                    if not resp.data:
                        break
                    for row in resp.data:
                        if not is_uk_location(row.get("location") or "", url=row.get("url") or "", company=row.get("company") or ""):
                            non_uk_ids.append(row["id"])
                    if len(resp.data) < scan_page_size:
                        break
                    scan_offset += scan_page_size
                batch_delete_ids(non_uk_ids, "non-UK jobs (strict UK location filter)")
            except Exception as e:
                print(f"[Supabase] Error purging non-UK jobs: {e}")

            # 6. Purge jobs whose description explicitly excludes visa sponsorship (e.g. "not eligible for visa sponsorship")
            try:
                from ..core.sponsorship_filter import excludes_visa_sponsorship
                no_spons_ids = []
                scan_offset = 0
                scan_page_size = 500
                while True:
                    resp = supabase.table("jobs").select("id, title, description").range(scan_offset, scan_offset + scan_page_size - 1).execute()
                    if not resp.data:
                        break
                    for row in resp.data:
                        if excludes_visa_sponsorship(row.get("description") or "", title=row.get("title") or ""):
                            no_spons_ids.append(row["id"])
                    if len(resp.data) < scan_page_size:
                        break
                    scan_offset += scan_page_size
                batch_delete_ids(no_spons_ids, "explicit no-sponsorship jobs (JD screener)")
            except Exception as e:
                print(f"[Supabase] Error purging no-sponsorship jobs: {e}")
                
        except Exception as e:
            print(f"[Supabase] Error upserting/deleting jobs: {e}")
