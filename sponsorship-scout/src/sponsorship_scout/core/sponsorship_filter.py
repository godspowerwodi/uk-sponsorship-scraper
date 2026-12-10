import re

# Precision regexes that match ONLY explicit, unambiguous "no visa sponsorship" statements
# inside UK job descriptions (both NHS Jobs and private ATS boards).
# Designed to have zero false positives on positive NHS Certificate of Sponsorship boilerplate
# or standard UK Right-to-Work / equality statements.
_NO_SPONSORSHIP_PATTERNS = [
    # 1. "not eligible for visa sponsorship", "ineligible for sponsorship", "no longer eligible for sponsorship"
    re.compile(
        r'\b(?:not|no\s+longer|in)\s*eligible\s+for\s+'
        r'(?:uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|a\s+){0,4}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b',
        re.IGNORECASE,
    ),
    # 2. "unable / not able / not in a position to offer/provide/support/issue visa sponsorship or sponsor"
    re.compile(
        r'\b(?:unable|not\s+able|not\s+in\s+a\s+position)\s+to\s+'
        r'(?:currently\s+)?'
        r'(?:(?:offer|provide|support|grant|issue|arrange|consider|facilitate)\s+'
        r'(?:any\s+|uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|a\s+){0,4}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b|'
        r'sponsor\s+(?:visas?|work\s+visas?|skilled\s+worker|tier\s*2|applicants?|candidates?|individuals?|this\s+(?:role|post|position)|for\s+this)\b|'
        r'sponsor\b(?=\s*(?:[.,;!?)]|$)))',
        re.IGNORECASE,
    ),
    # 3a. "cannot / do not / does not / will not offer/provide/support/issue visa sponsorship"
    re.compile(
        r'\b(?:cannot|can[\'’]t|do\s+not|don[\'’]t|does\s+not|doesn[\'’]t|will\s+not|won[\'’]t)\s+'
        r'(?:currently\s+)?(?:be\s+able\s+to\s+)?'
        r'(?:offer|offering|provide|providing|support|supporting|grant|granting|issue|issuing|consider|considering|arrange|facilitate)\s+'
        r'(?:any\s+|uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|a\s+){0,4}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b',
        re.IGNORECASE,
    ),
    # 3b. "cannot / do not / does not / will not sponsor visas / applicants / this role"
    re.compile(
        r'\b(?:cannot|can[\'’]t|do\s+not|don[\'’]t|does\s+not|doesn[\'’]t|will\s+not|won[\'’]t)\s+'
        r'(?:currently\s+)?(?:be\s+able\s+to\s+)?sponsor\s+'
        r'(?:visas?|work\s+visas?|skilled\s+worker|tier\s*2|applicants?|candidates?|individuals?|this\s+(?:role|post|position)|for\s+this)\b',
        re.IGNORECASE,
    ),
    # 3c. "does not qualify / meet the criteria / salary requirements for visa sponsorship"
    re.compile(
        r'\b(?:does\s+not|doesn[\'’]t|do\s+not|will\s+not|fails?\s+to)\s+'
        r'(?:qualify|meet\s+(?:the\s+)?(?:(?:ukvi|home\s+office|salary|minimum|eligibility|visa|skilled\s+worker)\s+){0,3}(?:criteria|requirements?|threshold))\s+'
        r'for\s+(?:uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|a\s+){0,4}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b',
        re.IGNORECASE,
    ),
    # 4. "visa sponsorship [for this role] is [unfortunately] not [normally] available / offered / provided / supported / possible"
    #    and "sponsorship cannot / will not be offered / provided / considered"
    re.compile(
        r'\b(?:uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|visa\s+)?'
        r'(?:sponsorship|certificate\s+of\s+sponsorship)\s+'
        r'(?:for\s+this\s+(?:role|post|position|vacancy|job)\s+)?'
        r'(?:(?:is|are|will\s+be)\s+'
        r'(?:(?:currently|presently|unfortunately|regrettably|normally|usually|generally|typically)\s+){0,2}'
        r'(?:not\s+(?:(?:normally|usually|generally|typically|currently|presently|able\s+to\s+be)\s+)?'
        r'(?:available|offered|provided|supported|possible|applicable|included|considered|an\s+option|permitted)|'
        r'unavailable|no\s+longer\s+available)|'
        r'(?:cannot|can[\'’]t|will\s+not|won[\'’]t)\s+be\s+'
        r'(?:offered|provided|supported|granted|issued|considered|arranged|guaranteed))\b',
        re.IGNORECASE,
    ),
    # 5. "no visa sponsorship", "no sponsorship available / offered / provided", "no certificate of sponsorship"
    re.compile(
        r'(?<!have\s)(?<!has\s)(?<!require\s)(?<!requiring\s)\bno\s+'
        r'(?:uk\s+|skilled\s+worker\s+|tier\s*2\s+)?'
        r'(?:visa\s+sponsorship|'
        r'sponsorship\s+(?:is\s+|will\s+be\s+)?(?:available|offered|provided|supported|possible)|'
        r'certificate\s+of\s+sponsorship)\b',
        re.IGNORECASE,
    ),
    # 6. "without requiring / needing / the need for visa sponsorship", "will not require sponsorship",
    #    or "right to work in the UK without sponsorship"
    re.compile(
        r'\bwithout\s+(?:requiring|needing|the\s+need\s+for|any\s+need\s+for)\s+'
        r'(?:current\s+|future\s+|uk\s+|employer\s+|company\s+|work\s+|skilled\s+worker\s+){0,3}'
        r'(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\bwill\s+not\s+(?:require|need)\s+'
        r'(?:any\s+|current\s+|future\s+|uk\s+|employer\s+|company\s+|work\s+|skilled\s+worker\s+){0,3}'
        r'(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\bright[\s-]+to[\s-]+work\s+in\s+the\s+(?:uk|united\s+kingdom)\s+without\s+'
        r'(?:any\s+|employer\s+|company\s+)?(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
]


def excludes_visa_sponsorship(description: str, title: str = "") -> bool:
    """
    Returns True if the job title or description contains an explicit, unambiguous
    statement that the role does NOT offer or is NOT eligible for UK visa sponsorship.
    """
    text = f"{title or ''}\n{description or ''}".strip()
    if not text:
        return False
    # Fast pre-check so 99% of regex work is skipped if "sponsor" isn't even mentioned
    if "sponsor" not in text.lower():
        return False
    # Collapse excess whitespace/newlines so line-wrapped disclaimers still match cleanly
    normalized = " ".join(text.split())
    return any(pat.search(normalized) for pat in _NO_SPONSORSHIP_PATTERNS)
