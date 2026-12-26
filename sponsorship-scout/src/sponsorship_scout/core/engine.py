import asyncio
import aiohttp
import os
import json
import random
import re
from datetime import datetime
from typing import List, Dict, Set

from .config import Config, Profile, DestinationType, DiscordDestination, GistDestination, SqliteDestination, SupabaseDestination
from .uk_sponsors import fetch_sponsors_and_generate_tenants, is_sponsored, PRIORITY_TENANTS, WORKABLE_PRIORITY_TENANTS, WORKDAY_BOARDS
from .location_filter import is_uk_location
from .sponsorship_filter import (
    excludes_visa_sponsorship,
    excludes_visa_sponsorship_in_form,
    confirms_visa_sponsorship,
    extract_closing_date,
    parse_date_to_iso,
    is_ineligible_skilled_worker_title,
)
from .db_cache import get_existing_job_ids_with_desc, get_job_id_from_url
from ..ats import (
    TENANT_SCRAPERS,
    CENTRALIZED_SCRAPERS,
    fetch_workable,
    fetch_workday_boards,
    set_existing_smartrecruiters_ids,
    set_existing_rippling_ids,
)
from ..destinations import send_to_discord, send_to_gist, send_to_sqlite, send_to_supabase

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(limited|ltd|plc|llp|inc|corp|corporation|group|holdings|uk|u\.k\.|nhs\s+foundation\s+trust|nhs\s+trust)\b",
    re.IGNORECASE,
)


def _source_priority(url: str) -> int:
    """Higher score wins when the same company+title appears across multiple platforms (Direct ATS > Portal)."""
    u = (url or "").lower()
    if any(d in u for d in ("greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "workable.com", "rippling.com", "myworkdayjobs.com")):
        return 3
    if any(d in u for d in ("jobs.nhs.uk", "jobs.scot.nhs.uk", "trac.jobs", "jobs.ac.uk", "teaching-vacancies.service.gov.uk", "jobs.justice.gov.uk")):
        return 2
    return 1


def _semantic_job_key(job: Dict) -> str:
    company = _LEGAL_SUFFIX_RE.sub(" ", str(job.get("company") or "").lower())
    company = re.sub(r"[^a-z0-9]+", " ", company).strip()
    title = re.sub(r"[^a-z0-9]+", " ", str(job.get("title") or "").lower()).strip()
    if not company or not title:
        return ""
    return f"{company}||{title}"


def deduplicate_cross_source_jobs(jobs: List[Dict]) -> List[Dict]:
    """Deduplicate overlapping listings across direct ATS boards and centralised portals (Direct ATS wins)."""
    best_by_key: Dict[str, Dict] = {}
    passthrough: List[Dict] = []

    def _rank_tuple(j: Dict):
        return (
            _source_priority(j.get("url") or ""),
            1 if j.get("sponsorship_confirmed") else 0,
            1 if (j.get("salary") or "").strip() else 0,
            len(str(j.get("description") or "")),
            0 if j.get("_already_in_db") else 1,
        )

    for job in jobs:
        key = _semantic_job_key(job)
        if not key:
            passthrough.append(job)
            continue
        existing = best_by_key.get(key)
        if existing is None:
            best_by_key[key] = job
            continue
        if _rank_tuple(job) > _rank_tuple(existing):
            best_by_key[key] = job
    return list(best_by_key.values()) + passthrough


WORKABLE_MAX_TENANTS = 150

async def fetch_with_sem(func, session, arg, sem):
    async with sem:
        return await func(session, arg)

async def scan_companies(tenant_ids: Set[str], search_terms: List[str] = None) -> List[Dict]:
    search_terms = search_terms or []
    print(f"Scanning {len(tenant_ids)} companies asynchronously across {len(TENANT_SCRAPERS)} ATS platforms + Workable (Phase 1b, max {WORKABLE_MAX_TENANTS}) + {len(CENTRALIZED_SCRAPERS)} centralized scrapers...")
    sem = asyncio.Semaphore(50)
    connector = aiohttp.TCPConnector(limit=60) 
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'}
    
    all_jobs = []

    # Prefetch existing SmartRecruiters & Rippling job IDs that already have full JDs in Supabase
    # so we skip redundant detail requests and backfill any previously capped (#121+) roles cleanly.
    existing_sr_ids = get_existing_job_ids_with_desc("jobs.smartrecruiters.com")
    set_existing_smartrecruiters_ids(existing_sr_ids)
    existing_rippling_ids = get_existing_job_ids_with_desc("rippling.com")
    set_existing_rippling_ids(existing_rippling_ids)
    if existing_sr_ids or existing_rippling_ids:
        print(
            f"[DB Cache] Prefetched existing JD IDs: SmartRecruiters={len(existing_sr_ids)}, "
            f"Rippling={len(existing_rippling_ids)}"
        )

    async with aiohttp.ClientSession(connector=connector, headers=headers) as session:
        # Phase 1: Scan high-priority verified UK sponsors FIRST before the 125k speculative
        # register scan, so ATS rate limits or event-loop contention never drop Monzo, Stripe,
        # Deliveroo, Cloudflare, OakNorth, OpenAI, Anthropic, Wayve, Wise, Palantir, etc.
        priority_list = sorted(t for t in tenant_ids if t in PRIORITY_TENANTS)
        if priority_list:
            print(f"[Phase 1] Scanning {len(priority_list)} priority UK sponsors first...")
            priority_sem = asyncio.Semaphore(15)
            p_tasks = [
                fetch_with_sem(scraper, session, company, priority_sem)
                for company in priority_list
                for scraper in TENANT_SCRAPERS
            ]
            p_results = await asyncio.gather(*p_tasks)
            p_counts = {}
            for company, jobs in p_results:
                if jobs:
                    p_counts[company] = p_counts.get(company, 0) + len(jobs)
                for job in jobs:
                    job['company'] = job.get('company') or company
                    job['added_date'] = datetime.now().strftime('%Y-%m-%d')
                    all_jobs.append(job)
            top_hits = sorted(p_counts.items(), key=lambda x: -x[1])[:12]
            print(f"[Phase 1] Priority scan complete: {sum(p_counts.values())} jobs across {len(p_counts)} active sponsors. Top: {top_hits}")

        # Phase 1b: Polite Workable scan — verified UK sponsors FIRST, then a rotating discovery
        # slice of fresh register slugs up to WORKABLE_MAX_TENANTS (150) per run.
        # DB-cache skips detail fetches for already-ingested jobs (~85% fewer Workable requests),
        # and a shared 2-strike 429 circuit breaker pauses discovery cleanly if IP quota fills.
        priority_workable = sorted(WORKABLE_PRIORITY_TENANTS)
        discovery_slots = max(0, WORKABLE_MAX_TENANTS - len(priority_workable))
        discovery_pool = [
            t for t in tenant_ids
            if t not in WORKABLE_PRIORITY_TENANTS and t not in PRIORITY_TENANTS
        ]
        discovery_slice = (
            random.sample(discovery_pool, min(discovery_slots, len(discovery_pool)))
            if discovery_slots and discovery_pool
            else []
        )
        workable_queue = priority_workable + discovery_slice
        if workable_queue:
            existing_workable_ids = get_existing_job_ids_with_desc("apply.workable.com")
            workable_state = {"consecutive_429_companies": 0, "aborted": False}
            print(
                f"[Phase 1b] Starting polite Workable scan: {len(priority_workable)} curated sponsors "
                f"+ {len(discovery_slice)} rotating discovery slugs ({len(existing_workable_ids)} cached JDs)."
            )
            w_total = 0
            w_cached_skipped = 0
            w_scanned = 0
            for c in workable_queue:
                if workable_state.get("aborted"):
                    break
                w_scanned += 1
                company, jobs = await fetch_workable(
                    session,
                    c,
                    existing_ids=existing_workable_ids,
                    state=workable_state,
                )
                if jobs and c not in WORKABLE_PRIORITY_TENANTS:
                    print(f"[Workable Discovery] HIT: {c} ({len(jobs)} UK jobs)")
                for job in jobs:
                    job['company'] = job.get('company') or company
                    job['added_date'] = datetime.now().strftime('%Y-%m-%d')
                    if job.get('_already_in_db'):
                        w_cached_skipped += 1
                    all_jobs.append(job)
                    w_total += 1
            status_note = " [paused early by 429 circuit breaker]" if workable_state.get("aborted") else "."
            print(
                f"[Phase 1b] Polite Workable scan complete: {w_total} UK jobs "
                f"({w_cached_skipped} cached JDs skipped) across {w_scanned}/{len(workable_queue)} sponsors{status_note}"
            )

        # Phase 1c: Polite Workday CXS scan for verified FTSE 100 / Big 4 / UK Banks / Pharma sponsors
        # (loaded privately from Supabase scraper_sources, cluster-interleaved with 429 circuit breakers).
        if WORKDAY_BOARDS:
            existing_wd_ids = get_existing_job_ids_with_desc("myworkdayjobs.com")
            print(
                f"[Phase 1c] Starting polite Workday scan across {len(WORKDAY_BOARDS)} curated UK sponsors "
                f"({len(existing_wd_ids)} cached JDs)."
            )
            wd_jobs = await fetch_workday_boards(session, WORKDAY_BOARDS, existing_ids=existing_wd_ids)
            for job in wd_jobs:
                job['added_date'] = datetime.now().strftime('%Y-%m-%d')
                all_jobs.append(job)

        centralized_tasks = []
        for scraper in CENTRALIZED_SCRAPERS:
            centralized_tasks.append(fetch_with_sem(scraper, session, search_terms, sem))
                
        centralized_results = await asyncio.gather(*centralized_tasks)
        for company, jobs in centralized_results:
            for job in jobs:
                job['company'] = job.get('company') or company
                job['added_date'] = datetime.now().strftime('%Y-%m-%d')
                all_jobs.append(job)

        tenant_list = [t for t in tenant_ids if t not in PRIORITY_TENANTS]
        chunk_size = 5000
        for i in range(0, len(tenant_list), chunk_size):
            chunk = tenant_list[i:i + chunk_size]
            print(f"Processing chunk {i//chunk_size + 1} of {(len(tenant_list) - 1)//chunk_size + 1} ({len(chunk)} tenants)...")
            tenant_tasks = []
            for company in chunk:
                for scraper in TENANT_SCRAPERS:
                    tenant_tasks.append(fetch_with_sem(scraper, session, company, sem))
            
            chunk_results = await asyncio.gather(*tenant_tasks)
            for company, jobs in chunk_results:
                for job in jobs:
                    job['company'] = job.get('company') or company
                    job['added_date'] = datetime.now().strftime('%Y-%m-%d')
                    all_jobs.append(job)
            
            tenant_tasks.clear()
            chunk_results.clear()

        raw_count = len(all_jobs)
        # Filter to UK-located jobs BEFORE dead-link checking so we never blast tens of thousands
        # of foreign URLs through the connection pool.
        all_jobs = [
            job for job in all_jobs
            if is_uk_location(job.get('location') or '', url=job.get('url') or '', company=job.get('company') or '')
        ]
        print(f"Pre-filtered {raw_count} raw jobs -> {len(all_jobs)} UK-located jobs.")

        # Screen application-form questions for brand-new UK Greenhouse jobs (skipping already-cached
        # Supabase rows and roles already excluded by their JD) to catch hidden no-sponsorship disclaimers.
        existing_gh_ids = get_existing_job_ids_with_desc("greenhouse.io")
        gh_candidates = []
        for job in all_jobs:
            gh_board = job.pop('_gh_board', '')
            gh_id = job.pop('_gh_id', '')
            if not gh_board or not gh_id:
                continue
            url = (job.get('url') or '').strip()
            if not url or get_job_id_from_url(url) in existing_gh_ids:
                continue
            if excludes_visa_sponsorship(job.get('description') or '', title=job.get('title') or ''):
                continue
            gh_candidates.append((job, gh_board, gh_id))

        if gh_candidates:
            gh_cap = 400
            to_check = gh_candidates[:gh_cap]
            gh_sem = asyncio.Semaphore(10)
            gh_excluded_urls = set()

            async def check_gh_form(job, board, jid):
                async with gh_sem:
                    try:
                        await asyncio.sleep(random.uniform(0.05, 0.15))
                        async with session.get(
                            f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{jid}?questions=true",
                            timeout=10,
                            ssl=False,
                        ) as rf:
                            if rf.status == 200:
                                detail = await rf.json()
                                q_fields = detail.get("questions") or []
                                if excludes_visa_sponsorship_in_form(q_fields, title=job.get("title") or ""):
                                    gh_excluded_urls.add((job.get("url") or "").strip())
                                    print(f"[Greenhouse] Excluded {board} - {job.get('title')} (application form excludes visa sponsorship)")
                    except Exception:
                        pass

            print(f"[Greenhouse] Screening application forms for {len(to_check)} brand-new UK roles (of {len(gh_candidates)} new, {len(existing_gh_ids)} cached skipped)...")
            await asyncio.gather(*(check_gh_form(j, b, jid) for j, b, jid in to_check))
            if gh_excluded_urls:
                all_jobs = [j for j in all_jobs if (j.get('url') or '').strip() not in gh_excluded_urls]
                print(f"[Greenhouse] Filtered out {len(gh_excluded_urls)} roles whose application form excludes visa sponsorship.")

        # Only Lever's API occasionally returns 404 ghost postings; Greenhouse, Ashby, SmartRecruiters,
        # Workable, Rippling, NHS Jobs, and jobs.ac.uk were just fetched live from active-jobs APIs
        # (and pinging job-boards.greenhouse.io in bulk triggers 429/timeout drops that wiped out Monzo etc.).
        link_sem = asyncio.Semaphore(25)
        async def check_link(job, session):
            url = (job.get('url') or '').strip()
            if not url:
                return None
            if "jobs.lever.co" not in url.lower():
                return job
            try:
                async with link_sem:
                    async with session.head(url, timeout=10, ssl=False, allow_redirects=True) as resp:
                        if resp.status in (404, 410):
                            return None
                        if resp.status == 405:
                            async with session.get(url, timeout=10, ssl=False, allow_redirects=True) as get_resp:
                                if get_resp.status in (404, 410):
                                    return None
                        return job
            except Exception:
                # Never silently delete a live job on transient network timeout / rate-limit
                return job

        lever_count = sum(1 for j in all_jobs if "jobs.lever.co" in (j.get('url') or '').lower())
        print(f"Validating {lever_count} UK Lever URLs for 404 ghost links (keeping {len(all_jobs) - lever_count} live-API jobs)...")
        check_tasks = [check_link(job, session) for job in all_jobs]
        results = await asyncio.gather(*check_tasks)
        dead_lever = len(all_jobs) - sum(1 for r in results if r)
        all_jobs = [r for r in results if r]
        if dead_lever:
            print(f"Removed {dead_lever} confirmed 404/410 Lever ghost jobs.")
            
    print(f"Scanned endpoints. Found {len(all_jobs)} total UK jobs.")
    return all_jobs

def process_destinations(jobs: List[Dict], profile: Profile):
    for dest in profile.destinations:
        if isinstance(dest, DiscordDestination):
            webhook_url = dest.webhook_url or os.environ.get("DISCORD_WEBHOOK_URL")
            if webhook_url:
                send_to_discord(jobs, webhook_url)
            else:
                print("Warning: Discord destination configured but no webhook_url provided or DISCORD_WEBHOOK_URL env var found.")
        elif isinstance(dest, GistDestination):
            safe_name = "".join(c if c.isalnum() else "_" for c in profile.name.lower())
            send_to_gist(jobs, dest.gist_id, dest.github_token, f"queue_{safe_name}.json")
        elif isinstance(dest, SqliteDestination):
            send_to_sqlite(jobs, dest.table_name)
        elif isinstance(dest, SupabaseDestination):
            send_to_supabase(jobs)

async def run_engine(config: Config, search_terms: List[str] = None):
    if not config.profiles:
        print("No profiles configured. Exiting.")
        return

    master_keywords = set()
    for profile in config.profiles:
        for kw in profile.industry_keywords:
            master_keywords.add(kw.lower())
            
    sponsors, tenant_ids = fetch_sponsors_and_generate_tenants(master_keywords)
    if not sponsors: return
    
    # If search_terms not passed directly, try getting them from profiles
    if not search_terms:
        master_target_terms = set()
        for profile in config.profiles:
            if profile.target_terms:
                for term in profile.target_terms:
                    master_target_terms.add(term.lower())
        search_terms = list(master_target_terms)

    all_jobs = await scan_companies(tenant_ids, search_terms)
    
    for profile in config.profiles:
        print(f"--- Processing jobs for user: {profile.name} ---")
        
        history_file = f"history_{profile.name.lower()}.json"
        if os.path.exists(history_file):
            with open(history_file, "r") as f:
                history = set(json.load(f))
        else:
            history = set()

        new_jobs = []
        excluded_no_spons = 0
        excluded_expired = 0
        excluded_ineligible = 0
        today_iso = datetime.utcnow().strftime('%Y-%m-%d')
        sponsor_cache = {}
        for job in all_jobs:
            title = str(job.get('title') or '').lower()
            loc = str(job.get('location') or '').lower()
            url = job.get('url') or ''
            company = job.get('company') or ''
            
            matches_title = True
            if profile.target_terms:
                from rapidfuzz import fuzz
                matches_title = any(fuzz.partial_ratio(term.lower(), title) > 75 or fuzz.token_set_ratio(term.lower(), title) > 75 for term in profile.target_terms)
                
            # --- STRICT UK BOUNCER LOGIC ---
            url_lower = (job.get('url') or '').lower()
            company_lower = company.lower()
            is_uk_public_portal = (
                "jobs.nhs.uk" in url_lower
                or "jobs.scot.nhs.uk" in url_lower
                or "jobs.justice.gov.uk" in url_lower
                or "civilservicejobs.service.gov.uk" in url_lower
                or "teaching-vacancies.service.gov.uk" in url_lower
                or "nhs" in company_lower
            )
            matches_loc = is_uk_location(job.get('location') or '', url=url, company=company)
            # -------------------------------

            if matches_loc and profile.target_locations:
                broad_uk_terms = {"uk", "gb", "united kingdom"}
                user_searched_broad = any(l.lower() in broad_uk_terms for l in profile.target_locations)

                if is_uk_public_portal and user_searched_broad:
                    matches_loc = True
                else:
                    common_uk_locs = {"uk", "united kingdom", "gb", "england", "scotland", "wales", "northern ireland", "london", "manchester", "birmingham", "leeds", "glasgow", "liverpool", "newcastle", "sheffield", "belfast", "bristol", "edinburgh", "cardiff"}
                    
                    if user_searched_broad:
                        import re
                        matches_loc = any(re.search(r'\b' + re.escape(uk_term) + r'\b', loc) for uk_term in common_uk_locs)
                    else:
                        from rapidfuzz import fuzz
                        matches_loc = any(fuzz.partial_ratio(l.lower(), loc) > 75 or fuzz.token_set_ratio(l.lower(), loc) > 75 for l in profile.target_locations)
            
            if matches_title and matches_loc:
                closing_iso = parse_date_to_iso(job.get('closing_date') or '') or extract_closing_date(job.get('description') or '')
                if closing_iso and closing_iso < today_iso:
                    excluded_expired += 1
                    continue
                job['closing_date'] = closing_iso or None

                if job.get('_already_in_db'):
                    if url not in history:
                        new_jobs.append(job)
                        history.add(url)
                    continue
                if excludes_visa_sponsorship(job.get('description') or '', title=job.get('title') or ''):
                    excluded_no_spons += 1
                    continue
                if company_lower not in sponsor_cache:
                    sponsor_cache[company_lower] = is_sponsored(company, sponsors)
                is_spons, routes = sponsor_cache[company_lower]
                if is_spons:
                    job['visa_routes'] = ', '.join(routes)
                    job['sponsorship_confirmed'] = bool(job.get('sponsorship_confirmed')) or confirms_visa_sponsorship(job.get('description') or '', title=job.get('title') or '')
                    if is_ineligible_skilled_worker_title(job.get('title') or '', sponsorship_confirmed=job['sponsorship_confirmed']):
                        excluded_ineligible += 1
                        continue
                    if url not in history:
                        print(f"[{profile.name}] Found: {company} - {job['title']}")
                        new_jobs.append(job)
                        history.add(url)

        if excluded_no_spons:
            print(f"[{profile.name}] Filtered out {excluded_no_spons} roles explicitly excluding visa sponsorship in their JD.")
        if excluded_ineligible:
            print(f"[{profile.name}] Filtered out {excluded_ineligible} Skilled Worker-ineligible elementary roles (e.g. Cleaner, Receptionist, Kitchen Porter).")
        if excluded_expired:
            print(f"[{profile.name}] Filtered out {excluded_expired} roles whose application closing date has already passed.")
                        
        if new_jobs:
            before_dedup = len(new_jobs)
            new_jobs = deduplicate_cross_source_jobs(new_jobs)
            if len(new_jobs) < before_dedup:
                print(f"[{profile.name}] Cross-source semantic dedup removed {before_dedup - len(new_jobs)} overlapping portal/ATS duplicates (Direct ATS prioritised).")
            process_destinations(new_jobs, profile)
            with open(history_file, "w") as f:
                json.dump(list(history), f)
            print(f"[{profile.name}] Processed {len(new_jobs)} new jobs.\n")
        else:
            print(f"[{profile.name}] No new jobs today.\n")
