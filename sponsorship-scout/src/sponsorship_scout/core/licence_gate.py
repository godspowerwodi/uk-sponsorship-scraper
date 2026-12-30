"""Lets a scraper check the employer's licence before it spends a request on the advert."""
from typing import Dict, List, Optional, Set, Tuple

_SPONSORS: Optional[Dict[str, Set[str]]] = None
_CACHE: Dict[str, Tuple[str, List[str]]] = {}


def set_sponsors(sponsors: Optional[Dict[str, Set[str]]]) -> None:
    global _SPONSORS
    _SPONSORS = sponsors or None
    _CACHE.clear()


def employer_match_status(name: str) -> Tuple[str, List[str]]:
    """Tri-state licence check: ('licensed', routes) | ('ambiguous', []) | ('absent', []).

    When no register is loaded (local unit tests), returns ('licensed', []).
    """
    if _SPONSORS is None:
        return "licensed", []
    key = (name or "").strip().lower()
    if not key:
        return "absent", []
    if key not in _CACHE:
        from .uk_sponsors import match_sponsor
        _CACHE[key] = match_sponsor(key, _SPONSORS)
    status, routes = _CACHE[key]
    return status, list(routes)


def employer_is_licensed(name: str) -> bool:
    """True when the register unambiguously licenses the employer, or when no register is loaded."""
    if _SPONSORS is None:
        return True
    status, _ = employer_match_status(name)
    return status == "licensed"
