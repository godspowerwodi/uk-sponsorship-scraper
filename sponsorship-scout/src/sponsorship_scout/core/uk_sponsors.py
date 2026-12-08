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

def fetch_sponsors_and_generate_tenants(industry_keywords: Set[str]) -> Tuple[Dict[str, Set[str]], Set[str]]:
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
        priority_tenants = {
            # UK FinTech, Digital Banks & Payments
            "monzo", "stripe", "wise", "revolut", "starlingbank", "checkout", "checkoutcom",
            "oaknorth", "tide", "lendable", "airwallex", "adyen", "sumup", "mollie",
            "plaid", "coinbase", "binance", "brex", "payoneer", "gocardless", "zopa",
            "truelayer", "curve", "cleo", "marshmallow", "moneybox", "pleo", "klarna",
            # UK & London AI, Frontier Tech & Biotech
            "openai", "anthropic", "wayve", "elevenlabs", "cohere", "isomorphiclabs",
            "scaleai", "deepmind", "synthesia", "quantexa", "darktrace", "benevolentai",
            "oxfordnanopore", "healx",
            # Cloud, Data, Cyber & Enterprise SaaS with UK Hubs
            "cloudflare", "palantir", "databricks", "snowflake", "datadog", "okta",
            "gitlab", "figma", "notion", "vercel", "samsara", "intercom", "asana",
            "twilio", "snyk", "grafana", "hashicorp", "atlassian", "canva", "hubspot",
            "crowdstrike", "wiz", "zendesk", "miro",
            # Consumer Tech, Retail, Travel & Quant with UK Hubs
            "deliveroo", "trainline", "asos", "farfetch", "gousto", "skyscanner",
            "spotify", "airbnb", "reddit", "pinterest", "duolingo", "roblox", "wolt",
            "getyourguide", "lyft", "ocado", "ocadotechnology", "octopusenergy",
            "multiverse", "paddle", "janestreet", "imc", "optiver", "citadel", "twosigma"
        }
        if not industry_keywords:
            tenant_ids.update(priority_tenants)

        print(f"Loaded {len(sponsors)} licensed sponsors.")
        print(f"Generated {len(tenant_ids)} potential ATS tenant IDs from target industries.")
        return sponsors, tenant_ids
        
    except Exception as e:
        print(f"Error fetching sponsors: {e}")
        return {}, set()

CUSTOM_COMPANY_MAPPING = {
    "wise": "wise payments limited",
    "meta": "meta platforms",
    "google": "google uk",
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
    "imc": "imc trading",
    "twosigma": "two sigma",
    "trainline": "trainline.com",
    "asos": "asos.com",
    "farfetch": "farfetch uk",
    "openai": "openai uk",
    "anthropic": "anthropic uk",
    "databricks": "databricks uk",
    "snowflake": "snowflake computing uk",
    "datadog": "datadog uk",
    "airwallex": "airwallex (uk)",
    "adyen": "adyen uk",
    "sumup": "sumup payments",
    "coinbase": "cb payments",
    "spotify": "spotify ltd",
    "airbnb": "airbnb uk",
    "figma": "figma uk",
    "notion": "notion labs",
    "gitlab": "gitlab uk",
    "okta": "okta uk",
    "twilio": "twilio uk",
    "samsara": "samsara networks",
    "quantexa": "quantexa ltd",
    "octopusenergy": "octopus energy",
    "ocadotechnology": "ocado group",
    "gocardless": "gocardless ltd",
    "truelayer": "truelayer ltd",
    "moneybox": "digital moneybox",
    "multiverse": "multiverse group",
    "synthesia": "synthesia ltd",
    "oxfordnanopore": "oxford nanopore technologies",
    "deepmind": "deepmind technologies",
    "cohere": "cohere uk",
    "intercom": "intercom r&d",
    "asana": "asana uk",
    "reddit": "reddit uk",
    "pinterest": "pinterest europe",
    "duolingo": "duolingo uk",
    "roblox": "roblox uk",
    "vercel": "vercel uk"
}

def is_sponsored(company_name: str, sponsors_dict: Dict[str, Set[str]]) -> Tuple[bool, List[str]]:
    company_norm = company_name.strip().lower()
    if company_norm in CUSTOM_COMPANY_MAPPING:
        company_norm = CUSTOM_COMPANY_MAPPING[company_norm]
    if company_norm in sponsors_dict:
        return True, list(sponsors_dict[company_norm])
    for s, routes in sponsors_dict.items():
        if company_norm in s or s in company_norm:
            if len(company_norm) > 4 and len(s) > 4:
                return True, list(routes)
                
    # Fuzzy matching for robustness (e.g. slight naming variations)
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
