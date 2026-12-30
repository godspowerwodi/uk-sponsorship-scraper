"""Remembers what past runs learned, so each run only does useful work.

Two things are remembered:
  job_sources    which company boards exist, and when each was last read completely
  rejected_jobs  adverts already read and turned down, with the reason

Supabase is used when SUPABASE_URL and SUPABASE_KEY are set. Without them the store
lives in memory, so local runs and tests still work.
"""
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urlsplit

from .sponsorship_filter import get_verdict_rules_version

REJECTION_RULES_VERSION_PREFIX = "2026-12-29"


def current_rejection_rules_version() -> str:
    """Dynamic rules version tied to the active UK immigration rule epoch."""
    try:
        return f"{REJECTION_RULES_VERSION_PREFIX}-{get_verdict_rules_version()}"
    except Exception:
        return f"{REJECTION_RULES_VERSION_PREFIX}-v7:pre2027"


# Default snapshot exported for backwards compatibility; runtime code calls current_rejection_rules_version().
REJECTION_RULES_VERSION = current_rejection_rules_version()
REJECTION_DAYS = 7
MISSES_BEFORE_DROPPING = 3
REPROBE_MISSING_DAYS = 30
REPROBE_MISSING_LIMIT = 200
PAGE = 1000

# Closed set of reasons allowed in rejected_jobs. Never cache licence misses or transient errors.
ALLOWED_REJECTION_REASONS = frozenset({
    "advert refuses sponsorship",
    "application form refuses sponsorship",
    "job title not eligible",
    "not in the UK",
})

NOW = lambda: datetime.now(timezone.utc)

_BOARD_URL = [
    ("greenhouse", re.compile(r"boards-api\.greenhouse\.io/v1/boards/([^/?]+)/jobs(?:\?|$)", re.I)),
    ("lever", re.compile(r"api\.lever\.co/v0/postings/([^/?]+)", re.I)),
    ("ashby", re.compile(r"api\.ashbyhq\.com/posting-api/job-board/([^/?]+)", re.I)),
    ("smartrecruiters", re.compile(r"api\.smartrecruiters\.com/v1/companies/([^/?]+)/postings\?", re.I)),
    ("rippling", re.compile(r"rippling\.com/[^?]*?/board/([^/?]+)/jobs(?:\?|$)", re.I)),
]

_JOB_URL = [
    ("workday", re.compile(r"^https?://([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)\.(wd\d+)\.myworkdayjobs\.com/([a-z0-9][a-z0-9._-]*)/", re.I), "{0}|{1}|{2}"),
    ("workable", re.compile(r"^https?://apply\.workable\.com/([a-z0-9][a-z0-9._-]*)/j/", re.I), "{0}"),
    ("teamtailor", re.compile(r"^https?://([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.teamtailor\.com)/jobs/", re.I), "{0}"),
    ("oracle", re.compile(r"^https?://([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.oraclecloud\.com)/hcmUI/CandidateExperience/[a-z0-9_-]+/sites/([a-z0-9][a-z0-9._-]*)/job/", re.I), "{0}|{1}"),
    ("greenhouse", re.compile(r"^https?://(?:boards|job-boards(?:\.eu)?)\.greenhouse\.io/([a-z0-9][a-z0-9._-]*)/jobs/", re.I), "{0}"),
    ("lever", re.compile(r"^https?://jobs(?:\.eu)?\.lever\.co/([a-z0-9][a-z0-9._-]*)/", re.I), "{0}"),
    ("ashby", re.compile(r"^https?://jobs\.ashbyhq\.com/([a-z0-9][a-z0-9._-]*)/", re.I), "{0}"),
    ("smartrecruiters", re.compile(r"^https?://jobs\.smartrecruiters\.com/([a-z0-9][a-z0-9._-]*)/", re.I), "{0}"),
    ("rippling", re.compile(r"^https?://ats\.rippling\.com/([a-z0-9][a-z0-9._-]*)/jobs/", re.I), "{0}"),
]

_PORTAL_URL_DOMAINS = (
    "jobs.scot.nhs.uk",
    "jobs.ac.uk",
    "jobs.justice.gov.uk",
    "careers.dwp.gov.uk",
    "teaching-vacancies.service.gov.uk",
)


def board_from_job_url(url: str) -> Optional[Tuple[str, str]]:
    """Which board or portal a stored job came from (strict host/slug parsing; rejects '#', '@', ':', whitespace)."""
    u = (url or "").strip()
    if not u or any(ch in u for ch in (" ", "\t", "\r", "\n", "\\")):
        return None
    for platform, pattern, shape in _JOB_URL:
        m = pattern.match(u)
        if m:
            return platform, shape.format(*m.groups()).lower()
    parsed = urlsplit(u)
    host = (parsed.hostname or "").lower()
    if not host or "@" in (parsed.netloc or "") or parsed.scheme.lower() not in ("http", "https"):
        return None
    for domain in _PORTAL_URL_DOMAINS:
        if host == domain or host.endswith(f".{domain}"):
            return "portal", domain
    if host == "jobs.nhs.uk" or host.endswith(".jobs.nhs.uk"):
        return "tracjobs", "nhs_england"
    return None


def board_from_url(url: str) -> Optional[Tuple[str, str]]:
    """The platform and board a listing request was for, or None for any other request."""
    for platform, pattern in _BOARD_URL:
        m = pattern.search(url or "")
        if m:
            return platform, m.group(1).lower()
    return None


class SourceStore:
    def __init__(self, client=None):
        self.client = client
        self.sources: Dict[Tuple[str, str], Dict] = {}
        self.rejected: Dict[str, Dict] = {}
        self._dirty_sources: Set[Tuple[str, str]] = set()
        self._new_discovery_keys: Set[Tuple[str, str]] = set()
        self._reprobe_updates: Set[Tuple[str, str]] = set()
        self._seeded_keys: Set[Tuple[str, str]] = set()
        self._dirty_rejected: Set[str] = set()
        # platform -> [requests answered, requests refused or failed] for this run
        self.health: Dict[str, List[int]] = {}
        self.usable = True

    # ---- loading and saving ------------------------------------------------
    @classmethod
    def open(cls) -> "SourceStore":
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY")
        if not url or not key:
            return cls()
        try:
            from supabase import create_client
            store = cls(create_client(url, key))
            store.load()
            return store
        except Exception as e:
            print(f"[Source Store] Not available ({e}). Run 1-migration.sql. Using the old full scan this time.")
            store = cls()
            store.usable = False
            return store

    def _read_job_sources_all(self) -> Iterable[Dict]:
        offset = 0
        while True:
            rows = (
                self.client.table("job_sources")
                .select("platform,slug,status,uk_jobs,last_ok_at,last_checked_at,extra")
                .order("platform")
                .order("slug")
                .range(offset, offset + PAGE - 1)
                .execute()
                .data
                or []
            )
            yield from rows
            if len(rows) < PAGE:
                return
            offset += PAGE

    def _read_rejected_all(self, rules_version: str, cutoff_iso: str) -> Iterable[Dict]:
        offset = 0
        while True:
            rows = (
                self.client.table("rejected_jobs")
                .select("job_id,url,reason,rules_version,checked_at")
                .eq("rules_version", rules_version)
                .gt("checked_at", cutoff_iso)
                .order("job_id")
                .range(offset, offset + PAGE - 1)
                .execute()
                .data
                or []
            )
            yield from rows
            if len(rows) < PAGE:
                return
            offset += PAGE

    def load(self) -> None:
        rules_ver = current_rejection_rules_version()
        cutoff = NOW() - timedelta(days=REJECTION_DAYS)
        cutoff_iso = cutoff.isoformat()
        loaded_sources: Dict[Tuple[str, str], Dict] = {}
        loaded_rejected: Dict[str, Dict] = {}
        try:
            for row in self._read_job_sources_all():
                loaded_sources[(row["platform"], row["slug"])] = row
            for row in self._read_rejected_all(rules_ver, cutoff_iso):
                if (
                    row.get("rules_version") == rules_ver
                    and row.get("reason") in ALLOWED_REJECTION_REASONS
                    and _when(row.get("checked_at")) >= cutoff
                ):
                    loaded_rejected[row["job_id"]] = row
        except Exception:
            self.sources.clear()
            self.rejected.clear()
            self.usable = False
            raise
        self.sources = loaded_sources
        self.rejected = loaded_rejected
        self.usable = True
        print(f"[Source Store] {len(self.sources)} boards and {len(self.rejected)} turned-down jobs remembered.")

    def save(self, discovery_mode: bool = False) -> None:
        if not self.client:
            return
        if discovery_mode:
            new_rows = [
                self.sources[k]
                for k in self._new_discovery_keys
                if k in self.sources and not k[0].startswith("_")
            ]
            cursor_rows = [
                self.sources[k]
                for k in self._dirty_sources
                if k in self.sources and k[0].startswith("_")
            ]
            for i in range(0, len(new_rows), 500):
                try:
                    self.client.table("job_sources").upsert(
                        new_rows[i:i + 500],
                        on_conflict="platform,slug",
                        ignore_duplicates=True,
                        returning="minimal",
                    ).execute()
                except TypeError:
                    # Fallback if a mock/client lacks ignore_duplicates keyword
                    self.client.table("job_sources").upsert(
                        new_rows[i:i + 500],
                        on_conflict="platform,slug",
                        returning="minimal",
                    ).execute()
                except Exception as e:
                    print(f"[Source Store] Could not save new discovery boards: {e}")
                    break
            for k in list(self._reprobe_updates):
                row = self.sources.get(k)
                if not row:
                    continue
                try:
                    payload = {
                        "status": row["status"],
                        "uk_jobs": row.get("uk_jobs", 0),
                        "last_ok_at": row.get("last_ok_at"),
                        "last_checked_at": row.get("last_checked_at"),
                        "extra": row.get("extra") or {},
                    }
                    (
                        self.client.table("job_sources")
                        .update(payload, returning="minimal")
                        .eq("platform", k[0])
                        .eq("slug", k[1])
                        .eq("status", "missing")
                        .execute()
                    )
                except Exception as e:
                    print(f"[Source Store] Could not update re-probed board {k}: {e}")
            for i in range(0, len(cursor_rows), 500):
                try:
                    self.client.table("job_sources").upsert(
                        cursor_rows[i:i + 500],
                        on_conflict="platform,slug",
                        returning="minimal",
                    ).execute()
                except Exception as e:
                    print(f"[Source Store] Could not save discovery cursors: {e}")
                    break
            self._dirty_sources.clear()
            self._new_discovery_keys.clear()
            self._reprobe_updates.clear()
            return

        for table, rows, conflict in (
            ("job_sources", [self.sources[k] for k in self._dirty_sources if k in self.sources], "platform,slug"),
            ("rejected_jobs", [self.rejected[k] for k in self._dirty_rejected if k in self.rejected], "job_id"),
        ):
            for i in range(0, len(rows), 500):
                try:
                    self.client.table(table).upsert(
                        rows[i:i + 500],
                        on_conflict=conflict,
                        returning="minimal",
                    ).execute()
                except Exception as e:
                    print(f"[Source Store] Could not save {table}: {e}")
                    break
        try:
            old = (NOW() - timedelta(days=REJECTION_DAYS)).isoformat()
            self.client.table("rejected_jobs").delete(returning="minimal").lt("checked_at", old).execute()
        except Exception as e:
            print(f"[Source Store] Could not tidy rejected_jobs: {e}")
        self._dirty_sources.clear()
        self._new_discovery_keys.clear()
        self._reprobe_updates.clear()
        self._dirty_rejected.clear()

    # ---- metadata helpers ----------------------------------------------------
    def get_meta(self, slug: str) -> Dict:
        return dict((self.sources.get(("_meta", slug)) or {}).get("extra") or {})

    def set_meta(self, slug: str, extra: Dict) -> None:
        key = ("_meta", slug)
        now_iso = NOW().isoformat()
        merged = {**self.get_meta(slug), **(extra or {})}
        self.sources[key] = {
            "platform": "_meta",
            "slug": slug,
            "status": "active",
            "uk_jobs": 0,
            "last_ok_at": now_iso,
            "last_checked_at": now_iso,
            "extra": merged,
        }
        self._dirty_sources.add(key)

    def register_seeded(self, platform: str, slug: str) -> None:
        """Mark a pre-cutover board that has live rows in public.jobs so 404s are tracked toward 'missing'."""
        if platform and slug and not platform.startswith("_"):
            self._seeded_keys.add((platform, slug))

    # ---- boards --------------------------------------------------------------
    def note_board(
        self,
        platform: str,
        slug: str,
        status: int,
        uk_jobs: Optional[int] = None,
        extra: Optional[Dict] = None,
        count: bool = True,
        complete: bool = True,
        discovery: bool = False,
        reprobe: bool = False,
        seeded: bool = False,
    ) -> None:
        """Record the outcome of one completed board listing attempt.

        last_ok_at advances ONLY when status == 200, complete is True, and a drop
        from uk_jobs > 0 to 0 has been confirmed across two consecutive valid reads.
        """
        ok = status == 200
        refused = status in (0, 401, 403, 429) or status >= 500
        if count and not platform.startswith("_"):
            h = self.health.setdefault(platform, [0, 0])
            h[1 if refused else 0] += 1
        key = (platform, slug)
        existed = key in self.sources
        row = self.sources.get(key)
        if row is None:
            is_seeded_404 = (status in (404, 410)) and (seeded or key in self._seeded_keys)
            if uk_jobs is None and not extra and not is_seeded_404:
                return
            row = {
                "platform": platform,
                "slug": slug,
                "status": "new",
                "uk_jobs": 0,
                "last_ok_at": None,
                "extra": {},
            }
        now_iso = NOW().isoformat()
        row["last_checked_at"] = now_iso
        row_extra = dict(row.get("extra") or {})

        if ok and complete:
            prev_uk = int(row.get("uk_jobs") or 0)
            is_first_zero = (
                uk_jobs is not None
                and uk_jobs == 0
                and prev_uk > 0
                and (
                    int(row_extra.get("zero_streak") or 0) < 1
                    or now_iso <= str(row_extra.get("first_zero_at") or "")
                )
            )
            if is_first_zero:
                # Two-consecutive-zero-reads guard: do NOT advance last_ok_at on first zero.
                row_extra["zero_streak"] = 1
                if not row_extra.get("first_zero_at"):
                    row_extra["first_zero_at"] = now_iso
                row_extra.pop("misses", None)
            else:
                old_last_ok = row.get("last_ok_at")
                if old_last_ok and _when(now_iso) > _when(old_last_ok):
                    row_extra["prev_ok_at"] = old_last_ok
                row["last_ok_at"] = now_iso
                row["status"] = "active"
                if uk_jobs is not None:
                    row["uk_jobs"] = uk_jobs
                row_extra.pop("misses", None)
                row_extra.pop("zero_streak", None)
                row_extra.pop("first_zero_at", None)
                row_extra.pop("capped", None)
        elif ok and not complete:
            # Partial / capped / narrower-mode read: do NOT advance last_ok_at.
            row_extra.pop("misses", None)
            if uk_jobs is not None and uk_jobs > 0:
                row["uk_jobs"] = uk_jobs
                if row.get("status") == "new":
                    row["status"] = "active"
        elif status in (404, 410):
            misses = int(row_extra.get("misses") or 0) + 1
            row_extra["misses"] = misses
            if misses >= MISSES_BEFORE_DROPPING:
                row["status"] = "missing"
        # A refusal (0/401/403/429/5xx) never changes board status or last_ok_at.

        if extra:
            for ek, ev in extra.items():
                if ev is None:
                    row_extra.pop(ek, None)
                else:
                    row_extra[ek] = ev

        row["extra"] = row_extra
        self.sources[key] = row
        self._dirty_sources.add(key)
        if discovery and not existed:
            self._new_discovery_keys.add(key)
        if reprobe:
            self._reprobe_updates.add(key)

    def get(self, platform: str, slug: str) -> Dict:
        return self.sources.get((platform, slug)) or {}

    def read_since(self, platform: str, slug: str, moment) -> bool:
        """True when this board was read in full after `moment`."""
        last_ok = _when(self.get(platform, slug).get("last_ok_at"))
        return last_ok.year > 1970 and last_ok > _when(moment)

    def read_twice_since(self, platform: str, slug: str, moment) -> bool:
        """True ONLY when TWO consecutive complete reads completed after `moment`."""
        row = self.get(platform, slug)
        last_ok = _when(row.get("last_ok_at"))
        prev_ok = _when((row.get("extra") or {}).get("prev_ok_at"))
        m = _when(moment)
        return (
            prev_ok.year > 1970
            and last_ok.year > 1970
            and prev_ok > m
            and last_ok > prev_ok
        )

    def is_missing(self, platform: str, slug: str) -> bool:
        return self.get(platform, slug).get("status") == "missing"

    def is_capped_recently(self, platform: str, slug: str, days: int = 7) -> bool:
        row = self.get(platform, slug)
        if not row:
            return False
        if not (row.get("extra") or {}).get("capped"):
            return False
        checked = _when(row.get("last_checked_at"))
        return checked.year > 1970 and checked >= (NOW() - timedelta(days=days))

    def known(self, platform: str) -> List[Dict]:
        if platform.startswith("_"):
            return []
        return [r for (p, _), r in self.sources.items() if p == platform and r.get("status") == "active"]

    def has_active_boards(self, platforms: Optional[Iterable[str]] = None) -> bool:
        allowed = set(platforms) if platforms is not None else None
        for (p, _), r in self.sources.items():
            if p.startswith("_"):
                continue
            if allowed is not None and p not in allowed:
                continue
            if r.get("status") == "active":
                return True
        return False

    def missing_reprobe_candidates(
        self,
        platforms: Iterable[str],
        limit: int = REPROBE_MISSING_LIMIT,
        days: int = REPROBE_MISSING_DAYS,
    ) -> List[Dict]:
        """Return up to `limit` 'missing' boards older than `days`, oldest last_checked_at first."""
        allowed = {p for p in platforms if not p.startswith("_")}
        cutoff = NOW() - timedelta(days=days)
        cands = [
            r
            for (p, _), r in self.sources.items()
            if p in allowed
            and r.get("status") == "missing"
            and _when(r.get("last_checked_at")) <= cutoff
        ]
        cands.sort(key=lambda r: (_when(r.get("last_checked_at")), r.get("platform", ""), r.get("slug", "")))
        return cands[:limit]

    def oldest_first(self, platform: str, slugs: Iterable[str]) -> List[str]:
        """Boards never read come first, then the one that has waited longest."""
        def key(s):
            row = self.sources.get((platform, s)) or {}
            return (_when(row.get("last_ok_at")), _when(row.get("last_checked_at")), s)
        return sorted(slugs, key=key)

    def next_slice(self, name: str, pool: Iterable[str], size: int) -> List[str]:
        """The next `size` names to try. The place is saved, so a missed run never skips names."""
        ordered = sorted(set(pool))
        if not ordered or size <= 0:
            return []
        key = ("_cursor", name)
        after = ((self.sources.get(key) or {}).get("extra") or {}).get("after", "")
        rest = [n for n in ordered if n > after] or ordered
        chosen = rest[:size]
        self.sources[key] = {
            "platform": "_cursor",
            "slug": name,
            "status": "new",
            "uk_jobs": 0,
            "last_ok_at": None,
            "last_checked_at": NOW().isoformat(),
            "extra": {"after": chosen[-1]},
        }
        self._dirty_sources.add(key)
        return chosen

    def unhealthy(self, share: float = 0.02) -> Set[str]:
        """Platforms that refused or failed enough requests that missing jobs prove nothing."""
        return {
            p
            for p, (good, bad) in self.health.items()
            if not p.startswith("_") and bad and bad / (good + bad) > share
        }

    # ---- turned-down jobs ------------------------------------------------------
    def reject(self, job_id: str, url: str, reason: str) -> None:
        if reason not in ALLOWED_REJECTION_REASONS:
            return
        if not job_id or not url:
            return
        self.rejected[job_id] = {
            "job_id": job_id,
            "url": url[:2000],
            "reason": reason,
            "rules_version": current_rejection_rules_version(),
            "checked_at": NOW().isoformat(),
        }
        self._dirty_rejected.add(job_id)

    def rejected_ids(self, url_part: str) -> Set[str]:
        part = url_part.lower()
        return {k for k, r in self.rejected.items() if part in (r.get("url") or "").lower()}


def _when(value) -> datetime:
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return datetime.fromtimestamp(0, timezone.utc)


_STORE: Optional[SourceStore] = None


def get_store() -> SourceStore:
    global _STORE
    if _STORE is None:
        _STORE = SourceStore.open()
    return _STORE


def set_store(store: Optional[SourceStore]) -> None:
    global _STORE
    _STORE = store


def make_trace_config(store: SourceStore):
    """Kept for backwards import compatibility; board status is now recorded post-parse inside each connector."""
    import aiohttp
    return aiohttp.TraceConfig()
