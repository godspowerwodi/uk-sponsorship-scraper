---
trigger: always_on
description: Multi-agent governance, Zero-Rogue-Agent Pipeline Policy, Founder Charter, Claude Opus audit requirement, and anti-branch-stacking rules for Sponsorship Scout Scraper.
---

# Sponsorship Scout Scraper — Multi-Agent Pipeline & Governance Constitution

This repository (`uk_sponsorship_scraper`) is governed by the exact same **Zero-Rogue-Agent Pipeline Policy** as `sponsorshipscout-web`.

## 0. Zero-Rogue-Agent Hard Stop (Unbreakable Pipeline Law)
1. **One Job at a Time — Zero Unaudited Branch Stacking:** Never start coding Job N+1 or create a new feature branch stacked on an unmerged, unstamped feature branch. Finish the current job's pipeline or switch cleanly back to `dev` / `origin/dev` first.
2. **Mandatory Triage Before Any Edit:** Every engineering task must open with `[LANE A: FULL BOARD]` or `[LANE B: FAST-TRACK]`. Any change to `sponsorship_filter.py`, `sync_d1.py`, `uk_sponsors.py`, `engine.py`, `destinations/supabase.py`, SQL migrations, or `.github/workflows/**` is **Lane A** and requires `full-board-pipeline.py` (`mode="plan"`) + Pre-Dev Spec Audit before implementation, and Post-Dev Board Review + External Diff Audit + offline unit tests (`python -m unittest discover -s sponsorship-scout/tests -p "test_*.py" -v`) before merging to `dev`.
3. **Zero Silent Workarounds on Failure or Quota Limits:** If Claude Opus CLI (Option A1) hits quota or any Board/Auditor/Test gate fails, **STOP immediately**, report the block loudly to the owner, and wait for explicit owner instruction. Never silently skip an audit or keep stacking additional jobs.
4. **Honest Dual-Repo Enforcement Scope:**
   - **`uk_sponsorship_scraper` (Active Now):** Tracks this constitution in git (`.agents/rules/multi-agent-governance.md`) and activates `.agents/hooks.json` to delegate local `PreToolUse` checks (blocking direct `git push` to `main`, `git commit --no-verify`, and unaudited branch stacking) to the sibling `../sponsorshipscout-web/scripts/hooks/pre-tool-guard.mjs` when present.
   - **`sponsorshipscout-web` (Active Now):** Enforces tamper-evident local SHA-256 pipeline receipts (`.wrangler/pipeline-receipts.json`), mechanical Lane B caps, `deploy-gate.mjs --stamp`/`--check-push`, and `.githooks/pre-push`.
   - **Phase 2 (Tracked Backlog):** Full standalone Python port of `deploy-gate.mjs` and local receipt verification inside `uk_sponsorship_scraper`.

## 1. Non-Negotiable Founder Charter & Data Safety
1. **Open Job Access Forever:** Keep job search and sponsorship verdicts free and accurate — never hide accuracy caveats or overclaim employer licences.
2. **Mandatory 4-Tier Applicant Labels:** `Sponsorship Confirmed` (`confirmed`), `Can Sponsor` (`likely`), `May Not Sponsor` (`unlikely`), `No Sponsorship` (`ruled_out`), plus orthogonal `UK Only` (`in_uk_only: true` for SOC 6135/6136).
3. **Hard $5/Month Infrastructure Ceiling:** £0 recurring AI cost for scraping/verdicts, 0 unnecessary Supabase egress, safe batched D1 writes, polite ATS rate-limit waits (never shorten waits or use proxies).
4. **Never Touch Untracked Scratch Files:** Never run `git add -A` in `uk_sponsorship_scraper` — always stage explicit file paths.
5. **Never Push Directly to `main` or Mutate Live DBs Without Owner Approval:** Always ask the owner before running SQL migrations, live D1 verdict refreshes, or merging PRs into `main`.
