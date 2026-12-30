"""Shared manners and structural readability helpers for feeds and HTML portals."""
import random
import re
from typing import Optional

USER_AGENT = "SponsorshipScoutBot/1.0 (+https://sponsorshipscout.co.uk/about/)"

PLACEHOLDER_TITLE_NAMES = frozenset({"", "nhs scotland role", "untitled"})

ERROR_SHELL_HEADING_PHRASES = (
    "down for maintenance",
    "under maintenance",
    "scheduled maintenance",
    "sorry, there is a problem with the service",
    "this job is no longer available",
    "vacancy has closed",
    "page not found",
    "404 not found",
    "service temporarily unavailable",
)


def retry_after_seconds(headers, default: float) -> float:
    """The full wait the site asked for. It is never shortened."""
    raw = str((headers or {}).get("Retry-After") or "").strip()
    try:
        return max(1.0, float(raw))
    except ValueError:
        return default


def jitter(low: float, high: float) -> float:
    return random.uniform(low, high)


def is_error_shell_heading(soup) -> bool:
    """Check error/closed-job shell phrases strictly against <title> and primary <h1> (never body text)."""
    texts = []
    if soup.title and soup.title.get_text():
        texts.append(" ".join(soup.title.get_text(" ", strip=True).split()).lower())
    h1 = soup.find("h1")
    if h1 and h1.get_text():
        texts.append(" ".join(h1.get_text(" ", strip=True).split()).lower())
    for t in texts:
        if any(phrase in t for phrase in ERROR_SHELL_HEADING_PHRASES):
            return True
    return False


def title_matches_expected(fetched_title: str, expected_title: Optional[str]) -> bool:
    """Return True when fetched_title shares >=50% normalised tokens with expected_title.

    If expected_title is empty or a placeholder (e.g. 'NHS Scotland Role' or ''),
    returns True so callers fall back to structural container / JSON-LD validation.
    """
    exp = " ".join(str(expected_title or "").strip().lower().split())
    if exp in PLACEHOLDER_TITLE_NAMES:
        return True
    exp_tokens = {t for t in re.findall(r"[a-z0-9]+", exp) if len(t) >= 2}
    if not exp_tokens:
        return True
    got_tokens = {t for t in re.findall(r"[a-z0-9]+", str(fetched_title or "").lower()) if len(t) >= 2}
    if not got_tokens:
        return False
    overlap = len(exp_tokens & got_tokens)
    return (overlap / len(exp_tokens)) >= 0.5
