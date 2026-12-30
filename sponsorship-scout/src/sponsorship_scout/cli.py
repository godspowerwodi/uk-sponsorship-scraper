import typer
import asyncio
import re
import schedule
import time
import os
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Dict, List, Optional, Set, Tuple

from .core.config import load_config
from .core.engine import run_discovery, run_engine, _source_bucket
from .core.source_store import NOW, _when
from .core.sponsorship_filter import excludes_visa_sponsorship, is_ineligible_skilled_worker_title, confirms_visa_sponsorship
from .core.uk_sponsors import (
    CUSTOM_COMPANY_MAPPING,
    PRIORITY_TENANTS,
    WORKABLE_PRIORITY_TENANTS,
    fetch_sponsors_and_generate_tenants,
    match_sponsor,
    _get_sponsor_index,
    _normalize_org_text,
    _strip_pure_legal_suffix,
)
from .core.db_cache import get_stored_jobs_index
from .destinations.supabase import PLACEHOLDER_COMPANY_NAMES

app = typer.Typer(help="Sponsorship Scout CLI")


def _top_register_candidates(company: str, register_names: List[str], limit: int = 2) -> List[str]:
    tokens = {t for t in re.findall(r"[a-z0-9]+", (company or "").lower()) if len(t) > 2}
    if not tokens:
        return []
    scored = []
    for name in register_names:
        ntoks = {t for t in re.findall(r"[a-z0-9]+", name) if len(t) > 2}
        if not ntoks:
            continue
        inter = len(tokens & ntoks)
        if inter:
            score = inter / len(tokens | ntoks)
            scored.append((score, inter, name))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
    return [s[2] for s in scored[:limit]]


def run_audit_matcher(
    sponsors: Optional[Dict[str, Set[str]]] = None,
    stored_jobs: Optional[Dict[str, Dict]] = None,
    descriptions_by_id: Optional[Dict[str, str]] = None,
) -> Dict:
    """Read-only pre-cutover audit of strict tri-state matcher + v7 refusal dry-run."""
    if sponsors is None:
        sponsors, _ = fetch_sponsors_and_generate_tenants(set())
    if not sponsors:
        raise RuntimeError("Could not load GOV.UK sponsor register for audit-matcher.")
    if stored_jobs is None:
        stored_jobs, _ = get_stored_jobs_index()

    reg_names = sorted(sponsors.keys())
    idx = _get_sponsor_index(sponsors)
    now_dt = NOW()
    seven_days_ago = now_dt - timedelta(days=7)

    # 1. Curated entries check
    bad_curated: List[Tuple[str, str, str]] = []
    for k in sorted(CUSTOM_COMPANY_MAPPING.keys()):
        st, _ = match_sponsor(k, sponsors)
        if st != "licensed":
            bad_curated.append(("CUSTOM_COMPANY_MAPPING", k, st))
    for slug in sorted(PRIORITY_TENANTS):
        st, _ = match_sponsor(slug, sponsors)
        if st != "licensed":
            bad_curated.append(("PRIORITY_TENANTS", slug, st))
    for slug in sorted(WORKABLE_PRIORITY_TENANTS):
        st, _ = match_sponsor(slug, sponsors)
        if st != "licensed":
            bad_curated.append(("WORKABLE_PRIORITY_TENANTS", slug, st))

    # 2. Stored jobs audit (all-stored + listed-comparable <7d + trading-only / ambiguous + refusal dry-run)
    absent_employers: Dict[str, Dict] = {}
    ambiguous_employers: Counter = Counter()
    trading_only_employers: Counter = Counter()

    total_checked = 0
    total_absent = 0
    recent_checked = 0
    recent_absent = 0
    portal_checked: Dict[str, int] = defaultdict(int)
    portal_absent: Dict[str, int] = defaultdict(int)

    refusal_checked = 0
    refusal_hits = 0
    refusal_by_portal: Dict[str, List[int]] = defaultdict(lambda: [0, 0])

    desc_map = descriptions_by_id or {}

    for jid, row in stored_jobs.items():
        comp = str(row.get("company") or "").strip()
        bucket = _source_bucket(row)
        is_recent = _when(row.get("last_seen_at") or row.get("created_at")) >= seven_days_ago

        if comp and comp.lower() not in PLACEHOLDER_COMPANY_NAMES:
            total_checked += 1
            portal_checked[bucket] += 1
            if is_recent:
                recent_checked += 1
            st, _ = match_sponsor(comp, sponsors)
            if st == "absent":
                total_absent += 1
                portal_absent[bucket] += 1
                if is_recent:
                    recent_absent += 1
                entry = absent_employers.setdefault(comp, {"count": 0, "portals": Counter()})
                entry["count"] += 1
                entry["portals"][bucket] += 1
            elif st == "ambiguous":
                ambiguous_employers[comp] += 1
            else:
                q_core = _strip_pure_legal_suffix(_normalize_org_text(comp))
                if q_core and q_core not in idx.legal_cores and q_core in idx.trading_cores:
                    trading_only_employers[comp] += 1

        desc = str(row.get("description") or desc_map.get(jid) or "").strip()
        if len(desc) >= 80:
            refusal_checked += 1
            refusal_by_portal[bucket][0] += 1
            title = str(row.get("title") or "")
            spons_conf = bool(row.get("sponsorship_confirmed")) or confirms_visa_sponsorship(desc, title=title)
            if excludes_visa_sponsorship(desc, title=title) or is_ineligible_skilled_worker_title(title, sponsorship_confirmed=spons_conf):
                refusal_hits += 1
                refusal_by_portal[bucket][1] += 1

    global_absent_share = (total_absent / total_checked) if total_checked else 0.0
    recent_absent_share = (recent_absent / recent_checked) if recent_checked else 0.0
    global_refusal_share = (refusal_hits / refusal_checked) if refusal_checked else 0.0

    absent_rows = []
    for comp, info in sorted(absent_employers.items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        top_portal = info["portals"].most_common(1)[0][0]
        cands = _top_register_candidates(comp, reg_names, limit=2)
        absent_rows.append({
            "company": comp,
            "count": info["count"],
            "portal": top_portal,
            "candidates": cands,
        })

    portal_breaches = []
    for p, chk in sorted(portal_checked.items()):
        ab = portal_absent.get(p, 0)
        if chk >= 20 and (ab / chk) >= 0.20:
            portal_breaches.append((p, ab, chk, ab / chk))

    passed = (
        len(bad_curated) == 0
        and global_absent_share < 0.12
        and len(portal_breaches) == 0
        and (refusal_checked < 20 or global_refusal_share <= 0.15)
    )

    print(f"=== AUDIT-MATCHER REPORT (register={len(sponsors)}, stored_jobs={len(stored_jobs)}) ===")
    print(f"Curated failures (absent/ambiguous): {len(bad_curated)}")
    for src, key, st in bad_curated[:30]:
        print(f"  [CURATED FAIL] {src}: {key!r} -> {st}")
    print(
        f"Stored absent share: all={total_absent}/{total_checked} ({global_absent_share:.2%}), "
        f"recent(<7d)={recent_absent}/{recent_checked} ({recent_absent_share:.2%})"
    )
    print(f"Distinct 'absent' stored employers ({len(absent_rows)}):")
    for r in absent_rows:
        print(f"  - {r['company']} ({r['count']} jobs, portal={r['portal']}) | closest={r['candidates']}")
    if ambiguous_employers:
        print(f"Stored 'ambiguous' employers ({len(ambiguous_employers)}): {ambiguous_employers.most_common(30)}")
    if trading_only_employers:
        print(f"Stored trading-name-only employers ({len(trading_only_employers)}): {trading_only_employers.most_common(30)}")
    if refusal_checked:
        print(f"v7 Refusal dry-run: {refusal_hits}/{refusal_checked} ({global_refusal_share:.2%})")
        for p, (chk, hits) in sorted(refusal_by_portal.items()):
            if hits:
                print(f"  - {p}: {hits}/{chk} ({hits / chk:.2%})")
    print(f"AUDIT RESULT: {'PASS' if passed else 'FAIL'}")

    return {
        "passed": passed,
        "bad_curated": bad_curated,
        "absent_rows": absent_rows,
        "ambiguous_employers": dict(ambiguous_employers),
        "trading_only_employers": dict(trading_only_employers),
        "global_absent_share": global_absent_share,
        "recent_absent_share": recent_absent_share,
        "portal_breaches": portal_breaches,
        "global_refusal_share": global_refusal_share,
    }


@app.command()
def run(config: str = "config.yaml"):
    """Run the scraper once."""
    abs_config = os.path.abspath(config)
    cfg = load_config(abs_config)
    target_terms = set(t.lower() for p in cfg.profiles if p.target_terms for t in p.target_terms)
    asyncio.run(run_engine(cfg, list(target_terms)))


@app.command()
def discover(names: int = 4000, workable_names: int = 80, teamtailor_names: int = 300):
    """Look for company boards we don't know yet. Publishes nothing."""
    asyncio.run(run_discovery(names, workable_names, teamtailor_names))


@app.command("audit-matcher")
def audit_matcher():
    """Read-only dry-run audit of the strict tri-state sponsor matcher and v7 refusal screen."""
    res = run_audit_matcher()
    if not res["passed"]:
        raise typer.Exit(code=1)


def run_job(config_path: str):
    print("Running scheduled scrape...")
    cfg = load_config(os.path.abspath(config_path))
    target_terms = set(t.lower() for p in cfg.profiles if p.target_terms for t in p.target_terms)
    asyncio.run(run_engine(cfg, list(target_terms)))


@app.command()
def start_schedule(config: str = "config.yaml", hours: int = 24):
    """Run the scraper on a continuous schedule."""
    abs_config = os.path.abspath(config)
    print(f"Starting scheduler. Will run every {hours} hours using config {abs_config}.")
    schedule.every(hours).hours.do(run_job, config_path=abs_config)
    while True:
        schedule.run_pending()
        time.sleep(60)


@app.command()
def ui(config: str = "config.yaml", port: int = 8501):
    """Launch the Streamlit web dashboard."""
    ui_path = os.path.join(os.path.dirname(__file__), "ui", "app.py")
    os.environ["SPONSOR_SCOUT_CONFIG"] = os.path.abspath(config)
    subprocess.run([sys.executable, "-m", "streamlit", "run", ui_path, "--server.port", str(port)])


if __name__ == "__main__":
    app()
