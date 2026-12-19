import html as _html
import re
from typing import Optional

_SCRIPT_STYLE_RE = re.compile(r'<(script|style)[^>]*>.*?</\1>', re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r'<[^>]+>')


def strip_html_fast(raw_html: Optional[str]) -> str:
    """Fast, non-blocking HTML-to-text converter (avoids BeautifulSoup CPU stalls on huge ATS JSON payloads)."""
    if not raw_html or not isinstance(raw_html, str):
        return ''
    unescaped = _html.unescape(raw_html)
    no_scripts = _SCRIPT_STYLE_RE.sub(' ', unescaped)
    text = _TAG_RE.sub(' ', no_scripts)
    return re.sub(r'\s+', ' ', text).strip()

# Negative context words immediately before/after a £ amount that indicate funding, budgets, perks, or bonuses
_NEGATIVE_CONTEXT_RE = re.compile(
    r'\b(raised|funding|series\s+[a-f]|valuation|revenue|arr|gmv|turnover|market\s+cap|assets|aum|'
    r'billion|million|bn|mn|stipend|budget|allowance|voucher|sign[\-\s]?on|relocation|referral|'
    r'learning|training|wellbeing|equipment|home\s+office|desk|wfh|per\s+day|daily|day\s+rate|'
    r'per\s+hour|hourly|p/h|per\s+week|weekly|per\s+month|monthly|pcm|grant|award|prize|fine|fee|cost)\b',
    re.IGNORECASE,
)

# Match GBP salary ranges first: "£55,000 - £75,000", "£55,000 to £75,000", "£60k - £80k", "GBP 60,000 - 80,000"
_RANGE_RE = re.compile(
    r'(?:£|GBP\s*)\s*(\d{2,3}(?:,\d{3})+|\d{2,3}\s*[kK])\s*(?:-|–|—|to)\s*(?:£|GBP\s*)?\s*(\d{2,3}(?:,\d{3})+|\d{2,3}\s*[kK])(?![mMbB]\b)',
    re.IGNORECASE,
)

# Match single annual GBP salary: "£65,000", "£70k", "GBP 55,000"
_SINGLE_RE = re.compile(
    r'(?:£|GBP\s*)\s*(\d{2,3}(?:,\d{3})+|\d{2,3}\s*[kK])(?![mMbB]\b)',
    re.IGNORECASE,
)


def _parse_amount(token: str) -> Optional[int]:
    t = token.strip().lower().replace(',', '').replace(' ', '')
    if not t:
        return None
    try:
        if t.endswith('k'):
            val = int(float(t[:-1]) * 1000)
        else:
            val = int(float(t))
    except ValueError:
        return None
    if 18000 <= val <= 450000:
        return val
    return None


def _is_negative_context(text: str, start: int, end: int) -> bool:
    window_start = max(0, start - 45)
    window_end = min(len(text), end + 45)
    window = text[window_start:window_end]
    return bool(_NEGATIVE_CONTEXT_RE.search(window))


def clean_whitespace(text: Optional[str]) -> str:
    if not text:
        return ''
    return re.sub(r'\s+', ' ', str(text)).strip()


def extract_gbp_salary(text: Optional[str]) -> str:
    """Extract a clean annual GBP salary or range (e.g. '£55,000 - £75,000') from job description text or HTML."""
    if not text or not isinstance(text, str):
        return ''
    if '<' in text:
        text = strip_html_fast(text)
    if '£' not in text and 'GBP' not in text.upper():
        return ''
    # Normalize spaced GBP figures from government/ATS spans (e.g. "£ 38 , 316" -> "£38,316")
    text = re.sub(r'£\s*(\d{2,3})\s*,\s*(\d{3})', r'£\1,\2', text)

    for m in _RANGE_RE.finditer(text):
        if _is_negative_context(text, m.start(), m.end()):
            continue
        low = _parse_amount(m.group(1))
        high = _parse_amount(m.group(2))
        if low and high:
            if low > high:
                low, high = high, low
            return f"£{low:,} - £{high:,}"

    for m in _SINGLE_RE.finditer(text):
        if _is_negative_context(text, m.start(), m.end()):
            continue
        val = _parse_amount(m.group(1))
        if val:
            return f"£{val:,}"

    return ''
