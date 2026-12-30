"""
Polite scraper for Department for Work and Pensions (DWP Digital) public vacancies
at https://careers.dwp.gov.uk/all-digital-jobs/.
"""

from __future__ import annotations

import html as _html
import re
from typing import Dict, List, Tuple
import aiohttp
from bs4 import BeautifulSoup

from ._polite import is_error_shell_heading
from .salary_utils import clean_whitespace, extract_gbp_salary
from ..core.source_store import get_store
from ..core.sponsorship_filter import extract_closing_date

_DWP_DIGITAL_URL = "https://careers.dwp.gov.uk/all-digital-jobs/"
_DWP_EMPTY_RE = re.compile(r"\b(?:no\s+(?:current\s+)?vacancies|0\s+jobs|no\s+digital\s+jobs)\b", re.IGNORECASE)


def _parse_dwp_digital_page(raw_html: str) -> Tuple[List[Dict], bool]:
    soup = BeautifulSoup(raw_html, "html.parser")
    jobs: List[Dict] = []
    seen_urls = set()

    cards = soup.select("div.job.direct, div.job")
    for card in cards:
        link = card.select_one("a[href]")
        if not link:
            continue
        url = clean_whitespace(link.get("href") or "")
        if not url or not url.startswith("http") or url in seen_urls:
            continue

        h2 = card.find(["h2", "h3"])
        title = clean_whitespace(h2.get_text(" ", strip=True)) if h2 else ""
        if not title:
            continue

        large_ps = [clean_whitespace(p.get_text(" ", strip=True)) for p in card.select("p.new-job-card-large")]
        other_ps = [
            clean_whitespace(p.get_text(" ", strip=True))
            for p in card.find_all("p")
            if "new-job-card-large" not in (p.get("class") or [])
        ]

        location = large_ps[0] if len(large_ps) >= 1 and large_ps[0] else "United Kingdom"
        if "uk" not in location.lower() and "united kingdom" not in location.lower():
            location = f"{location.rstrip('.')}, United Kingdom"

        raw_salary = large_ps[1] if len(large_ps) >= 2 else ""
        salary = extract_gbp_salary(raw_salary) or raw_salary

        closing_text = ""
        summary_parts: List[str] = []
        for p_txt in other_ps:
            if not p_txt:
                continue
            if re.match(r"^(?:closing|closes)\b", p_txt, re.IGNORECASE):
                closing_text = p_txt
            else:
                summary_parts.append(p_txt)

        closing_iso = extract_closing_date(closing_text) or extract_closing_date(" ".join(other_ps))

        desc_blocks = ["<h3>Role overview</h3>"]
        if summary_parts:
            for sp in summary_parts:
                desc_blocks.append(f"<p>{_html.escape(sp)}</p>")
        desc_blocks.append(
            "<h3>Civil Service eligibility &amp; sponsorship</h3>\n"
            "<p>This Digital, Data and Technology (DDaT) role is advertised by the "
            "<strong>Department for Work and Pensions (DWP)</strong>, a UK Home Office licensed "
            "Skilled Worker sponsor. Individual Civil Service vacancies are governed by "
            "Civil Service Nationality Rules and campaign-specific sponsorship criteria — "
            "confirm right-to-work and visa sponsorship eligibility on the official Civil Service Jobs advert before applying.</p>"
        )

        seen_urls.add(url)
        jobs.append(
            {
                "title": title,
                "company": "Department for Work and Pensions",
                "location": location,
                "url": url,
                "salary": salary,
                "closing_date": closing_iso or None,
                "description": "\n".join(desc_blocks),
                "_source_platform": "dwp",
            }
        )

    page_text = " ".join(soup.get_text(" ", strip=True).split())
    has_container = bool(cards or _DWP_EMPTY_RE.search(page_text) or "dwp digital" in page_text.lower())
    is_valid = bool(jobs) or (has_container and not is_error_shell_heading(soup))
    return jobs, is_valid


def _parse_dwp_digital_html(raw_html: str) -> List[Dict]:
    jobs, _ = _parse_dwp_digital_page(raw_html)
    return jobs


async def fetch_dwp_digital(
    session: aiohttp.ClientSession, search_terms: List[str] = None
) -> Tuple[str, List[Dict]]:
    """Fetch live DWP Digital UK vacancies from careers.dwp.gov.uk."""
    store = get_store()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
    }
    try:
        async with session.get(_DWP_DIGITAL_URL, headers=headers, timeout=15) as resp:
            if resp.status != 200:
                store.note_board("portal", "careers.dwp.gov.uk", resp.status, complete=False)
                print(f"[DWP Digital] Returned HTTP {resp.status}; skipping this cycle.")
                return "Department for Work and Pensions", []
            raw_html = await resp.text()
            jobs, is_valid = _parse_dwp_digital_page(raw_html)
            if not is_valid:
                store.note_board("portal", "careers.dwp.gov.uk", 0, complete=False)
                print("[DWP Digital] Returned unrecognised shell page; keeping stored jobs.")
                return "Department for Work and Pensions", []
            store.note_board("portal", "careers.dwp.gov.uk", 200, uk_jobs=len(jobs), complete=True)
            print(f"[DWP Digital] Collected {len(jobs)} live UK digital vacancies.")
            return "Department for Work and Pensions", jobs
    except Exception as e:
        store.note_board("portal", "careers.dwp.gov.uk", 0, complete=False)
        print(f"[DWP Digital] Fetch failed: {e}")
        return "Department for Work and Pensions", []
