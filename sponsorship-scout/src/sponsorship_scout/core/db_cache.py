import hashlib
import os
import time
from typing import Dict, Iterable, List, Optional, Set, Tuple


def get_job_id_from_url(url: str) -> str:
    return hashlib.sha256((url or "").strip().encode()).hexdigest()


FEED_BOARDS: Dict[str, List[Dict[str, str]]] = {"teamtailor": [], "oracle": []}

_PREFETCH_FAILED = False
_RETRY_BACKOFFS = (1.0, 2.0)


def reset_prefetch_failure() -> None:
    global _PREFETCH_FAILED
    _PREFETCH_FAILED = False


def mark_prefetch_failure() -> None:
    global _PREFETCH_FAILED
    _PREFETCH_FAILED = True


def had_prefetch_failure() -> bool:
    return _PREFETCH_FAILED


def _exec_with_retries(fn, label: str):
    """Run a read-only Supabase page query with up to 3 bounded attempts (1s/2s backoff)."""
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


def _is_missing_reread_col_error(err: Exception) -> bool:
    msg = str(err).lower()
    return (
        ("advert_checked_at" in msg or "advert_reread_attempted_at" in msg)
        and ("pgrst204" in msg or "does not exist" in msg or "could not find" in msg or "column" in msg)
    )


def load_private_sponsor_sources() -> Tuple[Set[str], Set[str], Dict[str, str], List[Dict[str, str]]]:
    """
    Loads private curated ATS slugs, Workday/Teamtailor/Oracle boards, and legal-name
    mappings from Supabase table `public.scraper_sources` (RLS-locked to service_role).

    Fail-closed when SUPABASE_URL and SUPABASE_KEY are configured: any persistent error
    on any page raises instead of silently returning empty aliases. Only unset env vars
    (local runs) or a genuinely missing `scraper_sources` table return empty collections.
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        return set(), set(), {}, []

    try:
        from supabase import create_client, Client
        supabase: Client = create_client(supabase_url, supabase_key)
        priority: Set[str] = set()
        workable: Set[str] = set()
        mappings: Dict[str, str] = {}
        workday_boards: List[Dict[str, str]] = []
        seen_wd: Set[Tuple[str, str, str]] = set()
        FEED_BOARDS["teamtailor"] = []
        FEED_BOARDS["oracle"] = []
        page_size = 1000
        offset = 0
        total_rows = 0
        while True:
            cur_offset = offset
            resp = _exec_with_retries(
                lambda: (
                    supabase.table("scraper_sources")
                    .select("slug,source_kind,legal_name,notes")
                    .eq("is_active", True)
                    .order("source_kind")
                    .order("slug")
                    .range(cur_offset, cur_offset + page_size - 1)
                    .execute()
                ),
                f"scraper_sources@{cur_offset}",
            )
            rows = resp.data or []
            if not rows:
                break
            total_rows += len(rows)
            for row in rows:
                raw_slug = str(row.get("slug") or "").strip()
                slug = raw_slug.lower()
                kind = str(row.get("source_kind") or "").strip().lower()
                legal = str(row.get("legal_name") or "").strip().lower()
                notes = str(row.get("notes") or "").strip()
                if not raw_slug:
                    continue
                if kind == "workday":
                    parts = [p.strip() for p in raw_slug.split("|")]
                    if len(parts) == 3 and parts[0] and parts[1] and parts[2]:
                        tenant, wd, site = parts[0].lower(), parts[1].lower(), parts[2]
                        key = (tenant, wd, site)
                        if key not in seen_wd:
                            seen_wd.add(key)
                            company_display = notes or tenant
                            workday_boards.append({
                                "tenant": tenant,
                                "wd": wd,
                                "site": site,
                                "company": company_display,
                            })
                            if legal:
                                mappings[company_display.lower()] = legal
                                mappings[tenant] = legal
                    continue
                if kind in FEED_BOARDS:
                    name = notes or (slug if kind == "teamtailor" else "")
                    if not name or (kind == "oracle" and "|" not in raw_slug):
                        print(f"[Private Sources] Skipping {kind} row {raw_slug!r}: check slug and notes.")
                        continue
                    if all(b["slug"].lower() != slug for b in FEED_BOARDS[kind]):
                        FEED_BOARDS[kind].append({"slug": raw_slug, "company": name})
                    if legal:
                        mappings[name.lower()] = legal
                    continue
                if kind == "priority":
                    priority.add(slug)
                elif kind == "workable":
                    workable.add(slug)
                if legal:
                    mappings[slug] = legal
            if len(rows) < page_size:
                break
            offset += page_size
        if total_rows:
            print(
                f"[Private Sources] Loaded {len(priority)} priority slugs, "
                f"{len(workable)} Workable slugs, {len(workday_boards)} Workday boards, "
                f"and {len(mappings)} legal-name mappings from Supabase."
            )
        else:
            print(
                "[Private Sources] scraper_sources returned 0 active rows "
                "(verify table is seeded and SUPABASE_KEY has service_role access past RLS)."
            )
        return priority, workable, mappings, workday_boards
    except Exception as e:
        msg = str(e).lower()
        if "scraper_sources" in msg and ("does not exist" in msg or "pgrst205" in msg or "could not find" in msg):
            return set(), set(), {}, []
        raise RuntimeError(f"Failed to load scraper_sources from Supabase: {e}") from e


def get_stored_jobs_index() -> Tuple[Dict[str, Dict], bool]:
    """
    Fetches a single consistent snapshot of all stored jobs in `public.jobs` using
    stable `.order('id')` pagination and bounded retries.

    Returns: (jobs_by_id, reread_columns_available).
    When SUPABASE_URL/SUPABASE_KEY are unset (local CLI), returns ({}, False) without error.
    When configured, raises on persistent error after retries (fail-closed!).
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        return {}, False

    from supabase import create_client, Client
    supabase: Client = create_client(supabase_url, supabase_key)
    full_cols = "id,company,title,location,url,visa_routes,created_at,advert_checked_at,advert_reread_attempted_at"
    fallback_cols = "id,company,title,location,url,visa_routes,created_at"
    reread_cols_available = True

    def _fetch(select_cols: str) -> Dict[str, Dict]:
        index: Dict[str, Dict] = {}
        page_size = 1000
        offset = 0
        while True:
            cur_offset = offset
            resp = _exec_with_retries(
                lambda: (
                    supabase.table("jobs")
                    .select(select_cols)
                    .order("id")
                    .range(cur_offset, cur_offset + page_size - 1)
                    .execute()
                ),
                f"stored_jobs_index@{cur_offset}",
            )
            rows = resp.data or []
            if not rows:
                break
            for row in rows:
                jid = row.get("id")
                if jid:
                    index[jid] = dict(row)
            if len(rows) < page_size:
                break
            offset += page_size
        return index

    try:
        return _fetch(full_cols), True
    except Exception as e:
        if _is_missing_reread_col_error(e):
            reread_cols_available = False
            print(
                "[ReRead] advert_checked_at / advert_reread_attempted_at not migrated yet — "
                "rotating re-reads paused until sql/scraper-pack/1-migration.sql is applied."
            )
            try:
                return _fetch(fallback_cols), reread_cols_available
            except Exception as fb_err:
                mark_prefetch_failure()
                raise RuntimeError(f"Failed to prefetch stored jobs index: {fb_err}") from fb_err
        mark_prefetch_failure()
        raise RuntimeError(f"Failed to prefetch stored jobs index: {e}") from e


def get_audit_job_details() -> Dict[str, Dict]:
    """
    Read-only paginated fetch of (id, description, sponsorship_confirmed, last_seen_at)
    used EXCLUSIVELY by the offline/pre-cutover `audit-matcher` CLI (never by 6h scrapes).
    """
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        return {}

    from supabase import create_client, Client
    supabase: Client = create_client(supabase_url, supabase_key)
    details: Dict[str, Dict] = {}
    page_size = 500
    offset = 0
    while True:
        cur_offset = offset
        resp = _exec_with_retries(
            lambda: (
                supabase.table("jobs")
                .select("id,description,sponsorship_confirmed,last_seen_at")
                .order("id")
                .range(cur_offset, cur_offset + page_size - 1)
                .execute()
            ),
            f"audit_job_details@{cur_offset}",
        )
        rows = resp.data or []
        if not rows:
            break
        for row in rows:
            jid = row.get("id")
            if jid:
                details[jid] = dict(row)
        if len(rows) < page_size:
            break
        offset += page_size
    return details


def get_all_stored_job_ids() -> Set[str]:
    """Convenience wrapper returning all stored job IDs (fail-closed when Supabase is configured)."""
    idx, _ = get_stored_jobs_index()
    return set(idx.keys())


def get_existing_job_companies(job_ids: Iterable[str]) -> Dict[str, str]:
    """Batch-resolve stored company names for specific job IDs (200 IDs per batch)."""
    ids = [jid for jid in dict.fromkeys(job_ids) if jid]
    if not ids:
        return {}
    supabase_url = os.environ.get("SUPABASE_URL")
    supabase_key = os.environ.get("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        return {}
    try:
        from supabase import create_client, Client
        supabase: Client = create_client(supabase_url, supabase_key)
        out: Dict[str, str] = {}
        for i in range(0, len(ids), 200):
            chunk = ids[i:i + 200]
            resp = _exec_with_retries(
                lambda c=chunk: supabase.table("jobs").select("id,company").in_("id", c).execute(),
                f"existing_companies@{i}",
            )
            for row in resp.data or []:
                if row.get("id"):
                    out[row["id"]] = str(row.get("company") or "").strip()
        return out
    except Exception as e:
        print(f"[DB Cache] Could not resolve stored company names: {e}")
        return {}


def get_existing_job_ids_with_desc(url_substring: str, exclude_truncated: bool = False) -> Set[str]:
    """
    Returns a set of job IDs already stored in Supabase for a given portal with a
    non-empty description, using stable `.order('id')` pagination and bounded retries.
    Sets `_PREFETCH_FAILED = True` on error so unseen-based deletions are safely skipped.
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
            cur_offset = offset
            resp = _exec_with_retries(
                lambda: (
                    supabase.table("jobs")
                    .select(select_cols)
                    .filter("url", "ilike", f"%{url_substring}%")
                    .not_.is_("description", "null")
                    .neq("description", "")
                    .order("id")
                    .range(cur_offset, cur_offset + page_size - 1)
                    .execute()
                ),
                f"existing_ids:{url_substring}@{cur_offset}",
            )
            rows = resp.data or []
            if not rows:
                break
            for row in rows:
                jid = row.get("id")
                if not jid:
                    continue
                if exclude_truncated:
                    desc = str(row.get("description") or "").strip()
                    if len(desc) < 650 and desc.endswith("..."):
                        continue
                existing_ids.add(jid)
            if len(rows) < page_size:
                break
            offset += page_size
        return existing_ids
    except Exception as e:
        mark_prefetch_failure()
        print(f"[DB Cache] Could not prefetch existing IDs for {url_substring}: {e}")
        return set()
