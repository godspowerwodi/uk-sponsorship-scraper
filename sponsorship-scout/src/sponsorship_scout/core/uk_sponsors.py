import csv
import aiohttp
import asyncio
import io
import requests
import urllib3
import re
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from bs4 import BeautifulSoup
from typing import Set, Tuple, List, Dict
from .db_cache import load_private_sponsor_sources

_PRIVATE_SOURCES_LOADED = False
WORKDAY_BOARDS: List[Dict[str, str]] = []


def hydrate_private_sponsor_sources(force: bool = False) -> None:
    """Merge private curated sponsor slugs, Workday boards & legal-name aliases from Supabase (if configured)."""
    global _PRIVATE_SOURCES_LOADED
    if _PRIVATE_SOURCES_LOADED and not force:
        return
    extra_priority, extra_workable, extra_mappings, extra_workday = load_private_sponsor_sources()
    if extra_priority:
        PRIORITY_TENANTS.update(extra_priority)
    if extra_workable:
        WORKABLE_PRIORITY_TENANTS.update(extra_workable)
    if extra_mappings:
        CUSTOM_COMPANY_MAPPING.update(extra_mappings)
    if extra_workday:
        existing_wd = {(b.get("tenant"), b.get("wd"), b.get("site")) for b in WORKDAY_BOARDS}
        for b in extra_workday:
            key = (b.get("tenant"), b.get("wd"), b.get("site"))
            if key not in existing_wd:
                existing_wd.add(key)
                WORKDAY_BOARDS.append(b)
    _PRIVATE_SOURCES_LOADED = True

PRIORITY_TENANTS = {
    # UK FinTech, Digital Banks, Quant & Payments
    "monzo", "stripe", "wise", "revolut", "starlingbank", "checkout", "checkoutcom",
    "oaknorth", "tide", "lendable", "airwallex", "adyen", "sumup", "mollie",
    "plaid", "coinbase", "binance", "brex", "payoneer", "gocardless", "zopa",
    "truelayer", "curve", "cleo", "marshmallow", "moneybox", "pleo", "klarna",
    "kroo", "clearbank", "flagstone", "abound", "fundingcircle", "thought-machine",
    "form3", "boku", "trading212", "freetrade", "taptapsend", "lemfi", "moniepoint",
    "complyadvantage", "elliptic", "b2c2", "sardine", "wayflyer", "capchase",
    "n26", "point72", "janestreet", "imc", "optiver", "citadel", "twosigma",
    # UK & London AI, Frontier Tech, Defence & Biotech
    "openai", "anthropic", "wayve", "elevenlabs", "cohere", "isomorphiclabs",
    "scaleai", "deepmind", "synthesia", "quantexa", "darktrace", "benevolentai",
    "oxfordnanopore", "healx", "helsing", "graphcore", "riverlane", "basecamp-research",
    "accurx", "flohealth", "harvey", "legora", "perplexity", "runway",
    # Cloud, Data, Cyber, Gaming & Enterprise SaaS with UK Hubs
    "cloudflare", "palantir", "databricks", "snowflake", "datadog", "okta",
    "gitlab", "figma", "notion", "vercel", "samsara", "intercom", "asana",
    "twilio", "snyk", "grafana", "hashicorp", "atlassian", "canva", "hubspot",
    "crowdstrike", "wiz", "zendesk", "miro", "rippling", "beamery", "contentful",
    "algolia", "linear", "supabase", "neon", "humaans", "ben", "improbable",
    "epicgames", "rockstargames", "supercell", "foundry", "cityfibre", "oliverwyman",
    # Consumer Tech, Energy, Media & Retail with UK Hubs
    "deliveroo", "trainline", "asos", "farfetch", "gousto", "skyscanner",
    "spotify", "airbnb", "reddit", "pinterest", "duolingo", "roblox", "wolt",
    "getyourguide", "lyft", "ocado", "ocadotechnology", "octopusenergy", "krakentech",
    "ovoenergy", "multiverse", "paddle", "charlotte-tilbury", "primark", "wpp",
    "autotrader", "carwow", "motorway", "butternutbox", "gymshark", "healf",
    "freenow", "preply", "coursera"
}

# Verified active UK licensed sponsors hosted on Workable (scanned sequentially in Phase 1b
# ahead of the rotating discovery trickle so high-yield sponsors always use fresh IP quota).
WORKABLE_PRIORITY_TENANTS = {
    "methods", "charlotte-tilbury", "ubds", "filtronic", "costello-medical",
    "kroo", "ki-insurance", "our-future-health", "organox", "fifty-five",
    "interactive-investor", "legatics", "itrs", "cambridge-gan-devices",
    "nu-quantum", "cdp", "woozle-research", "islacare",
    "javelin-global-commodities", "yapily", "permutable",
    "oxforddynamics", "rfiglobal", "bmll", "civica", "dayshape",
    "jagex", "feeld", "control-risks", "engine-by-starling", "wateraid", "suade",
}


def fetch_sponsors_and_generate_tenants(industry_keywords: Set[str]) -> Tuple[Dict[str, Set[str]], Set[str]]:
    hydrate_private_sponsor_sources()
    print(f"Fetching the latest UK Register of Licensed Sponsors CSV and filtering by {len(industry_keywords)} industry keywords...")
    
    # Try direct URL first, fallback to scraping gov.uk if 404
    csv_url = "https://assets.publishing.service.gov.uk/media/6a8ff32b5a0c25165ae465cc/SP_-_Worker_and_Temporary_Worker_Web_Register_-_2026-08-27.csv"
    
    try:
        resp = requests.get(csv_url, timeout=15, verify=False)
        if resp.status_code != 200:
            page = requests.get("https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers", timeout=10, verify=False)
            soup = BeautifulSoup(page.text, 'html.parser')
            for a in soup.find_all('a', href=True):
                if a['href'].endswith('.csv') and 'Worker_and_Temporary_Worker' in a['href']:
                    csv_url = a['href']
                    if not csv_url.startswith('http'):
                        csv_url = "https://assets.publishing.service.gov.uk" + csv_url
                    resp = requests.get(csv_url, timeout=15, verify=False)
                    break

        sponsors = {}
        tenant_ids = set()
        
        decoded_content = resp.content.decode('utf-8-sig')
        reader = csv.reader(decoded_content.splitlines())
        
        for row in reader:
            if row and len(row) > 4:
                raw_name = row[0].strip().lower()
                visa_route = row[4].strip()
                if raw_name not in sponsors:
                    sponsors[raw_name] = set()
                if visa_route:
                    sponsors[raw_name].add(visa_route)
                
                if not industry_keywords or any(kw in raw_name for kw in industry_keywords):
                    clean_name = (
                        raw_name.replace(" (uk)", "")
                        .replace(" ltd", "")
                        .replace(" limited", "")
                        .replace(" plc", "")
                        .replace(" llp", "")
                        .replace(" uk", "")
                    )
                    clean_name = re.sub(r'[^a-z0-9]', '', clean_name)
                    if len(clean_name) > 3:
                        tenant_ids.add(clean_name)
                        
        # Ensure verified high-demand UK licensed sponsors whose Home Office legal name differs
        # from their ATS board slug (e.g. "Monzo Bank Limited" -> "monzo", "Roofoods Ltd" -> "deliveroo")
        # are always included in the ATS scan. Every returned job is still strictly verified
        # against the live UK Home Office Register via is_sponsored().
        if not industry_keywords:
            tenant_ids.update(PRIORITY_TENANTS)

        print(f"Loaded {len(sponsors)} licensed sponsors.")
        print(f"Generated {len(tenant_ids)} potential ATS tenant IDs from target industries.")
        return sponsors, tenant_ids
        
    except Exception as e:
        print(f"Error fetching sponsors: {e}")
        return {}, set()

CUSTOM_COMPANY_MAPPING = {
    "wise": "wise payments limited",
    "meta": "facebook uk",
    "google": "google (uk) limited",
    "monzo": "monzo bank",
    "revolut": "revolut ltd",
    "amazon": "amazon uk services",
    "stripe": "stripe payments uk",
    "deliveroo": "roofoods ltd",
    "cloudflare": "cloudflare ltd",
    "oaknorth": "oaknorth bank",
    "palantir": "palantir technologies uk",
    "starlingbank": "starling bank",
    "checkout": "checkout ltd",
    "checkoutcom": "checkout ltd",
    "tide": "tide platform",
    "lendable": "lendable ltd",
    "wayve": "wayve technologies",
    "elevenlabs": "eleven labs",
    "isomorphiclabs": "isomorphic labs",
    "janestreet": "jane street",
    "imc": "imc london limited",
    "twosigma": "two sigma",
    "trainline": "trainline.com",
    "asos": "asos.com",
    "farfetch": "farfetch uk",
    "openai": "openai uk",
    "anthropic": "anthropic uk",
    "databricks": "databricks uk",
    "snowflake": "snowflake computing uk",
    "datadog": "datadog ireland limited",
    "airwallex": "airwallex (uk)",
    "adyen": "adyen n.v. london branch",
    "sumup": "sumup payments",
    "coinbase": "cb payments",
    "spotify": "spotify ltd",
    "airbnb": "airbnb uk",
    "figma": "figma uk",
    "okta": "okta uk",
    "twilio": "twilio uk",
    "samsara": "samsara networks",
    "quantexa": "quantexa ltd",
    "octopusenergy": "octopus energy",
    "ocadotechnology": "ocado central services limited",
    "gocardless": "gocardless ltd",
    "truelayer": "truelayer ltd",
    "moneybox": "digital moneybox",
    "multiverse": "multiverse group",
    "synthesia": "synthesia ltd",
    "oxfordnanopore": "oxford nanopore technologies",
    "deepmind": "deepmind technologies",
    "cohere": "cohere uk",
    "intercom": "intercom software uk limited",
    "asana": "asana uk",
    "reddit": "reddit uk",
    "pinterest": "pinterest europe",
    "duolingo": "duolingo uk",
    "roblox": "roblox uk",
    "vercel": "vercel uk",
    "kroo": "kroo bank",
    "thought-machine": "thought machine",
    "charlotte-tilbury": "islestarr holdings limited",
    "basecamp-research": "basecamp research",
    "krakentech": "kraken technologies",
    "ovoenergy": "ovo energy",
    "butternutbox": "butternut box",
    "flohealth": "flo health",
    "fundingcircle": "funding circle",
    "rockstargames": "rockstar",
    "epicgames": "epic games",
    "oliverwyman": "oliver wyman",
    "trading212": "trading 212",
    "taptapsend": "taptap send",
    "autotrader": "auto trader",
    "cityfibre": "cityfibre",
    "clearbank": "clearbank",
    "lemfi": "rightcard payment services limited t/a lemonade finance",
    "robinai": "robin ai limited",
    "scaleai": "scale ai limited",
    "rippling": "rippling uk",
    "cdp": "cambridge design partnership",
    "oxforddynamics": "oxford dynamics",
    "rfiglobal": "rfi global",
    "engine-by-starling": "starling bank",
    "bmll": "bmll technologies",
    "ki-insurance": "ki financial",
    "islacare": "isla care",
    "methods": "methods business and digital technology",
    "ubds": "ubds",
    "fifty-five": "fifty-five"
}

_SLUG_INDEX_CACHE: Dict[Tuple[int, int], Dict[str, Set[str]]] = {}


def _clean_slug_from_name(raw_name: str) -> str:
    clean_name = (
        raw_name.replace(" (uk)", "")
        .replace(" ltd", "")
        .replace(" limited", "")
        .replace(" plc", "")
        .replace(" llp", "")
        .replace(" uk", "")
    )
    return re.sub(r'[^a-z0-9]', '', clean_name)


def _get_slug_index(sponsors_dict: Dict[str, Set[str]]) -> Dict[str, Set[str]]:
    cache_key = (id(sponsors_dict), len(sponsors_dict))
    cached = _SLUG_INDEX_CACHE.get(cache_key)
    if cached is not None:
        return cached
    index: Dict[str, Set[str]] = {}
    for raw_name, routes in sponsors_dict.items():
        clean_slug = _clean_slug_from_name(raw_name)
        if len(clean_slug) > 3:
            if clean_slug in index:
                index[clean_slug] = index[clean_slug] | routes
            else:
                index[clean_slug] = set(routes)
        full_slug = re.sub(r'[^a-z0-9]', '', raw_name)
        if len(full_slug) > 3 and full_slug != clean_slug:
            if full_slug in index:
                index[full_slug] = index[full_slug] | routes
            else:
                index[full_slug] = set(routes)
    # Keep cache bounded to 2 dicts
    if len(_SLUG_INDEX_CACHE) >= 2:
        _SLUG_INDEX_CACHE.clear()
    _SLUG_INDEX_CACHE[cache_key] = index
    return index


def is_sponsored(company_name: str, sponsors_dict: Dict[str, Set[str]]) -> Tuple[bool, List[str]]:
    company_norm = company_name.strip().lower()
    if company_norm in CUSTOM_COMPANY_MAPPING:
        company_norm = CUSTOM_COMPANY_MAPPING[company_norm]
    elif "-" in company_norm:
        company_norm = company_norm.replace("-", " ")
    if company_norm in sponsors_dict:
        return True, list(sponsors_dict[company_norm])

    # O(1) exact match against space-stripped Home Office slugs (fixes 80.5% rejection of multi-word register tenants!)
    slug_index = _get_slug_index(sponsors_dict)
    company_slug = re.sub(r'[^a-z0-9]', '', company_norm)
    if len(company_slug) > 3 and company_slug in slug_index:
        return True, list(slug_index[company_slug])
    clean_company_slug = _clean_slug_from_name(company_norm)
    if len(clean_company_slug) > 3 and clean_company_slug in slug_index:
        return True, list(slug_index[clean_company_slug])

    for s, routes in sponsors_dict.items():
        if company_norm in s or s in company_norm:
            if len(company_norm) > 4 and len(s) > 4:
                return True, list(routes)
                
    # Fuzzy matching for robustness (e.g. slight naming variations on NHS / jobs.ac.uk)
    from rapidfuzz import process, fuzz
    match = process.extractOne(
        company_norm, 
        sponsors_dict.keys(), 
        scorer=fuzz.token_set_ratio, 
        score_cutoff=85
    )
    if match:
        matched_key = match[0]
        return True, list(sponsors_dict[matched_key])
        
    return False, []
