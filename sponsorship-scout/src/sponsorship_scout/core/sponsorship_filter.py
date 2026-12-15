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
    # 3c. "does not qualify / meet the criteria / salary requirements for visa sponsorship / Skilled Worker visas"
    re.compile(
        r'\b(?:does\s+not|doesn[\'’]t|do\s+not|will\s+not|fails?\s+to)\s+'
        r'(?:qualify|meet\s+(?:the\s+)?(?:(?:ukvi|home\s+office|salary|minimum|eligibility|visa|skilled\s+worker)\s+){0,3}(?:criteria|requirements?|threshold))\s+'
        r'for\s+(?:uk\s+|skilled\s+worker\s*[\/&]?\s*|health\s+and\s+care\s+(?:worker\s+)?|tier\s*2\s+|work\s+|a\s+){0,6}'
        r'(?:(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)|visas?)\b',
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

# Generic NHS Trust-wide boilerplate: "Band 2, Band 3 and Band 4 roles are not eligible for sponsorship."
# Should exclude Band 2-4 jobs, but NOT false-positive on Band 5/6/7/8/Doctor/Consultant roles at the same Trust.
_NHS_BAND_2_TO_4_BOILERPLATE_RE = re.compile(
    r'\bbands?\s*2(?:\s*,\s*band\s*3|\s*[-–to]+\s*4|\s*,\s*3)(?:\s*(?:and|&)\s*(?:band\s*)?4)?\s+'
    r'(?:roles|posts|positions|vacancies)\s+are\s+not\s+eligible\s+for\s+(?:visa\s+)?sponsorship\b',
    re.IGNORECASE,
)
_SENIOR_NHS_ROLE_RE = re.compile(
    r'\b(?:band\s*[56789][a-d]?|consultant|registrar|specialty\s+doctor|staff\s+grade|foundation\s+doctor|general\s+practitioner)\b',
    re.IGNORECASE,
)
_JUNIOR_NHS_BAND_RE = re.compile(r'\bband\s*[234]\b', re.IGNORECASE)


def excludes_visa_sponsorship(description: str, title: str = "") -> bool:
    """
    Returns True if the job title or description contains an explicit, unambiguous
    statement that the role does NOT offer or is NOT eligible for UK visa sponsorship.
    """
    text = f"{title or ''}\n{description or ''}".strip()
    if not text:
        return False
    # Fast pre-check so 99% of regex work is skipped if neither "sponsor" nor "visa" is mentioned
    text_lower = text.lower()
    if "sponsor" not in text_lower and "visa" not in text_lower:
        return False
    # Collapse excess whitespace/newlines so line-wrapped disclaimers still match cleanly
    normalized = " ".join(text.split())

    # If the advert includes the generic NHS Trust footer about Band 2-4 roles, don't let that
    # boilerplate false-positive on a Band 5+ / Doctor / Consultant role (unless the role also has
    # a direct exclusion like "This role is not eligible for visa sponsorship").
    if _NHS_BAND_2_TO_4_BOILERPLATE_RE.search(normalized):
        title_str = title or ""
        without_bp = _NHS_BAND_2_TO_4_BOILERPLATE_RE.sub("", normalized)
        # Strip the sentence "only certain roles at Band 5 & above" so it doesn't trick _SENIOR_NHS_ROLE_RE
        without_band5_note = re.sub(
            r'only\s+certain\s+roles\s+at\s+band\s*5\s*(?:&|and)\s*above\s+are\s+eligible\s+for\s+(?:visa\s+)?sponsorship',
            '',
            without_bp,
            flags=re.IGNORECASE,
        )
        is_senior_nhs = bool(_SENIOR_NHS_ROLE_RE.search(title_str)) or (
            bool(_SENIOR_NHS_ROLE_RE.search(without_band5_note)) and not _JUNIOR_NHS_BAND_RE.search(title_str)
        )
        if is_senior_nhs and not _JUNIOR_NHS_BAND_RE.search(without_band5_note):
            normalized = without_band5_note

    return any(pat.search(normalized) for pat in _NO_SPONSORSHIP_PATTERNS)


# Precision patterns for ATS application form questions / helper text.
# Excludes neutral Yes/No screening questions ("Do you require sponsorship?",
# "Do you have the right to work in the UK without sponsorship?") asked by real sponsors,
# while catching explicit refusals ("Please note we are unable to offer visa sponsorship")
# and mandatory attestation requirements ("Applicants must have the right to work without sponsorship").
_FORM_DECLARATIVE_PATTERNS = _NO_SPONSORSHIP_PATTERNS[:7] + [
    # Declarative requirement ("must have / require / hold right to work ... without sponsorship",
    # "only apply if you do not require sponsorship", "candidates must not require sponsorship")
    re.compile(
        r'\b(?:applicants?|candidates?|you)\s+(?:must|need\s+to|should)\s+'
        r'(?:already\s+)?(?:have|hold|possess)\s+(?:the\s+)?(?:unrestricted\s+)?'
        r'right[\s-]+to[\s-]+work\s+(?:in\s+the\s+(?:uk|united\s+kingdom)\s+)?without\s+'
        r'(?:requiring\s+|needing\s+|any\s+|employer\s+|company\s+|current\s+or\s+future\s+){0,3}'
        r'(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:only\s+(?:apply|consider)|must\s+not\s+(?:require|need))\b.{0,80}'
        r'\b(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
]

_FORM_INTERN_ONLY_CAVEAT_RE = re.compile(
    r'[^.?!\n]*\b(?:internships?|summer\s+interns?|placement\s+students?|student\s+visas?)\b[^.?!\n]*',
    re.IGNORECASE,
)

_FORM_HTML_TAG_RE = re.compile(r'<[^>]+>')


def _extract_form_field_text(field) -> str:
    if isinstance(field, str):
        return field
    if not isinstance(field, dict):
        return ""
    parts = []
    for key in ("label", "helper", "description", "title", "text"):
        val = field.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(_FORM_HTML_TAG_RE.sub(" ", val))
    return " ".join(parts).strip()


def excludes_visa_sponsorship_in_form(fields, title: str = "") -> bool:
    """
    Returns True ONLY if an ATS application form (Workable / Greenhouse) contains an
    explicit, unambiguous refusal of UK visa sponsorship — either as a declarative
    statement in a question/helper/description or as a mandatory confirmation checkbox
    (onlyTrueAllowed=True) requiring right to work without sponsorship.

    Neutral screening questions ("Do you require sponsorship now or in the future?")
    return False.
    """
    if not fields:
        return False

    title_is_intern = bool(re.search(r'\b(?:intern|internship|placement)\b', title or "", re.IGNORECASE))

    for field in fields:
        raw = _extract_form_field_text(field)
        if not raw:
            continue
        lower = raw.lower()
        if "sponsor" not in lower and "visa" not in lower:
            continue

        normalized = " ".join(raw.split())

        # Case 1: Mandatory checkbox forcing the applicant to attest they need no sponsorship
        if isinstance(field, dict) and field.get("onlyTrueAllowed") is True:
            if re.search(r'\bwithout\s+(?:requiring\s+|needing\s+|any\s+|employer\s+|company\s+)?(?:visa\s+)?sponsorship\b', normalized, re.IGNORECASE):
                return True

        # Strip intern/student-only caveats when evaluating full-time roles
        check_text = normalized if title_is_intern else _FORM_INTERN_ONLY_CAVEAT_RE.sub(" ", normalized)
        check_text = " ".join(check_text.split())
        if not check_text:
            continue

        if any(pat.search(check_text) for pat in _FORM_DECLARATIVE_PATTERNS):
            return True

    return False

