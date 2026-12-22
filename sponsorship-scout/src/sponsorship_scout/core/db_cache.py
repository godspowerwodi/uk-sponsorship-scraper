import hashlib
import os
from typing import Set


def get_job_id_from_url(url: str) -> str:
    return hashlib.sha256((url or "").strip().encode()).hexdigest()


def get_existing_job_ids_with_desc(url_substring: str, exclude_truncated: bool = False) -> Set[str]:
    """
    Returns a set of job IDs (sha256 of canonical URL) already stored in Supabase
    for a given portal (e.g. 'jobs.nhs.uk' or 'jobs.ac.uk') that already have a
    non-empty description. Allows HTML scrapers to skip re-downloading full detail
    pages for already-ingested jobs (~80-90% reduction in HTML requests) while still
    refreshing last_seen_at cleanly.

    When exclude_truncated=True (used by Reed API), rows whose stored description is
    a short search-preview snippet (< 650 chars ending with '...') are excluded so the
    next run automatically re-fetches and overwrites them with the full JD.

    Gracefully returns an empty set when SUPABASE_URL/SUPABASE_KEY are not set
    (e.g. local CLI runs using SQLite/Discord).
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        return set()

    try:
        from supabase import create_client, Client
        supabase: Client = create_client(supabase_url, supabase_key)
        existing_ids: Set[str] = set()
        page_size = 1000
        offset = 0
        select_cols = "id,description" if exclude_truncated else "id"
        while True:
            resp = (
                supabase.table("jobs")
                .select(select_cols)
                .filter("url", "ilike", f"%{url_substring}%")
                .not_.is_("description", "null")
                .neq("description", "")
                .range(offset, offset + page_size - 1)
                .execute()
            )
            if not resp.data:
                break
            for row in resp.data:
                jid = row.get("id")
                if not jid:
                    continue
                if exclude_truncated:
                    desc = str(row.get("description") or "").strip()
                    if len(desc) < 650 and desc.endswith("..."):
                        continue
                existing_ids.add(jid)
            if len(resp.data) < page_size:
                break
            offset += page_size
        return existing_ids
    except Exception as e:
        print(f"[DB Cache] Could not prefetch existing IDs for {url_substring}: {e}")
        return set()
