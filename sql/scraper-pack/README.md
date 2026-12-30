# Scraper Reliability Pack — Owner Rollout & Operations Runbook

## 1. Pre-Cutover Checklist (Do Before Merging to `main`)

1. **Run SQL migrations in order** in the Supabase SQL Editor for the jobs database:
   - `sql/scraper-pack/1-migration.sql` (creates `job_sources` and `rejected_jobs`, adds `advert_checked_at` & `advert_reread_attempted_at` to `public.jobs`, enables RLS, revokes `public`/`anon`/`authenticated`, grants `service_role`, extends `scraper_sources`).
   - `sql/scraper-pack/2-sources-to-add.sql` (adds Marks & Spencer Oracle HCM board using exact register name `'marks and spencer group plc'`).
2. **Run the read-only matcher & refusal dry-run against live `public.jobs`:**
   ```bash
   cd sponsorship-scout
   uv run python -m sponsorship_scout.cli audit-matcher
   ```
   - Review **every** distinct `"absent"` stored employer listed (especially **Teaching Vacancies**, where adverts name an individual school whose licence may sit under its academy trust). Add verified aliases to `public.scraper_sources` (`source_kind='mapping'`), or confirm unlicensed rows.
   - Verify **zero** curated entries in `CUSTOM_COMPANY_MAPPING`, `PRIORITY_TENANTS`, `WORKABLE_PRIORITY_TENANTS`, or active `scraper_sources` resolve as `"absent"` or `"ambiguous"`.
   - Verify the `v7` refusal dry-run share stays safely below the `15%` global and `25%` per-platform refusal breaker thresholds.
3. **Measure `sync_d1.py` sibling impact separately before scraper cutover:**
   - Recommended rollout order during the Phase 0 SEO URL Stability Freeze (through `2027-01-10`): deploy the `scripts/sync_d1.py` same-source sibling change first and run a read-only dry-run with enforced gates right after a normal sync:
     ```bash
     python scripts/sync_d1.py --dry-run --max-sibling-growth-pct 15 --max-sibling-growth-rows 3000 --max-dedupe-deletes 100
     ```
   - **Pass/fail gates:** sibling-row net increase `<= +15%` (and `<= 3,000` rows), AND dedupe-caused `to_delete <= 100` (ideally `0` unexpected `/job/<id>` losses during the SEO freeze).
4. **First scrape before discovery:** Run `scrape.yml` once before triggering `discover-boards.yml` (the engine also falls back to a full scan whenever `job_sources` has zero `"active"` boards and seeds any board seen in `public.jobs`).

## 2. Operational Trade-Offs & Known Limits

- **Workday `curl_cffi` & WAF risk:** `ats/workday.py` retains `curl_cffi(impersonate="chrome")` as in the prior codebase. Workday sits behind Cloudflare WAF on GitHub Actions Azure IPs; rate-limited boards are skipped cleanly and placed first on the next run, but no scraper can force a WAF to reply. Oracle, Teamtailor, Workable, and `run_discovery()` send an honest `SponsorshipScoutBot/1.0` user-agent, while `core/engine.py` (`scan_companies`), `ats/dwp_digital.py`, and `ats/moj_justice.py` retain standard browser `Mozilla/5.0` headers for portal compatibility.
- **Ambiguous generated slugs (~420 candidates):** Under the strict tri-state matcher, ~420 multi-entity slugs (such as `globallogic`, `caudalie`, `qima`) return `"ambiguous"` so unrelated companies cannot borrow another employer's licence. Add explicit verified rows to `scraper_sources` (`source_kind='mapping'`) for any legitimate sponsor you want unlocked.
- **Capped boards & portals (`CAPPED_MAX_UNSEEN_DAYS = 21`):** Closed jobs on permanently capped boards (e.g. Workday `>50` UK offices, SmartRecruiters `>10` pages, NHS Scotland `>75` pages, NHS England `>13,400` listings) stay protected past 7 days and expire at 21 days unseen (or immediately past 7 days if their employer loses its licence).
- **Rotating advert re-reads:** Target SLA is **28 days + queue delay** (`<= 35` days for any platform with `<= 840` long-lived `>28d` jobs per 7-day catch-up window at `30/platform/run × 4 runs/day`; larger platform backlogs log a warning and take proportionally longer). Greenhouse full adverts are re-screened every run; Greenhouse application-form questions remain initial-ingest-only to avoid extra per-job form requests. Description-only edits update Supabase immediately while D1 `sync_hash` omits `description` (existing D1 pages refresh on next `sync_hash` change; refusal deletions remove rows from D1 on the very next sync).
- **Source ranking & portal notes:**
  - Direct ATS (`3`) always outranks Public Portals (`2`) which always outrank Reed/Adzuna (`1`), so a new direct-employer copy intentionally replaces a stored Reed copy in D1.
  - Custom-domain Greenhouse URLs (not containing `greenhouse.io`) fall back to priority `1` on off-board runs when unlisted and expire via Step 1 at 7 days unseen.
  - Reed (`100`/query) and Adzuna (`50`/query) APIs expose only top-ranked results per search query, so lower-ranked live jobs can still expire after 3 days unseen.
  - DWP Digital listings whose outbound link points to Civil Service Jobs rather than `careers.dwp.gov.uk` expire via Step 1 at 7 days unseen.
- **Rule version bumps:** `current_rejection_rules_version()` tracks `get_verdict_rules_version()` dynamically across all 4 immigration rule epochs (`pre2027`, `2027tsl`, `2027tsl_postcare`, `post2028tsl`). If you change sponsorship refusal wording outside an epoch boundary, bump the date prefix in `core/source_store.py`.

## 3. 24-Hour Circuit-Breaker Triage & Recovery

Because `scrape.yml` runs `sync_d1.py` only on `success()`, triage any tripped circuit breaker within **24 hours**:

1. **GOV.UK Register Truncation Brake (`>10%` single-run drop or `< 115,000` cold start / `< 90,000` hard floor):**
   - Verify the latest CSV on GOV.UK manually.
   - If it was a genuine `>10%` UK register contraction that remains `>= 90,000` organisations, reset the baseline with an UPSERT:
     ```sql
     insert into public.job_sources (platform, slug, status, uk_jobs, extra)
     values ('_meta', 'register_count', 'active', 0, jsonb_build_object('count', <verified_new_count>))
     on conflict (platform, slug) do update set extra = excluded.extra;
     ```
   - Only if the official UK register ever genuinely dropped below `90,000` would a reviewed code PR updating `MIN_SPONSOR_ROWS` be needed.
2. **Revocation Share Circuit Breaker (`>15%` global or `>25%` per multi-employer portal bucket):**
   - Inspect the logged top-20 refused employers and run `audit-matcher`.
   - Add verified aliases for legitimate employers to `public.scraper_sources` (`source_kind='mapping'`), and/or run a targeted SQL `DELETE FROM public.jobs WHERE company IN (...)` for confirmed-unlicensed legacy rows.
3. **Refusal Spike Circuit Breaker (`>15%` global `immediate_delete_ids`; single-platform `>25%` auto-quarantines only that platform):**
   - Inspect the top 20 logged `(job_id, company, title, reason)` entries.
   - If a wording regex false-positive caused the spike, fix the regex in code; if an employer genuinely withdrew sponsorship across its board, run targeted SQL deletion for those confirmed rows.

## 4. FinOps Budget & Week-1 Check

- **Cloudflare runtime:** `$0` change (stays inside existing `$5/mo` Workers Paid commit).
- **Supabase Free egress estimate (150 runs/mo at ~20.5k jobs):**
  - `source_store` (`job_sources` + `rejected_jobs`): `~124 MB/mo` raw (`~40 MB/mo` gzipped).
  - Unified `get_stored_jobs_index()`: `~7.9–10.0 MB/run` raw (`~2.4–3.0 MB/run` gzipped) = `~1.18–1.50 GB/mo` raw (`~0.36–0.45 GB/mo` gzipped), alongside existing lightweight per-platform ID prefetches (`~230 MB/mo` raw) and `sync_d1.py` metadata sync (`~1.6 GB/mo` raw) -> total `~3.7–3.8 GB/mo` raw (`~1.1–1.4 GB/mo` wire-gzipped), safely inside the `5.0 GB/mo` free cap.
- **Week-1 owner check thresholds:**
  - Total Supabase egress: warn at **4.0 GB/mo** (cap **5.0 GB/mo**).
  - Supabase Postgres DB size (since open jobs are no longer deleted at 28 days): warn at **400 MB** (cap **500 MB**).
