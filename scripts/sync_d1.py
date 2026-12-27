#!/usr/bin/env python3
"""
Delta-sync live UK sponsored jobs from Supabase -> Cloudflare D1 Edge Search Mirror.

Designed for Cloudflare D1 Free Tier (5 GB storage, 5M reads/day, 100k writes/day):
- Filters to genuine UK, non-expired, canonical-URL-deduplicated jobs.
- Pre-computes salary_check, salary_max, role_level, is_remote, is_hybrid, is_uk_broad,
  and HTML-stripped desc_plain (<= 6,500 chars) so Worker search uses <1ms CPU.
- Compares sync_hash against existing D1 rows so unchanged jobs use 0 D1 writes!

Required env vars:
  SUPABASE_URL        (e.g. https://iegqongbvcetyerbhcom.supabase.co)
  SUPABASE_KEY        (service role or anon key with read access to public.jobs)
  CF_ACCOUNT_ID       (Cloudflare Account ID)
  CF_API_TOKEN        (Cloudflare API Token with D1:Edit permission)
  CF_D1_DATABASE_ID   (Cloudflare D1 Database UUID)

Usage:
  python scripts/sync_d1.py               # Delta sync (auto-creates schema if missing)
  python scripts/sync_d1.py --dry-run     # Show diff counts without writing to D1
  python scripts/sync_d1.py --full        # Force rewrite all rows (e.g. after schema tweak)
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import requests

REPO_SRC = Path(__file__).resolve().parent.parent / "sponsorship-scout" / "src"
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from sponsorship_scout.ats.html_utils import strip_scraped_chrome_plain  # noqa: E402
from sponsorship_scout.core.sponsorship_filter import (  # noqa: E402
    evaluate_sponsorship_verdict,
    is_ineligible_skilled_worker_title,
)

VERDICT_SCHEMA_TAG = "v1"

D1_SCHEMA_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      company TEXT NOT NULL,
      location TEXT NOT NULL,
      url TEXT NOT NULL,
      salary TEXT NOT NULL DEFAULT '',
      visa_routes TEXT NOT NULL DEFAULT 'Skilled Worker',
      created_at TEXT NOT NULL DEFAULT '',
      posted_at TEXT NOT NULL DEFAULT '',
      last_seen_at TEXT NOT NULL DEFAULT '',
      ts_ms INTEGER NOT NULL DEFAULT 0,
      salary_check TEXT NOT NULL DEFAULT 'Unlisted',
      salary_max INTEGER NOT NULL DEFAULT 0,
      role_level TEXT NOT NULL DEFAULT 'Mid Level',
      is_remote INTEGER NOT NULL DEFAULT 0,
      is_hybrid INTEGER NOT NULL DEFAULT 0,
      is_nhs INTEGER NOT NULL DEFAULT 0,
      is_uk_broad INTEGER NOT NULL DEFAULT 1,
      sponsorship_confirmed INTEGER NOT NULL DEFAULT 0,
      verdict TEXT NOT NULL DEFAULT 'likely',
      verdict_reasons TEXT NOT NULL DEFAULT '',
      in_uk_only INTEGER NOT NULL DEFAULT 0,
      closing_date TEXT NOT NULL DEFAULT '',
      desc_plain TEXT NOT NULL DEFAULT '',
      sync_hash TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE IF NOT EXISTS sync_meta (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS expired_job_stubs (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      company TEXT NOT NULL DEFAULT '',
      location TEXT NOT NULL DEFAULT '',
      expired_at INTEGER NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_expired_job_stubs_exp ON expired_job_stubs (expired_at)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_recent ON jobs (ts_ms DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_created_ts ON jobs (created_at DESC, ts_ms DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_salary ON jobs (salary_max DESC, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs (company COLLATE NOCASE, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_confirmed ON jobs (sponsorship_confirmed, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_verdict ON jobs (verdict, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_level ON jobs (role_level, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_closing ON jobs (closing_date)",
    """CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
      title, company, location, desc_plain,
      content='jobs', content_rowid='rowid',
      tokenize="unicode61 tokenchars '+#'"
    )""",
    """CREATE TRIGGER IF NOT EXISTS jobs_ai AFTER INSERT ON jobs BEGIN
      INSERT INTO jobs_fts(rowid, title, company, location, desc_plain)
      VALUES (new.rowid, new.title, new.company, new.location, new.desc_plain);
    END""",
    """CREATE TRIGGER IF NOT EXISTS jobs_ad AFTER DELETE ON jobs BEGIN
      INSERT INTO jobs_fts(jobs_fts, rowid, title, company, location, desc_plain)
      VALUES ('delete', old.rowid, old.title, old.company, old.location, old.desc_plain);
    END""",
    """CREATE TRIGGER IF NOT EXISTS jobs_au AFTER UPDATE ON jobs BEGIN
      INSERT INTO jobs_fts(jobs_fts, rowid, title, company, location, desc_plain)
      VALUES ('delete', old.rowid, old.title, old.company, old.location, old.desc_plain);
      INSERT INTO jobs_fts(rowid, title, company, location, desc_plain)
      VALUES (new.rowid, new.title, new.company, new.location, new.desc_plain);
    END""",
    """CREATE TRIGGER IF NOT EXISTS trg_jobs_archive_expired_stub AFTER DELETE ON jobs
    WHEN OLD.title IS NOT NULL AND TRIM(OLD.title) != '' BEGIN
      INSERT OR REPLACE INTO expired_job_stubs (id, title, company, location, expired_at)
      VALUES (OLD.id, OLD.title, COALESCE(OLD.company, ''), COALESCE(OLD.location, ''), unixepoch());
    END""",
]

UK_LOC_RE = re.compile(
    r"\b(uk|u\.k\.|united kingdom|gb|great britain|england|scotland|wales|northern ireland|"
    r"london|manchester|birmingham|leeds|glasgow|liverpool|newcastle|sheffield|belfast|bristol|"
    r"edinburgh|cardiff|cambridge|oxford|reading|derby|southampton|stevenage|bournemouth|"
    r"farnborough|nottingham|leicester|coventry|york|bath|brighton|exeter|aberdeen|dundee|"
    r"swansea|milton keynes|watford|guildford|slough|maidenhead|bracknell|basingstoke|warwick|"
    r"norwich|gloucester|yeovil|cheltenham|maidstone|broomfield|plymouth|portsmouth|preston|"
    r"bolton|warrington|chester|stoke|wolverhampton|northampton|peterborough|ipswich|colchester|"
    r"luton|st albans|hemel hempstead|crawley|woking|kingston|croydon|bromley|swindon|salisbury|"
    r"truro|inverness|stirling|hull|bradford|huddersfield|wakefield|doncaster|rotherham|"
    r"sunderland|middlesbrough|durham|carlisle|lancaster|blackpool|burnley|stockport|salford|"
    r"oldham|solihull|dudley|walsall|worcester|hereford|shrewsbury|telford|lincoln|grimsby|"
    r"scunthorpe|newport|wrexham|bangor|derry|lisburn|newry|macclesfield|knutsford|filton|"
    r"barrow-in-furness|ware|worthing|barnard castle|chichester|epping|essex|surrey|kent|sussex|"
    r"berkshire|hampshire|hertfordshire|devon|cornwall|somerset|dorset|wiltshire|oxfordshire|"
    r"cambridgeshire|norfolk|suffolk|yorkshire|lancashire|cheshire|staffordshire|warwickshire|"
    r"buckinghamshire|bedfordshire|northamptonshire|leicestershire|nottinghamshire|derbyshire|"
    r"gloucestershire|worcestershire|shropshire|cumbria|northumberland|tyne and wear|merseyside|"
    r"west midlands|greater manchester|west yorkshire|south yorkshire)\b",
    re.I,
)
UK_POSTCODE_RE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.I)
NON_UK_LOC_RE = re.compile(
    r"\b(usa|united states|u\.s\.a\.|canada|australia|india|germany|france|spain|italy|poland|"
    r"romania|china|japan|singapore|brazil|mexico|ireland|dublin|austin|pittsburgh|suzhou|pune|"
    r"bucharest|st\.?\s*louis|new york|san francisco|seattle|chicago|boston|atlanta|dallas|"
    r"houston|denver|miami|los angeles|toronto|vancouver|montreal|sydney|melbourne|berlin|"
    r"munich|paris|amsterdam|warsaw|krakow|prague|zurich|madrid|barcelona|bangalore|bengaluru|"
    r"hyderabad|mumbai|chennai|noida|gurgaon|gurugram|tallinn|budapest|lisbon|manila|tokyo|"
    r"shanghai|beijing)\b",
    re.I,
)
UK_BROAD_RE = re.compile(
    r"\b(uk|united kingdom|gb|england|scotland|wales|northern ireland|london|manchester|"
    r"birmingham|leeds|glasgow|liverpool|newcastle|sheffield|belfast|bristol|edinburgh|"
    r"cardiff|cambridge|oxford|reading|derby|southampton|stevenage|bournemouth|farnborough)\b",
    re.I,
)
JUNIOR_RE = re.compile(
    r"\b(junior|jr|entry|entry-level|entry level|graduate|grad|new grad|trainee|intern|"
    r"internship|apprentice|apprenticeship|placement|early career|early careers|summer analyst)\b",
    re.I,
)
SENIOR_RE = re.compile(r"\b(senior|sr|lead|principal|head|staff|manager|architect)\b", re.I)
DIRECTOR_RE = re.compile(
    r"\b(director|vp|vice president|svp|evp|chief|cto|cfo|cio|ciso|coo|ceo)\b", re.I
)
REMOTE_RE = re.compile(r"\bremote\b", re.I)
HYBRID_RE = re.compile(r"\bhybrid\b", re.I)

HTML_TAG_RE = re.compile(r"<[^>]+>")
META_HEADER_RE = re.compile(r"^(Role|Company|Location|Salary):\s*", re.I)
# Org-unit / reporting-group tags appended by ATS feeds (e.g. "Warsaw; Group - London")
# that describe the parent org rather than the job's physical work location.
ORG_GROUP_TAG_RE = re.compile(
    r"(?:[;|/]\s*|\(\s*)(?:group|team|hub|hq|headquarters|division|department|org|reporting\s+to)\s*[-–—:]\s*[^;|/)]+\)?",
    re.I,
)


def clean_space(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip()


def strip_org_group_tags(loc: Any) -> str:
    cleaned = ORG_GROUP_TAG_RE.sub("", clean_space(loc))
    return cleaned.strip(" ;|/-–—")


def is_uk_job(row: Dict[str, Any]) -> bool:
    url = str(row.get("url") or "").lower()
    company = str(row.get("company") or "").lower()
    loc = strip_org_group_tags(row.get("location"))
    if any(
        d in url
        for d in (
            "jobs.nhs.uk",
            "jobs.scot.nhs.uk",
            "jobs.ac.uk",
            "jobs.justice.gov.uk",
            "careers.dwp.gov.uk",
            "civilservicejobs.service.gov.uk",
            "teaching-vacancies.service.gov.uk",
        )
    ) or re.search(r"\bnhs\b", company):
        return True
    if not loc:
        return False
    # Strip foreign homonym phrases before checking UK nations/cities
    # (e.g. "New South Wales" contains "Wales", "New York" contains "York", "New England" contains "England")
    loc_for_uk = re.sub(r"\b(?:new\s+south\s+wales|new\s+england|new\s+york)\b", "", loc, flags=re.I)
    if UK_LOC_RE.search(loc_for_uk) or UK_POSTCODE_RE.search(loc_for_uk):
        return True
    if NON_UK_LOC_RE.search(loc):
        return False
    return False


def parse_salary_info(salary_str: str) -> Tuple[str, int]:
    s = clean_space(salary_str)
    if not s or re.search(r"unlisted|competitive|negotiable|tbc|n/a", s, re.I):
        return ("Unlisted", 0)
    # Hourly
    hr_nums = [
        float(m.group(1))
        for m in re.finditer(r"(?:£|gbp\s*)(\d{1,3}(?:\.\d{1,2})?)\s*(?:per\s+hour|an\s+hour|/\s*h(?:ou)?r|p/h\b)", s, re.I)
    ]
    if hr_nums:
        annual = round(max(hr_nums) * 1950)
        return ("Meets £41.7k" if annual >= 41700 else "Below £41.7k", annual)
    # Daily
    day_nums = [
        float(m.group(1).replace(",", ""))
        for m in re.finditer(r"(?:£|gbp\s*)(\d{3,4}(?:,\d{3})?)\s*(?:per\s+day|a\s+day|/\s*day|p/d\b)", s, re.I)
    ]
    if day_nums:
        annual = round(max(day_nums) * 230)
        return ("Meets £41.7k" if annual >= 41700 else "Below £41.7k", annual)
    # Shorthand k
    annuals: List[int] = []
    for m in re.finditer(r"(?:£|gbp\s*)?(\d{2,3}(?:\.\d)?)\s*k\b", s, re.I):
        n = round(float(m.group(1)) * 1000)
        if 15000 <= n <= 500000:
            annuals.append(n)
    # Full annual numbers
    for m in re.finditer(r"(?:£|gbp\s*)?(\d{2,3},?\d{3})(?:\.\d{2})?\b", s, re.I):
        n = int(m.group(1).replace(",", ""))
        if 15000 <= n <= 500000:
            annuals.append(n)
    if not annuals:
        return ("Unlisted", 0)
    mx = max(annuals)
    return ("Meets £41.7k" if mx >= 41700 else "Below £41.7k", mx)


def clean_desc_plain(raw_desc: Any) -> str:
    text = html.unescape(str(raw_desc or ""))
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(p|div|li|h[1-6]|tr)>", "\n", text, flags=re.I)
    text = HTML_TAG_RE.sub(" ", text)
    text = strip_scraped_chrome_plain(text)
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        trimmed = lines[idx].strip()
        if not trimmed:
            idx += 1
            continue
        if len(trimmed) <= 120 and META_HEADER_RE.match(trimmed):
            idx += 1
            continue
        break
    rest = "\n".join(lines[idx:]).strip()
    body = rest if len(rest) >= 80 else text.strip()
    body = re.sub(r"[ \t]+", " ", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body[:6500]


def parse_ts_ms(ts_str: str) -> int:
    if not ts_str:
        return 0
    try:
        s = ts_str.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except Exception:
        return 0


def sql_str(val: Any) -> str:
    return "'" + str(val or "").replace("'", "''") + "'"


class D1Client:
    def __init__(self, account_id: str, api_token: str, database_id: str):
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
            }
        )

    def query(self, sql: str, params: List[Any] | None = None, retries: int = 3) -> List[Dict[str, Any]]:
        payload: Dict[str, Any] = {"sql": sql}
        if params:
            payload["params"] = params
        last_err = None
        for attempt in range(retries):
            try:
                resp = self.session.post(self.url, json=payload, timeout=60)
                data = resp.json()
                if resp.ok and data.get("success"):
                    results = data.get("result") or []
                    if results and isinstance(results, list):
                        return results[0].get("results") or []
                    return []
                last_err = f"HTTP {resp.status_code}: {data.get('errors') or resp.text[:300]}"
            except Exception as exc:
                last_err = str(exc)
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"D1 query failed after {retries} attempts: {last_err}")

    def ensure_schema(self) -> None:
        for stmt in D1_SCHEMA_STATEMENTS:
            self.query(stmt)
        # Auto-migrate existing D1 databases to include employer posted_at & 4-tier verdict columns
        try:
            cols = {str(r.get("name") or "") for r in self.query("PRAGMA table_info(jobs)")}
            if cols and "posted_at" not in cols:
                self.query("ALTER TABLE jobs ADD COLUMN posted_at TEXT NOT NULL DEFAULT ''")
            if cols and "verdict" not in cols:
                self.query("ALTER TABLE jobs ADD COLUMN verdict TEXT NOT NULL DEFAULT 'likely'")
            if cols and "verdict_reasons" not in cols:
                self.query("ALTER TABLE jobs ADD COLUMN verdict_reasons TEXT NOT NULL DEFAULT ''")
            if cols and "in_uk_only" not in cols:
                self.query("ALTER TABLE jobs ADD COLUMN in_uk_only INTEGER NOT NULL DEFAULT 0")
            self.query("CREATE INDEX IF NOT EXISTS idx_jobs_posted ON jobs (posted_at DESC, created_at DESC, id DESC)")
            self.query("CREATE INDEX IF NOT EXISTS idx_jobs_verdict ON jobs (verdict, ts_ms DESC)")
        except Exception as exc:
            print(f"    (Schema migration note: {exc})")


def fetch_all_supabase_metadata(supabase_url: str, supabase_key: str) -> List[Dict[str, Any]]:
    """Fetch lightweight job metadata (NO description) so recurring 6-hour syncs use ~3MB instead of ~85MB egress."""
    base = supabase_url.rstrip("/")
    headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {supabase_key}",
        "Accept": "application/json",
        "Range-Unit": "items",
    }
    cols_tiers = [
        "id,title,company,location,url,salary,visa_routes,created_at,posted_at,last_seen_at,sponsorship_confirmed,closing_date",
        "id,title,company,location,url,salary,visa_routes,created_at,last_seen_at,sponsorship_confirmed,closing_date",
        "id,title,company,location,url,salary,visa_routes,created_at,last_seen_at",
    ]
    tier_idx = 0
    all_rows: List[Dict[str, Any]] = []
    page_size = 1000
    offset = 0
    session = requests.Session()

    while True:
        cols = cols_tiers[tier_idx]
        url = f"{base}/rest/v1/jobs?select={cols}&order=created_at.desc,id.desc"
        req_headers = dict(headers, Range=f"{offset}-{offset + page_size - 1}")
        resp = session.get(url, headers=req_headers, timeout=60)
        if resp.status_code == 400 and tier_idx + 1 < len(cols_tiers):
            tier_idx += 1
            continue
        if resp.status_code not in (200, 206):
            raise RuntimeError(f"Supabase metadata fetch failed at offset {offset}: HTTP {resp.status_code} {resp.text[:250]}")
        batch = resp.json()
        if not isinstance(batch, list) or not batch:
            break
        all_rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size

    return all_rows


def fetch_supabase_descriptions_by_ids(supabase_url: str, supabase_key: str, job_ids: List[str]) -> Dict[str, str]:
    """Fetch raw descriptions ONLY for new or changed job IDs (chunked <= 60 SHA-256 IDs per URL)."""
    out: Dict[str, str] = {}
    if not job_ids:
        return out
    base = supabase_url.rstrip("/")
    session = requests.Session()
    session.headers.update(
        {
            "apikey": supabase_key,
            "Authorization": f"Bearer {supabase_key}",
            "Accept": "application/json",
        }
    )
    chunk_size = 60
    for i in range(0, len(job_ids), chunk_size):
        chunk = job_ids[i : i + chunk_size]
        in_expr = "(" + ",".join(f'"{str(jid).replace(chr(34), "")}"' for jid in chunk) + ")"
        resp = session.get(
            f"{base}/rest/v1/jobs",
            params={"select": "id,description", "id": f"in.{in_expr}"},
            timeout=60,
        )
        if resp.ok:
            rows = resp.json()
            if isinstance(rows, list):
                for row in rows:
                    if row and row.get("id"):
                        out[str(row["id"])] = str(row.get("description") or "")
    return out


PUBLIC_SECTOR_DOMAINS = (
    "jobs.nhs.uk",
    "jobs.scot.nhs.uk",
    "jobs.ac.uk",
    "jobs.justice.gov.uk",
    "careers.dwp.gov.uk",
    "civilservicejobs.service.gov.uk",
    "teaching-vacancies.service.gov.uk",
)


def _fold_ascii(text: Any) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _canonical_location_set(location: Any) -> str:
    cleaned = strip_org_group_tags(location) or clean_space(location)
    parts = re.split(r"[;|/,]+", _fold_ascii(cleaned).lower())
    tokens = sorted({re.sub(r"[^a-z0-9]+", " ", p).strip() for p in parts if p.strip()})
    return "|".join(t for t in tokens if t)


def _first_loc_is_uk(location: Any) -> int:
    cleaned = strip_org_group_tags(location) or clean_space(location)
    first_seg = re.split(r"[;|/]+", cleaned, maxsplit=1)[0].strip()
    if not first_seg:
        return 0
    return 1 if (UK_LOC_RE.search(first_seg) or UK_POSTCODE_RE.search(first_seg)) else 0


def build_semantic_dedup_key(row: Dict[str, Any]) -> str:
    company_norm = re.sub(r"[^a-z0-9]+", " ", _fold_ascii(row.get("company")).lower()).strip()
    title_norm = re.sub(r"[^a-z0-9+#]+", " ", _fold_ascii(row.get("title")).lower()).strip()
    loc_norm = _canonical_location_set(row.get("location"))
    if not company_norm or not title_norm:
        return ""
    url_low = str(row.get("url") or "").lower()
    if any(d in url_low for d in PUBLIC_SECTOR_DOMAINS):
        closing = str(row.get("closing_date") or "").strip()[:10]
        sal = clean_space(row.get("salary")).lower()
        return f"pub|{company_norm}|{title_norm}|{loc_norm}|{closing}|{sal}"
    return f"ats|{company_norm}|{title_norm}|{loc_norm}"


def _row_preference_rank(row: Dict[str, Any]) -> Tuple[int, int, int, int, str]:
    sal_check, sal_max = parse_salary_info(str(row.get("salary") or ""))
    has_salary = 1 if sal_max > 0 else 0
    confirmed = 1 if row.get("sponsorship_confirmed") else 0
    uk_first = _first_loc_is_uk(row.get("location"))
    clean_url = 0 if "?" in str(row.get("url") or "") else 1
    freshness = str(row.get("last_seen_at") or row.get("created_at") or "")
    return (confirmed, has_salary, uk_first, clean_url, freshness)


def prepare_uk_records(raw_rows: List[Dict[str, Any]], today_utc: str) -> Dict[str, Dict[str, Any]]:
    deduped_url: Dict[str, Dict[str, Any]] = {}
    for row in raw_rows:
        raw_url = str(row.get("url") or "").strip()
        jid = str(row.get("id") or "").strip()
        if not raw_url or not jid:
            continue
        if not is_uk_job(row):
            continue
        closing = str(row.get("closing_date") or "").strip()[:10]
        if closing and closing < today_utc:
            continue
        if is_ineligible_skilled_worker_title(
            str(row.get("title") or ""),
            sponsorship_confirmed=bool(row.get("sponsorship_confirmed")),
        ):
            continue

        url_low = raw_url.lower()
        canon_key = (
            url_low.split("?")[0].split("#")[0].rstrip("/")
            if "jobs.nhs.uk" in url_low
            else url_low.rstrip("/")
        )
        existing = deduped_url.get(canon_key)
        if not existing or _row_preference_rank(row) > _row_preference_rank(existing):
            deduped_url[canon_key] = row

    # Second pass: collapse multi-office / mirrored ATS duplicates
    # (e.g. "Malmö; London" vs "London; Malmö" for the exact same company & title),
    # preferring confirmed sponsorship, listed salary, and UK-first location order.
    deduped: Dict[str, Dict[str, Any]] = {}
    for canon_url, row in deduped_url.items():
        sem_key = build_semantic_dedup_key(row) or f"url|{canon_url}"
        existing = deduped.get(sem_key)
        if not existing or _row_preference_rank(row) > _row_preference_rank(existing):
            deduped[sem_key] = row

    records: Dict[str, Dict[str, Any]] = {}
    for row in deduped.values():
        jid = str(row["id"])
        title = clean_space(row.get("title")) or "UK Sponsored Role"
        company = clean_space(row.get("company")) or "Verified Sponsor"
        location = clean_space(row.get("location")) or "United Kingdom"
        url = str(row.get("url") or "").strip()
        salary = clean_space(row.get("salary"))
        visa_routes = clean_space(row.get("visa_routes")) or "Skilled Worker"
        created_at = str(row.get("created_at") or "")
        posted_at = str(row.get("posted_at") or "")
        last_seen_at = str(row.get("last_seen_at") or "")
        ts_ms = parse_ts_ms(posted_at or last_seen_at or created_at)
        sal_check, sal_max = parse_salary_info(salary)

        t_low = title.lower()
        c_low = company.lower()
        l_clean = strip_org_group_tags(location) or location
        l_low = l_clean.lower()
        u_low = url.lower()

        is_dir = bool(DIRECTOR_RE.search(t_low))
        is_sr = bool(SENIOR_RE.search(t_low))
        is_jr = bool(JUNIOR_RE.search(t_low))
        if is_dir:
            role_level = "Director / Exec"
        elif is_sr:
            role_level = "Senior / Lead"
        elif is_jr:
            role_level = "Junior / Entry"
        else:
            role_level = "Mid Level"

        is_remote = 1 if (REMOTE_RE.search(l_low) or REMOTE_RE.search(t_low)) else 0
        is_hybrid = 1 if (HYBRID_RE.search(l_low) or HYBRID_RE.search(t_low)) else 0
        is_nhs = 1 if ("jobs.nhs.uk" in u_low or "nhs" in c_low) else 0
        is_uk_broad = 1 if (is_nhs or UK_BROAD_RE.search(l_low)) else 0
        sponsorship_confirmed = 1 if row.get("sponsorship_confirmed") else 0
        closing_date = str(row.get("closing_date") or "").strip()[:10]
        desc_plain = clean_desc_plain(row.get("description")) if "description" in row else ""

        # Metadata-based sync_hash (excludes last_seen_at & description so unchanged rows use 0 Supabase desc egress & 0 D1 writes!)
        hash_input = "|".join(
            [
                title,
                company,
                location,
                url,
                salary,
                visa_routes,
                sal_check,
                str(sal_max),
                role_level,
                str(is_remote),
                str(is_hybrid),
                str(sponsorship_confirmed),
                closing_date,
                posted_at,
                VERDICT_SCHEMA_TAG,
            ]
        )
        sync_hash = hashlib.sha1(hash_input.encode("utf-8", errors="ignore")).hexdigest()[:16]

        records[jid] = {
            "id": jid,
            "title": title,
            "company": company,
            "location": location,
            "url": url,
            "salary": salary,
            "visa_routes": visa_routes,
            "created_at": created_at,
            "posted_at": posted_at,
            "last_seen_at": last_seen_at,
            "ts_ms": ts_ms,
            "salary_check": sal_check,
            "salary_max": sal_max,
            "role_level": role_level,
            "is_remote": is_remote,
            "is_hybrid": is_hybrid,
            "is_nhs": is_nhs,
            "is_uk_broad": is_uk_broad,
            "sponsorship_confirmed": sponsorship_confirmed,
            "verdict": "confirmed" if sponsorship_confirmed else "likely",
            "verdict_reasons": "",
            "in_uk_only": 0,
            "closing_date": closing_date,
            "desc_plain": desc_plain,
            "sync_hash": sync_hash,
        }
    return records


def build_upsert_batch_sql(rows: List[Dict[str, Any]]) -> str:
    stmts = []
    for r in rows:
        stmts.append(
            "INSERT OR REPLACE INTO jobs ("
            "id,title,company,location,url,salary,visa_routes,created_at,posted_at,last_seen_at,"
            "ts_ms,salary_check,salary_max,role_level,is_remote,is_hybrid,is_nhs,"
            "is_uk_broad,sponsorship_confirmed,verdict,verdict_reasons,in_uk_only,closing_date,desc_plain,sync_hash"
            ") VALUES ("
            f"{sql_str(r['id'])},{sql_str(r['title'])},{sql_str(r['company'])},{sql_str(r['location'])},"
            f"{sql_str(r['url'])},{sql_str(r['salary'])},{sql_str(r['visa_routes'])},"
            f"{sql_str(r['created_at'])},{sql_str(r['posted_at'])},{sql_str(r['last_seen_at'])},"
            f"{int(r['ts_ms'])},{sql_str(r['salary_check'])},{int(r['salary_max'])},"
            f"{sql_str(r['role_level'])},{int(r['is_remote'])},{int(r['is_hybrid'])},{int(r['is_nhs'])},"
            f"{int(r['is_uk_broad'])},{int(r['sponsorship_confirmed'])},{sql_str(r['verdict'])},"
            f"{sql_str(r['verdict_reasons'])},{int(r['in_uk_only'])},{sql_str(r['closing_date'])},"
            f"{sql_str(r['desc_plain'])},{sql_str(r['sync_hash'])});"
        )
    return "\n".join(stmts)


def main() -> int:
    parser = argparse.ArgumentParser(description="Delta-sync UK sponsored jobs from Supabase to Cloudflare D1.")
    parser.add_argument("--dry-run", action="store_true", help="Compute diff without modifying D1.")
    parser.add_argument("--full", action="store_true", help="Force upsert all live UK rows.")
    parser.add_argument("--batch-size", type=int, default=25, help="Rows per D1 upsert batch (default: 25).")
    parser.add_argument("--max-upserts", type=int, default=25000, help="Safety cap on upserts per run.")
    args = parser.parse_args()

    supa_url = os.getenv("SUPABASE_URL", "").strip()
    supa_key = os.getenv("SUPABASE_KEY", "").strip()
    cf_account = os.getenv("CF_ACCOUNT_ID", "").strip()
    cf_token = os.getenv("CF_API_TOKEN", "").strip()
    cf_db_id = os.getenv("CF_D1_DATABASE_ID", "").strip()

    missing = [
        name
        for name, val in [
            ("SUPABASE_URL", supa_url),
            ("SUPABASE_KEY", supa_key),
            ("CF_ACCOUNT_ID", cf_account),
            ("CF_API_TOKEN", cf_token),
            ("CF_D1_DATABASE_ID", cf_db_id),
        ]
        if not val
    ]
    if missing:
        print(f"Skipping D1 sync — missing env vars: {', '.join(missing)}")
        return 0 if os.getenv("GITHUB_ACTIONS") == "true" else 1

    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    t0 = time.time()

    print("1/5 Fetching lightweight job metadata from Supabase (no descriptions yet)...")
    raw_rows = fetch_all_supabase_metadata(supa_url, supa_key)
    records = prepare_uk_records(raw_rows, today_utc)
    print(f"    Loaded {len(raw_rows)} raw rows -> {len(records)} live UK deduplicated jobs ({time.time() - t0:.1f}s)")

    d1 = D1Client(cf_account, cf_token, cf_db_id)
    if not args.dry_run:
        print("2/5 Ensuring D1 schema & FTS5 triggers...")
        d1.ensure_schema()

    print("3/5 Reading existing D1 sync_hash, desc_len & verdict map...")
    existing_map: Dict[str, str] = {}
    existing_desc_len: Dict[str, int] = {}
    existing_verdict: Dict[str, str] = {}
    empty_desc_ids: set[str] = set()
    try:
        try:
            rows = d1.query(
                "SELECT id, sync_hash, LENGTH(desc_plain) AS desc_len, verdict, "
                "CASE WHEN LENGTH(desc_plain) < 650 AND desc_plain LIKE '%...' THEN 1 ELSE 0 END AS is_trunc "
                "FROM jobs"
            )
        except Exception:
            rows = d1.query(
                "SELECT id, sync_hash, LENGTH(desc_plain) AS desc_len, "
                "CASE WHEN LENGTH(desc_plain) < 650 AND desc_plain LIKE '%...' THEN 1 ELSE 0 END AS is_trunc "
                "FROM jobs"
            )
        for r in rows:
            if r.get("id"):
                jid = str(r["id"])
                dlen = int(r.get("desc_len") or 0)
                existing_map[jid] = str(r.get("sync_hash") or "")
                existing_desc_len[jid] = dlen
                if r.get("verdict"):
                    existing_verdict[jid] = str(r["verdict"])
                if dlen < 80 or int(r.get("is_trunc") or 0) == 1:
                    empty_desc_ids.add(jid)
    except Exception as exc:
        if args.dry_run:
            print(f"    (Dry-run note: jobs table may not exist yet: {exc})")
        else:
            raise

    to_delete = [jid for jid in existing_map.keys() if jid not in records]
    changed_upserts = [
        rec
        for jid, rec in records.items()
        if args.full or existing_map.get(jid) != rec["sync_hash"]
    ]
    changed_ids = {rec["id"] for rec in changed_upserts}
    backfill_candidates = [
        rec
        for jid, rec in records.items()
        if jid in empty_desc_ids and jid not in changed_ids
    ][:1500]
    unchanged = len(records) - len(changed_upserts)

    print(
        f"4/5 Delta plan: {len(changed_upserts)} changed upserts, {len(backfill_candidates)} empty-JD backfill checks, "
        f"{len(to_delete)} deletes, {unchanged} unchanged"
    )

    if args.dry_run:
        return 0

    # Delete stale / expired rows in batches of 80 (AFTER DELETE trigger archives stubs automatically)
    for i in range(0, len(to_delete), 80):
        chunk = to_delete[i : i + 80]
        in_list = ",".join(sql_str(jid) for jid in chunk)
        d1.query(f"DELETE FROM jobs WHERE id IN ({in_list})")

    # Keep expired_job_stubs compact (auto-prune stubs older than 90 days)
    try:
        d1.query("DELETE FROM expired_job_stubs WHERE expired_at < unixepoch() - (90 * 86400)")
    except Exception:
        pass

    to_upsert = list(changed_upserts)
    fetch_ids = [r["id"] for r in changed_upserts] + [r["id"] for r in backfill_candidates]
    if fetch_ids:
        print(
            f"5/5 Fetching descriptions for {len(changed_upserts)} new/changed jobs "
            f"+ checking {len(backfill_candidates)} empty-JD D1 rows..."
        )
        desc_map = fetch_supabase_descriptions_by_ids(supa_url, supa_key, fetch_ids)
        for rec in changed_upserts:
            rec["desc_plain"] = clean_desc_plain(desc_map.get(rec["id"], ""))

        backfilled = 0
        for rec in backfill_candidates:
            cleaned = clean_desc_plain(desc_map.get(rec["id"], ""))
            old_len = existing_desc_len.get(rec["id"], 0)
            if len(cleaned) >= 80 and len(cleaned) > old_len + 40:
                rec["desc_plain"] = cleaned
                to_upsert.append(rec)
                backfilled += 1
        if backfill_candidates:
            print(f"    Empty-JD backfill: {backfilled}/{len(backfill_candidates)} now have descriptions and will update D1 (0 writes for still-empty rows).")

    # Compute 4-tier sponsorship verdict for all rows being upserted (using their full desc_plain)
    for rec in to_upsert:
        v_info = evaluate_sponsorship_verdict(rec)
        rec["verdict"] = v_info["verdict"]
        rec["verdict_reasons"] = json.dumps(v_info["verdict_reasons"], ensure_ascii=False, separators=(",", ":"))
        rec["in_uk_only"] = 1 if v_info["in_uk_only"] else 0
        rec["sponsorship_confirmed"] = 1 if v_info["verdict"] == "confirmed" else 0
        existing_verdict[rec["id"]] = v_info["verdict"]

    if len(to_upsert) > args.max_upserts:
        print(f"    Capping upserts to --max-upserts={args.max_upserts}")
        to_upsert = to_upsert[: args.max_upserts]

    if to_upsert:
        bs = max(1, min(50, args.batch_size))
        done = 0
        for i in range(0, len(to_upsert), bs):
            chunk = to_upsert[i : i + bs]
            sql = build_upsert_batch_sql(chunk)
            d1.query(sql)
            done += len(chunk)
            if done % 500 == 0 or done == len(to_upsert):
                print(f"    Synced {done}/{len(to_upsert)} jobs to D1 ({time.time() - t0:.1f}s)")
    else:
        print("5/5 Everything already up to date in D1 (0 writes).")

    # Pre-compute 1-row summary metadata so Cloudflare Workers read 1 row instead of
    # running 27k-row COUNT(*) and broad-UK facet full-table scans on cold edge PoPs.
    def _build_default_facets(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
        lvl_jr = sum(1 for r in subset if r.get("role_level") == "Junior / Entry")
        lvl_mid = sum(1 for r in subset if r.get("role_level") == "Mid Level")
        lvl_sr = sum(1 for r in subset if r.get("role_level") == "Senior / Lead")
        lvl_dir = sum(1 for r in subset if r.get("role_level") == "Director / Exec")
        sal_strict = sum(1 for r in subset if r.get("salary_check") == "Meets £41.7k")
        sal_or_unk = sum(1 for r in subset if r.get("salary_check") in ("Meets £41.7k", "Unlisted"))
        wk_rem = sum(1 for r in subset if r.get("is_remote"))
        wk_hyb = sum(1 for r in subset if r.get("is_hybrid"))
        conf_cnt = sum(1 for r in subset if r.get("sponsorship_confirmed"))
        companies = {str(r.get("company") or "").strip().lower() for r in subset if r.get("company")}
        total_n = len(subset)
        return {
            "facets": {
                "level": {
                    "Any": total_n,
                    "Junior / Entry": lvl_jr,
                    "Mid Level": lvl_mid,
                    "Senior / Lead": lvl_sr,
                    "Director / Exec": lvl_dir,
                },
                "salary": {
                    "Any": total_n,
                    "Meets Threshold or Unknown": sal_or_unk,
                    "Strictly Meets Threshold": sal_strict,
                },
                "workplace": {
                    "Any": total_n,
                    "Remote": wk_rem,
                    "Hybrid": wk_hyb,
                },
                "sponsorship_confirmed": conf_cnt,
            },
            "strictTotal": total_n,
            "strictCompanies": len(companies),
        }

    # Propagate persisted D1 verdict to unchanged rows so uk_summary excludes ruled_out accurately
    for jid, rec in records.items():
        if jid in existing_verdict:
            rec["verdict"] = existing_verdict[jid]
            if existing_verdict[jid] != "confirmed":
                rec["sponsorship_confirmed"] = 0

    all_recs = [r for r in records.values() if r.get("verdict") != "ruled_out"]
    broad_recs = [r for r in all_recs if r.get("is_uk_broad")]
    ruled_out_cnt = len(records) - len(all_recs)
    summary_payload = {
        "day": today_utc,
        "total_live_jobs": len(all_recs),
        "ruled_out_hidden": ruled_out_cnt,
        "broad_uk_default": _build_default_facets(broad_recs),
        "all_uk_default": _build_default_facets(all_recs),
    }
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    d1.query(
        "INSERT INTO sync_meta (key, value, updated_at) "
        f"VALUES ('uk_summary', {sql_str(json.dumps(summary_payload, separators=(',', ':')))}, {sql_str(now_iso)}) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at"
    )

    print(f"D1 sync complete: {len(all_recs)} live UK jobs + 1-row uk_summary ready at the Cloudflare edge in {time.time() - t0:.1f}s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
