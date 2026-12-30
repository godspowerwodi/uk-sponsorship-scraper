"""Teamtailor: each company's public job feed holds every advert in full, so one request reads a board."""
import asyncio
import ipaddress
import re
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlsplit

import aiohttp

from ._polite import USER_AGENT, jitter, retry_after_seconds
from .html_utils import sanitize_jd_html
from .salary_utils import clean_whitespace, extract_gbp_salary, normalize_posted_at
from ..core.db_cache import get_job_id_from_url
from ..core.location_filter import is_uk_location
from ..core.source_store import get_store

PAGE_SIZE = 200
MAX_PAGES = 5
MAX_WAIT_SECONDS = 120
NS = {"tt": "https://teamtailor.com/locations"}
_VALID_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")


def feed_host(slug: str) -> str:
    slug = (slug or "").strip().lower()
    return slug if "." in slug else f"{slug}.teamtailor.com"


def is_valid_feed_host(host: str) -> bool:
    """Strict hostname check rejecting IP literals, loopback/local/internal domains, fragments, userinfo, and ports."""
    h = (host or "").strip().lower()
    if not h or len(h) > 253 or not _VALID_HOST_RE.fullmatch(h):
        return False
    if h == "localhost" or h.endswith((".localhost", ".local", ".localdomain", ".internal")):
        return False
    try:
        ipaddress.ip_address(h)
        return False
    except ValueError:
        return True


def parse_feed(
    xml_text: str,
    host: str,
    stored_ids: Optional[Set[str]] = None,
) -> Tuple[str, int, List[Dict]]:
    """Returns the company name, how many adverts the page held, and the UK/stored ones."""
    if re.search(r"<!(?:DOCTYPE|ENTITY)\b", xml_text, re.IGNORECASE):
        raise ValueError("unexpected document type")
    channel = ET.fromstring(xml_text.strip()).find("channel")
    if channel is None:
        raise ValueError("not a job feed")
    stored_set = set(stored_ids or ())
    company = clean_whitespace(channel.findtext("title") or "")
    items = channel.findall("item")
    jobs: List[Dict] = []
    for item in items:
        title = clean_whitespace(item.findtext("title") or "")
        path = urlsplit((item.findtext("link") or "").strip()).path
        if not title or not re.match(r"^(?:/[a-z-]+)?/jobs/\d+", path):
            continue
        url = f"https://{host}{path}"
        is_stored = get_job_id_from_url(url) in stored_set
        places = []
        for loc in item.findall("tt:locations/tt:location", NS):
            city = clean_whitespace(loc.findtext("tt:city", "", NS) or loc.findtext("tt:name", "", NS) or "")
            country = clean_whitespace(loc.findtext("tt:country", "", NS) or "")
            places.append(", ".join(p for p in (city, country) if p))
        uk = [p for p in places if is_uk_location(p)]
        if not uk and not is_stored:
            continue
        location = "; ".join(dict.fromkeys(uk)) if uk else ("; ".join(dict.fromkeys(places)) or "United Kingdom")
        if (item.findtext("remoteStatus") or "").strip().lower() == "fully":
            location += " (Remote)"
        description = sanitize_jd_html(item.findtext("description") or "", is_full_page=False)
        jobs.append({
            "title": title,
            "company": company,
            "location": location,
            "url": url,
            "salary": extract_gbp_salary(description),
            "posted_at": normalize_posted_at(_rfc_date(item.findtext("pubDate"))),
            "description": description,
            "_source_platform": "teamtailor",
        })
    return company, len(items), jobs


def _rfc_date(raw: Optional[str]) -> str:
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(raw or "").isoformat()
    except (TypeError, ValueError):
        return ""


async def fetch_teamtailor(
    session: aiohttp.ClientSession,
    slug: str,
    state: Optional[Dict] = None,
    all_stored_ids: Optional[Set[str]] = None,
    discovery: bool = False,
    reprobe: bool = False,
) -> Tuple[str, List[Dict]]:
    """state is shared across boards: once Teamtailor refuses twice, the rest wait for the next run."""
    state = state if state is not None else {}
    host, store = feed_host(slug), get_store()
    if not is_valid_feed_host(host):
        return slug, []
    company = ""
    jobs: List[Dict] = []
    seen_urls: Set[str] = set()
    had_overlap = False
    hit_cap = False
    complete = False

    for page in range(MAX_PAGES):
        if state.get("stopped"):
            break
        text, status = None, 0
        for attempt in range(2):
            await asyncio.sleep(jitter(1.0, 1.8))
            try:
                async with session.get(
                    f"https://{host}/jobs.rss",
                    params={"per_page": str(PAGE_SIZE), "offset": str(page * PAGE_SIZE)},
                    headers={"User-Agent": USER_AGENT},
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=25),
                ) as resp:
                    status = resp.status
                    if status == 200:
                        text = await resp.text()
                        break
                    if status != 429:
                        break
                    wait = retry_after_seconds(resp.headers, 30)
            except (aiohttp.ClientError, asyncio.TimeoutError):
                status = 0
                break
            if attempt or wait > MAX_WAIT_SECONDS:
                state["stopped"] = True
                print(f"[Teamtailor] Asked to slow down (wait {wait:.0f}s). Leaving the rest for the next run.")
                break
            await asyncio.sleep(wait)
        if text is None:
            store.note_board("teamtailor", host, status, complete=False, discovery=discovery, reprobe=reprobe)
            return company or slug, jobs
        try:
            company, found, page_jobs = parse_feed(text, host, stored_ids=all_stored_ids)
        except (ET.ParseError, ValueError) as e:
            print(f"[Teamtailor] Could not read {host}: {e}")
            store.note_board("teamtailor", host, 0, complete=False, discovery=discovery, reprobe=reprobe)
            return company or slug, jobs
        for pj in page_jobs:
            u = pj["url"]
            if u in seen_urls:
                had_overlap = True
                continue
            seen_urls.add(u)
            jobs.append(pj)
        if found < PAGE_SIZE:
            complete = not had_overlap
            break
    else:
        hit_cap = True

    is_known = bool(jobs or store.get("teamtailor", host))
    extra: Dict = {"company": company} if (company and is_known) else {}
    if hit_cap and is_known:
        extra["capped"] = True
    store.note_board(
        "teamtailor",
        host,
        200,
        uk_jobs=len(jobs) if is_known else None,
        extra=extra or None,
        complete=complete and not hit_cap,
        discovery=discovery,
        reprobe=reprobe,
    )
    return company or slug, jobs
