import csv
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .db_cache import load_private_sponsor_sources

_PRIVATE_SOURCES_LOADED = False
_LAST_PRIVATE_SOURCES_COUNT = 0
WORKDAY_BOARDS: List[Dict[str, str]] = []

REGISTER_PAGE = "https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers"
ALLOWED_REGISTER_HOSTS = frozenset({"www.gov.uk", "assets.publishing.service.gov.uk"})

# Truncation safety floors (measured on full raw register before industry keyword filtering)
MIN_SPONSOR_ROWS = 90_000
COLD_START_MIN_SPONSOR_ROWS = 115_000
MAX_RELATIVE_DROP_RATIO = 0.10

GENERIC_COMPANY_TOKENS = frozenset({
    "care", "services", "service", "uk", "operations", "group", "limited", "ltd",
    "plc", "llp", "holdings", "solutions", "consulting", "consultancy", "management",
    "partners", "healthcare", "health", "trust", "nhs", "foundation", "global",
    "international", "europe", "britain", "british", "london", "england", "scotland",
    "wales", "company", "co", "technologies", "technology", "systems", "digital",
    "recruitment", "staffing", "support", "home", "homecare", "medical", "clinical",
    "academy", "school", "schools", "college", "university",
})

# Verified active UK licensed sponsors (every entry verified against the 126,928-row GOV.UK register)
PRIORITY_TENANTS = {
    # UK FinTech, Digital Banks, Quant & Payments
    "monzo", "stripe", "wise", "revolut", "starlingbank", "checkout", "checkoutcom",
    "oaknorth", "tide", "lendable", "airwallex", "adyen", "sumup", "mollie",
    "plaid", "coinbase", "binance", "payoneer", "gocardless", "zopa",
    "truelayer", "curve", "cleo", "marshmallow", "moneybox", "pleo", "klarna",
    "kroo", "clearbank", "flagstone", "abound", "fundingcircle", "thought-machine",
    "form3", "boku", "trading212", "freetrade", "taptapsend", "lemfi", "moniepoint",
    "complyadvantage", "elliptic", "b2c2", "wayflyer", "capchase",
    "point72", "janestreet", "imc", "optiver", "citadel", "twosigma",
    # UK & London AI, Frontier Tech, Defence & Biotech
    "openai", "anthropic", "wayve", "elevenlabs", "cohere", "isomorphiclabs",
    "scaleai", "deepmind", "synthesia", "quantexa", "darktrace", "benevolentai",
    "oxfordnanopore", "healx", "helsing", "graphcore", "riverlane", "basecamp-research",
    "accurx", "flohealth", "harvey", "legora", "perplexity",
    # Cloud, Data, Cyber, Gaming & Enterprise SaaS with UK Hubs
    "cloudflare", "palantir", "databricks", "snowflake", "datadog", "okta",
    "figma", "vercel", "samsara", "intercom", "asana",
    "twilio", "snyk", "grafana", "atlassian", "canva", "hubspot",
    "crowdstrike", "wiz", "zendesk", "miro", "rippling", "beamery", "contentful",
    "algolia", "humaans", "improbable",
    "epicgames", "rockstargames", "supercell", "foundry", "cityfibre", "oliverwyman",
    # Consumer Tech, Energy, Media & Retail with UK Hubs
    "deliveroo", "trainline", "asos", "farfetch", "gousto", "skyscanner",
    "spotify", "airbnb", "reddit", "pinterest", "duolingo", "roblox", "wolt",
    "getyourguide", "ocado", "ocadotechnology", "octopusenergy", "krakentech",
    "multiverse", "paddle", "charlotte-tilbury", "wpp",
    "autotrader", "carwow", "motorway", "butternutbox", "gymshark",
    "freenow", "preply", "coursera",
}

WORKABLE_PRIORITY_TENANTS = {
    "methods", "charlotte-tilbury", "ubds", "filtronic", "costello-medical",
    "kroo", "organox", "fifty-five",
    "legatics", "itrs", "cambridge-gan-devices",
    "nu-quantum", "cdp", "woozle-research", "islacare",
    "javelin-global-commodities", "yapily", "permutable",
    "bmll", "civica", "dayshape",
    "jagex", "feeld", "control-risks", "engine-by-starling", "wateraid", "suade",
}

# Explicit verified aliases -> exact GOV.UK Home Office Register organisation names
CUSTOM_COMPANY_MAPPING: Dict[str, str] = {
    # Core Tech / FinTech / AI / Retail / Energy
    "wise": "wise payments limited",
    "meta": "facebook uk",
    "google": "google (uk) limited",
    "deepmind": "google (uk) limited",
    "monzo": "monzo bank ltd",
    "revolut": "revolut ltd",
    "amazon": "amazon uk services ltd",
    "stripe": "stripe payments uk ltd",
    "deliveroo": "roofoods ltd t/a deliveroo",
    "cloudflare": "cloudflare limited",
    "oaknorth": "oaknorth bank plc",
    "palantir": "palantir technologies uk limited",
    "starlingbank": "starling bank limited",
    "engine-by-starling": "starling bank limited",
    "checkout": "checkout ltd",
    "checkoutcom": "checkout ltd",
    "tide": "tide platform ltd",
    "lendable": "lendable operations ltd",
    "wayve": "wayve technologies ltd",
    "elevenlabs": "eleven labs ltd",
    "isomorphiclabs": "isomorphic labs limited",
    "janestreet": "jane street europe limited",
    "imc": "imc london limited",
    "twosigma": "two sigma international limited",
    "trainline": "trainline.com ltd",
    "asos": "asos.com",
    "farfetch": "farfetch uk limited",
    "openai": "openai uk ltd",
    "anthropic": "anthropic limited",
    "databricks": "databricks uk limited",
    "snowflake": "snowflake computing u.k. limited",
    "datadog": "datadog ireland limited",
    "airwallex": "airwallex (uk) limited",
    "adyen": "adyen n.v. london branch",
    "sumup": "sumup payments limited",
    "coinbase": "cb payments ltd",
    "spotify": "spotify limited",
    "airbnb": "airbnb uk limited",
    "figma": "figma uk limited",
    "okta": "okta uk ltd",
    "twilio": "twilio uk limited",
    "samsara": "samsara networks limited",
    "quantexa": "quantexa ltd",
    "octopusenergy": "octopus energy limited",
    "ocado": "ocado central services limited",
    "ocadotechnology": "ocado central services limited",
    "gocardless": "gocardless limited",
    "truelayer": "truelayer limited",
    "moneybox": "digital moneybox limited",
    "multiverse": "multiverse group limited",
    "synthesia": "synthesia limited",
    "oxfordnanopore": "oxford nanopore technologies plc.",
    "cohere": "cohere uk ltd",
    "intercom": "intercom software uk limited",
    "asana": "asana software uk limited",
    "reddit": "reddit uk ltd",
    "pinterest": "pinterest uk",
    "duolingo": "duolingo uk limited",
    "roblox": "roblox uk limited",
    "vercel": "vercel uk limited",
    "kroo": "kroo bank ltd",
    "thought-machine": "thought machine group limited",
    "charlotte-tilbury": "islestarr holdings limited",
    "basecamp-research": "basecamp research",
    "krakentech": "kraken technologies limited",
    "butternutbox": "dogmates ltd t/a butternut box",
    "flohealth": "flo health uk limited",
    "fundingcircle": "funding circle ltd",
    "rockstargames": "rockstar games uk limited",
    "epicgames": "epic games uk ltd",
    "oliverwyman": "oliver wyman limited",
    "trading212": "trading 212 uk ltd",
    "taptapsend": "taptap send uk ltd.",
    "autotrader": "autotrader limited",
    "cityfibre": "cityfibre holdings ltd",
    "clearbank": "clearbank group holdings limited",
    "lemfi": "rightcard payment services limited t/a lemonade finance",
    "robinai": "robin ai limited",
    "scaleai": "scale ai limited",
    "rippling": "rippling uk limited",
    "cdp": "cambridge design partnership ltd",
    "bmll": "bmll technologies limited",
    "islacare": "islacare ltd",
    "methods": "methods business and digital technology",
    "ubds": "ubds it consulting ltd",
    "fifty-five": "fifty-five uk ltd t/a fifty-five",
    # Audited PRIORITY_TENANTS & WORKABLE_PRIORITY_TENANTS explicit mappings
    "abound": "fintern ltd",
    "atlassian": "atlassian (uk) operations limited",
    "binance": "binance europe limited",
    "boku": "boku network services uk ltd",
    "canva": "canva uk operations limited",
    "citadel": "citadel enterprise europe limited",
    "cleo": "cleo ai ltd",
    "complyadvantage": "ivxs uk limited",
    "control-risks": "control risks group limited",
    "costello-medical": "costello medical consulting limited",
    "darktrace": "darktrace holdings limited",
    "dayshape": "dayshape software ltd",
    "elliptic": "elliptic enterprises limited",
    "flagstone": "flagstone group limited",
    "form3": "form3 technology limited",
    "freenow": "transopco uk ltd",
    "gousto": "sca investments t/a gousto",
    "grafana": "grafana labs ltd",
    "harvey": "harvey ai uk ltd",
    "hubspot": "hubspot uk holdings limited",
    "humaans": "humaans software uk limited",
    "improbable": "improbable worlds ltd",
    "itrs": "itrs group ltd",
    "klarna": "klarna bank ab uk branch",
    "legora": "judilica uk ltd t/a legora",
    "marshmallow": "marshmallow technology ltd",
    "miro": "miro emea uk ltd.",
    "mollie": "mollie b.v.",
    "motorway": "motorway online limited",
    "paddle": "paddle.com market limited",
    "permutable": "permutable technologies limited",
    "perplexity": "perplexity ai ltd",
    "plaid": "plaid financial ltd",
    "pleo": "pleo technologies ltd",
    "preply": "preply uk services limited",
    "suade": "suade labs ltd",
    "wiz": "wiz cloud limited",
    "wolt": "wolt development uk ltd",
    "wpp": "wpp 2005 limited",
    "zopa": "zopa bank limited",
    # Major UK Employers, Oracle / Portal / NHS / Universities
    "marks & spencer": "marks and spencer group plc",
    "marks and spencer": "marks and spencer group plc",
    "vodafone": "vodafone limited",
    "dwp digital": "department for work and pensions",
    "barclays": "barclays bank plc",
    "siemens": "siemens holdings plc (including siemens plc)",
    "airbus": "airbus operations limited",
    "pwc": "pricewaterhousecoopers llp",
    "tesco": "tesco stores limited",
    "goldman sachs": "goldman sachs international",
    "nuffield health": "nuffield health - hospitals division",
    "pret a manger": "pret a manger (europe) limited",
    "oxford university hospitals nhs foundation trust": "oxford university hospitals nhs trust",
    "mersey care nhs foundation trust": "mersey care nhs trust",
    "durham university": "university of durham",
    "keele university": "keele university - human resources",
    "royal holloway, university of london": "royal holloway and bedford new college",
    "birkbeck, university of london": "birkbeck college",
    "teesside university": "university of teesside",
    "ulster university": "university of ulster",
    "soas university of london": "school of oriental and african studies",
    "university of hertfordshire": "university of hertfordshire higher education corporation",
    "entain": "entain marketing (uk) limited",
    "pa consulting": "pa holdings limited",
    "version 1": "version 1 solutions limited",
    "capital one": "capital one (europe) plc",
    "ucl": "university college london",
    "practice plus group - health in justice": "practice plus group health and rehabilitation services limited",
    "priory healthcare": "priory group",
}

PRIVATE_COMPANY_MAPPING: Dict[str, str] = {}
_WARNED_STALE_PRIVATE_MAPPINGS: Set[Tuple[str, str]] = set()


def hydrate_private_sponsor_sources(force: bool = False, store=None) -> int:
    """Merge private curated sponsor slugs, Workday boards & legal-name aliases from Supabase.

    Fail-closed on persistent Supabase errors and zero-row RLS regressions when a prior
    `_meta/private_sources_count` > 0 exists. Returns total active private source items loaded.
    """
    global _PRIVATE_SOURCES_LOADED, _LAST_PRIVATE_SOURCES_COUNT
    if _PRIVATE_SOURCES_LOADED and not force:
        return _LAST_PRIVATE_SOURCES_COUNT

    extra_priority, extra_workable, extra_mappings, extra_workday = load_private_sponsor_sources()
    from .db_cache import FEED_BOARDS

    total_loaded = (
        len(extra_priority)
        + len(extra_workable)
        + len(extra_mappings)
        + len(extra_workday)
        + len(FEED_BOARDS.get("teamtailor") or [])
        + len(FEED_BOARDS.get("oracle") or [])
    )

    if store is not None:
        if not store.usable:
            print("[Private Sources] Warning: SourceStore unavailable; cannot verify _meta/private_sources_count.")
        else:
            prev_count = int(store.get_meta("private_sources_count").get("count") or 0)
            if prev_count > 0 and total_loaded == 0:
                raise RuntimeError(
                    f"scraper_sources returned 0 active rows (previous count={prev_count}); "
                    "possible RLS or service_role key regression. Aborting before writes."
                )

    if extra_priority:
        PRIORITY_TENANTS.update(extra_priority)
    if extra_workable:
        WORKABLE_PRIORITY_TENANTS.update(extra_workable)
    PRIVATE_COMPANY_MAPPING.clear()
    _WARNED_STALE_PRIVATE_MAPPINGS.clear()
    if extra_mappings:
        PRIVATE_COMPANY_MAPPING.update(extra_mappings)
    if extra_workday:
        existing_wd = {(b.get("tenant"), b.get("wd"), b.get("site")) for b in WORKDAY_BOARDS}
        for b in extra_workday:
            key = (b.get("tenant"), b.get("wd"), b.get("site"))
            if key not in existing_wd:
                existing_wd.add(key)
                WORKDAY_BOARDS.append(b)
    _LAST_PRIVATE_SOURCES_COUNT = total_loaded
    _PRIVATE_SOURCES_LOADED = True
    return total_loaded


def _validate_gov_url(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_REGISTER_HOSTS:
        raise ValueError(f"Blocked untrusted register URL: {url!r}")


def _safe_gov_get(
    url: str,
    timeout: int = 20,
    max_redirects: int = 5,
    headers: Optional[Dict[str, str]] = None,
) -> requests.Response:
    """Hop-by-hop redirect-validated HTTPS GET against ALLOWED_REGISTER_HOSTS with verify=True."""
    current = url
    for _ in range(max_redirects + 1):
        _validate_gov_url(current)
        req_kwargs = {"timeout": timeout, "verify": True, "allow_redirects": False}
        if headers:
            req_kwargs["headers"] = headers
        resp = requests.get(current, **req_kwargs)
        if resp.status_code in (301, 302, 303, 307, 308):
            location = (resp.headers or {}).get("Location") or (resp.headers or {}).get("location")
            if not location:
                raise RuntimeError(f"Redirect response {resp.status_code} missing Location header")
            current = urljoin(current, location)
            continue
        resp.raise_for_status()
        return resp
    raise RuntimeError(f"Too many redirects fetching register from {url}")


def _download_register() -> requests.Response:
    """Always takes the latest CSV linked from GOV.UK with hop-by-hop allowlist & gzip-safe Content-Length."""
    page = _safe_gov_get(REGISTER_PAGE, timeout=20)
    links = [
        a["href"]
        for a in BeautifulSoup(page.text, "html.parser").find_all("a", href=True)
        if a["href"].endswith(".csv") and "Worker_and_Temporary_Worker" in a["href"]
    ]
    if not links:
        raise RuntimeError("GOV.UK page has no register file")
    csv_url = urljoin(REGISTER_PAGE, links[0])
    resp = _safe_gov_get(csv_url, timeout=60, headers={"Accept-Encoding": "identity"})
    resp_headers = getattr(resp, "headers", None) or {}
    content_encoding = str(
        resp_headers.get("Content-Encoding") or resp_headers.get("content-encoding") or ""
    ).strip().lower()
    content_length_raw = str(
        resp_headers.get("Content-Length") or resp_headers.get("content-length") or ""
    ).strip()
    if content_length_raw.isdigit() and (not content_encoding or content_encoding == "identity"):
        expected = int(content_length_raw)
        actual = len(resp.content)
        if actual != expected:
            raise RuntimeError(
                f"GOV.UK register download truncated: received {actual} bytes, Content-Length={expected}"
            )
    print(f"[Register] Using {links[0].rsplit('/', 1)[-1]}")
    return resp


def _check_register_truncation(row_count: int, last_good_count: int = 0) -> None:
    """Abort loudly if the parsed GOV.UK register is truncated against absolute or relative floors."""
    if row_count < MIN_SPONSOR_ROWS:
        raise RuntimeError(
            f"GOV.UK register row count {row_count} is below hard floor {MIN_SPONSOR_ROWS}."
        )
    if last_good_count > 0:
        min_allowed = int(last_good_count * (1.0 - MAX_RELATIVE_DROP_RATIO))
        if row_count < min_allowed:
            raise RuntimeError(
                f"GOV.UK register dropped >10% ({last_good_count} -> {row_count}; min allowed {min_allowed})."
            )
    elif row_count < COLD_START_MIN_SPONSOR_ROWS:
        raise RuntimeError(
            f"GOV.UK register cold-start row count {row_count} is below {COLD_START_MIN_SPONSOR_ROWS}."
        )


def name_variants(raw_name: str) -> Set[str]:
    """Board names a company might use: 'thoughtmachine' and 'thought-machine'."""
    name = re.sub(r"\(.*?\)", " ", (raw_name or "").lower()).replace("&", " and ")
    name = re.sub(r"\b(limited|ltd|plc|llp|uk)\b\.?", " ", name)
    words = re.findall(r"[a-z0-9]+", name)
    return {v for v in ("".join(words), "-".join(words)) if 3 < len(v) <= 60}


def _clean_slug_from_name(raw_name: str) -> str:
    """Single canonical tenant-slug generator shared between fetch_sponsors_and_generate_tenants & Step 5."""
    clean_name = (
        (raw_name or "").lower()
        .replace(" (uk)", "")
        .replace(" ltd", "")
        .replace(" limited", "")
        .replace(" plc", "")
        .replace(" llp", "")
        .replace(" uk", "")
    )
    return re.sub(r"[^a-z0-9]", "", clean_name)


def fetch_sponsors_and_generate_tenants(
    industry_keywords: Set[str],
    store=None,
    enforce_row_floor: bool = True,
) -> Tuple[Dict[str, Set[str]], Set[str]]:
    hydrate_private_sponsor_sources(store=store)
    print(f"Fetching the latest UK Register of Licensed Sponsors CSV and filtering by {len(industry_keywords)} industry keywords...")

    try:
        resp = _download_register()

        sponsors: Dict[str, Set[str]] = {}
        tenant_ids: Set[str] = set()

        decoded_content = resp.content.decode("utf-8-sig")
        reader = csv.reader(decoded_content.splitlines())

        for row in reader:
            if row and len(row) > 4:
                raw_name = row[0].strip().lower()
                if raw_name in ("organisation name", "organization name"):
                    continue
                visa_route = row[4].strip()
                if not raw_name:
                    continue
                if raw_name not in sponsors:
                    sponsors[raw_name] = set()
                if visa_route:
                    sponsors[raw_name].add(visa_route)

                if not industry_keywords or any(kw in raw_name for kw in industry_keywords):
                    clean_name = _clean_slug_from_name(raw_name)
                    if len(clean_name) > 3:
                        tenant_ids.add(clean_name)

        if enforce_row_floor:
            last_good = 0
            if store is not None and store.usable:
                last_good = int(store.get_meta("register_count").get("count") or 0)
            _check_register_truncation(len(sponsors), last_good_count=last_good)

        if not industry_keywords:
            tenant_ids.update(PRIORITY_TENANTS)

        print(f"Loaded {len(sponsors)} licensed sponsors.")
        print(f"Generated {len(tenant_ids)} potential ATS tenant IDs from target industries.")
        return sponsors, tenant_ids

    except Exception as e:
        print(f"Error fetching sponsors: {e}")
        return {}, set()


# ==============================================================================
# Strict O(1) Tri-State UK Home Office Sponsor Matcher
# ==============================================================================

_PURE_LEGAL_SUFFIX_RE = re.compile(
    r"(?:[\s,./-]+|^)(?:limited|ltd|plc|llp|inc|corp|corporation)\.?(?=\s|$|[),;])",
    re.IGNORECASE,
)
_HAS_PURE_LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:limited|ltd|plc|llp|inc|corp|corporation)\b\.?",
    re.IGNORECASE,
)
_SECONDARY_SUFFIX_RE = re.compile(
    r"(?:[\s,/-]+|^)(?:group|holdings|\(uk\)|u\.k\.|uk)(?=\s|$|[),;])",
    re.IGNORECASE,
)
_HR_SUFFIX_RE = re.compile(
    r"(?:\s*\((?:hr|human\s+resources)\)\s*$|\s*[-–—]\s*(?:hr|human\s+resources)\s*$)",
    re.IGNORECASE,
)
_REVERSED_TRADING_OF_RE = re.compile(
    r"(?:\(\s*(?:is\s+a\s+|a\s+)?trading\s+name\s+of\s+([^)]+)\s*\)|\b(?:is\s+a\s+|a\s+)?trading\s+name\s+of\b\s+(.+))$",
    re.IGNORECASE,
)
_PAREN_TRADING_RE = re.compile(
    r"\(\s*(?:(?<!\.)t\s*[/\\]\s*as\b|(?<!\.)t\s*[/\\]\s*a\b|(?<!\.)t\s*[/\\]\s*n\b|(?<!\.)t\.a\.?(?=\s|$)|d/b/a\b|dba\b|trad(?:ing|e)\s+as\b|trading\s+name\b|ta\b)\s*([^)]*)\)",
    re.IGNORECASE,
)
_GENERAL_TRADING_RE = re.compile(
    r"[\s.,;:/-]+(?:(?<!\.)t\s*[/\\]\s*as\b|(?<!\.)t\s*[/\\]\s*a\b|(?<!\.)t\s*[/\\]\s*n\b|(?<!\.)\bt\.a\.?(?=\s|$)|d/b/a\b|\bdba\b|\btrad(?:ing|e)\s+as\b|\btrading\s+name\b)\s*",
    re.IGNORECASE,
)
_POST_SUFFIX_TA_RE = re.compile(
    r"(\b(?:limited|ltd|plc|llp|inc|corp|corporation)\.?)[\s.,;:/-]+ta\b\s*",
    re.IGNORECASE,
)
_GLUED_TA_RE = re.compile(
    r"[\s.,;:/-]+(?<!\.)\bt\s*[/\\]\s*a(?:s)?(?=[a-z])",
    re.IGNORECASE,
)
_NON_NHS_TRUST_EXCLUSION_RE = re.compile(
    r"\b(?:academy|academies|school|schools|"
    r"college(?!\s+(?:hospital|hospitals|london\s+hospitals|healthcare)\b)|colleges|"
    r"charity|charitable|pension|pensions|investment|investments)\b",
    re.IGNORECASE,
)


def _fold_punctuation(text: str) -> str:
    s = (text or "").strip().lower()
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    s = s.replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", s).strip()


def _normalize_org_text(text: str) -> str:
    s = _fold_punctuation(text)
    s = _HR_SUFFIX_RE.sub("", s).strip()
    s = re.sub(r"\bnational\s+health\s+service\b", "nhs", s)
    s = re.sub(r"\b(?:nhs\s+foundation|foundation\s+nhs)\s+trust\b", "nhs trust", s)
    s = re.sub(r"\s*&\s*", " and ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;-")
    if s.startswith("the ") and len(s) > 4:
        s = s[4:].strip()
    return s


def _strip_pure_legal_suffix(norm_text: str) -> str:
    s = norm_text
    while True:
        new_s = re.sub(
            r"(?:^|[\s,/-]+)(?:limited|ltd|plc|llp|inc|corp|corporation)\.?(?=\s*$)",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip(" ,;.-")
        if new_s == s:
            break
        s = new_s
    return re.sub(r"\s+", " ", s).strip()


def _strip_secondary_suffixes(core: str) -> str:
    """Strip group/holdings/uk/(uk)/u.k. ONLY if >=1 distinctive non-generic token remains."""
    s = core
    while True:
        new_s = re.sub(
            r"(?:^|[\s,/-]+)(?:group|holdings|\(uk\)|u\.k\.|uk)(?=\s*$)",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip(" ,;.-")
        if new_s == s:
            break
        s = new_s
    s = re.sub(r"\s+", " ", s).strip()
    if not s or s == core:
        return ""
    tokens = re.findall(r"[a-z0-9]+", s)
    if any(t not in GENERIC_COMPANY_TOKENS and len(t) > 1 for t in tokens):
        return s
    return ""


def _split_trading_name(raw_name: str) -> Tuple[str, str, bool]:
    """Split a register entry into (legal_part, trading_part, glued_trading).

    Never produces an empty legal_part; handles reversed 'trading name of' cleanly.
    """
    folded = _fold_punctuation(raw_name)
    if not folded:
        return "", "", False

    # 1. Reversed '(is a / a) trading name of <legal>'
    m_rev = _REVERSED_TRADING_OF_RE.search(folded)
    if m_rev:
        brand_left = folded[:m_rev.start()].strip(" ,;-(")
        legal_right = (m_rev.group(1) or m_rev.group(2) or "").strip(" ,;-)")
        if legal_right and brand_left:
            return legal_right, brand_left, False

    # 2. Parenthesised trading marker '(t/a ...)' / '(ta ...)' / '(trading as ...)'
    m_par = _PAREN_TRADING_RE.search(folded)
    if m_par:
        legal_left = folded[:m_par.start()].strip(" ,;-")
        trading_mid = (m_par.group(1) or "").strip(" ,;-")
        if legal_left and trading_mid:
            return legal_left, trading_mid, False

    # 3. General markers longest-first (with (?<!\.) protecting i.t.a / r.t.a.)
    m_gen = _GENERAL_TRADING_RE.search(folded)
    if m_gen:
        legal_left = folded[:m_gen.start()].strip(" ,;-")
        trading_right = folded[m_gen.end():].strip(" ,;-'\"")
        if legal_left and trading_right:
            return legal_left, trading_right, False

    # 4. Bare 'ta' ONLY immediately following a pure legal suffix
    m_ta = _POST_SUFFIX_TA_RE.search(folded)
    if m_ta:
        legal_left = (folded[:m_ta.start()] + m_ta.group(1)).strip(" ,;-")
        trading_right = folded[m_ta.end():].strip(" ,;-'\"")
        if legal_left and trading_right:
            return legal_left, trading_right, False

    # 5. Glued 't/aThe' / 't/asThe' (index legal_part only, mark trading_part non-qualifying)
    m_glue = _GLUED_TA_RE.search(folded)
    if m_glue:
        legal_left = folded[:m_glue.start()].strip(" ,;-")
        trading_right = folded[m_glue.end():].strip(" ,;-'\"")
        if legal_left and trading_right:
            return legal_left, trading_right, True

    return folded, "", False


def _slug_variants_for_legal(raw_text: str) -> Set[str]:
    out: Set[str] = set()
    if not raw_text:
        return out
    s_clean = _clean_slug_from_name(raw_text)
    if len(s_clean) > 3:
        out.add(s_clean)
    s_and = _clean_slug_from_name(re.sub(r"\s*&\s*", " and ", raw_text.lower()))
    if len(s_and) > 3:
        out.add(s_and)
    norm = _normalize_org_text(raw_text)
    core = _strip_pure_legal_suffix(norm)
    for cand in (norm, core, _strip_secondary_suffixes(core)):
        if cand:
            sl = re.sub(r"[^a-z0-9]", "", cand)
            if len(sl) > 3:
                out.add(sl)
    return out


class _SponsorIndex:
    def __init__(self, sponsors_dict: Dict[str, Set[str]]):
        # raw_norm -> set of routes (exact register string normalised)
        self.exact_raw: Dict[str, Set[str]] = {}
        # legal_core -> set of routes (pure-legal-suffix canonical core)
        self.legal_cores: Dict[str, Set[str]] = {}
        # legal_norm (with suffix) -> canonical legal_core
        self.legal_norm_to_core: Dict[str, Set[str]] = {}
        # secondary_core -> dict(legal_core -> routes)
        self.secondary_cores: Dict[str, Dict[str, Set[str]]] = {}
        # trading_core -> dict(legal_core -> routes) (non-glued only)
        self.trading_cores: Dict[str, Dict[str, Set[str]]] = {}
        # trading_slug -> set of legal_cores owning that trading name
        self.trading_slugs: Dict[str, Set[str]] = {}
        # slug -> dict(legal_core -> routes)
        self.slug_index: Dict[str, Dict[str, Set[str]]] = {}
        # omitted_nhs_trust_core -> dict(legal_core -> routes)
        self.nhs_trust_cores: Dict[str, Dict[str, Set[str]]] = {}

        for raw_name, routes in sponsors_dict.items():
            if not raw_name:
                continue
            rset = set(routes or ())
            raw_norm = _normalize_org_text(raw_name)
            if raw_norm:
                self.exact_raw.setdefault(raw_norm, set()).update(rset)

            legal_part, trading_part, glued = _split_trading_name(raw_name)
            legal_norm = _normalize_org_text(legal_part)
            legal_core = _strip_pure_legal_suffix(legal_norm) or legal_norm
            if not legal_core:
                continue

            self.legal_cores.setdefault(legal_core, set()).update(rset)
            if legal_norm:
                self.legal_norm_to_core.setdefault(legal_norm, set()).add(legal_core)

            if re.search(r"\bnhs\b", legal_core) and re.search(r"\btrust$", legal_core):
                omitted_nhs = re.sub(r"\b(?:foundation\s+)?nhs\s+trust$", "trust", legal_core).replace("'", "")
                if omitted_nhs != legal_core and len(re.findall(r"[a-z0-9]+", omitted_nhs)) >= 3:
                    self.nhs_trust_cores.setdefault(omitted_nhs, {}).setdefault(legal_core, set()).update(rset)

            sec_core = _strip_secondary_suffixes(legal_core)
            if sec_core:
                self.secondary_cores.setdefault(sec_core, {}).setdefault(legal_core, set()).update(rset)

            # Index slugs derived from full raw_name AND legal_part
            for sl in _slug_variants_for_legal(raw_name) | _slug_variants_for_legal(legal_part):
                self.slug_index.setdefault(sl, {}).setdefault(legal_core, set()).update(rset)

            # Index trading_part (never let glued trading halves grant 'licensed')
            if trading_part and not glued:
                t_norm = _normalize_org_text(trading_part)
                t_core = _strip_pure_legal_suffix(t_norm) or t_norm
                if t_core:
                    self.trading_cores.setdefault(t_core, {}).setdefault(legal_core, set()).update(rset)
                    t_sec = _strip_secondary_suffixes(t_core)
                    if t_sec:
                        self.trading_cores.setdefault(t_sec, {}).setdefault(legal_core, set()).update(rset)
                    for tsl in _slug_variants_for_legal(trading_part):
                        self.trading_slugs.setdefault(tsl, set()).add(legal_core)


_SPONSOR_INDEX_CACHE: Dict[Tuple[int, int], _SponsorIndex] = {}


def _get_sponsor_index(sponsors_dict: Dict[str, Set[str]]) -> _SponsorIndex:
    cache_key = (id(sponsors_dict), len(sponsors_dict))
    cached = _SPONSOR_INDEX_CACHE.get(cache_key)
    if cached is not None:
        return cached
    idx = _SponsorIndex(sponsors_dict)
    if len(_SPONSOR_INDEX_CACHE) >= 2:
        _SPONSOR_INDEX_CACHE.clear()
    _SPONSOR_INDEX_CACHE[cache_key] = idx
    return idx


def _sorted_routes(routes: Set[str]) -> List[str]:
    return sorted({r.strip() for r in routes if r and r.strip()})


def _resolve_mapped_target(
    mapped_target: str,
    sponsors_dict: Dict[str, Set[str]],
    idx: _SponsorIndex,
) -> Optional[List[str]]:
    mt = _fold_punctuation(mapped_target)
    if not mt:
        return None
    if mt in sponsors_dict:
        return _sorted_routes(sponsors_dict[mt])
    mt_norm = _normalize_org_text(mt)
    if mt_norm in idx.exact_raw:
        return _sorted_routes(idx.exact_raw[mt_norm])
    mt_core = _strip_pure_legal_suffix(mt_norm) or mt_norm
    if mt_core in idx.legal_cores:
        return _sorted_routes(idx.legal_cores[mt_core])
    return None


def match_sponsor(company_name: str, sponsors_dict: Dict[str, Set[str]]) -> Tuple[str, List[str]]:
    """Strict O(1) tri-state sponsor matcher: ('licensed', routes) | ('ambiguous', []) | ('absent', [])."""
    raw = (company_name or "").strip()
    if not raw or not sponsors_dict:
        return "absent", []

    folded = _fold_punctuation(raw)
    idx = _get_sponsor_index(sponsors_dict)
    norm_key = _normalize_org_text(folded)

    # Step 1.1: Private scraper_sources mappings (stale DB rows warn once and fall through!)
    private_key = None
    private_target = PRIVATE_COMPANY_MAPPING.get(folded)
    if private_target is not None:
        private_key = folded
    elif norm_key != folded:
        private_target = PRIVATE_COMPANY_MAPPING.get(norm_key)
        if private_target is not None:
            private_key = norm_key
    if private_target is not None:
        routes = _resolve_mapped_target(private_target, sponsors_dict, idx)
        if routes is not None:
            return "licensed", routes
        warn_pair = (private_key or folded, private_target)
        if warn_pair not in _WARNED_STALE_PRIVATE_MAPPINGS:
            _WARNED_STALE_PRIVATE_MAPPINGS.add(warn_pair)
            print(
                f"[Private Sources] Warning: stale scraper_sources mapping {warn_pair[0]} -> "
                f"{warn_pair[1]} not found on GOV.UK register; falling back to built-in matcher."
            )

    # Step 1.2: Explicit verified aliases in built-in CUSTOM_COMPANY_MAPPING
    mapped_target = CUSTOM_COMPANY_MAPPING.get(folded)
    if mapped_target is None and norm_key != folded:
        mapped_target = CUSTOM_COMPANY_MAPPING.get(norm_key)
    if mapped_target is not None:
        routes = _resolve_mapped_target(mapped_target, sponsors_dict, idx)
        if routes is not None:
            return "licensed", routes
        return "absent", []

    # Step 2: Exact normalised register name, pre-t/a legal name & pure-legal-suffix canonical core
    q_has_legal_suffix = bool(_HAS_PURE_LEGAL_SUFFIX_RE.search(folded))
    q_norm = norm_key
    q_core = _strip_pure_legal_suffix(q_norm) or q_norm

    if folded in sponsors_dict:
        # Check bare-franchise override when query has NO pure legal suffix
        if not q_has_legal_suffix:
            other_traders = set(idx.trading_cores.get(q_core, {}).keys()) - {q_core}
            if len(other_traders) >= 2:
                return "ambiguous", []
        return "licensed", _sorted_routes(sponsors_dict[folded])

    if q_norm in idx.exact_raw:
        if not q_has_legal_suffix:
            other_traders = set(idx.trading_cores.get(q_core, {}).keys()) - {q_core}
            if len(other_traders) >= 2:
                return "ambiguous", []
        return "licensed", _sorted_routes(idx.exact_raw[q_norm])

    if q_core in idx.legal_cores:
        if not q_has_legal_suffix:
            other_traders = set(idx.trading_cores.get(q_core, {}).keys()) - {q_core}
            if len(other_traders) >= 2:
                return "ambiguous", []
        return "licensed", _sorted_routes(idx.legal_cores[q_core])

    # Step 2.5: Unambiguous NHS-omitted trust lookup (e.g. 'Royal Cornwall Hospitals Trust' / 'Oxford Health Foundation Trust')
    q_trust_no_ft = re.sub(r"\bfoundation\s+trust$", "trust", q_core)
    q_trust_key = q_trust_no_ft.replace("'", "")
    if (
        not q_has_legal_suffix
        and q_trust_key.endswith(" trust")
        and not _NON_NHS_TRUST_EXCLUSION_RE.search(q_trust_key)
        and q_trust_key in idx.nhs_trust_cores
    ):
        nhs_owners = idx.nhs_trust_cores[q_trust_key]
        nhs_owner_keys = set(nhs_owners.keys())
        check_keys = {q_core, q_trust_no_ft, q_trust_key}
        colliding_trading = set().union(*(idx.trading_cores.get(k, {}).keys() for k in check_keys)) - nhs_owner_keys
        colliding_secondary = set().union(*(idx.secondary_cores.get(k, {}).keys() for k in check_keys)) - nhs_owner_keys
        colliding_legal = any(k != q_core and k in idx.legal_cores for k in check_keys)
        if len(nhs_owners) == 1 and not colliding_trading and not colliding_secondary and not colliding_legal:
            only_routes = next(iter(nhs_owners.values()))
            return "licensed", _sorted_routes(only_routes)
        return "ambiguous", []

    # Step 3: Conservative trading-name rule (same-entity secondary-suffix match only; single-franchisee -> ambiguous)
    traders = idx.trading_cores.get(q_core)
    if traders:
        sec_owners = idx.secondary_cores.get(q_core, {})
        all_owners = set(traders.keys()) | set(sec_owners.keys())
        if len(all_owners) == 1:
            only_owner = next(iter(all_owners))
            if only_owner in sec_owners:
                return "licensed", _sorted_routes(traders[only_owner] | sec_owners[only_owner])
        return "ambiguous", []

    # Step 4: Unambiguous secondary-suffix core index (with cross-entity trading guard)
    sec_candidates = [q_core]
    q_sec = _strip_secondary_suffixes(q_core)
    if q_sec and q_sec not in sec_candidates:
        sec_candidates.append(q_sec)

    for sc in sec_candidates:
        owners = idx.secondary_cores.get(sc)
        if not owners:
            continue
        if len(owners) > 1:
            return "ambiguous", []
        only_owner, routes = next(iter(owners.items()))
        # Cross-entity trading guard: if ANY different legal core trades under `sc`, return ambiguous!
        trading_owners = set(idx.trading_cores.get(sc, {}).keys())
        if trading_owners - {only_owner}:
            return "ambiguous", []
        return "licensed", _sorted_routes(routes)

    # Also check if q_sec matches a legal core directly (e.g. query 'Foo UK' for register 'Foo Limited')
    if q_sec and q_sec in idx.legal_cores:
        trading_owners = set(idx.trading_cores.get(q_sec, {}).keys())
        if trading_owners - {q_sec}:
            return "ambiguous", []
        return "licensed", _sorted_routes(idx.legal_cores[q_sec])

    # Step 5: Unambiguous exact slug index (sharing _clean_slug_from_name, with cross-entity trading-slug guard)
    query_slugs = []
    for cand_slug in (
        re.sub(r"[^a-z0-9]", "", folded),
        _clean_slug_from_name(folded),
        re.sub(r"[^a-z0-9]", "", q_core),
        re.sub(r"[^a-z0-9]", "", q_sec) if q_sec else "",
    ):
        if len(cand_slug) > 3 and cand_slug not in query_slugs:
            query_slugs.append(cand_slug)

    for sl in query_slugs:
        owners = idx.slug_index.get(sl)
        if not owners:
            continue
        if len(owners) > 1:
            return "ambiguous", []
        only_owner, routes = next(iter(owners.items()))
        trading_slug_owners = idx.trading_slugs.get(sl, set())
        if trading_slug_owners - {only_owner}:
            return "ambiguous", []
        return "licensed", _sorted_routes(routes)

    # Check if query slug belongs ONLY to a trading name (e.g. 'greggs', 'burgerking') -> ambiguous
    for sl in query_slugs:
        if sl in idx.trading_slugs:
            return "ambiguous", []

    return "absent", []


def is_sponsored(company_name: str, sponsors_dict: Dict[str, Set[str]]) -> Tuple[bool, List[str]]:
    """Boolean wrapper for new jobs: ONLY 'licensed' returns True ('ambiguous' is conservatively refused)."""
    status, routes = match_sponsor(company_name, sponsors_dict)
    return (status == "licensed"), routes
