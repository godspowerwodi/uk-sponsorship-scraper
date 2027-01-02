import asyncio
import aiohttp
import os
import json
import random
import re
from collections import Counter
from datetime import timedelta
from typing import Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urlparse

from .config import Config, Profile, DiscordDestination, GistDestination, SqliteDestination, SupabaseDestination
from .uk_sponsors import (
    fetch_sponsors_and_generate_tenants,
    is_sponsored,
    match_sponsor,
    name_variants,
    PRIORITY_TENANTS,
    WORKABLE_PRIORITY_TENANTS,
    WORKDAY_BOARDS,
)
from .location_filter import (
    is_uk_location,
    _NON_UK_HOMONYM_RE,
    _US_STATE_CODE_RE,
    _BARE_US_CODE_RE,
    _FOREIGN_RE,
    _UK_COUNTRY_RE,
    _UK_CITY_REGION_RE,
    _UK_POSTCODE_RE,
    _COMMA_UK_HUB_RE,
    _WORK_MODE_PARENS_RE,
    _split_multi_locations,
    _strip_safe_uk_phrases_for_foreign,
    _is_comma_multi_hub_uk,
)
from .sponsorship_filter import (
    excludes_visa_sponsorship,
    excludes_visa_sponsorship_in_form,
    confirms_visa_sponsorship,
    extract_closing_date,
    parse_date_to_iso,
    is_ineligible_skilled_worker_title,
)
from .db_cache import (
    FEED_BOARDS,
    get_existing_job_ids_with_desc,
    get_job_id_from_url,
    get_stored_jobs_index,
    reset_prefetch_failure,
)
from .licence_gate import set_sponsors
from .source_store import NOW, board_from_job_url, get_store, make_trace_config, _when
from ..ats import (
    TENANT_SCRAPERS,
    CENTRALIZED_SCRAPERS,
    fetch_workable,
    fetch_workday_boards,
    fetch_teamtailor,
    fetch_oracle,
    set_existing_smartrecruiters_ids,
    set_existing_rippling_ids,
)
from ..ats.smartrecruiters import list_smartrecruiters_board, fetch_smartrecruiters_details
from ..ats.rippling import list_rippling_board, fetch_rippling_details
from ..ats.workable import list_workable_board, screen_workable_jobs
from ..ats.oracle import list_oracle_board, fetch_oracle_details
from ..ats.adzuna_api import extract_adzuna_ad_id
from ..ats._polite import USER_AGENT
from ..destinations import send_to_discord, send_to_gist, send_to_sqlite, send_to_supabase
from ..destinations.supabase import PLACEHOLDER_COMPANY_NAMES, COMPANY_PLATFORMS

# ==============================================================================
# Constants & Rotating Re-Read Budget
# ==============================================================================

REREAD_INTERVAL_DAYS = 28
REREAD_RETRY_COOLDOWN_HOURS = 24
REREAD_PER_PLATFORM_CAP = 30
REREAD_MAX_PER_RUN = 300  # 10 cached platforms x 30 -> zero cross-platform squeeze
REREAD_BACKLOG_WARN_PER_PLATFORM = 840  # 30/run x 4 runs/day x 7 days

WORKABLE_MAX_TENANTS = 150

REMEMBER_REJECTED = (
    "jobs.nhs.uk", "jobs.scot.nhs.uk", "jobs.ac.uk", "jobs.justice.gov.uk",
    "teaching-vacancies.service.gov.uk", "reed.co.uk", "apply.workable.com",
    "myworkdayjobs.com", "oraclecloud.com", "jobs.smartrecruiters.com", "rippling.com",
)

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(limited|ltd|plc|llp|inc|corp|corporation|group|holdings|uk|u\.k\.|nhs\s+foundation\s+trust|nhs\s+trust)\b",
    re.IGNORECASE,
)

# ==============================================================================
# D1-Safe UK Location Normalisation & 4-Step Foreign Relocation Check (Rev 28)
# ==============================================================================

_UK_PORTAL_DOMAINS = (
    "jobs.nhs.uk",
    "jobs.scot.nhs.uk",
    "jobs.ac.uk",
    "jobs.justice.gov.uk",
    "careers.dwp.gov.uk",
    "civilservicejobs.service.gov.uk",
    "teaching-vacancies.service.gov.uk",
)

# Exact mirror of scripts/sync_d1.py UK_LOC_RE / UK_POSTCODE_RE / ORG_GROUP_TAG_RE (parity-tested!)
_D1_UK_LOC_RE = re.compile(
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
    re.IGNORECASE,
)
_D1_UK_POSTCODE_RE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE)
_D1_ORG_GROUP_TAG_RE = re.compile(
    r"(?:[;|/]\s*|\(\s*)(?:group|team|hub|hq|headquarters|division|department|org|reporting\s+to)\s*[-–—:]\s*[^;|/)]+\)?",
    re.IGNORECASE,
)

# Explicit module constant for Step 4 UK towns / neutral work modes (zero foreign signal)
_EXTRA_KNOWN_UK_TOWNS = frozenset({
    "harwell", "frimley", "borehamwood", "filton", "alderley park",
    "porton down", "babraham", "granta park", "stevenage", "welwyn garden city",
    "hatfield", "bracknell", "farnborough", "cramlington", "didcot", "abingdon",
})
_NEUTRAL_WORK_MODES_RE = re.compile(
    r"^(?:hybrid|remote|on[\s-]?site|multiple\s+locations|\d+\s+locations?)$",
    re.IGNORECASE,
)

# Full US states excluding bare 'washington' (handled contextually so 'Washington, Tyne and Wear' passes!)
_FULL_US_STATE_RE = re.compile(
    r"\b(?:alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|"
    r"georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|"
    r"massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|"
    r"new\s+hampshire|new\s+jersey|new\s+mexico|new\s+york|north\s+carolina|north\s+dakota|"
    r"ohio|oklahoma|oregon|pennsylvania|rhode\s+island|south\s+carolina|south\s+dakota|"
    r"tennessee|texas|utah|vermont|virginia|washington\s+(?:state|d\.?c\.?)|west\s+virginia|"
    r"wisconsin|wyoming|district\s+of\s+columbia)\b",
    re.IGNORECASE,
)
_BARE_WASHINGTON_RE = re.compile(r"\bwashington\b", re.IGNORECASE)

# Explicit closed foreign countries/major foreign cities for Step 2 (NEVER matches EMEA, Global, bare Boston, or lowercase English 'us'!)
_EXPLICIT_FOREIGN_RE = re.compile(
    r"\b(?:united\s+states|u\.s\.a\.?|usa|canada|germany|france|netherlands|holland|"
    r"spain|italy|poland|sweden|norway|denmark|finland|switzerland|austria|belgium|portugal|"
    r"ireland|republic\s+of\s+ireland|australia|new\s+zealand|singapore|india|japan|china|"
    r"hong\s+kong|south\s+korea|brazil|mexico|argentina|south\s+africa|uae|dubai|israel|"
    r"berlin|munich|frankfurt|hamburg|paris|lyon|amsterdam|rotterdam|madrid|barcelona|"
    r"milan|rome|warsaw|krakow|stockholm|oslo|copenhagen|helsinki|zurich|geneva|vienna|"
    r"brussels|lisbon|dublin|cork|galway|sydney|melbourne|brisbane|auckland|tokyo|seoul|"
    r"bengaluru|bangalore|mumbai|hyderabad|delhi|toronto|vancouver|montreal|ottawa|calgary|"
    r"san\s+francisco|los\s+angeles|seattle|chicago|austin|denver|atlanta|miami|philadelphia|"
    r"dallas|houston|phoenix|san\s+diego|san\s+jose|raleigh|tulsa|palo\s+alto|mountain\s+view|"
    r"manhattan|brooklyn)\b",
    re.IGNORECASE,
)
_BARE_US_RE = re.compile(r"(?:^|[\s,\-/|(])(?:usa|u\.s\.a\.?)(?=$|[\s,\-/|)])", re.IGNORECASE)


def _strip_org_group_tags(location: str) -> str:
    raw = str(location or "").strip()
    if not raw:
        return ""
    cleaned = _D1_ORG_GROUP_TAG_RE.sub("", re.sub(r"\s+", " ", raw).strip())
    return cleaned.strip(" ;|/-–—")


def _passes_d1_uk_check(location: str, url: str = "", company: str = "") -> bool:
    """Exact parity mirror of scripts/sync_d1.py::is_uk_job()."""
    u = str(url or "").lower()
    if any(d in u for d in _UK_PORTAL_DOMAINS):
        return True
    comp = str(company or "").lower()
    if re.search(r"\bnhs\b", comp):
        return True
    loc = _strip_org_group_tags(location)
    if not loc:
        return False
    loc_for_uk = re.sub(r"\b(?:new\s+south\s+wales|new\s+england|new\s+york)\b", "", loc, flags=re.IGNORECASE)
    return bool(_D1_UK_LOC_RE.search(loc_for_uk) or _D1_UK_POSTCODE_RE.search(loc_for_uk))


def _has_us_washington_signal(text: str) -> bool:
    """True when 'Washington' appears WITHOUT a UK marker ('Washington, Tyne and Wear' -> False)."""
    if not _BARE_WASHINGTON_RE.search(text or ""):
        return False
    return not (
        _UK_COUNTRY_RE.search(text)
        or _UK_POSTCODE_RE.search(text)
        or _UK_CITY_REGION_RE.search(text)
    )


def _segment_has_foreign_veto(seg: str) -> bool:
    """Foreign veto protecting Step 1 against US/CA homonyms while letting explicit UK markers/postcodes win."""
    s = (seg or "").strip()
    if not s:
        return False
    if _is_comma_multi_hub_uk(s):
        return False
    uk_view = _NON_UK_HOMONYM_RE.sub("", s)
    if _UK_COUNTRY_RE.search(uk_view) or _UK_POSTCODE_RE.search(uk_view):
        return False
    s_foreign = _strip_safe_uk_phrases_for_foreign(s)
    if _NON_UK_HOMONYM_RE.search(s):
        return True
    if _US_STATE_CODE_RE.search(s):
        return True
    if _FULL_US_STATE_RE.search(s_foreign) or _has_us_washington_signal(s):
        return True
    if _BARE_US_RE.search(s_foreign) or _BARE_US_CODE_RE.search(s_foreign):
        return True
    if "," in s:
        tail = _strip_safe_uk_phrases_for_foreign(s.rsplit(",", 1)[-1].strip())
        if tail and (_FOREIGN_RE.search(tail) or _EXPLICIT_FOREIGN_RE.search(tail) or _FULL_US_STATE_RE.search(tail)):
            return True
    return False


def _segment_is_safe_uk(seg: str, url: str = "", company: str = "") -> bool:
    """True when a single location segment is unambiguously UK (veto runs BEFORE is_uk_location!)."""
    s = (seg or "").strip()
    if not s:
        return False
    if _segment_has_foreign_veto(s):
        return False
    if is_uk_location(s):
        return True
    if _passes_d1_uk_check(s, "", company):
        return True
    return False


def _normalize_stored_location_for_d1(
    new_loc: str,
    stored_loc: str,
    url: str = "",
    company: str = "",
) -> Tuple[Optional[str], bool]:
    """4-step D1-safe location & foreign-relocation rule for stored UK jobs.

    Invariant: ANY location accepted by is_uk_location() on insert MUST survive Step 1
    (never classified as foreign relocation on the next run).
    Returns: (final_location_or_None, is_explicit_foreign_relocation).
    """
    fallback_loc = (stored_loc or "").strip() or "United Kingdom"

    # Pre-Step 0a: empty guard BEFORE any portal shortcut
    if not (new_loc or "").strip():
        return fallback_loc, False

    # Pre-Step 0b: strip ORG_GROUP_TAG_RE ONCE before Step 1 + post-strip empty check
    cleaned_loc = _strip_org_group_tags(new_loc)
    if not cleaned_loc:
        return fallback_loc, False

    u_low = (url or "").lower()
    is_uk_portal = any(d in u_low for d in _UK_PORTAL_DOMAINS)

    # Step 1: UK-only portal, unified is_uk_location() parity, OR any safe UK segment
    segments = _split_multi_locations(cleaned_loc)
    any_safe_uk_seg = any(_segment_is_safe_uk(seg, url, company) for seg in segments)
    whole_safe_uk = is_uk_location(cleaned_loc, url=url, company=company)

    if is_uk_portal or whole_safe_uk or any_safe_uk_seg:
        if _passes_d1_uk_check(cleaned_loc, url, company):
            return cleaned_loc, False
        cand = f"{cleaned_loc}, UK"
        if _passes_d1_uk_check(cand, url, company):
            return cand, False
        return fallback_loc, False

    # Step 2: Explicit foreign relocation -> delete via immediate_delete_ids (NEVER append ', UK')
    # Defensive stored-path safety: if a stored UK job still contains a strong unambiguous UK hub
    # (e.g. 'London / NY', 'Greater London, New York', 'London, Harlow, New York') where the UK hub
    # is NOT paired with a real homonym state/country (ON/KY/OH/OR/US/USA/Canada or non-NY US state),
    # fall back to stored_loc instead of deleting a live UK /job/<id> URL!
    foreign_view = _strip_safe_uk_phrases_for_foreign(cleaned_loc)
    raw_tokens = [
        t for t in (_WORK_MODE_PARENS_RE.sub("", x).strip() for x in re.split(r"[,;/|&]+|\s+[-–—]\s+", cleaned_loc))
        if t and not _NEUTRAL_WORK_MODES_RE.match(t)
    ]
    stored_hub_re = re.compile(
        r"^(?:greater\s+london|greater\s+manchester|london|edinburgh|belfast|glasgow|cardiff|leeds|liverpool|sheffield)$",
        re.IGNORECASE,
    )
    has_unambiguous_hub_token = any(stored_hub_re.match(t) for t in raw_tokens)
    has_non_ny_full_us_state = any(
        _FULL_US_STATE_RE.fullmatch(t) and t.lower() != "new york" for t in raw_tokens[1:]
    )
    is_london_homonym_target = bool(
        re.search(
            r"\b(?:greater\s+)?london\b\s*(?:,\s*|\s*[-–—/]\s*)(?:on(?!\s*[-]?\s*site\b)|ontario|canada|ky|kentucky|oh|ohio|or|oregon|us|usa|united\s+states)\b"
            r"|\b(?:us|usa)\s*[-–—/]\s*london\b",
            cleaned_loc,
            re.IGNORECASE,
        )
        or (len(raw_tokens) == 2 and stored_hub_re.match(raw_tokens[0]) and _US_STATE_CODE_RE.search(cleaned_loc) and raw_tokens[1].upper() != "NY")
        or (len(raw_tokens) == 2 and stored_hub_re.match(raw_tokens[0]) and _BARE_US_CODE_RE.search(cleaned_loc))
        or (len(raw_tokens) == 2 and _BARE_US_CODE_RE.search(raw_tokens[0]) and stored_hub_re.match(raw_tokens[1]))
        or (stored_hub_re.match(raw_tokens[0]) and has_non_ny_full_us_state if raw_tokens else False)
    )
    if has_unambiguous_hub_token and not is_london_homonym_target:
        return fallback_loc, False

    if (
        _NON_UK_HOMONYM_RE.search(cleaned_loc)
        or _US_STATE_CODE_RE.search(cleaned_loc)
        or _BARE_US_RE.search(foreign_view)
        or _BARE_US_CODE_RE.search(foreign_view)
        or _FULL_US_STATE_RE.search(foreign_view)
        or _has_us_washington_signal(cleaned_loc)
        or _EXPLICIT_FOREIGN_RE.search(foreign_view)
    ):
        return None, True

    # Step 4: Zero foreign signal & known UK town / neutral work mode -> append ', UK'
    low_clean = cleaned_loc.lower().strip()
    if low_clean in _EXTRA_KNOWN_UK_TOWNS or _NEUTRAL_WORK_MODES_RE.match(low_clean):
        cand = f"{cleaned_loc}, UK"
        if _passes_d1_uk_check(cand, url, company):
            return cand, False
        return fallback_loc, False

    # Step 3: Weak / ambiguous / unknown location hint (EMEA, Global, bare Boston, Gdynia) -> keep stored_loc
    return fallback_loc, False


# ==============================================================================
# Whole-Place Location Compatibility & Cross-Source Deduplication
# ==============================================================================

_UK_POSTCODE_STRIP_RE = re.compile(r"\b[a-z]{1,2}\d[a-z\d]?\s*\d[a-z]{2}\b", re.IGNORECASE)
_GENERIC_PLACE_SEGMENTS = frozenset({
    "", "uk", "u.k.", "united kingdom", "great britain", "gb", "england",
    "scotland", "wales", "northern ireland", "remote", "hybrid", "on-site",
    "onsite", "multiple locations", "various", "nationwide",
})
_MULTI_LOC_SEG_RE = re.compile(r"^\d+\s+locations?$", re.IGNORECASE)
_UK_COUNTIES = frozenset({
    "west yorkshire", "south yorkshire", "north yorkshire", "east yorkshire",
    "east riding of yorkshire", "greater manchester", "greater london",
    "west midlands", "merseyside", "tyne and wear", "lancashire", "cheshire",
    "kent", "essex", "surrey", "sussex", "west sussex", "east sussex",
    "hampshire", "berkshire", "buckinghamshire", "oxfordshire", "hertfordshire",
    "cambridgeshire", "norfolk", "suffolk", "devon", "cornwall", "dorset",
    "somerset", "wiltshire", "gloucestershire", "warwickshire", "leicestershire",
    "nottinghamshire", "derbyshire", "staffordshire", "shropshire",
    "worcestershire", "herefordshire", "northamptonshire", "bedfordshire",
    "lincolnshire", "cumbria", "northumberland", "county durham", "dyfed",
    "gwynedd", "powys", "glamorgan", "lanarkshire", "lothian", "fife", "ayrshire",
})


def _extract_place_segments(location: str) -> Set[str]:
    raw = _strip_org_group_tags(location) or str(location or "")
    raw = re.sub(r"\((?:remote|hybrid|uk|u\.k\.|on[\s-]?site|united\s+kingdom)\)", "", raw, flags=re.IGNORECASE)
    parts = re.split(r"[,;/|•]+", raw.lower())
    cleaned_segs: List[str] = []
    for p in parts:
        seg = _UK_POSTCODE_STRIP_RE.sub("", p)
        seg = re.sub(r"[^a-z0-9\s'-]+", " ", seg)
        seg = re.sub(r"\s+", " ", seg).strip(" '-")
        if not seg or seg in _GENERIC_PLACE_SEGMENTS or _MULTI_LOC_SEG_RE.match(seg):
            continue
        cleaned_segs.append(seg)
    if not cleaned_segs:
        return set()
    # Drop UK counties when a more specific town/city segment is also present!
    non_county = {s for s in cleaned_segs if s not in _UK_COUNTIES}
    return non_county if non_county else set(cleaned_segs)


def locations_compatible(loc_a: str, loc_b: str) -> bool:
    """Whole place-segment compatibility check for cross-source dedupe."""
    places_a = _extract_place_segments(loc_a)
    places_b = _extract_place_segments(loc_b)
    if not places_a or not places_b:
        return True
    return bool(places_a & places_b)


_DIRECT_ATS_PLATFORMS = frozenset({
    "greenhouse", "lever", "ashby", "smartrecruiters", "rippling",
    "workday", "workable", "teamtailor", "oracle",
})
_PORTAL_PLATFORMS = frozenset({
    "tracjobs", "nhs_scotland", "jobs_ac_uk", "moj", "dwp", "teaching_vacancies",
})


def _source_priority(job_or_url) -> int:
    """Rank by explicit _source_platform first (fixing custom-domain Greenhouse URLs), then URL host."""
    if isinstance(job_or_url, dict):
        plat = str(job_or_url.get("_source_platform") or "").strip().lower()
        if plat in _DIRECT_ATS_PLATFORMS:
            return 3
        if plat in _PORTAL_PLATFORMS:
            return 2
        if plat in ("reed", "adzuna"):
            return 1
        url = str(job_or_url.get("url") or "")
    else:
        url = str(job_or_url or "")

    u = url.lower()
    if any(d in u for d in (
        "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com",
        "workable.com", "rippling.com", "myworkdayjobs.com", "teamtailor.com", "oraclecloud.com",
    )):
        return 3
    if any(d in u for d in (
        "jobs.nhs.uk", "jobs.scot.nhs.uk", "trac.jobs", "jobs.ac.uk",
        "teaching-vacancies.service.gov.uk", "jobs.justice.gov.uk", "careers.dwp.gov.uk",
    )):
        return 2
    return 1


def _source_bucket(job: Dict) -> str:
    plat = str(job.get("_source_platform") or "").strip().lower()
    if plat:
        return plat
    u = str(job.get("url") or "").lower()
    for d, label in (
        ("greenhouse.io", "greenhouse"),
        ("lever.co", "lever"),
        ("ashbyhq.com", "ashby"),
        ("smartrecruiters.com", "smartrecruiters"),
        ("rippling.com", "rippling"),
        ("myworkdayjobs.com", "workday"),
        ("apply.workable.com", "workable"),
        ("teamtailor.com", "teamtailor"),
        ("oraclecloud.com", "oracle"),
        ("jobs.nhs.uk", "tracjobs"),
        ("jobs.scot.nhs.uk", "nhs_scotland"),
        ("jobs.ac.uk", "jobs_ac_uk"),
        ("jobs.justice.gov.uk", "moj"),
        ("careers.dwp.gov.uk", "dwp"),
        ("teaching-vacancies.service.gov.uk", "teaching_vacancies"),
        ("reed.co.uk", "reed"),
        ("adzuna.co.uk", "adzuna"),
    ):
        if d in u:
            return label
    host = (urlparse(u).hostname or "").lower()
    return host or "unknown"


def _semantic_job_key(job: Dict) -> str:
    company = _LEGAL_SUFFIX_RE.sub(" ", str(job.get("company") or "").lower())
    company = re.sub(r"[^a-z0-9]+", " ", company).strip()
    title = re.sub(r"[^a-z0-9]+", " ", str(job.get("title") or "").lower()).strip()
    if not company or not title:
        return ""
    return f"{company}||{title}"


def deduplicate_cross_source_jobs(
    jobs: List[Dict],
    stored_competitors: Optional[List[Dict]] = None,
    stored_competitors_ok: bool = True,
) -> List[Dict]:
    """Deduplicate ONLY across DIFFERENT sources using whole-place location matching.

    - Same-source jobs with different URLs NEVER collapse against each other.
    - Stored jobs (_already_in_db or matching a stored_competitor ID) are never dropped.
    - Brand-new lower-or-equal-priority copies colliding cross-source with a higher-or-equal
      priority stored competitor (even off-slice/429 Workday rows) are dropped.
    - If stored_competitors_ok is False, brand-new lower-priority (<3) copies are held back.
    """
    stored_comp_list = list(stored_competitors or ())
    stored_ids: Set[str] = set()
    stored_by_key: Dict[str, List[Dict]] = {}
    for sc in stored_comp_list:
        sid = sc.get("id") or get_job_id_from_url(sc.get("url") or "")
        if sid:
            stored_ids.add(sid)
        k = _semantic_job_key(sc)
        if k:
            stored_by_key.setdefault(k, []).append(sc)

    def _rank_tuple(j: Dict):
        return (
            _source_priority(j),
            1 if j.get("sponsorship_confirmed") else 0,
            1 if (j.get("salary") or "").strip() else 0,
            len(str(j.get("description") or "")),
            0 if j.get("_already_in_db") else 1,
        )

    protected: List[Dict] = []
    brand_new: List[Dict] = []
    seen_ids: Set[str] = set()

    for job in jobs:
        jid = get_job_id_from_url(job.get("url") or "")
        if jid and jid in seen_ids:
            continue
        if jid:
            seen_ids.add(jid)
        is_stored = bool(job.get("_already_in_db")) or (bool(jid) and jid in stored_ids)
        if is_stored:
            protected.append(job)
        else:
            if not stored_competitors_ok and _source_priority(job) < 3:
                continue
            brand_new.append(job)

    # Filter brand-new jobs against higher-or-equal priority cross-source stored competitors
    surviving_new: List[Dict] = []
    for job in brand_new:
        k = _semantic_job_key(job)
        if not k:
            surviving_new.append(job)
            continue
        src = _source_bucket(job)
        prio = _source_priority(job)
        loc = job.get("location") or ""
        blocked_by_stored = False
        for comp in stored_by_key.get(k, []):
            if _source_bucket(comp) == src:
                continue  # Same-source siblings never block each other
            if _source_priority(comp) >= prio and locations_compatible(loc, comp.get("location") or ""):
                blocked_by_stored = True
                break
        if not blocked_by_stored:
            surviving_new.append(job)

    # Cross-source dedupe among surviving brand-new jobs ONLY (never collapsing same-source siblings!)
    groups: Dict[str, List[Dict]] = {}
    passthrough: List[Dict] = []
    for job in surviving_new:
        k = _semantic_job_key(job)
        if not k:
            passthrough.append(job)
        else:
            groups.setdefault(k, []).append(job)

    kept_new: List[Dict] = []
    for k, items in groups.items():
        # Order highest-rank first; accept a job unless a higher-ranked job from a DIFFERENT
        # source with a compatible location has already been kept!
        ordered = sorted(items, key=_rank_tuple, reverse=True)
        group_kept: List[Dict] = []
        for cand in ordered:
            c_src = _source_bucket(cand)
            c_loc = cand.get("location") or ""
            duplicate = any(
                _source_bucket(prev) != c_src and locations_compatible(c_loc, prev.get("location") or "")
                for prev in group_kept
            )
            if not duplicate:
                group_kept.append(cand)
        kept_new.extend(group_kept)

    return protected + kept_new + passthrough


class ReReadBudget:
    """Oldest-first, per-platform rotating re-read allocator with zero cross-platform squeeze."""

    def __init__(
        self,
        stored_jobs_index: Dict[str, Dict],
        enabled: bool = True,
        per_platform_cap: int = REREAD_PER_PLATFORM_CAP,
        global_cap: int = REREAD_MAX_PER_RUN,
    ):
        self.enabled = enabled
        self.per_platform_cap = per_platform_cap
        self.global_cap = global_cap
        self.due_ts: Dict[str, float] = {}
        self.due_by_platform: Dict[str, int] = {}
        self.selected_by_platform: Dict[str, List[str]] = {}
        self.total_selected = 0
        self.oldest_age_days = 0

        if not enabled or not stored_jobs_index:
            return

        now_dt = NOW()
        reread_cutoff = now_dt - timedelta(days=REREAD_INTERVAL_DAYS)
        retry_cutoff = now_dt - timedelta(hours=REREAD_RETRY_COOLDOWN_HOURS)

        for jid, row in stored_jobs_index.items():
            eff_checked = row.get("advert_checked_at") or row.get("created_at")
            checked_dt = _when(eff_checked)
            if checked_dt.year <= 1970 or checked_dt >= reread_cutoff:
                continue
            attempted_raw = row.get("advert_reread_attempted_at")
            if attempted_raw:
                att_dt = _when(attempted_raw)
                if att_dt.year > 1970 and att_dt >= retry_cutoff:
                    continue
            eff_attempt_dt = _when(attempted_raw or eff_checked)
            self.due_ts[jid] = eff_attempt_dt.timestamp()
            age_days = max(0, (now_dt - checked_dt).days)
            if age_days > self.oldest_age_days:
                self.oldest_age_days = age_days
            plat = _source_bucket(row)
            self.due_by_platform[plat] = self.due_by_platform.get(plat, 0) + 1

        for plat, cnt in sorted(self.due_by_platform.items()):
            if cnt > REREAD_BACKLOG_WARN_PER_PLATFORM:
                print(
                    f"[ReRead] WARNING platform={plat} backlog={cnt} exceeds "
                    f"7-day catch-up capacity ({REREAD_BACKLOG_WARN_PER_PLATFORM})."
                )

    def select_for_platform(self, platform: str, listed_ids: Iterable[str]) -> List[str]:
        """Grant up to per_platform_cap slots strictly oldest-first across all listed due IDs."""
        if not self.enabled or not self.due_ts:
            return []
        already = len(self.selected_by_platform.get(platform, []))
        plat_remaining = max(0, self.per_platform_cap - already)
        global_remaining = max(0, self.global_cap - self.total_selected)
        allow = min(plat_remaining, global_remaining)
        if allow <= 0:
            return []

        already_set = set(self.selected_by_platform.get(platform, []))
        eligible = [
            jid for jid in dict.fromkeys(listed_ids)
            if jid in self.due_ts and jid not in already_set
        ]
        eligible.sort(key=lambda jid: (self.due_ts[jid], jid))
        chosen = eligible[:allow]
        self.selected_by_platform.setdefault(platform, []).extend(chosen)
        self.total_selected += len(chosen)
        return chosen


def _build_stored_adzuna_map(stored_jobs_index: Dict[str, Dict]) -> Dict[str, str]:
    """Build deterministic ad_id -> oldest-created_at stored_url lookup for Adzuna."""
    best: Dict[str, Tuple[str, str, str]] = {}  # ad_id -> (created_at, job_id, url)
    for jid, row in stored_jobs_index.items():
        url = str(row.get("url") or "").strip()
        if "adzuna.co.uk" not in url.lower():
            continue
        ad_id = extract_adzuna_ad_id(url)
        if not ad_id:
            continue
        cand = (str(row.get("created_at") or "9999-99-99"), jid, url)
        prev = best.get(ad_id)
        if prev is None or cand[:2] < prev[:2]:
            best[ad_id] = cand
    return {ad_id: tup[2] for ad_id, tup in best.items()}


async def fetch_with_sem(func, session, arg, sem):
    async with sem:
        return await func(session, arg)


def platform_of(scraper) -> str:
    return scraper.__name__.replace("fetch_", "", 1)


async def read_board(scraper, session, company, sem, **kwargs):
    async with sem:
        return await scraper(session, company, **kwargs)


def _remember_rejection(job: Dict, reason: str) -> None:
    url = (job.get("url") or "").strip()
    if any(d in url.lower() for d in REMEMBER_REJECTED):
        get_store().reject(get_job_id_from_url(url), url, reason)


async def scan_companies(
    tenant_ids: Set[str],
    search_terms: List[str] = None,
    *,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
    reread_budget: Optional[ReReadBudget] = None,
) -> List[Dict]:
    search_terms = search_terms or []
    stored_idx = stored_jobs_index or {}
    all_stored_ids = set(stored_idx.keys())
    stored_adzuna_by_ad = _build_stored_adzuna_map(stored_idx)
    store = get_store()

    print(
        f"Scanning {len(tenant_ids)} companies asynchronously across {len(TENANT_SCRAPERS)} ATS platforms "
        f"+ Workable (Phase 1b, max {WORKABLE_MAX_TENANTS}) + {len(CENTRALIZED_SCRAPERS)} centralized scrapers..."
    )
    sem = asyncio.Semaphore(50)
    connector = aiohttp.TCPConnector(limit=60)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}

    all_jobs: List[Dict] = []

    existing_sr_ids = get_existing_job_ids_with_desc("jobs.smartrecruiters.com")
    set_existing_smartrecruiters_ids(existing_sr_ids)
    existing_rippling_ids = get_existing_job_ids_with_desc("rippling.com")
    set_existing_rippling_ids(existing_rippling_ids)
    if existing_sr_ids or existing_rippling_ids:
        print(
            f"[DB Cache] Prefetched existing JD IDs: SmartRecruiters={len(existing_sr_ids)}, "
            f"Rippling={len(existing_rippling_ids)}"
        )

    # Seed any board with live stored jobs in public.jobs that isn't yet in job_sources
    seeded_by_platform: Dict[str, Set[str]] = {}
    for row in stored_idx.values():
        b = board_from_job_url(row.get("url") or "")
        if b and b[0] in COMPANY_PLATFORMS | {"workable", "teamtailor"}:
            seeded_by_platform.setdefault(b[0], set()).add(b[1])
            store.register_seeded(b[0], b[1])

    today_str = NOW().strftime("%Y-%m-%d")

    async with aiohttp.ClientSession(connector=connector, headers=headers, trace_configs=[make_trace_config(store)]) as session:
        # Collect SmartRecruiters & Rippling listings across Phase 1 + known boards for ONE two-phase select_for_platform!
        sr_listed_jobs: List[Dict] = []
        rippling_listed_jobs: List[Dict] = []

        async def _run_company_board(scraper, company: str, s: asyncio.Semaphore):
            plat = platform_of(scraper)
            if plat == "smartrecruiters":
                async with s:
                    c, jobs = await list_smartrecruiters_board(session, company, existing_ids=existing_sr_ids, store=store)
                for j in jobs:
                    j["company"] = j.get("company") or c
                    j["added_date"] = today_str
                sr_listed_jobs.extend(jobs)
                return c, jobs
            if plat == "rippling":
                async with s:
                    c, jobs = await list_rippling_board(
                        session, company, existing_ids=existing_rippling_ids, all_stored_ids=all_stored_ids, store=store
                    )
                for j in jobs:
                    j["company"] = j.get("company") or c
                    j["added_date"] = today_str
                rippling_listed_jobs.extend(jobs)
                return c, jobs
            c, jobs = await read_board(scraper, session, company, s)
            for j in jobs:
                j["company"] = j.get("company") or c
                j["added_date"] = today_str
            all_jobs.extend(jobs)
            return c, jobs

        # Phase 1: Priority verified UK sponsors
        priority_list = sorted(t for t in tenant_ids if t in PRIORITY_TENANTS)
        if priority_list:
            print(f"[Phase 1] Scanning {len(priority_list)} priority UK sponsors first...")
            priority_sem = asyncio.Semaphore(15)
            p_tasks = [
                _run_company_board(scraper, company, priority_sem)
                for company in priority_list
                for scraper in TENANT_SCRAPERS
            ]
            p_results = await asyncio.gather(*p_tasks)
            p_counts: Dict[str, int] = {}
            for company, jobs in p_results:
                if jobs:
                    p_counts[company] = p_counts.get(company, 0) + len(jobs)
            top_hits = sorted(p_counts.items(), key=lambda x: -x[1])[:12]
            print(f"[Phase 1] Priority scan complete: {sum(p_counts.values())} jobs across {len(p_counts)} active sponsors. Top: {top_hits}")

        # Phase 1b: Workable (two-phase listing -> ONE select_for_platform("workable") -> detail/form screening!)
        workable_names = (
            set(WORKABLE_PRIORITY_TENANTS)
            | {row["slug"] for row in store.known("workable")}
            | seeded_by_platform.get("workable", set())
        )
        workable_queue = store.oldest_first("workable", workable_names)[:WORKABLE_MAX_TENANTS]
        if workable_queue:
            existing_workable_ids = get_existing_job_ids_with_desc("apply.workable.com")
            workable_state = {"aborted": False}
            print(f"[Phase 1b] Reading {len(workable_queue)} Workable boards ({len(existing_workable_ids)} jobs already stored).")
            workable_listed_by_company: List[Tuple[str, List[Dict]]] = []
            w_scanned = 0
            for c in workable_queue:
                if workable_state.get("aborted"):
                    break
                w_scanned += 1
                comp, listed = await list_workable_board(
                    session, c, all_stored_ids=all_stored_ids | existing_workable_ids, state=workable_state
                )
                if listed:
                    workable_listed_by_company.append((comp, listed))

            all_w_cached_ids = [
                get_job_id_from_url(j["url"])
                for _, listed in workable_listed_by_company
                for j in listed
                if get_job_id_from_url(j["url"]) in existing_workable_ids
            ]
            w_rereads = (
                set(reread_budget.select_for_platform("workable", all_w_cached_ids))
                if reread_budget is not None
                else set()
            )
            w_total = 0
            w_cached_skipped = 0
            for comp, listed in workable_listed_by_company:
                kept = await screen_workable_jobs(
                    session,
                    comp,
                    listed,
                    existing_ids=existing_workable_ids,
                    all_stored_ids=all_stored_ids,
                    reread_ids=w_rereads,
                    state=workable_state,
                )
                for job in kept:
                    job["company"] = job.get("company") or comp
                    job["added_date"] = today_str
                    if job.get("_already_in_db"):
                        w_cached_skipped += 1
                    all_jobs.append(job)
                    w_total += 1
            status_note = " Stopped early because Workable asked us to." if workable_state.get("aborted") else ""
            print(
                f"[Phase 1b] Workable: {w_total} UK jobs ({w_cached_skipped} already stored) from "
                f"{w_scanned} of {len(workable_queue)} boards, {workable_state.get('forms', 0)} forms read, "
                f"{workable_state.get('waiting', 0)} jobs waiting for a form check.{status_note}"
            )

        # Phase 1c: Workday
        if WORKDAY_BOARDS:
            existing_wd_ids = get_existing_job_ids_with_desc("myworkdayjobs.com")
            print(
                f"[Phase 1c] Starting polite Workday scan across {len(WORKDAY_BOARDS)} curated UK sponsors "
                f"({len(existing_wd_ids)} cached JDs)."
            )
            wd_jobs = await fetch_workday_boards(
                session,
                WORKDAY_BOARDS,
                existing_ids=existing_wd_ids,
                all_stored_ids=all_stored_ids,
                reread_budget=reread_budget,
            )
            for job in wd_jobs:
                job["added_date"] = today_str
                all_jobs.append(job)

        # Phase 1d: Teamtailor and Oracle
        tt_names = {b["slug"].lower(): b["company"] for b in FEED_BOARDS["teamtailor"]}
        for row in store.known("teamtailor"):
            tt_names.setdefault(row["slug"].removesuffix(".teamtailor.com"), "")
        for s_slug in seeded_by_platform.get("teamtailor", set()):
            tt_names.setdefault(s_slug.removesuffix(".teamtailor.com"), "")
        tt_state: Dict = {}
        tt_hosts = {f"{n}.teamtailor.com" if "." not in n else n: name for n, name in tt_names.items()}
        for host in store.oldest_first("teamtailor", tt_hosts):
            if tt_state.get("stopped"):
                break
            company, jobs = await fetch_teamtailor(session, host, tt_state, all_stored_ids=all_stored_ids)
            for job in jobs:
                job["company"] = tt_hosts[host] or job.get("company") or company
                job["added_date"] = today_str
                all_jobs.append(job)

        if FEED_BOARDS["oracle"]:
            existing_oracle_ids = get_existing_job_ids_with_desc("oraclecloud.com")
            sites = {b["slug"].lower(): b for b in FEED_BOARDS["oracle"]}
            listed_oracle_boards: List[Dict] = []
            for key in store.oldest_first("oracle", sites):
                lb = await list_oracle_board(
                    session,
                    sites[key]["slug"],
                    sites[key]["company"],
                    existing_ids=existing_oracle_ids,
                    all_stored_ids=all_stored_ids,
                )
                if lb:
                    listed_oracle_boards.append(lb)
            all_oracle_listed_cached_ids = [
                cid for lb in listed_oracle_boards for cid in lb["listed_cached_ids"]
            ]
            oracle_rereads = (
                set(reread_budget.select_for_platform("oracle", all_oracle_listed_cached_ids))
                if reread_budget is not None
                else set()
            )
            for lb in listed_oracle_boards:
                _, jobs = await fetch_oracle_details(
                    session,
                    lb,
                    existing_ids=existing_oracle_ids,
                    all_stored_ids=all_stored_ids,
                    reread_ids=oracle_rereads,
                )
                for job in jobs:
                    job["added_date"] = today_str
                    all_jobs.append(job)

        # Centralized portals & job APIs
        async def _run_centralized(scraper):
            name = scraper.__name__
            async with sem:
                if name in ("fetch_tracjobs", "fetch_jobs_ac_uk", "fetch_nhs_scotland", "fetch_teaching_vacancies", "fetch_moj_justice"):
                    return await scraper(session, search_terms, reread_budget=reread_budget, stored_jobs_index=stored_idx)
                if name == "fetch_reed_api":
                    return await scraper(session, search_terms, reread_budget=reread_budget, all_stored_ids=all_stored_ids)
                if name == "fetch_adzuna_api":
                    return await scraper(session, search_terms, stored_adzuna_by_ad_id=stored_adzuna_by_ad)
                return await scraper(session, search_terms)

        centralized_results = await asyncio.gather(*(_run_centralized(s) for s in CENTRALIZED_SCRAPERS))
        for company, jobs in centralized_results:
            for job in jobs:
                job["company"] = job.get("company") or company
                job["added_date"] = today_str
                all_jobs.append(job)

        # Remaining company boards: active known boards + seeded stored boards (or full scan if zero active boards)
        known_tasks: List[Tuple] = []
        seen_known: Set[Tuple[str, str]] = set()
        for scraper in TENANT_SCRAPERS:
            plat = platform_of(scraper)
            slugs = {row["slug"] for row in store.known(plat)} | seeded_by_platform.get(plat, set())
            for slug in sorted(slugs):
                if slug not in PRIORITY_TENANTS and (plat, slug) not in seen_known:
                    seen_known.add((plat, slug))
                    known_tasks.append((scraper, slug))

        full_scan = (not store.has_active_boards(COMPANY_PLATFORMS)) or (
            os.environ.get("FULL_SCAN", "").strip().lower() in ("1", "true", "yes")
        )
        if full_scan:
            others = sorted(t for t in tenant_ids if t not in PRIORITY_TENANTS)
            for name in others:
                for scraper in TENANT_SCRAPERS:
                    plat = platform_of(scraper)
                    if (plat, name) not in seen_known:
                        seen_known.add((plat, name))
                        known_tasks.append((scraper, name))
            print(f"[Boards] Full scan: trying {len(others)} register names ({len(known_tasks)} total board checks including seeded boards).")
        else:
            print(f"[Boards] Reading {len(known_tasks)} boards found on earlier runs.")

        chunk_size = 25000
        for i in range(0, len(known_tasks), chunk_size):
            chunk = known_tasks[i:i + chunk_size]
            await asyncio.gather(*(_run_company_board(scraper, name, sem) for scraper, name in chunk))

        # Phase 2 for SmartRecruiters & Rippling: ONE platform-wide oldest-first select_for_platform call each!
        if sr_listed_jobs:
            sr_cached_ids = [
                get_job_id_from_url(j["url"])
                for j in sr_listed_jobs
                if get_job_id_from_url(j["url"]) in existing_sr_ids
            ]
            sr_rereads = (
                set(reread_budget.select_for_platform("smartrecruiters", sr_cached_ids))
                if reread_budget is not None
                else set()
            )
            all_jobs.extend(await fetch_smartrecruiters_details(session, sr_listed_jobs, reread_ids=sr_rereads))

        if rippling_listed_jobs:
            rip_cached_ids = [
                get_job_id_from_url(j["url"])
                for j in rippling_listed_jobs
                if get_job_id_from_url(j["url"]) in existing_rippling_ids
            ]
            rip_rereads = (
                set(reread_budget.select_for_platform("rippling", rip_cached_ids))
                if reread_budget is not None
                else set()
            )
            all_jobs.extend(await fetch_rippling_details(session, rippling_listed_jobs, reread_ids=rip_rereads))

        for platform, (good, bad) in sorted(store.health.items()):
            if bad:
                print(f"[Health] {platform}: {bad} of {good + bad} requests refused or failed.")

        # Partition ALL listed stored jobs (_already_in_db stubs + job_id in all_stored_ids) BEFORE UK location filter!
        raw_count = len(all_jobs)
        preserved_stored: List[Dict] = []
        fresh_candidates: List[Dict] = []
        for job in all_jobs:
            url = (job.get("url") or "").strip()
            jid = get_job_id_from_url(url) if url else ""
            if job.get("_already_in_db") or (jid and jid in all_stored_ids):
                preserved_stored.append(job)
            elif is_uk_location(job.get("location") or "", url=url, company=job.get("company") or ""):
                fresh_candidates.append(job)

        all_jobs = preserved_stored + fresh_candidates
        print(
            f"Pre-filtered {raw_count} raw jobs -> {len(all_jobs)} jobs "
            f"({len(preserved_stored)} stored/cached preserved + {len(fresh_candidates)} new UK-located)."
        )

        # Screen application-form questions for brand-new UK Greenhouse jobs (initial-ingest-only)
        existing_gh_ids = get_existing_job_ids_with_desc("greenhouse.io") | all_stored_ids
        gh_candidates = []
        for job in all_jobs:
            gh_board = job.pop("_gh_board", "")
            gh_id = job.pop("_gh_id", "")
            if not gh_board or not gh_id:
                continue
            url = (job.get("url") or "").strip()
            if not url or get_job_id_from_url(url) in existing_gh_ids:
                continue
            if excludes_visa_sponsorship(job.get("description") or "", title=job.get("title") or ""):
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
                        ) as rf:
                            if rf.status == 200:
                                detail = await rf.json(content_type=None)
                                q_fields = detail.get("questions") or []
                                if excludes_visa_sponsorship_in_form(q_fields, title=job.get("title") or ""):
                                    gh_excluded_urls.add((job.get("url") or "").strip())
                                    print(f"[Greenhouse] Excluded {board} - {job.get('title')} (application form excludes visa sponsorship)")
                    except Exception:
                        pass

            print(f"[Greenhouse] Screening application forms for {len(to_check)} brand-new UK roles...")
            await asyncio.gather(*(check_gh_form(j, b, jid) for j, b, jid in to_check))
            if gh_excluded_urls:
                all_jobs = [j for j in all_jobs if (j.get("url") or "").strip() not in gh_excluded_urls]
                print(f"[Greenhouse] Filtered out {len(gh_excluded_urls)} roles whose application form excludes visa sponsorship.")

        # Validate Lever ghost 404/410 links (never dropping stored stubs on network timeout)
        link_sem = asyncio.Semaphore(25)

        async def check_link(job, sess):
            url = (job.get("url") or "").strip()
            if not url:
                return None
            if "jobs.lever.co" not in url.lower():
                return job
            try:
                async with link_sem:
                    async with sess.head(url, timeout=10, allow_redirects=True) as resp:
                        if resp.status in (404, 410):
                            return None
                        if resp.status == 405:
                            async with sess.get(url, timeout=10, allow_redirects=True) as get_resp:
                                if get_resp.status in (404, 410):
                                    return None
                        return job
            except Exception:
                return job

        lever_count = sum(1 for j in all_jobs if "jobs.lever.co" in (j.get("url") or "").lower())
        print(f"Validating {lever_count} UK Lever URLs for 404 ghost links (keeping {len(all_jobs) - lever_count} live-API jobs)...")
        results = await asyncio.gather(*(check_link(job, session) for job in all_jobs))
        dead_lever = len(all_jobs) - sum(1 for r in results if r)
        all_jobs = [r for r in results if r]
        if dead_lever:
            print(f"Removed {dead_lever} confirmed 404/410 Lever ghost jobs.")

    print(f"Scanned endpoints. Found {len(all_jobs)} total UK/stored jobs.")
    return all_jobs


def process_destinations(
    jobs: List[Dict],
    profile: Profile,
    *,
    stored_jobs_index: Optional[Dict[str, Dict]] = None,
    immediate_delete_ids: Optional[Set[str]] = None,
    reread_attempted_ids: Optional[Set[str]] = None,
    route_updates: Optional[Dict[str, str]] = None,
):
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
            send_to_supabase(
                jobs,
                stored_jobs_index=stored_jobs_index,
                immediate_delete_ids=immediate_delete_ids,
                reread_attempted_ids=reread_attempted_ids,
                route_updates=route_updates,
            )


async def run_engine(config: Config, search_terms: List[str] = None):
    if not config.profiles:
        print("No profiles configured. Exiting.")
        return

    reset_prefetch_failure()
    store = get_store()

    master_keywords = set()
    for profile in config.profiles:
        for kw in profile.industry_keywords:
            master_keywords.add(kw.lower())

    try:
        sponsors, tenant_ids = fetch_sponsors_and_generate_tenants(master_keywords, store=store)
    except Exception as e:
        raise SystemExit(f"Failed to load sponsor register or private aliases: {e}")
    if not sponsors:
        raise SystemExit("The sponsor register could not be read or failed safety checks. Nothing was changed.")
    set_sponsors(sponsors)

    # Prefetch unified stored-jobs snapshot (fail-closed when Supabase is configured!)
    try:
        stored_jobs_index, reread_cols_available = get_stored_jobs_index()
    except Exception as e:
        raise SystemExit(f"Failed to prefetch stored jobs index: {e}. Nothing was changed.")
    all_stored_ids = set(stored_jobs_index.keys())
    reread_budget = ReReadBudget(stored_jobs_index, enabled=reread_cols_available)

    if not search_terms:
        master_target_terms = set()
        for profile in config.profiles:
            if profile.target_terms:
                for term in profile.target_terms:
                    master_target_terms.add(term.lower())
        search_terms = list(master_target_terms)

    all_jobs = await scan_companies(
        tenant_ids,
        search_terms,
        stored_jobs_index=stored_jobs_index,
        reread_budget=reread_budget,
    )

    from .uk_sponsors import _LAST_PRIVATE_SOURCES_COUNT

    # Build active stored dedupe competitors (excluding rows from confirmed 'missing' / 404 boards!)
    live_stored_competitors: List[Dict] = []
    for row in stored_jobs_index.values():
        b = board_from_job_url(row.get("url") or "")
        if b and store.is_missing(b[0], b[1]):
            continue
        if b and int((store.get(b[0], b[1]).get("extra") or {}).get("misses") or 0) > 0:
            continue
        live_stored_competitors.append(row)

    for profile in config.profiles:
        print(f"--- Processing jobs for user: {profile.name} ---")

        history_file = f"history_{profile.name.lower()}.json"
        if os.path.exists(history_file):
            with open(history_file, "r") as f:
                history = set(json.load(f))
        else:
            history = set()

        new_jobs: List[Dict] = []
        excluded_no_spons = 0
        excluded_expired = 0
        excluded_ineligible = 0
        held_unread = 0
        today_iso = NOW().strftime("%Y-%m-%d")
        sponsor_cache: Dict[str, Tuple[str, List[str]]] = {}

        # Observability & circuit-breaker accumulators
        stored_checked = 0
        stored_revoked = 0
        stored_absent_counter: Counter = Counter()
        rev_bucket_checked: Dict[str, int] = {}
        rev_bucket_revoked: Dict[str, int] = {}
        rev_bucket_employers: Dict[str, Set[str]] = {}
        rev_bucket_absent_counter: Dict[str, Counter] = {}
        rev_bucket_absent_employers: Dict[str, Set[str]] = {}
        rev_bucket_absent_jobs: Dict[str, List[Dict]] = {}

        full_screen_checked = 0
        ref_bucket_checked: Dict[str, int] = {}
        ref_bucket_employers: Dict[str, Set[str]] = {}
        ref_candidates: Dict[str, Tuple[str, Dict, str]] = {}  # job_id -> (bucket, job_dict, reason)
        expired_stored_delete_ids: Set[str] = set()
        reread_attempted_ids: Set[str] = set()
        reread_succeeded = 0
        reread_failed = 0
        reread_refused = 0
        route_updates: Dict[str, str] = {}
        refused_absent_counter: Counter = Counter()
        refused_ambiguous_counter: Counter = Counter()
        refused_tv_schools: Set[str] = set()

        def _check_company(comp_name: str) -> Tuple[str, List[str]]:
            ck = (comp_name or "").strip().lower()
            if ck not in sponsor_cache:
                sponsor_cache[ck] = match_sponsor(comp_name, sponsors)
            return sponsor_cache[ck]

        def _resolve_stored_company_and_match(job: Dict, job_id: str) -> Tuple[str, List[str], str, bool]:
            """Resolve employer for a stored job (falling back to stored_jobs_index).

            Returns: (status, routes, effective_company, resolved_from_db)
            Placeholder / blank companies with no exact match fail safe as ('ambiguous', [], ...).
            """
            raw_comp = str(job.get("company") or "").strip()
            stored_row = stored_jobs_index.get(job_id) or {}
            stored_comp = str(stored_row.get("company") or "").strip()

            if raw_comp and raw_comp.lower() not in PLACEHOLDER_COMPANY_NAMES:
                st, rts = _check_company(raw_comp)
                if st == "licensed":
                    # Preserve richer stored display/legal name over raw ATS slug (e.g. 'acmerobotics' -> 'Acme Robotics UK Limited')
                    if (
                        stored_comp
                        and stored_comp.lower() not in PLACEHOLDER_COMPANY_NAMES
                        and stored_comp.lower() != raw_comp.lower()
                        and (
                            (" " not in raw_comp and " " in stored_comp)
                            or (raw_comp == raw_comp.lower() and stored_comp != stored_comp.lower())
                        )
                    ):
                        st_db, rts_db = _check_company(stored_comp)
                        if st_db == "licensed":
                            return st_db, rts_db, stored_comp, True
                    return st, rts, raw_comp, False
                if stored_comp and stored_comp.lower() != raw_comp.lower():
                    st2, rts2 = _check_company(stored_comp)
                    if st2 == "licensed":
                        return st2, rts2, stored_comp, True
                    # Fail safe: if EITHER raw_comp or stored_comp is ambiguous (or placeholder), return 'ambiguous'!
                    if st == "ambiguous" or st2 == "ambiguous" or stored_comp.lower() in PLACEHOLDER_COMPANY_NAMES:
                        return "ambiguous", [], stored_comp, True
                    return "absent", [], stored_comp, True
                return st, rts, raw_comp, False

            # Blank or placeholder incoming company -> resolve from stored_jobs_index
            if stored_comp and stored_comp.lower() not in PLACEHOLDER_COMPANY_NAMES:
                st, rts = _check_company(stored_comp)
                return st, rts, stored_comp, True
            # Still blank or placeholder -> fail safe (NEVER count as revoked!)
            return "ambiguous", [], stored_comp or raw_comp, True

        for job in all_jobs:
            title = str(job.get("title") or "").lower()
            loc = str(job.get("location") or "").lower()
            url = (job.get("url") or "").strip()
            if not url:
                continue
            job_id = get_job_id_from_url(url)
            company = str(job.get("company") or "").strip()
            bucket = _source_bucket(job)
            is_stored_row = bool(job.get("_already_in_db")) or (job_id in all_stored_ids)
            is_reread_attempt = bool(job.get("_reread_attempted"))
            if is_reread_attempt:
                reread_attempted_ids.add(job_id)

            # ---- STORED JOB PATH (touches + full-record re-screens + rotating re-reads) ----
            if is_stored_row:
                stored_row = stored_jobs_index.get(job_id) or {}
                closing_iso = parse_date_to_iso(job.get("closing_date") or "") or extract_closing_date(job.get("description") or "")
                if closing_iso and closing_iso < today_iso:
                    excluded_expired += 1
                    expired_stored_delete_ids.add(job_id)
                    continue
                job["closing_date"] = closing_iso or None

                # Resolve & check sponsor licence (ONLY confirmed 'absent' revokes a stored job!)
                st, routes, eff_company, resolved_from_db = _resolve_stored_company_and_match(job, job_id)
                if eff_company and eff_company.lower() not in PLACEHOLDER_COMPANY_NAMES:
                    stored_checked += 1
                    rev_bucket_checked[bucket] = rev_bucket_checked.get(bucket, 0) + 1
                    rev_bucket_employers.setdefault(bucket, set()).add(eff_company.lower())
                    if st == "absent":
                        stored_revoked += 1
                        rev_bucket_revoked[bucket] = rev_bucket_revoked.get(bucket, 0) + 1
                        stored_absent_counter[eff_company] += 1
                        rev_bucket_absent_counter.setdefault(bucket, Counter())[eff_company] += 1
                        rev_bucket_absent_employers.setdefault(bucket, set()).add(eff_company.lower())
                        rev_bucket_absent_jobs.setdefault(bucket, []).append(job)
                        refused_absent_counter[eff_company] += 1
                        if bucket == "teaching_vacancies":
                            refused_tv_schools.add(eff_company)
                        # Withhold touch so expired/revoked employer ages out safely
                        continue

                # Case 1: Cached stub (_already_in_db) -> touch path (never filtered by history_*.json!)
                if job.get("_already_in_db"):
                    if is_reread_attempt:
                        reread_failed += 1
                    # Repair stale wrong visa_routes immediately on cached 'licensed' touch!
                    if st == "licensed" and routes:
                        new_r_str = ", ".join(routes)
                        old_r_str = str(stored_row.get("visa_routes") or "").strip()
                        if new_r_str != old_r_str:
                            route_updates[job_id] = new_r_str
                    new_jobs.append(job)
                    continue

                # Case 2: Full-record stored job OR successful rotating re-read
                desc = str(job.get("description") or "").strip()
                confirmed_refusal_flag = bool(job.get("_confirmed_refusal"))
                if not confirmed_refusal_flag and len(desc) < 80:
                    # Transient unread advert on stored job -> fall back to preserved touch (NEVER delete!)
                    if is_reread_attempt:
                        reread_failed += 1
                    job["_already_in_db"] = True
                    new_jobs.append(job)
                    continue

                full_screen_checked += 1
                ref_bucket_checked[bucket] = ref_bucket_checked.get(bucket, 0) + 1
                if eff_company:
                    ref_bucket_employers.setdefault(bucket, set()).add(eff_company.lower())

                # Re-run refusal, ineligible title, and 4-step foreign-relocation checks!
                refusal_reason = ""
                if confirmed_refusal_flag:
                    refusal_reason = str(job.get("_refusal_reason") or "application form refuses sponsorship")
                elif excludes_visa_sponsorship(desc, title=job.get("title") or ""):
                    refusal_reason = "advert refuses sponsorship"
                else:
                    spons_conf = bool(job.get("sponsorship_confirmed")) or confirms_visa_sponsorship(desc, title=job.get("title") or "")
                    job["sponsorship_confirmed"] = spons_conf
                    if is_ineligible_skilled_worker_title(job.get("title") or "", sponsorship_confirmed=spons_conf):
                        refusal_reason = "job title not eligible"

                if not refusal_reason:
                    norm_loc, is_foreign_move = _normalize_stored_location_for_d1(
                        job.get("location") or "",
                        stored_row.get("location") or "",
                        url,
                        company=eff_company,
                    )
                    if is_foreign_move:
                        refusal_reason = "not in the UK"
                    elif norm_loc:
                        job["location"] = norm_loc

                if refusal_reason:
                    ref_candidates[job_id] = (bucket, job, refusal_reason)
                    if is_reread_attempt:
                        reread_refused += 1
                    if refusal_reason in ("advert refuses sponsorship", "application form refuses sponsorship"):
                        excluded_no_spons += 1
                    elif refusal_reason == "job title not eligible":
                        excluded_ineligible += 1
                    continue

                # Passed all screens -> preserve stored visa_routes & company where needed and upsert in place!
                if is_reread_attempt:
                    reread_succeeded += 1
                if st == "licensed" and routes:
                    job["visa_routes"] = ", ".join(routes)
                else:
                    stored_vr = str(stored_row.get("visa_routes") or "").strip()
                    if stored_vr and stored_vr.lower() != "unknown":
                        job["visa_routes"] = stored_vr
                if resolved_from_db or st == "ambiguous" or (not company or company.lower() in PLACEHOLDER_COMPANY_NAMES):
                    stored_comp = str(stored_row.get("company") or "").strip()
                    if stored_comp:
                        job["company"] = stored_comp
                new_jobs.append(job)
                continue

            # ---- BRAND-NEW JOB PATH ----
            matches_title = True
            if profile.target_terms:
                from rapidfuzz import fuzz
                matches_title = any(
                    fuzz.partial_ratio(term.lower(), title) > 75 or fuzz.token_set_ratio(term.lower(), title) > 75
                    for term in profile.target_terms
                )

            url_lower = url.lower()
            company_lower = company.lower()
            is_uk_public_portal = (
                "jobs.nhs.uk" in url_lower
                or "jobs.scot.nhs.uk" in url_lower
                or "jobs.justice.gov.uk" in url_lower
                or "civilservicejobs.service.gov.uk" in url_lower
                or "teaching-vacancies.service.gov.uk" in url_lower
                or "nhs" in company_lower
            )
            matches_loc = is_uk_location(job.get("location") or "", url=url, company=company)

            if matches_loc and profile.target_locations:
                broad_uk_terms = {"uk", "gb", "united kingdom"}
                user_searched_broad = any(l.lower() in broad_uk_terms for l in profile.target_locations)
                if is_uk_public_portal and user_searched_broad:
                    matches_loc = True
                else:
                    common_uk_locs = {
                        "uk", "united kingdom", "gb", "england", "scotland", "wales",
                        "northern ireland", "london", "manchester", "birmingham", "leeds",
                        "glasgow", "liverpool", "newcastle", "sheffield", "belfast",
                        "bristol", "edinburgh", "cardiff",
                    }
                    if user_searched_broad:
                        matches_loc = any(re.search(r"\b" + re.escape(uk_term) + r"\b", loc) for uk_term in common_uk_locs)
                    else:
                        from rapidfuzz import fuzz
                        matches_loc = any(
                            fuzz.partial_ratio(l.lower(), loc) > 75 or fuzz.token_set_ratio(l.lower(), loc) > 75
                            for l in profile.target_locations
                        )

            if not (matches_title and matches_loc):
                continue

            closing_iso = parse_date_to_iso(job.get("closing_date") or "") or extract_closing_date(job.get("description") or "")
            if closing_iso and closing_iso < today_iso:
                excluded_expired += 1
                continue
            job["closing_date"] = closing_iso or None

            if len(str(job.get("description") or "").strip()) < 80:
                held_unread += 1
                continue
            if excludes_visa_sponsorship(job.get("description") or "", title=job.get("title") or ""):
                _remember_rejection(job, "advert refuses sponsorship")
                excluded_no_spons += 1
                continue

            st, routes = _check_company(company)
            if st == "licensed":
                job["visa_routes"] = ", ".join(routes)
                job["sponsorship_confirmed"] = bool(job.get("sponsorship_confirmed")) or confirms_visa_sponsorship(
                    job.get("description") or "", title=job.get("title") or ""
                )
                if is_ineligible_skilled_worker_title(job.get("title") or "", sponsorship_confirmed=job["sponsorship_confirmed"]):
                    _remember_rejection(job, "job title not eligible")
                    excluded_ineligible += 1
                    continue
                if url not in history:
                    print(f"[{profile.name}] Found: {company} - {job['title']}")
                    new_jobs.append(job)
                    history.add(url)
            elif st == "ambiguous":
                refused_ambiguous_counter[company] += 1
                if bucket == "teaching_vacancies":
                    refused_tv_schools.add(company)
            else:
                # Never cache 'employer not on the register' in rejected_jobs!
                refused_absent_counter[company] += 1
                if bucket == "teaching_vacancies":
                    refused_tv_schools.add(company)

        # ---- CIRCUIT BREAKER 1: Revoked-Share Breaker (Global >15% abort; Single-Portal >25% quarantine!) ----
        if stored_checked >= 50 and (stored_revoked / stored_checked) > 0.15:
            top20 = (stored_absent_counter or refused_absent_counter).most_common(20)
            raise SystemExit(
                f"[Breaker] Global revocation share tripped: {stored_revoked}/{stored_checked} "
                f"({stored_revoked / stored_checked:.1%} > 15%). Top absent: {top20}. Aborting before any writes."
            )
        new_job_ids = {
            get_job_id_from_url((j.get("url") or "").strip())
            for j in new_jobs
            if (j.get("url") or "").strip()
        }
        for bkt, b_chk in sorted(rev_bucket_checked.items()):
            b_rev = rev_bucket_revoked.get(bkt, 0)
            b_emp = len(rev_bucket_employers.get(bkt, set()))
            if b_chk >= 20 and b_emp >= 3 and (b_rev / b_chk) > 0.25:
                b_abs_emp = len(rev_bucket_absent_employers.get(bkt, set()))
                top20 = rev_bucket_absent_counter.get(bkt, Counter()).most_common(20)
                print(
                    f"[Breaker] QUARANTINED revocation portal={bkt}: {b_rev}/{b_chk} "
                    f"across {b_abs_emp}/{b_emp} absent/checked employers ({b_rev / b_chk:.1%} > 25%). "
                    f"Preserving stored rows as touches; healthy portals continue. Top absent: {top20}"
                )
                for j in rev_bucket_absent_jobs.get(bkt, []):
                    j_url = (j.get("url") or "").strip()
                    j_id = get_job_id_from_url(j_url) if j_url else ""
                    if j_id and j_id in new_job_ids:
                        continue
                    j["_already_in_db"] = True
                    new_jobs.append(j)
                    if j_id:
                        new_job_ids.add(j_id)

        # ---- CIRCUIT BREAKER 2: Refusal-Spike Breaker (Global >15% abort; Single-Platform >25% quarantine!) ----
        if full_screen_checked >= 20 and (len(ref_candidates) / full_screen_checked) > 0.15:
            offending = [
                (jid, j.get("company"), j.get("title"), rsn)
                for jid, (_, j, rsn) in list(ref_candidates.items())[:20]
            ]
            raise SystemExit(
                f"[Breaker] Global refusal spike tripped: {len(ref_candidates)}/{full_screen_checked} "
                f"({len(ref_candidates) / full_screen_checked:.1%} > 15%). Top offending: {offending}. Aborting before writes."
            )

        ref_by_bucket: Dict[str, List[Tuple[str, Dict, str]]] = {}
        for jid, (bkt, j, rsn) in ref_candidates.items():
            ref_by_bucket.setdefault(bkt, []).append((jid, j, rsn))

        immediate_delete_ids: Set[str] = set(expired_stored_delete_ids)
        for bkt, items in ref_by_bucket.items():
            b_chk = ref_bucket_checked.get(bkt, 0)
            b_emp = len(ref_bucket_employers.get(bkt, set()))
            if b_chk >= 10 and b_emp >= 3 and (len(items) / b_chk) > 0.25:
                # Quarantine ONLY this platform: keep rows as touches, do NOT write to rejected_jobs!
                sample = [(jid, j.get("company"), j.get("title"), rsn) for jid, j, rsn in items[:20]]
                print(
                    f"[Breaker] QUARANTINED platform={bkt}: {len(items)}/{b_chk} across {b_emp} employers "
                    f"({len(items) / b_chk:.1%} > 25%). Preserving rows as touches (not cached in rejected_jobs). "
                    f"Sample: {sample}"
                )
                for jid, j, _ in items:
                    j["_already_in_db"] = True
                    new_jobs.append(j)
            else:
                for jid, j, rsn in items:
                    _remember_rejection(j, rsn)
                    immediate_delete_ids.add(jid)

        # ---- Post-Cutover Observability Logs ----
        if refused_absent_counter:
            print(f"[Matcher] Top refused 'absent' employers: {refused_absent_counter.most_common(20)}")
        if refused_ambiguous_counter:
            print(f"[Matcher] Top refused 'ambiguous' employers: {refused_ambiguous_counter.most_common(20)}")
        if refused_tv_schools:
            print(f"[Matcher] All refused Teaching Vacancies schools ({len(refused_tv_schools)}): {sorted(refused_tv_schools)}")
        print(
            f"[ReRead] due={len(reread_budget.due_ts)} oldest_age_days={reread_budget.oldest_age_days} "
            f"attempted={len(reread_attempted_ids)} succeeded={reread_succeeded} "
            f"failed={reread_failed} refused={reread_refused}"
        )
        if held_unread:
            print(f"[{profile.name}] Held back {held_unread} jobs whose advert could not be read. They are tried again next run.")
        if excluded_no_spons:
            print(f"[{profile.name}] Filtered out {excluded_no_spons} roles explicitly excluding visa sponsorship.")
        if excluded_ineligible:
            print(f"[{profile.name}] Filtered out {excluded_ineligible} Skilled Worker-ineligible roles.")
        if excluded_expired:
            print(f"[{profile.name}] Filtered out {excluded_expired} expired closing-date roles.")

        if new_jobs or immediate_delete_ids or reread_attempted_ids:
            before_dedup = len(new_jobs)
            new_jobs = deduplicate_cross_source_jobs(
                new_jobs,
                stored_competitors=live_stored_competitors,
                stored_competitors_ok=True,
            )
            if len(new_jobs) < before_dedup:
                print(f"[{profile.name}] Cross-source semantic dedup removed {before_dedup - len(new_jobs)} overlapping duplicates (Direct ATS prioritised).")
            process_destinations(
                new_jobs,
                profile,
                stored_jobs_index=stored_jobs_index,
                immediate_delete_ids=immediate_delete_ids,
                reread_attempted_ids=reread_attempted_ids,
                route_updates=route_updates,
            )
            with open(history_file, "w") as f:
                json.dump(list(history), f)
            print(f"[{profile.name}] Processed {len(new_jobs)} jobs.\n")
        else:
            print(f"[{profile.name}] No new jobs today.\n")

        # Atomic _meta + job_sources save ONLY AFTER all brakes, circuit-breakers, AND job touches/writes have succeeded!
        if store.usable:
            store.set_meta("register_count", {"count": len(sponsors)})
            if _LAST_PRIVATE_SOURCES_COUNT > 0:
                store.set_meta("private_sources_count", {"count": _LAST_PRIVATE_SOURCES_COUNT})
        store.save()


async def run_discovery(names: int = 4000, workable_names: int = 80, teamtailor_names: int = 300) -> None:
    """Looks for new boards daily + re-probes up to 200 'missing' boards older than 30 days."""
    store = get_store()
    sponsors, tenant_ids = fetch_sponsors_and_generate_tenants(set(), store=store)
    if not sponsors:
        raise SystemExit("The sponsor register could not be read.")
    set_sponsors(sponsors)
    if not store.usable:
        raise SystemExit("job_sources is missing. Run 1-migration.sql first.")
    before = len(store.sources)
    variants = {v for name in sponsors for v in name_variants(name)}
    sem = asyncio.Semaphore(10)
    scraper_by_platform = {platform_of(s): s for s in TENANT_SCRAPERS}

    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=20), headers={"User-Agent": USER_AGENT}) as session:
        # 1. Starvation-free re-probe of up to 200 'missing' boards older than 30 days (oldest first!)
        reprobe_rows = store.missing_reprobe_candidates(
            list(scraper_by_platform.keys()) + ["workable", "teamtailor"]
        )
        if reprobe_rows:
            print(f"[Discovery] Re-probing {len(reprobe_rows)} 'missing' boards older than 30 days...")
            w_state: Dict = {"forms": 10 ** 6}
            t_state: Dict = {}
            for row in reprobe_rows:
                plat, slug = row["platform"], row["slug"]
                if plat in scraper_by_platform:
                    await read_board(scraper_by_platform[plat], session, slug, sem, reprobe=True)
                elif plat == "workable" and not w_state.get("aborted"):
                    await fetch_workable(session, slug, state=w_state, reprobe=True)
                elif plat == "teamtailor" and not t_state.get("stopped"):
                    await fetch_teamtailor(session, slug, t_state, reprobe=True)
            store.save(discovery_mode=True)

        # 2. Incremental discovery per platform (ignore_duplicates=True preserves concurrent scrape rows!)
        for scraper in TENANT_SCRAPERS:
            plat = platform_of(scraper)
            chosen = store.next_slice(plat, tenant_ids, names)
            results = await asyncio.gather(*(read_board(scraper, session, n, sem, discovery=True) for n in chosen))
            print(f"[Discovery] {plat}: {sum(1 for _, j in results if j)} boards from {len(chosen)} names.")
            store.save(discovery_mode=True)

        state: Dict = {"forms": 10 ** 6}
        for name in store.next_slice("workable", variants, workable_names):
            if state.get("aborted"):
                break
            await fetch_workable(session, name, state=state, discovery=True)
        store.save(discovery_mode=True)

        state = {}
        for name in store.next_slice("teamtailor", variants, teamtailor_names):
            if state.get("stopped"):
                break
            await fetch_teamtailor(session, name, state, discovery=True)
        store.save(discovery_mode=True)

    print(f"[Discovery] {len(store.sources) - before} new boards remembered.")
