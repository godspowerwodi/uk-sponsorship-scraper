#!/usr/bin/env python3
"""
Delta-sync live UK sponsored jobs from Supabase -> Cloudflare D1 Edge Search Mirror.

Designed for Cloudflare Workers Paid ($5/mo, 50M D1 writes/mo, 25B D1 reads/mo) & 0 Supabase desc egress:
- Runs ALTER TABLE column migrations BEFORE creating indexes so existing D1 databases never fail mid-migration.
- Replaces `jobs_au` trigger with `AFTER UPDATE OF title, company, location, desc_plain ... WHEN ...` so narrow
  verdict/epoch refreshes perform 0 FTS5 shadow-table writes (1 row write per job instead of 6-8).
- Uses `INSERT INTO jobs ... ON CONFLICT(id) DO UPDATE` (never `INSERT OR REPLACE`) so content updates never
  trigger `AFTER DELETE` (`trg_jobs_archive_expired_stub` or `jobs_ad`).
- Separates content `sync_hash` from `verdict_version`, refreshing stale `verdict_version` rows directly from
  D1's stored `desc_plain` (0 bytes of Supabase egress!), gated by `ALLOW_D1_VERDICT_REFRESH=1` / `--allow-verdict-refresh`.
- Stamps `uk_summary.verdict_version` ONLY when 0 live rows remain on an older `verdict_version`.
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
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

REPO_SRC = Path(__file__).resolve().parent.parent / "sponsorship-scout" / "src"
if str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from sponsorship_scout.ats.html_utils import strip_scraped_chrome_plain  # noqa: E402
from sponsorship_scout.core.sponsorship_filter import (  # noqa: E402
    evaluate_sponsorship_verdict,
    get_verdict_rules_version,
    is_ineligible_skilled_worker_title,
    match_soc_for_title,
    normalize_as_of_date,
    strip_non_guaranteed_pay_tokens,
)

D1_TABLE_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      company TEXT NOT NULL,
      location TEXT NOT NULL,
      url TEXT NOT NULL,
      salary TEXT NOT NULL DEFAULT '',
      visa_routes TEXT NOT NULL DEFAULT '',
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
      verdict_version TEXT NOT NULL DEFAULT '',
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
]

D1_REQUIRED_JOB_COLUMNS: List[Tuple[str, str]] = [
    ("posted_at", "TEXT NOT NULL DEFAULT ''"),
    ("verdict", "TEXT NOT NULL DEFAULT 'likely'"),
    ("verdict_reasons", "TEXT NOT NULL DEFAULT ''"),
    ("in_uk_only", "INTEGER NOT NULL DEFAULT 0"),
    ("verdict_version", "TEXT NOT NULL DEFAULT ''"),
]

D1_INDEX_AND_FTS_STATEMENTS = [
    "CREATE INDEX IF NOT EXISTS idx_expired_job_stubs_exp ON expired_job_stubs (expired_at)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_recent ON jobs (ts_ms DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_created_ts ON jobs (created_at DESC, ts_ms DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_posted ON jobs (posted_at DESC, created_at DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_salary ON jobs (salary_max DESC, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs (company COLLATE NOCASE, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_confirmed ON jobs (sponsorship_confirmed, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_verdict ON jobs (verdict, ts_ms DESC)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_verdict_version ON jobs (verdict_version)",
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
    "DROP TRIGGER IF EXISTS jobs_au",
    """CREATE TRIGGER jobs_au AFTER UPDATE OF title, company, location, desc_plain ON jobs
    WHEN old.title IS NOT new.title
      OR old.company IS NOT new.company
      OR old.location IS NOT new.location
      OR old.desc_plain IS NOT new.desc_plain
    BEGIN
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
    r"gloucestershire|worcestershire|shropshire|cumbria|northumberland|tyne\s+(?:and|&)\s+wear|merseyside|"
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
ORG_GROUP_TAG_RE = re.compile(
    r"(?:[;|/]\s*|\(\s*)(?:group|team|hub|hq|headquarters|division|department|org|reporting\s+to)\s*[-–—:]\s*[^;|/)]+\)?",
    re.I,
)


def clean_space(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip()


def normalize_visa_routes(raw: Any) -> str:
    s = clean_space(raw)
    if not s or re.match(r"^(?:unknown|n/?a|none|null|undefined|-)$", s, re.I):
        return ""
    return s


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
    loc_for_uk = re.sub(r"\b(?:new\s+south\s+wales|new\s+england|new\s+york)\b", "", loc, flags=re.I)
    if UK_LOC_RE.search(loc_for_uk) or UK_POSTCODE_RE.search(loc_for_uk):
        return True
    if NON_UK_LOC_RE.search(loc):
        return False
    return False


def parse_salary_info(salary_str: str) -> Tuple[str, int]:
    raw_clean = clean_space(salary_str)
    if not raw_clean:
        return ("Unlisted", 0)
    s, _ = strip_non_guaranteed_pay_tokens(raw_clean)
    if not s or re.search(r"^(?:unlisted|competitive|negotiable|tbc|n/a)$", s, re.I):
        return ("Unlisted", 0)
    hr_nums = [
        float(m.group(1))
        for m in re.finditer(r"(?:£|gbp\s*)(\d{1,3}(?:\.\d{1,2})?)\s*(?:per\s+hour|an\s+hour|/\s*h(?:ou)?r|p/h\b)", s, re.I)
    ]
    if hr_nums:
        annual = int(max(hr_nums) * 1950 + 0.5)
        return ("Meets £41.7k" if annual >= 41700 else "Below £41.7k", annual)
    day_nums = [
        float(m.group(1).replace(",", ""))
        for m in re.finditer(r"(?:£|gbp\s*)(\d{3,4}(?:,\d{3})?)\s*(?:per\s+day|a\s+day|/\s*day|p/d\b)", s, re.I)
    ]
    if day_nums:
        annual = int(max(day_nums) * 230 + 0.5)
        return ("Meets £41.7k" if annual >= 41700 else "Below £41.7k", annual)
    annuals: List[int] = []
    for m in re.finditer(r"(?:£|gbp\s*)?(\d{2,3}(?:\.\d)?)\s*k\b", s, re.I):
        n = int(float(m.group(1)) * 1000 + 0.5)
        if 15000 <= n <= 500000:
            annuals.append(n)
    for m in re.finditer(r"(?:£|gbp\s*)?(\d{2,3},\d{3}|\b\d{5,6}\b)(?:\.\d{2})?", s, re.I):
        n = int(m.group(1).replace(",", ""))
        if 15000 <= n <= 500000:
            annuals.append(n)
    if not annuals:
        return ("Unlisted", 0)
    mx = max(annuals)
    return ("Meets £41.7k" if mx >= 41700 else "Below £41.7k", mx)


def clean_desc_plain(raw_desc: Any) -> str:
    text = str(raw_desc or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<li\b[^>]*>", "\n• ", text, flags=re.I)
    text = re.sub(r"</li\s*>", "\n", text, flags=re.I)
    text = re.sub(r"</?(?:tr|td|th)\b[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"</?(?:p|div|h[1-6]|ul|ol|section|article|table)\b[^>]*>", "\n\n", text, flags=re.I)
    text = HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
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


def ensure_d1_schema(executor: Any) -> None:
    """
    Runs table creation -> PRAGMA table_info(jobs) + ALTER TABLE column additions ->
    index creation -> FTS5 & content-only `jobs_au` trigger replacement in strict order.
    Works identically against live D1Client and in-memory sqlite3 test adapters.
    """
    for stmt in D1_TABLE_STATEMENTS:
        executor.query(stmt)
    cols = {str(r.get("name") or "") for r in executor.query("PRAGMA table_info(jobs)")}
    if not cols:
        raise RuntimeError("PRAGMA table_info(jobs) returned no columns after CREATE TABLE")
    for col_name, col_def in D1_REQUIRED_JOB_COLUMNS:
        if col_name not in cols:
            executor.query(f"ALTER TABLE jobs ADD COLUMN {col_name} {col_def}")
    for stmt in D1_INDEX_AND_FTS_STATEMENTS:
        executor.query(stmt)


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
        ensure_d1_schema(self)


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
    """Fetch raw descriptions ONLY for new or content-changed job IDs (chunked <= 60 SHA-256 IDs per URL)."""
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


def fetch_d1_descriptions_by_ids(executor: Any, job_ids: List[str]) -> Dict[str, str]:
    """Reads stored desc_plain directly from D1 in chunks of 80 IDs (0 bytes of Supabase egress!)."""
    out: Dict[str, str] = {}
    if not job_ids:
        return out
    for i in range(0, len(job_ids), 80):
        chunk = job_ids[i : i + 80]
        in_list = ",".join(sql_str(jid) for jid in chunk)
        rows = executor.query(f"SELECT id, desc_plain FROM jobs WHERE id IN ({in_list})")
        for r in rows:
            if r and r.get("id") is not None:
                out[str(r["id"])] = str(r.get("desc_plain") or "")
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
    _, sal_max = parse_salary_info(str(row.get("salary") or ""))
    has_salary = 1 if sal_max > 0 else 0
    confirmed = 1 if row.get("sponsorship_confirmed") else 0
    uk_first = _first_loc_is_uk(row.get("location"))
    clean_url = 0 if "?" in str(row.get("url") or "") else 1
    freshness = str(row.get("last_seen_at") or row.get("created_at") or "")
    return (confirmed, has_salary, uk_first, clean_url, freshness)


def compute_content_sync_hash(rec: Dict[str, Any], raw_sponsorship_confirmed: int) -> str:
    """Content-only hash (excludes verdict_version, last_seen_at & description so policy refreshes use narrow UPDATEs)."""
    hash_input = "|".join(
        [
            str(rec["title"]),
            str(rec["company"]),
            str(rec["location"]),
            str(rec["url"]),
            str(rec["salary"]),
            normalize_visa_routes(rec.get("visa_routes")),
            str(rec["role_level"]),
            str(rec["is_remote"]),
            str(rec["is_hybrid"]),
            str(raw_sponsorship_confirmed),
            str(rec["closing_date"]),
            str(rec["posted_at"]),
        ]
    )
    return hashlib.sha1(hash_input.encode("utf-8", errors="ignore")).hexdigest()[:16]


def apply_verdict_to_record(rec: Dict[str, Any], as_of: str) -> Dict[str, Any]:
    v_info = evaluate_sponsorship_verdict({**rec, "as_of": as_of})
    rec["verdict"] = v_info["verdict"]
    rec["verdict_reasons"] = json.dumps(v_info["verdict_reasons"], ensure_ascii=False, separators=(",", ":"))
    rec["in_uk_only"] = 1 if v_info["in_uk_only"] else 0
    rec["sponsorship_confirmed"] = 1 if v_info["verdict"] == "confirmed" else 0
    rec["verdict_version"] = v_info["verdict_version"]
    eff_sal = int(v_info.get("effective_salary_annual") or 0)
    if eff_sal > 0:
        rec["salary_max"] = eff_sal
        rec["salary_check"] = "Meets £41.7k" if eff_sal >= 41700 else "Below £41.7k"
    return v_info


_ADZUNA_AD_ID_RE = re.compile(r"/(?:ad|details|land/ad)/(\d+)", re.IGNORECASE)

_DIRECT_ATS_DOMAINS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com",
    "workable.com", "rippling.com", "myworkdayjobs.com", "teamtailor.com", "oraclecloud.com",
)


def _d1_source_bucket(url: Any) -> str:
    u = str(url or "").lower()
    for d in _DIRECT_ATS_DOMAINS + PUBLIC_SECTOR_DOMAINS + ("reed.co.uk", "adzuna.co.uk"):
        if d in u:
            return d
    m = re.match(r"https?://([^/?#]+)", u)
    return m.group(1) if m else "other"


def _d1_source_priority(url: Any) -> int:
    u = str(url or "").lower()
    if any(d in u for d in _DIRECT_ATS_DOMAINS):
        return 3
    if any(d in u for d in PUBLIC_SECTOR_DOMAINS):
        return 2
    return 1


def _stable_row_id_order(row: Dict[str, Any]) -> Tuple[str, str]:
    """Oldest created_at first, then lexicographically smallest id (never uses last_seen_at!)."""
    return (str(row.get("created_at") or "9999-99-99"), str(row.get("id") or ""))


def _source_group_rank(rows: List[Dict[str, Any]]) -> Tuple[int, int, str, str]:
    """Stable, last_seen_at-free winning-source rank for a semantic dedup group.

    Direct ATS (3) > Public Portals (2) > Reed/Adzuna (1), then sponsorship_confirmed,
    then oldest created_at, then smallest id. We invert oldest_created_at / smallest_id
    by sorting on a separate key tuple in prepare_uk_records().
    """
    prio = max(_d1_source_priority(r.get("url")) for r in rows)
    confirmed = 1 if any(r.get("sponsorship_confirmed") for r in rows) else 0
    oldest_created, smallest_id = min(_stable_row_id_order(r) for r in rows)
    return (prio, confirmed, oldest_created, smallest_id)


def _pick_winning_source_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Partition rows by source host/platform, pick ONE winning source deterministically
    without using last_seen_at, and return ALL distinct-URL sibling rows from that source.
    """
    by_source: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_source.setdefault(_d1_source_bucket(r.get("url")), []).append(r)

    def _sort_key(item: Tuple[str, List[Dict[str, Any]]]):
        prio, confirmed, oldest_created, smallest_id = _source_group_rank(item[1])
        return (-prio, -confirmed, oldest_created, smallest_id, item[0])

    winner_bucket, winner_rows = min(by_source.items(), key=_sort_key)
    return winner_rows


def _canonical_url_or_ad_key(raw_url: str) -> str:
    url_low = raw_url.lower()
    if "jobs.nhs.uk" in url_low:
        return url_low.split("?")[0].split("#")[0].rstrip("/")
    if "adzuna.co.uk" in url_low:
        m = _ADZUNA_AD_ID_RE.search(url_low)
        if m:
            return f"adzuna_ad|{m.group(1)}"
    return url_low.rstrip("/")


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
        if is_ineligible_skilled_worker_title(str(row.get("title") or "")):
            continue

        canon_key = _canonical_url_or_ad_key(raw_url)
        existing = deduped_url.get(canon_key)
        # Deterministically keep oldest created_at (tie-break smallest id) when collapsing identical URL / Adzuna ad_id
        if not existing or _stable_row_id_order(row) < _stable_row_id_order(existing):
            deduped_url[canon_key] = row

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for canon_url, row in deduped_url.items():
        sem_key = build_semantic_dedup_key(row) or f"url|{canon_url}"
        grouped.setdefault(sem_key, []).append(row)

    kept_rows: List[Dict[str, Any]] = []
    for sem_key, group_rows in grouped.items():
        if len(group_rows) == 1:
            kept_rows.append(group_rows[0])
        else:
            kept_rows.extend(_pick_winning_source_rows(group_rows))

    records: Dict[str, Dict[str, Any]] = {}
    for row in kept_rows:
        jid = str(row["id"])
        title = clean_space(row.get("title")) or "UK Sponsored Role"
        company = clean_space(row.get("company")) or "Verified Sponsor"
        location = clean_space(row.get("location")) or "United Kingdom"
        url = str(row.get("url") or "").strip()
        salary = clean_space(row.get("salary"))
        visa_routes = normalize_visa_routes(row.get("visa_routes"))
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

        if DIRECTOR_RE.search(t_low):
            role_level = "Director / Exec"
        elif SENIOR_RE.search(t_low):
            role_level = "Senior / Lead"
        elif JUNIOR_RE.search(t_low):
            role_level = "Junior / Entry"
        else:
            role_level = "Mid Level"

        is_remote = 1 if (REMOTE_RE.search(l_low) or REMOTE_RE.search(t_low)) else 0
        is_hybrid = 1 if (HYBRID_RE.search(l_low) or HYBRID_RE.search(t_low)) else 0
        is_nhs = 1 if ("jobs.nhs.uk" in u_low or "nhs" in c_low) else 0
        is_uk_broad = 1 if (is_nhs or UK_BROAD_RE.search(l_low)) else 0
        raw_confirmed = 1 if row.get("sponsorship_confirmed") else 0
        closing_date = str(row.get("closing_date") or "").strip()[:10]
        desc_plain = clean_desc_plain(row.get("description")) if "description" in row else ""

        rec = {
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
            "sponsorship_confirmed": raw_confirmed,
            "raw_sponsorship_confirmed": raw_confirmed,
            "verdict": "confirmed" if raw_confirmed else "likely",
            "verdict_reasons": "",
            "in_uk_only": 0,
            "verdict_version": "",
            "closing_date": closing_date,
            "desc_plain": desc_plain,
        }
        rec["sync_hash"] = compute_content_sync_hash(rec, raw_confirmed)
        records[jid] = rec
    return records


def build_upsert_batch_sql(rows: List[Dict[str, Any]]) -> str:
    """
    Uses INSERT INTO jobs ... ON CONFLICT(id) DO UPDATE SET ... (never INSERT OR REPLACE)
    so rowids are preserved, AFTER DELETE triggers never fire on live updates, and `jobs_au`
    only touches FTS5 when title/company/location/desc_plain actually changed.
    """
    stmts = []
    for r in rows:
        stmts.append(
            "INSERT INTO jobs ("
            "id,title,company,location,url,salary,visa_routes,created_at,posted_at,last_seen_at,"
            "ts_ms,salary_check,salary_max,role_level,is_remote,is_hybrid,is_nhs,"
            "is_uk_broad,sponsorship_confirmed,verdict,verdict_reasons,in_uk_only,verdict_version,"
            "closing_date,desc_plain,sync_hash"
            ") VALUES ("
            f"{sql_str(r['id'])},{sql_str(r['title'])},{sql_str(r['company'])},{sql_str(r['location'])},"
            f"{sql_str(r['url'])},{sql_str(r['salary'])},{sql_str(r['visa_routes'])},"
            f"{sql_str(r['created_at'])},{sql_str(r['posted_at'])},{sql_str(r['last_seen_at'])},"
            f"{int(r['ts_ms'])},{sql_str(r['salary_check'])},{int(r['salary_max'])},"
            f"{sql_str(r['role_level'])},{int(r['is_remote'])},{int(r['is_hybrid'])},{int(r['is_nhs'])},"
            f"{int(r['is_uk_broad'])},{int(r['sponsorship_confirmed'])},{sql_str(r['verdict'])},"
            f"{sql_str(r['verdict_reasons'])},{int(r['in_uk_only'])},{sql_str(r['verdict_version'])},"
            f"{sql_str(r['closing_date'])},{sql_str(r['desc_plain'])},{sql_str(r['sync_hash'])}"
            ") ON CONFLICT(id) DO UPDATE SET "
            "title=excluded.title, company=excluded.company, location=excluded.location, url=excluded.url, "
            "salary=excluded.salary, visa_routes=excluded.visa_routes, created_at=excluded.created_at, "
            "posted_at=excluded.posted_at, last_seen_at=excluded.last_seen_at, ts_ms=excluded.ts_ms, "
            "salary_check=excluded.salary_check, salary_max=excluded.salary_max, role_level=excluded.role_level, "
            "is_remote=excluded.is_remote, is_hybrid=excluded.is_hybrid, is_nhs=excluded.is_nhs, "
            "is_uk_broad=excluded.is_uk_broad, sponsorship_confirmed=excluded.sponsorship_confirmed, "
            "verdict=excluded.verdict, verdict_reasons=excluded.verdict_reasons, in_uk_only=excluded.in_uk_only, "
            "verdict_version=excluded.verdict_version, closing_date=excluded.closing_date, "
            "desc_plain=excluded.desc_plain, sync_hash=excluded.sync_hash;"
        )
    return "\n".join(stmts)


def build_narrow_verdict_update_batch_sql(rows: List[Dict[str, Any]]) -> str:
    """
    Narrow verdict-only UPDATE for content-unchanged rows whose verdict_version is stale.
    Does not touch title/company/location/desc_plain, so `jobs_au` performs 0 FTS5 writes!
    """
    stmts = []
    for r in rows:
        stmts.append(
            "UPDATE jobs SET "
            f"verdict={sql_str(r['verdict'])}, "
            f"verdict_reasons={sql_str(r['verdict_reasons'])}, "
            f"in_uk_only={int(r['in_uk_only'])}, "
            f"sponsorship_confirmed={int(r['sponsorship_confirmed'])}, "
            f"salary_check={sql_str(r['salary_check'])}, "
            f"salary_max={int(r['salary_max'])}, "
            f"verdict_version={sql_str(r['verdict_version'])}, "
            f"sync_hash={sql_str(r['sync_hash'])} "
            f"WHERE id={sql_str(r['id'])};"
        )
    return "\n".join(stmts)


def _priority_key_for_verdict_refresh(rec: Dict[str, Any], as_of: str) -> Tuple[int, int]:
    """Prioritises confirmed, non-higher-skilled (TSL/ISL/transitional), and OTE/range rows first."""
    soc = match_soc_for_title(rec["title"], as_of)
    is_non_rqf6 = 1 if (soc and soc.get("tier") != "higher_skilled") else 0
    is_conf = 1 if rec.get("sponsorship_confirmed") else 0
    _, has_ote = strip_non_guaranteed_pay_tokens(rec.get("salary") or "")
    priority = (is_conf * 4) + (is_non_rqf6 * 2) + (1 if has_ote else 0)
    return (-priority, -int(rec.get("ts_ms") or 0))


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


def print_dry_run_verdict_report(
    records: Dict[str, Dict[str, Any]],
    before_verdicts: Dict[str, str],
    after_verdicts: Dict[str, str],
    after_reasons: Dict[str, List[str]],
    estimated_writes: Dict[str, int],
    as_of: str,
) -> None:
    before_counts = Counter(before_verdicts.get(jid, "unindexed") for jid in records)
    after_counts = Counter(after_verdicts.get(jid, "likely") for jid in records)
    transitions: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for jid, rec in records.items():
        old_v = before_verdicts.get(jid, "unindexed")
        new_v = after_verdicts.get(jid, rec.get("verdict", "likely"))
        if old_v != new_v:
            key = f"{old_v} -> {new_v}"
            if len(transitions[key]) < 20:
                reasons = after_reasons.get(jid) or []
                transitions[key].append(
                    {
                        "id": jid,
                        "title": rec["title"],
                        "company": rec["company"],
                        "salary": rec["salary"],
                        "reason": reasons[0] if reasons else "",
                    }
                )

    print(f"\n=== DRY-RUN VERDICT DIFF REPORT (as_of={as_of}, rules={get_verdict_rules_version(as_of)}) ===")
    print(f"Before D1 counts : {dict(before_counts)}")
    print(f"After  D1 counts : {dict(after_counts)}")
    print(f"Estimated writes : {estimated_writes} (total={sum(estimated_writes.values())} D1 row writes)")
    for trans_key in sorted(transitions.keys()):
        samples = transitions[trans_key]
        total_trans = sum(
            1
            for jid in records
            if f"{before_verdicts.get(jid, 'unindexed')} -> {after_verdicts.get(jid, 'likely')}" == trans_key
        )
        print(f"\n  Transition [{trans_key}]: {total_trans} jobs (showing up to {len(samples)}):")
        for ex in samples:
            sal_txt = f" [{ex['salary']}]" if ex["salary"] else ""
            print(f"    - {ex['title']} @ {ex['company']}{sal_txt} :: {ex['reason']}")


def run_sync(
    d1: Any,
    raw_rows: List[Dict[str, Any]],
    desc_fetcher: Any,
    *,
    as_of: str = "",
    dry_run: bool = False,
    full: bool = False,
    allow_verdict_refresh: bool = False,
    batch_size: int = 25,
    max_upserts: int = 25000,
    max_verdict_refreshes: int = 25000,
    max_sibling_growth_pct: Optional[float] = None,
    max_sibling_growth_rows: Optional[int] = None,
    max_dedupe_deletes: Optional[int] = None,
) -> Dict[str, Any]:
    today_utc = normalize_as_of_date(as_of)
    target_verdict_version = get_verdict_rules_version(today_utc)
    t0 = time.time()

    records = prepare_uk_records(raw_rows, today_utc)
    raw_live_ids = {
        str(r.get("id") or "").strip()
        for r in raw_rows
        if r.get("id")
        and r.get("url")
        and is_uk_job(r)
        and not (str(r.get("closing_date") or "").strip()[:10] and str(r.get("closing_date") or "").strip()[:10] < today_utc)
        and not is_ineligible_skilled_worker_title(str(r.get("title") or ""))
    }
    print(f"    Prepared {len(raw_rows)} raw rows -> {len(records)} live UK deduplicated jobs")

    if not dry_run:
        print("2/5 Ensuring D1 schema, indexes & content-only FTS5 triggers...")
        d1.ensure_schema()

    print("3/5 Reading existing D1 sync_hash, desc_len & verdict_version map...")
    existing_map: Dict[str, str] = {}
    existing_desc_len: Dict[str, int] = {}
    existing_verdict: Dict[str, str] = {}
    existing_verdict_version: Dict[str, str] = {}
    existing_in_uk_only: Dict[str, int] = {}
    empty_desc_ids: set[str] = set()

    select_variants = [
        "SELECT id, sync_hash, LENGTH(desc_plain) AS desc_len, verdict, verdict_version, in_uk_only, "
        "CASE WHEN LENGTH(desc_plain) < 650 AND desc_plain LIKE '%...' THEN 1 ELSE 0 END AS is_trunc FROM jobs",
        "SELECT id, sync_hash, LENGTH(desc_plain) AS desc_len, verdict, in_uk_only, "
        "CASE WHEN LENGTH(desc_plain) < 650 AND desc_plain LIKE '%...' THEN 1 ELSE 0 END AS is_trunc FROM jobs",
        "SELECT id, sync_hash, LENGTH(desc_plain) AS desc_len, "
        "CASE WHEN LENGTH(desc_plain) < 650 AND desc_plain LIKE '%...' THEN 1 ELSE 0 END AS is_trunc FROM jobs",
    ]
    rows: List[Dict[str, Any]] = []
    for idx, sql in enumerate(select_variants):
        try:
            rows = d1.query(sql)
            break
        except Exception as exc:
            if idx + 1 == len(select_variants):
                if dry_run:
                    print(f"    (Dry-run note: jobs table may not exist yet: {exc})")
                else:
                    raise

    for r in rows:
        if r.get("id"):
            jid = str(r["id"])
            dlen = int(r.get("desc_len") or 0)
            existing_map[jid] = str(r.get("sync_hash") or "")
            existing_desc_len[jid] = dlen
            if r.get("verdict"):
                existing_verdict[jid] = str(r["verdict"])
            existing_verdict_version[jid] = str(r.get("verdict_version") or "")
            existing_in_uk_only[jid] = int(r.get("in_uk_only") or 0)
            if dlen < 80 or int(r.get("is_trunc") or 0) == 1:
                empty_desc_ids.add(jid)

    to_delete = [jid for jid in existing_map.keys() if jid not in records]
    changed_upserts = [
        rec
        for jid, rec in records.items()
        if full or existing_map.get(jid) != rec["sync_hash"]
    ]
    changed_ids = {rec["id"] for rec in changed_upserts}
    backfill_candidates = [
        rec
        for jid, rec in records.items()
        if jid in empty_desc_ids and jid not in changed_ids
    ][:1500]

    stale_verdict_candidates = [
        rec
        for jid, rec in records.items()
        if jid not in changed_ids and existing_verdict_version.get(jid, "") != target_verdict_version
    ]
    stale_verdict_candidates.sort(key=lambda r: _priority_key_for_verdict_refresh(r, today_utc))

    unchanged_current = len(records) - len(changed_upserts) - len(stale_verdict_candidates)
    print(
        f"4/5 Delta plan (rules={target_verdict_version}): "
        f"{len(changed_upserts)} content-changed upserts, "
        f"{len(stale_verdict_candidates)} stale-verdict rows (refresh_enabled={allow_verdict_refresh}), "
        f"{len(backfill_candidates)} empty-JD backfill checks, "
        f"{len(to_delete)} deletes, {unchanged_current} fully current"
    )

    if dry_run:
        # Preview before/after verdicts using D1-stored desc_plain (0 D1 writes, 0 Supabase desc egress for existing D1 rows!)
        d1_existing_ids = [jid for jid in records.keys() if jid in existing_map and not records[jid].get("desc_plain")]
        d1_descs = fetch_d1_descriptions_by_ids(d1, d1_existing_ids) if existing_map else {}
        new_missing_ids = [jid for jid in records.keys() if jid not in existing_map and not records[jid].get("desc_plain")][:300]
        supa_preview_descs = desc_fetcher(new_missing_ids) if (new_missing_ids and desc_fetcher) else {}

        after_verdicts: Dict[str, str] = {}
        after_reasons: Dict[str, List[str]] = {}
        for jid, rec in records.items():
            preview_rec = dict(rec)
            if not preview_rec.get("desc_plain"):
                preview_rec["desc_plain"] = d1_descs.get(jid) or clean_desc_plain(supa_preview_descs.get(jid, ""))
            v_info = apply_verdict_to_record(preview_rec, today_utc)
            after_verdicts[jid] = v_info["verdict"]
            after_reasons[jid] = v_info["verdict_reasons"]

        refresh_target_cnt = min(len(stale_verdict_candidates), max_verdict_refreshes) if allow_verdict_refresh else 0
        dedupe_deletes = [jid for jid in to_delete if jid in raw_live_ids]
        net_growth_rows = len(records) - len(existing_map)
        net_growth_pct = (net_growth_rows / len(existing_map) * 100.0) if existing_map else 0.0
        est_writes = {
            "content_upserts": min(len(changed_upserts), max_upserts),
            "narrow_verdict_updates": refresh_target_cnt,
            "deletes": len(to_delete),
            "dedupe_deletes": len(dedupe_deletes),
            "summary_meta": 1,
        }
        print_dry_run_verdict_report(records, existing_verdict, after_verdicts, after_reasons, est_writes, today_utc)
        print(
            f"Dry-run delta summary: existing={len(existing_map)}, prepared={len(records)}, "
            f"net_growth={net_growth_rows:+d} ({net_growth_pct:+.2f}%), "
            f"total_deletes={len(to_delete)}, dedupe_deletes={len(dedupe_deletes)}"
        )
        gate_failures: List[str] = []
        if max_sibling_growth_pct is not None and existing_map and net_growth_pct > max_sibling_growth_pct:
            gate_failures.append(f"net_growth_pct {net_growth_pct:.2f}% > {max_sibling_growth_pct:.2f}%")
        if max_sibling_growth_rows is not None and net_growth_rows > max_sibling_growth_rows:
            gate_failures.append(f"net_growth_rows {net_growth_rows} > {max_sibling_growth_rows}")
        if max_dedupe_deletes is not None and len(dedupe_deletes) > max_dedupe_deletes:
            gate_failures.append(f"dedupe_deletes {len(dedupe_deletes)} > {max_dedupe_deletes}")
        return {
            "dry_run": True,
            "before_counts": dict(Counter(existing_verdict.get(jid, "unindexed") for jid in records)),
            "after_counts": dict(Counter(after_verdicts.values())),
            "estimated_writes": est_writes,
            "dedupe_deletes": len(dedupe_deletes),
            "net_growth_rows": net_growth_rows,
            "net_growth_pct": round(net_growth_pct, 2),
            "gate_failures": gate_failures,
        }

    # 1. Delete stale / expired rows in batches of 80 (AFTER DELETE trigger archives stubs automatically)
    for i in range(0, len(to_delete), 80):
        chunk = to_delete[i : i + 80]
        in_list = ",".join(sql_str(jid) for jid in chunk)
        d1.query(f"DELETE FROM jobs WHERE id IN ({in_list})")

    try:
        d1.query("DELETE FROM expired_job_stubs WHERE expired_at < unixepoch() - (90 * 86400)")
    except Exception:
        pass

    # 2. Fetch descriptions from Supabase ONLY for new/content-changed rows & empty-JD backfill checks
    to_upsert = list(changed_upserts)
    fetch_ids = [r["id"] for r in changed_upserts if not r.get("desc_plain")] + [r["id"] for r in backfill_candidates]
    if fetch_ids and desc_fetcher:
        print(
            f"5/5 Fetching descriptions for {len(changed_upserts)} new/changed jobs "
            f"+ checking {len(backfill_candidates)} empty-JD D1 rows..."
        )
        desc_map = desc_fetcher(fetch_ids)
        for rec in changed_upserts:
            if not rec.get("desc_plain"):
                rec["desc_plain"] = clean_desc_plain(desc_map.get(rec["id"], ""))

        backfilled = 0
        backfill_id_set: set[str] = set()
        for rec in backfill_candidates:
            cleaned = clean_desc_plain(desc_map.get(rec["id"], ""))
            old_len = existing_desc_len.get(rec["id"], 0)
            if len(cleaned) >= 80 and len(cleaned) > old_len + 40:
                rec["desc_plain"] = cleaned
                to_upsert.append(rec)
                backfill_id_set.add(rec["id"])
                backfilled += 1
        if backfill_candidates:
            print(f"    Empty-JD backfill: {backfilled}/{len(backfill_candidates)} updated in D1.")
        stale_verdict_candidates = [r for r in stale_verdict_candidates if r["id"] not in backfill_id_set]

    for rec in to_upsert:
        apply_verdict_to_record(rec, today_utc)

    unprocessed_upserts = 0
    if len(to_upsert) > max_upserts:
        unprocessed_upserts = len(to_upsert) - max_upserts
        print(f"    Capping content upserts to --max-upserts={max_upserts} ({unprocessed_upserts} deferred to next run)")
        to_upsert = to_upsert[:max_upserts]

    upserted_ids: set[str] = set()
    if to_upsert:
        bs = max(1, min(50, batch_size))
        done = 0
        for i in range(0, len(to_upsert), bs):
            chunk = to_upsert[i : i + bs]
            d1.query(build_upsert_batch_sql(chunk))
            for r in chunk:
                upserted_ids.add(r["id"])
                existing_verdict[r["id"]] = r["verdict"]
                existing_verdict_version[r["id"]] = r["verdict_version"]
                existing_in_uk_only[r["id"]] = r["in_uk_only"]
            done += len(chunk)
            if done % 500 == 0 or done == len(to_upsert):
                print(f"    Upserted {done}/{len(to_upsert)} content-changed jobs to D1 ({time.time() - t0:.1f}s)")

    # 3. Narrow verdict refresh for content-unchanged rows with stale verdict_version (0 Supabase egress, 0 FTS writes!)
    narrow_refreshed = 0
    if allow_verdict_refresh and stale_verdict_candidates:
        target_stale = stale_verdict_candidates[:max_verdict_refreshes]
        print(
            f"    Refreshing verdicts for {len(target_stale)}/{len(stale_verdict_candidates)} stale-version D1 rows "
            "(reading desc_plain from D1, 0 Supabase egress, 0 FTS writes)..."
        )
        d1_descs = fetch_d1_descriptions_by_ids(d1, [r["id"] for r in target_stale])
        for rec in target_stale:
            rec["desc_plain"] = d1_descs.get(rec["id"], "")
            apply_verdict_to_record(rec, today_utc)

        narrow_bs = 40
        for i in range(0, len(target_stale), narrow_bs):
            chunk = target_stale[i : i + narrow_bs]
            d1.query(build_narrow_verdict_update_batch_sql(chunk))
            for r in chunk:
                existing_verdict[r["id"]] = r["verdict"]
                existing_verdict_version[r["id"]] = r["verdict_version"]
                existing_in_uk_only[r["id"]] = r["in_uk_only"]
            narrow_refreshed += len(chunk)
            if narrow_refreshed % 1000 == 0 or narrow_refreshed == len(target_stale):
                print(f"    Refreshed {narrow_refreshed}/{len(target_stale)} narrow verdict rows ({time.time() - t0:.1f}s)")

    # Propagate persisted D1 verdict to untouched rows
    remaining_stale = 0
    for jid, rec in records.items():
        if jid not in upserted_ids and existing_verdict_version.get(jid) != target_verdict_version:
            remaining_stale += 1
        if jid in existing_verdict:
            rec["verdict"] = existing_verdict[jid]
            rec["sponsorship_confirmed"] = 1 if existing_verdict[jid] == "confirmed" else 0
            rec["in_uk_only"] = existing_in_uk_only.get(jid, rec.get("in_uk_only", 0))

    # CRITICAL: stamp uk_summary.verdict_version ONLY when 0 live rows remain on an older verdict_version!
    summary_verdict_version = target_verdict_version if (remaining_stale == 0 and unprocessed_upserts == 0) else ""

    all_recs = [r for r in records.values() if r.get("verdict") != "ruled_out"]
    broad_recs = [r for r in all_recs if r.get("is_uk_broad")]
    ruled_out_cnt = len(records) - len(all_recs)
    summary_payload = {
        "day": today_utc,
        "verdict_version": summary_verdict_version,
        "stale_verdict_rows": remaining_stale + unprocessed_upserts,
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

    print(
        f"D1 sync complete: {len(all_recs)} live UK jobs (verdict_version='{summary_verdict_version or 'IN_PROGRESS'}', "
        f"remaining_stale={remaining_stale + unprocessed_upserts}) in {time.time() - t0:.1f}s."
    )
    return {
        "dry_run": False,
        "upserted": len(upserted_ids),
        "narrow_refreshed": narrow_refreshed,
        "deleted": len(to_delete),
        "remaining_stale": remaining_stale + unprocessed_upserts,
        "summary_verdict_version": summary_verdict_version,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Delta-sync UK sponsored jobs from Supabase to Cloudflare D1.")
    parser.add_argument("--dry-run", action="store_true", help="Preview before/after verdict counts & transitions without modifying D1.")
    parser.add_argument("--full", action="store_true", help="Force content upsert all live UK rows.")
    parser.add_argument("--allow-verdict-refresh", action="store_true", help="Refresh content-unchanged rows with stale verdict_version via narrow D1 UPDATE.")
    parser.add_argument("--as-of", type=str, default="", help="Override YYYY-MM-DD policy date (e.g. 2027-01-01 for TSL dry-run preview).")
    parser.add_argument("--batch-size", type=int, default=25, help="Rows per D1 content upsert batch (default: 25).")
    parser.add_argument("--max-upserts", type=int, default=25000, help="Safety cap on content upserts per run.")
    parser.add_argument("--max-verdict-refreshes", type=int, default=25000, help="Safety cap on narrow verdict refreshes per run (default: 25000).")
    parser.add_argument("--max-sibling-growth-pct", type=float, default=None, help="Dry-run gate: fail non-zero if net row growth %% exceeds this threshold.")
    parser.add_argument("--max-sibling-growth-rows", type=int, default=None, help="Dry-run gate: fail non-zero if net row growth exceeds this row count.")
    parser.add_argument("--max-dedupe-deletes", type=int, default=None, help="Dry-run gate: fail non-zero if dedupe-caused deletes exceed this count.")
    args = parser.parse_args()

    supa_url = os.getenv("SUPABASE_URL", "").strip()
    supa_key = os.getenv("SUPABASE_KEY", "").strip()
    cf_account = os.getenv("CF_ACCOUNT_ID", "").strip()
    cf_token = os.getenv("CF_API_TOKEN", "").strip()
    cf_db_id = os.getenv("CF_D1_DATABASE_ID", "").strip()
    env_allow_refresh = os.getenv("ALLOW_D1_VERDICT_REFRESH", "0").strip().lower() in ("1", "true", "yes")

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

    print("1/5 Fetching lightweight job metadata from Supabase (no descriptions yet)...")
    raw_rows = fetch_all_supabase_metadata(supa_url, supa_key)
    d1 = D1Client(cf_account, cf_token, cf_db_id)

    result = run_sync(
        d1,
        raw_rows,
        lambda ids: fetch_supabase_descriptions_by_ids(supa_url, supa_key, ids),
        as_of=args.as_of,
        dry_run=args.dry_run,
        full=args.full,
        allow_verdict_refresh=bool(args.allow_verdict_refresh or env_allow_refresh),
        batch_size=args.batch_size,
        max_upserts=args.max_upserts,
        max_verdict_refreshes=args.max_verdict_refreshes,
        max_sibling_growth_pct=args.max_sibling_growth_pct,
        max_sibling_growth_rows=args.max_sibling_growth_rows,
        max_dedupe_deletes=args.max_dedupe_deletes,
    )
    if args.dry_run and result.get("gate_failures"):
        print(f"DRY-RUN GATE FAILED: {'; '.join(result['gate_failures'])}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
