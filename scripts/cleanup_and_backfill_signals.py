#!/usr/bin/env python3
"""
One-off polite cleanup & signal backfill utility for Sponsorship Scout UK (Supabase).

What it does:
  1. Audits cached Workable (apply.workable.com) and Greenhouse (greenhouse.io) jobs in Supabase
     by checking their application forms via excludes_visa_sponsorship_in_form() — catching roles
     that hide "no sponsorship" inside their application form (e.g. fifty-five).
  2. Scans existing Supabase job descriptions in paged batches to backfill:
     - sponsorship_confirmed (explicitly confirmed visa sponsorship in JD)
     - closing_date (ISO YYYY-MM-DD extracted from JD)
     and removes any rows whose closing_date has strictly passed (UTC) or whose JD explicitly
     excludes sponsorship.

Safety:
  - Runs in --dry-run mode by default (prints summary without modifying Supabase).
  - Pass --apply to execute deletes and updates.
  - Pass --skip-forms to only backfill signals & purge expired closing dates without hitting ATS APIs.

Usage:
  SUPABASE_URL=... SUPABASE_KEY=... python scripts/cleanup_and_backfill_signals.py
  SUPABASE_URL=... SUPABASE_KEY=... python scripts/cleanup_and_backfill_signals.py --apply
"""

import argparse
import asyncio
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import aiohttp
from supabase import create_client

# Allow running directly from repo root without installing the package
REPO_SRC = Path(__file__).resolve().parent.parent / "sponsorship-scout" / "src"
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from sponsorship_scout.core.location_filter import is_uk_location  # noqa: E402
from sponsorship_scout.core.sponsorship_filter import (  # noqa: E402
    confirms_visa_sponsorship,
    excludes_visa_sponsorship,
    excludes_visa_sponsorship_in_form,
    extract_closing_date,
    is_ineligible_skilled_worker_title,
)

WORKABLE_URL_RE = re.compile(r"apply\.workable\.com/([^/]+)/j/([A-Za-z0-9]+)", re.IGNORECASE)
GREENHOUSE_URL_RE = re.compile(r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/([^/]+)/jobs/(\d+)", re.IGNORECASE)
SMARTRECRUITERS_URL_RE = re.compile(r"jobs\.smartrecruiters\.com/([^/]+)/(\d+)", re.IGNORECASE)


async def audit_ats_forms(
    rows: List[Dict],
    workable_only: bool = False,
    company_filter: str = "",
) -> List[Tuple[str, str, str]]:
    """
    Checks cached Workable, Greenhouse & SmartRecruiters rows against their live ATS APIs.
    Flags non-sponsoring application forms as well as closed/expired postings (404/410 or active=false).
    Returns list of (id, company, title) to delete.
    """
    comp_q = company_filter.strip().lower()
    workable_targets = []
    greenhouse_targets = []
    smartrecruiters_targets = []
    for r in rows:
        if comp_q and comp_q not in (r.get("company") or "").lower() and comp_q not in (r.get("url") or "").lower():
            continue
        url = (r.get("url") or "").strip()
        wm = WORKABLE_URL_RE.search(url)
        if wm:
            workable_targets.append((r, wm.group(1), wm.group(2)))
            continue
        if not workable_only:
            gm = GREENHOUSE_URL_RE.search(url)
            if gm:
                greenhouse_targets.append((r, gm.group(1), gm.group(2)))
                continue
            sm = SMARTRECRUITERS_URL_RE.search(url)
            if sm:
                smartrecruiters_targets.append((r, sm.group(1), sm.group(2)))

    print(
        f"[Form Audit] Found {len(workable_targets)} Workable, "
        f"{len(greenhouse_targets)} Greenhouse, and "
        f"{len(smartrecruiters_targets)} SmartRecruiters rows to check."
    )
    flagged: List[Tuple[str, str, str]] = []
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
    }

    async with aiohttp.ClientSession(headers=headers) as session:
        # 1. Polite sequential Workable form check using the real v1/jobs/{shortcode}/form endpoint
        #    with smart Cloudflare Retry-After circuit breaker so it never loops endlessly.
        w_checked = 0
        consecutive_429 = 0
        workable_aborted = False
        for row, slug, shortcode in workable_targets:
            if workable_aborted:
                break
            await asyncio.sleep(random.uniform(1.1, 1.8))
            form_url = f"https://apply.workable.com/api/v1/jobs/{shortcode}/form"
            for attempt in range(2):
                try:
                    async with session.get(form_url, timeout=12, ssl=False) as resp:
                        if resp.status == 429:
                            retry_hdr = (resp.headers.get("Retry-After") or "").strip()
                            retry_s = int(retry_hdr) if retry_hdr.isdigit() else 0
                            if retry_s > 120:
                                hrs = retry_s / 3600.0
                                print(
                                    f"  [Workable 429] Cloudflare IP cooldown active (Retry-After={retry_s}s / ~{hrs:.1f}h). "
                                    f"Stopping Workable checks cleanly ({w_checked}/{len(workable_targets)} checked) so we do not extend the ban."
                                )
                                workable_aborted = True
                                break
                            consecutive_429 += 1
                            if consecutive_429 >= 3:
                                print(
                                    f"  [Workable 429] Hit 3 consecutive rate limits ({w_checked}/{len(workable_targets)} checked); "
                                    f"stopping Workable checks cleanly."
                                )
                                workable_aborted = True
                                break
                            wait_s = max(retry_s, 15 * (attempt + 1))
                            print(f"  [Workable 429] Waiting {wait_s}s before retry ({w_checked}/{len(workable_targets)} checked)...")
                            await asyncio.sleep(wait_s)
                            continue
                        if resp.status in (404, 410):
                            consecutive_429 = 0
                            w_checked += 1
                            flagged.append((row["id"], row.get("company") or slug, row.get("title") or ""))
                            print(f"  [DEAD Workable {resp.status}] {row.get('company')} — {row.get('title')}")
                            break
                        if resp.status != 200:
                            break
                        consecutive_429 = 0
                        w_checked += 1
                        payload = await resp.json()
                        fields = []
                        if isinstance(payload, list):
                            for sec in payload:
                                if isinstance(sec, dict) and isinstance(sec.get("fields"), list):
                                    fields.extend(sec["fields"])
                        elif isinstance(payload, dict):
                            fields = payload.get("form_fields") or payload.get("questions") or []
                        if excludes_visa_sponsorship_in_form(fields, title=row.get("title") or ""):
                            flagged.append((row["id"], row.get("company") or slug, row.get("title") or ""))
                            print(f"  [FLAG Workable] {row.get('company')} — {row.get('title')}")
                        break
                except Exception:
                    break
        if workable_targets:
            print(f"[Form Audit] Completed {w_checked}/{len(workable_targets)} Workable form checks.")

        # 2. Polite concurrent Greenhouse form check (sem=8)
        gh_sem = asyncio.Semaphore(8)

        async def check_gh(row: Dict, board: str, jid: str):
            async with gh_sem:
                await asyncio.sleep(random.uniform(0.08, 0.20))
                q_url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{jid}?questions=true"
                try:
                    async with session.get(q_url, timeout=10, ssl=False) as resp:
                        if resp.status in (404, 410):
                            flagged.append((row["id"], row.get("company") or board, row.get("title") or ""))
                            print(f"  [DEAD Greenhouse {resp.status}] {row.get('company')} — {row.get('title')}")
                            return
                        if resp.status != 200:
                            return
                        detail = await resp.json()
                        q_fields = detail.get("questions") or []
                        if excludes_visa_sponsorship_in_form(q_fields, title=row.get("title") or ""):
                            flagged.append((row["id"], row.get("company") or board, row.get("title") or ""))
                            print(f"  [FLAG Greenhouse] {row.get('company')} — {row.get('title')}")
                except Exception:
                    return

        if greenhouse_targets:
            await asyncio.gather(*(check_gh(r, b, jid) for r, b, jid in greenhouse_targets))

        # 3. Polite concurrent SmartRecruiters active-status check (sem=12)
        sr_sem = asyncio.Semaphore(12)

        async def check_sr(row: Dict, comp: str, pid: str):
            async with sr_sem:
                await asyncio.sleep(random.uniform(0.02, 0.08))
                api_url = f"https://api.smartrecruiters.com/v1/companies/{comp}/postings/{pid}"
                try:
                    async with session.get(api_url, timeout=10, ssl=False) as resp:
                        if resp.status in (404, 410):
                            flagged.append((row["id"], row.get("company") or comp, row.get("title") or ""))
                            print(f"  [DEAD SmartRecruiters {resp.status}] {row.get('company')} — {row.get('title')}")
                            return
                        if resp.status != 200:
                            return
                        detail = await resp.json()
                        if detail.get("active") is False:
                            flagged.append((row["id"], row.get("company") or comp, row.get("title") or ""))
                            print(f"  [EXPIRED SmartRecruiters active=false] {row.get('company')} — {row.get('title')}")
                except Exception:
                    return

        if smartrecruiters_targets:
            await asyncio.gather(*(check_sr(r, c, pid) for r, c, pid in smartrecruiters_targets))

    return flagged


def fetch_all_rows(supabase, select_cols: str, page_size: int = 1000) -> List[Dict]:
    all_rows: List[Dict] = []
    offset = 0
    while True:
        resp = supabase.table("jobs").select(select_cols).range(offset, offset + page_size - 1).execute()
        batch = resp.data or []
        all_rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return all_rows


def main():
    parser = argparse.ArgumentParser(description="Audit cached ATS forms & backfill sponsorship/closing_date signals.")
    parser.add_argument("--apply", action="store_true", help="Commit deletes and updates to Supabase (default: dry-run).")
    parser.add_argument("--skip-forms", action="store_true", help="Skip live Workable/Greenhouse application form checks.")
    parser.add_argument("--workable-only", action="store_true", help="Audit Workable forms only (skip Greenhouse + JD backfill).")
    parser.add_argument("--company", default="", help="Optional substring filter on company/URL for targeted form audits.")
    args = parser.parse_args()

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_KEY")
    if not url or not key:
        print("Error: SUPABASE_URL and SUPABASE_KEY environment variables are required.", file=sys.stderr)
        sys.exit(1)

    supabase = create_client(url, key)
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"=== Sponsorship Scout Cleanup & Signal Backfill ({mode}) | UTC Date: {today_iso} ===")

    # Step 1: Lightweight index for form & UK-location audit
    delete_ids = set()
    if not args.skip_forms:
        index_rows = fetch_all_rows(supabase, "id,title,company,location,url")
        print(f"[Step 1] Loaded {len(index_rows)} rows for Workable/Greenhouse form & location audit.")
        non_uk_count = 0
        for r in index_rows:
            if not is_uk_location(r.get("location") or "", url=r.get("url") or "", company=r.get("company") or ""):
                delete_ids.add(r["id"])
                non_uk_count += 1
        if non_uk_count:
            print(f"[Step 1] Location audit flagged {non_uk_count} non-UK rows (e.g. foreign cities with '; Group - London').")
        flagged_forms = asyncio.run(
            audit_ats_forms(index_rows, workable_only=args.workable_only, company_filter=args.company)
        )
        for jid, _, _ in flagged_forms:
            delete_ids.add(jid)
        print(f"[Step 1] Form audit flagged {len(flagged_forms)} non-sponsoring or dead (404/410) roles.")

    # Step 2: Paged description scan for sponsorship_confirmed, closing_date, expired roles & JD exclusions
    confirmed_ids: List[str] = []
    unconfirm_ids: List[str] = []
    closing_updates: List[Tuple[str, str]] = []
    expired_ids: List[str] = []
    jd_excluded_ids: List[str] = []
    ineligible_title_ids: List[str] = []
    total_scanned = 0

    if not args.workable_only:
        print("[Step 2] Scanning descriptions in batches of 500 to backfill signals & catch expired roles...")
        offset = 0
        batch_size = 500
        while True:
            resp = (
                supabase.table("jobs")
                .select("id,title,company,url,description,sponsorship_confirmed")
                .range(offset, offset + batch_size - 1)
                .execute()
            )
            batch = resp.data or []
            if not batch:
                break
            for row in batch:
                total_scanned += 1
                jid = row["id"]
                if jid in delete_ids:
                    continue
                title = row.get("title") or ""
                desc = row.get("description") or ""
                url_low = str(row.get("url") or "").lower()
                was_confirmed = bool(row.get("sponsorship_confirmed"))
                if excludes_visa_sponsorship(desc, title=title):
                    jd_excluded_ids.append(jid)
                    delete_ids.add(jid)
                    continue
                is_native_confirmed = "teaching-vacancies.service.gov.uk" in url_low
                is_confirmed = is_native_confirmed or confirms_visa_sponsorship(desc, title=title)
                if is_ineligible_skilled_worker_title(title, sponsorship_confirmed=is_confirmed):
                    ineligible_title_ids.append(jid)
                    delete_ids.add(jid)
                    continue
                c_iso = extract_closing_date(desc)
                if c_iso:
                    if c_iso < today_iso:
                        expired_ids.append(jid)
                        delete_ids.add(jid)
                        continue
                    closing_updates.append((jid, c_iso))
                if is_confirmed and not was_confirmed:
                    confirmed_ids.append(jid)
                elif not is_confirmed and was_confirmed:
                    unconfirm_ids.append(jid)
            if len(batch) < batch_size:
                break
            offset += batch_size

    print(f"[Summary] Scanned {total_scanned} rows:")
    print(f"  - To DELETE (total unique):        {len(delete_ids)}")
    print(f"      * Expired closing dates:       {len(expired_ids)}")
    print(f"      * Explicit no-sponsorship JD:  {len(jd_excluded_ids)}")
    print(f"      * Ineligible elementary title: {len(ineligible_title_ids)}")
    print(f"  - To MARK sponsorship_confirmed:   {len(confirmed_ids)}")
    print(f"  - To CLEAR false confirmed flag:   {len(unconfirm_ids)}")
    print(f"  - To SET future closing_date:      {len(closing_updates)}")

    if not args.apply:
        print("\nDry-run complete. Re-run with --apply to write changes to Supabase.")
        return

    # Execute deletes in chunks of 200
    del_list = list(delete_ids)
    for i in range(0, len(del_list), 200):
        chunk = del_list[i : i + 200]
        supabase.table("jobs").delete().in_("id", chunk).execute()
    print(f"[Applied] Deleted {len(del_list)} rows.")

    # Execute sponsorship_confirmed bulk updates in chunks of 200
    for i in range(0, len(confirmed_ids), 200):
        chunk = confirmed_ids[i : i + 200]
        supabase.table("jobs").update({"sponsorship_confirmed": True}).in_("id", chunk).execute()
    print(f"[Applied] Marked {len(confirmed_ids)} rows as sponsorship_confirmed = true.")

    # Clear stale false-positive sponsorship_confirmed flags in chunks of 200
    for i in range(0, len(unconfirm_ids), 200):
        chunk = unconfirm_ids[i : i + 200]
        supabase.table("jobs").update({"sponsorship_confirmed": False}).in_("id", chunk).execute()
    print(f"[Applied] Cleared sponsorship_confirmed = false on {len(unconfirm_ids)} rows.")

    # Group closing_date updates by date so each distinct date is a single bulk UPDATE!
    by_date: Dict[str, List[str]] = {}
    for jid, iso in closing_updates:
        by_date.setdefault(iso, []).append(jid)
    for iso, jids in by_date.items():
        for i in range(0, len(jids), 200):
            supabase.table("jobs").update({"closing_date": iso}).in_("id", jids[i : i + 200]).execute()
    print(f"[Applied] Backfilled closing_date across {len(closing_updates)} rows ({len(by_date)} distinct dates).")


if __name__ == "__main__":
    main()
