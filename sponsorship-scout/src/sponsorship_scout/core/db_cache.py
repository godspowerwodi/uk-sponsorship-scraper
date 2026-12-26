import hashlib
import os
from typing import Dict, List, Set, Tuple


def get_job_id_from_url(url: str) -> str:
    return hashlib.sha256((url or "").strip().encode()).hexdigest()


def load_private_sponsor_sources() -> Tuple[Set[str], Set[str], Dict[str, str], List[Dict[str, str]]]:
    """
    Optionally loads private curated ATS slugs, Workday boards, and legal-name
    mappings from Supabase table `public.scraper_sources` (RLS-locked to service_role).

    Table schema:
      slug TEXT NOT NULL,
      source_kind TEXT NOT NULL CHECK (source_kind IN ('priority', 'workable', 'mapping', 'workday')),
      legal_name TEXT,
      is_active BOOLEAN NOT NULL DEFAULT TRUE,
      notes TEXT

    For `source_kind = 'workday'`, `slug` uses `tenant|wd|site` (e.g. `rollsroyce|wd3|professional`),
    `notes` stores the clean display company name (e.g. `Rolls-Royce`), and `legal_name` stores
    the UK Home Office Register name (e.g. `rolls-royce`).

    Gracefully returns empty collections when SUPABASE_URL/SUPABASE_KEY are not
    configured or when the table has not been created yet (local open-source runs).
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
        page_size = 1000
        offset = 0
        while True:
            resp = (
                supabase.table("scraper_sources")
                .select("slug,source_kind,legal_name,notes")
                .eq("is_active", True)
                .range(offset, offset + page_size - 1)
                .execute()
            )
            if not resp.data:
                break
            for row in resp.data:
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
                if kind == "priority":
                    priority.add(slug)
                elif kind == "workable":
                    workable.add(slug)
                if legal:
                    mappings[slug] = legal
            if len(resp.data) < page_size:
                break
            offset += page_size
        if priority or workable or mappings or workday_boards:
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
        print(f"[Private Sources] Could not load scraper_sources from Supabase: {e}")
        return set(), set(), {}, []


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
