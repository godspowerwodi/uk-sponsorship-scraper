import re

# Precision regexes that match ONLY explicit, unambiguous "no visa sponsorship" statements
# inside UK job descriptions (both NHS Jobs and private ATS boards).
# Designed to have zero false positives on positive NHS Certificate of Sponsorship boilerplate
# or standard UK Right-to-Work / equality statements.
_NO_SPONSORSHIP_PATTERNS = [
    # 1. "not eligible for visa sponsorship", "ineligible for sponsorship", "no longer (be) eligible for sponsorship"
    re.compile(
        r'\b(?:not|no\s+longer|in)\s*(?:be\s+)?eligible\s+for\s+'
        r'(?:uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+(?:worker\s+)?|tier\s*2\s+|work\s+|a\s+){0,5}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b',
        re.IGNORECASE,
    ),
    # 1b. "unable to consider candidates/applicants requiring sponsorship"
    re.compile(
        r'\b(?:unable|not\s+able)\s+to\s+consider\s+(?:candidates?|applicants?|individuals?)\s+'
        r'(?:who\s+)?(?:require|requiring|need|needing)\s+'
        r'(?:uk\s+|skilled\s+worker\s+|work\s+|a\s+){0,3}(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
    # 2. "unable / not [currently] able / not in a position [to] offer/provide/support/issue visa sponsorship or sponsor"
    #    Optional "to" also catches employer typos like "We are not able offer visa sponsorship."
    re.compile(
        r'\b(?:unable|not\s+(?:(?:currently|presently|unfortunately|regrettably)\s+)?able|not\s+in\s+a\s+position)\s+'
        r'(?:to\s+)?(?:currently\s+)?'
        r'(?:(?:offer|provide|support|grant|issue|arrange|consider|facilitate)\s+'
        r'(?:any\s+|uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|a\s+){0,4}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b|'
        r'sponsor\s+(?:visas?|work\s+visas?|skilled\s+worker|tier\s*2|applicants?|candidates?|individuals?|this\s+(?:role|post|position)|for\s+this)\b|'
        r'sponsor\b(?=\s*(?:[.,;!?)]|$)))',
        re.IGNORECASE,
    ),
    # 2b. "not [currently/longer] offering/providing/supporting/sponsoring visa sponsorship / visas"
    #     (excludes caveats like "not sponsoring for every role")
    re.compile(
        r'\b(?:not|no\s+longer)\s+(?:(?:currently|presently|unfortunately|regrettably)\s+)?'
        r'(?:(?:offering|providing|supporting|granting|issuing)\s+'
        r'(?:any\s+|uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+|a\s+){0,4}'
        r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\b|'
        r'sponsoring\s+(?:any\s+|uk\s+|work\s+|skilled\s+worker\s+|tier\s*2\s+){0,3}(?:visas?|applicants?|candidates?)\b)'
        r'(?!\s+(?:for|in)\s+(?:every|all)\b)',
        re.IGNORECASE,
    ),
    # 2c. "do not accept applications from overseas [applicants] who do not already have a permit/right to work"
    re.compile(
        r'\b(?:do\s+not|don[\'’]t|cannot|can[\'’]t|unable\s+to)\s+accept\s+applications?\s+from\s+'
        r'(?:overseas|international)(?:\s+(?:applicants?|candidates?))?\s+who\s+do\s+not\s+'
        r'(?:already\s+)?(?:have|hold)\s+(?:a\s+|the\s+)?(?:permit|right)\s+to\s+work\b',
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
        r'\b(?:right[\s-]+to[\s-]+work|(?:live\s+and\s+)?work)\s+in\s+the\s+(?:uk|united\s+kingdom)\s+without\s+'
        r'(?:requiring\s+|needing\s+|the\s+need\s+for\s+|any\s+|current\s+or\s+future\s+|current\s+|future\s+|uk\s+|employer\s+|company\s+|work\s+|skilled\s+worker\s+){0,4}'
        r'(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\bright[\s-]+to[\s-]+work\s+without\s+'
        r'(?:requiring\s+|needing\s+|the\s+need\s+for\s+|any\s+|current\s+or\s+future\s+|current\s+|future\s+|uk\s+|employer\s+|company\s+|work\s+|skilled\s+worker\s+){0,4}'
        r'(?:visa\s+)?sponsorship\b',
        re.IGNORECASE,
    ),
    # 7. Civil Service / public sector phrasing: "not open to applicants/candidates who require visa sponsorship"
    re.compile(
        r'\bnot\s+open\s+to\s+(?:applicants?|candidates?|individuals?)\s+who\s+(?:require|need)\s+'
        r'(?:uk\s+|skilled\s+worker\s+|work\s+|a\s+){0,3}(?:visa\s+)?sponsorship\b',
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
    plain_desc = re.sub(r'<[^>]+>', ' ', description or '') if '<' in (description or '') else (description or '')
    text = f"{title or ''}\n{plain_desc}".strip()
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
        r'(?:(?:already\s+)?(?:have|hold|possess)\s+(?:the\s+)?(?:unrestricted\s+)?right[\s-]+to[\s-]+work|'
        r'(?:have\s+a\s+(?:uk|british)\s+passport\s+or\s+)?be\s+(?:able|eligible|entitled|authorised|authorized)\s+to\s+(?:live\s+and\s+)?work)\s+'
        r'(?:in\s+the\s+(?:uk|united\s+kingdom)\s+)?without\s+'
        r'(?:requiring\s+|needing\s+|the\s+need\s+for\s+|any\s+|employer\s+|company\s+|current\s+or\s+future\s+){0,4}'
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


# --- Positive Sponsorship Confirmation & Closing Date Extractors ---
# Mirrors sponsorshipscout-web/functions/_shared/job-signals.js so scraper & Worker stay 100% aligned.

# Conditional / uncertain disclaimers (e.g. NHS Trusts & UK Universities) that mean the
# employer holds a licence, NOT that this specific role is confirmed for sponsorship.
# These do NOT delete the job from Licensed Sponsor search, but strictly block sponsorship_confirmed=True.
_CONDITIONAL_SPONSORSHIP_DISCLAIMER_RE = re.compile(
    r'\b(?:'
    r'not\s+all\s+(?:of\s+our\s+)?(?:roles|posts|positions|jobs|vacancies)\s+(?:are|will\s+be)\s+eligible\s+for\s+(?:uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+)?(?:visa\s+)?sponsorship|'
    r'not\s+every\s+(?:role|post|position|job|vacancy)\s+(?:is|will\s+be)\s+eligible\s+for\s+(?:visa\s+)?sponsorship|'
    r'(?:this\s+)?(?:role|post|position|job|vacancy)\s+(?:may|might)\s+not\s+(?:be\s+eligible|qualify|meet\s+the\s+(?:criteria|requirements?))\s+for\s+(?:a\s+|uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+)?(?:visa\s+|certificate\s+of\s+)?sponsorship|'
    r'(?:salary\s+(?:for\s+(?:this|the)\s+(?:role|post|position|job)\s+)?)(?:may|might)\s+not\s+meet\s+(?:the\s+)?(?:minimum\s+)?(?:salary\s+)?(?:threshold|criteria|requirements?)\s+(?:required\s+)?for\s+(?:visa\s+)?sponsorship|'
    r'(?:may|might)\s+not\s+be\s+eligible\s+for\s+(?:a\s+|uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+|tier\s*2\s+|work\s+)?(?:visa\s+)?sponsorship|'
    r'(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\s+(?:is\s+)?not\s+guaranteed|'
    r'check\s+(?:if|whether)\s+(?:this\s+)?(?:role|post|position|job|you)\s+(?:is|are)\s+eligible\s+for\s+(?:visa\s+)?sponsorship'
    r')\b',
    re.IGNORECASE,
)

_CLAUSE_NEGATION_RE = re.compile(
    r'\b(?:not|no|never|unable|cannot|can[\'’]?t|don[\'’]?t|doesn[\'’]?t|won[\'’]?t|aren[\'’]?t|isn[\'’]?t|without|ineligible|neither|nor)\b',
    re.IGNORECASE,
)

_POSITIVE_SPONSORSHIP_PATTERNS = [
    re.compile(
        r'\b(?:we\s+(?:can|are\s+(?:able|happy|pleased|glad|delighted|proud|open)\s+to|do|will)\s+'
        r'(?:offer|provide|support|consider)\s+(?:uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+)?'
        r'(?:visa\s+)?sponsorship)\b',
        re.IGNORECASE,
    ),
    # Monzo & direct UK tech phrasing: "We can sponsor visas", "We can sponsor your visa"
    re.compile(
        r'\b(?:we\s+(?:can|will|do|are\s+(?:able|happy|pleased|glad|delighted|proud|open)\s+to)\s+'
        r'sponsor\s+(?:your\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+|tier\s*2\s+)?visas?)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:(?:able|happy|pleased|glad)\s+to\s+sponsor\s+(?:your\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+|tier\s*2\s+)?visas?)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:visa\s+sponsorship\s+(?:is\s+|will\s+be\s+|can\s+be\s+)?'
        r'(?:available|offered|provided|supported|considered|included))\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:sponsorship\s+(?:is\s+|will\s+be\s+|can\s+be\s+)?'
        r'(?:available|offered|provided|supported)\s+for\s+'
        r'(?:this\s+(?:role|post|position|vacancy|job)|successful|international|overseas))\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:certificate\s+of\s+sponsorship\s*\(?cos\)?\s+(?:can\s+be\s+|will\s+be\s+|is\s+)?'
        r'(?:issued|provided|offered|available|arranged|assigned))\b',
        re.IGNORECASE,
    ),
    # Strictly affirmative subject ("this role/post/position is eligible for ... sponsorship")
    # so disclaimers like "not all roles are eligible for visa sponsorship" NEVER match.
    re.compile(
        r'\b(?:this\s+(?:role|post|position|vacancy|job)\s+(?:is|will\s+be)\s+eligible\s+for\s+'
        r'(?:a\s+)?(?:uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+(?:worker\s+)?|tier\s*2\s+|work\s+)?'
        r'(?:visa\s+)?sponsorship)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:offer(?:s|ing)?\s+(?:uk\s+|skilled\s+worker\s+|tier\s*2\s+|work\s+)?visa\s+sponsorship)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:relocation\s+and\s+visa\s+sponsorship|visa\s+sponsorship\s+and\s+relocation)\b',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:sponsor(?:s|ing)?\s+(?:skilled\s+worker|health\s+and\s+care|tier\s*2)\s+visas?)\b',
        re.IGNORECASE,
    ),
]


def _has_affirmative_positive_match(normalized: str) -> bool:
    """
    Matches positive sponsorship patterns ONLY when the immediately preceding
    text in the same clause (stopping at punctuation boundaries) contains no
    negation word (guards against employer typos like "not able offer visa sponsorship").
    """
    for pat in _POSITIVE_SPONSORSHIP_PATTERNS:
        for m in pat.finditer(normalized):
            window_start = max(0, m.start() - 60)
            prefix = normalized[window_start:m.start()]
            # Restrict prefix to the current clause (after last sentence/clause punctuation)
            clause_prefix = re.split(r'[.!?;:,\n]', prefix)[-1]
            if not _CLAUSE_NEGATION_RE.search(clause_prefix):
                return True
    return False


def confirms_visa_sponsorship(description: str, title: str = "") -> bool:
    """
    Returns True if the job description explicitly confirms UK visa sponsorship is available,
    guarded against negative disclaimers, typo-laden negations, and generic "not all roles / may not be eligible" notices.
    """
    text = f"{title or ''}\n{_FORM_HTML_TAG_RE.sub(' ', description or '')}".strip()
    if not text:
        return False
    low = text.lower()
    if "sponsor" not in low and "visa" not in low:
        return False
    if excludes_visa_sponsorship(description or "", title=title or ""):
        return False
    normalized = " ".join(text.split())
    if _CONDITIONAL_SPONSORSHIP_DISCLAIMER_RE.search(normalized):
        return False
    return _has_affirmative_positive_match(normalized)


_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_CLOSING_LABEL_RE = re.compile(
    r'(?:closing\s+date|closes\s+on|closes|application\s+deadline|apply\s+by|'
    r'deadline\s+for\s+applications|applications?\s+close(?:\s+on)?)\s*[:\-–]?\s*'
    r'(?:(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+)?'
    r'(\d{1,2}(?:st|nd|rd|th)?[\s-]+[a-z]{3,9}[\s-]+\d{4}|'
    r'\d{4}-\d{2}-\d{2}|'
    r'\d{1,2}/\d{1,2}/\d{4}|'
    r'[a-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})',
    re.IGNORECASE,
)


def _to_valid_iso_date(year: int, month: int, day: int) -> str:
    from datetime import date
    if not (2024 <= year <= 2035):
        return ""
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def parse_date_to_iso(raw_date: str) -> str:
    """
    Normalizes an ISO, UK (DD/MM/YYYY or '28 December 2026'), or US ('December 28, 2026')
    date string into 'YYYY-MM-DD', or returns '' if unparseable/out-of-range.
    """
    s = str(raw_date or "").strip()
    if not s:
        return ""
    # Strip optional leading weekday name
    s = re.sub(r'^(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+', '', s, flags=re.IGNORECASE).strip()

    # 1. ISO YYYY-MM-DD (also handles full ISO timestamps like 2026-12-31T23:59:59Z)
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', s)
    if m:
        return _to_valid_iso_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # 2. UK DD/MM/YYYY
    m = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', s)
    if m:
        return _to_valid_iso_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))

    # 3. UK "28 December 2026", "10th Jan 2027", or "13-Jan-2027"
    m = re.match(r'^(\d{1,2})(?:st|nd|rd|th)?[\s-]+([a-z]{3,9})[\s-]+(\d{4})$', s, re.IGNORECASE)
    if m and m.group(2).lower() in _MONTH_MAP:
        return _to_valid_iso_date(int(m.group(3)), _MONTH_MAP[m.group(2).lower()], int(m.group(1)))

    # 4. US "December 28, 2026"
    m = re.match(r'^([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$', s, re.IGNORECASE)
    if m and m.group(1).lower() in _MONTH_MAP:
        return _to_valid_iso_date(int(m.group(3)), _MONTH_MAP[m.group(1).lower()], int(m.group(2)))

    return ""


def extract_closing_date(text: str) -> str:
    """
    Extracts an explicit application closing date from HTML or plain text into 'YYYY-MM-DD'.
    Returns '' if no clear deadline is present.
    """
    if not text:
        return ""
    plain = " ".join(_FORM_HTML_TAG_RE.sub(" ", str(text)).split())
    if len(plain) < 12:
        return ""
    m = _CLOSING_LABEL_RE.search(plain)
    if not m:
        return ""
    return parse_date_to_iso(m.group(1))


# --- Ineligible Elementary / Non-Skilled-Worker Occupation Title Filter ---
# UK Skilled Worker visa rules (SOC 2020 RQF Level 6+ / eligible occupations list) do NOT
# allow sponsorship for elementary cleaning, housekeeping, kitchen/bar, reception, retail
# assistant, warehouse/delivery operative, or physical security guard roles — even when
# posted by a company that holds a Home Office sponsor licence for corporate/clinical staff.
#
# Guarded strictly against false positives:
#   1. If sponsorship_confirmed=True, NEVER exclude.
#   2. Managerial, senior, clinical, and technical roles (e.g. Housekeeping Manager,
#      Executive Housekeeper, Cyber/IT/Information Security Officer, Data Cleaner,
#      Warehouse Manager, Chef) are explicitly preserved.

_INELIGIBLE_ELEMENTARY_TITLE_RE = re.compile(
    r'\b(?:'
    # Cleaners, domestics & laundry (SOC 9233 / 9232)
    r'cleaners?|'
    r'cleaning\s+(?:operative|assistant|attendant|staff|crew|team\s+member)|'
    r'domestic\s+(?:assistant|cleaner|helper|worker|operative|services\s+assistant)|'
    r'janitors?|caretakers?|'
    r'laundry\s+(?:assistant|attendant|operative|worker)|'
    r'linen\s+porter|'
    # Housekeeping & room attendants (SOC 9233 / 6231)
    r'housekeepers?|'
    r'housekeeping\s+(?:assistant|attendant|staff|team\s+member)|'
    r'room\s+attendants?|chambermaids?|'
    # Kitchen & catering assistants (SOC 9272)
    r'kitchen\s+(?:porters?|assistants?|hands?|team\s+members?|staff)|'
    r'catering\s+(?:assistants?|attendants?|staff|team\s+members?)|'
    r'food\s+(?:service|beverage)\s+(?:assistants?|attendants?|servers?|team\s+members?)|'
    r'food\s*(?:&|and)\s*beverage\s+(?:assistants?|attendants?|servers?|team\s+members?)|'
    r'dining\s+room\s+(?:assistants?|attendants?)|'
    r'pot\s*wash(?:er)?|dishwashers?|'
    # Waiting, bar & front-of-house staff (SOC 9273 / 9274)
    r'waiters?|waitress(?:es)?|waiting\s+staff|baristas?|bartenders?|'
    r'bar\s*(?:&|and)\s*waiting(?:\s+staff)?|'
    r'bar\s+(?:staff|person|tender|team\s+member|assistant|server|back)|'
    r'front\s+of\s+house\s+(?:assistant|team\s+member|staff)|'
    r'hospitality\s+(?:assistant|team\s+member|staff)|'
    r'hotel\s+(?:staff|team\s+members?|assistants?)|'
    r'pub\s+(?:staff|team\s+members?)|crew\s+member|'
    # Receptionists, porters & concierge (SOC 4216 / 9235 / 9279)
    r'receptionists?|'
    r'front\s+desk\s+(?:agent|clerk|assistant|attendant|receptionist)|'
    r'night\s+(?:porter|auditor|receptionist)|'
    r'concierges?|bellboys?|bellhops?|'
    r'(?:hospital|ward|hotel|general|site|day|night)\s+porters?|'
    # Delivery, van drivers & warehouse operatives (SOC 8212 / 9260)
    r'delivery\s+drivers?|van\s+drivers?|multi[-\s]*drop\s+drivers?|courier\s+drivers?|'
    r'forklift\s+(?:drivers?|operators?)|'
    r'warehouse\s+(?:operatives?|assistants?|workers?|associates?|pickers?|packers?)|'
    r'picker\s*(?:&|and|/)\s*packer|'
    r'goods[-\s]*in\s+operatives?|shelf\s+stackers?|stock\s+replenishment|'
    # Retail / shop assistants & cashiers (SOC 7111 / 7112)
    r'retail\s+(?:assistants?|associates?|colleagues?|advisors?|team\s+members?)|'
    r'sales\s+assistants?|shop\s+assistants?|'
    r'store\s+(?:assistants?|colleagues?|team\s+members?)|'
    r'checkout\s+(?:assistants?|operators?)|cashiers?|till\s+operators?'
    r')\b',
    re.IGNORECASE,
)

_ELEMENTARY_EXEMPT_QUALIFIER_RE = re.compile(
    r'\b(?:'
    r'manager|managers|director|directors|head\s+of|executive|'
    r'engineer|engineers|architect|architects|developer|developers|'
    r'scientist|scientists|analyst|analysts|consultant|consultants|'
    r'doctor|nurse|pharmacist|solicitor|lawyer|accountant|controller|'
    r'supervisor|supervisors|team\s+leader|coordinator|'
    r'data\s+cleaner'
    r')\b',
    re.IGNORECASE,
)

_INELIGIBLE_PHYSICAL_SECURITY_RE = re.compile(
    r'\b(?:'
    r'security\s+(?:guards?|officers?|wardens?|patrols?|stewards?|doorm[ae]n|door\s+supervisors?|concierges?)|'
    r'sia\s+security|door\s+supervisors?|night\s+watchm[ae]n|'
    r'loss\s+prevention\s+officers?|store\s+detectives?'
    r')\b',
    re.IGNORECASE,
)

_SECURITY_EXEMPT_QUALIFIER_RE = re.compile(
    r'\b(?:'
    r'cyber|it|ict|info(?:rmation)?|cloud|network|application|appsec|devsecops|'
    r'product|data|enterprise|software|systems?|technical|chief|ciso|'
    r'head\s+of|director|manager|engineer|architect|analyst|consultant|'
    r'specialist|lead|principal|advisor|governance|risk|compliance|audit|'
    r'national|defence|defense|aviation|nuclear|maritime'
    r')\b',
    re.IGNORECASE,
)


_INTERNAL_ONLY_TITLE_RE = re.compile(
    r'\b(?:'
    r'internal(?:\s+[a-z0-9&-]+){0,3}\s+(?:applicants?|candidates?|staff|employees?|vacanc(?:y|ies)|secondments?|applications?)\s+only|'
    r'internal\s+only|'
    r'for\s+internal(?:\s+[a-z0-9&-]+){0,2}\s+(?:applicants?|candidates?|staff|employees?)\s+only|'
    r'(?:current|existing)\s+(?:[a-z0-9&-]+\s+){0,2}(?:staff|employees?)\s+only|'
    r'secondment\s+only\s*[-–—:(]?\s*internal'
    r')\b',
    re.IGNORECASE,
)


_UNPAID_VOLUNTEER_TITLE_RE = re.compile(
    r'\b(?:volunteer(?:s)?|voluntary\s+(?:worker|assistant|role|position|helper))\b',
    re.IGNORECASE,
)

_VOLUNTEER_PAID_STAFF_RE = re.compile(
    r'\b(?:volunteer(?:ing)?\s+(?:coordinator|manager|lead|officer|director|head|supervisor|administrator|recruitment|engagement|services|development|support\s+(?:worker|officer|coordinator))|'
    r'head\s+of\s+volunteer(?:ing|s)?|'
    r'(?:manager|coordinator|lead|officer|director)\s*[-–—:,/]?\s*volunteer(?:ing|s)?)\b',
    re.IGNORECASE,
)


_NON_VACANCY_EXPLICIT_RE = re.compile(
    r'\b(?:'
    r'(?:join|sign\s+up\s+(?:for|to)|register\s+(?:for|with|in|to))\s+(?:our|the|a)?\s*(?:[a-z0-9&-]+\s+){0,3}talent\s+(?:[a-z0-9&-]+\s+){0,2}(?:community|network|pool|bank|pipeline|database)|'
    r'(?:general|speculative|open|unsolicited|spontaneous|wildcard)\s+(?:applications?|interest|consideration|submissions?|cv\s+drop|resume\s+drop|candidacy)|'
    r'expressions?\s+of\s+interest|'
    r'interested\s+in\s+joining\b|'
    r'register\s+your\s+interest|'
    r'(?:future|upcoming)\s+(?:[a-z0-9&-]+\s+){0,3}(?:opportunities|openings|roles|vacancies|positions|hiring)|'
    r'(?:don[\'’]?t|do\s+not|didn[\'’]?t|can[\'’]?t|cannot)\s+(?:see|find)\s+(?:your|the|a)\s+(?:role|job|position|fit|opening)|'
    r'(?:submit|drop|send(?:\s+us)?|upload)\s+your\s+(?:cv|resume)|'
    r'always\s+hiring|pitch\s+your\s+(?:own\s+)?role|create\s+your\s+own\s+role'
    r')\b',
    re.IGNORECASE,
)

_JOIN_PRACTICE_PREFIX_RE = re.compile(
    r'^\s*join\s+(?:our|the)\s+(?:[a-z0-9&-]+\s+){0,5}(?:team|practice|community|network|family)\b',
    re.IGNORECASE,
)

_TALENT_POOL_TITLE_RE = re.compile(
    r'\btalent\s+(?:community|network|pool|pipeline)\b',
    re.IGNORECASE,
)

_TALENT_POOL_REAL_ROLE_RE = re.compile(
    r'\b(?:manager|lead|leader|coordinator|specialist|recruiter|partner|director|head\s+of|analyst|engineer|developer|scientist|administrator|officer|architect|executive|advisor|consultant|designer|nurse|doctor|therapist|pharmacist|solicitor|lawyer|accountant|teacher|lecturer|technician)\b',
    re.IGNORECASE,
)


def is_ineligible_skilled_worker_title(title: str, sponsorship_confirmed: bool = False) -> bool:
    """
    Returns True if the job title is either:
      - An evergreen non-vacancy / talent-community / speculative CV-drop placeholder (excluded regardless of sponsorship_confirmed), or
      - Explicitly restricted to internal applicants/staff only (excluded regardless of sponsorship_confirmed), or
      - An unpaid Volunteer role (cannot meet Skilled Worker paid salary rules; excludes paid Volunteer Managers/Coordinators), or
      - Unambiguously belongs to a UK Skilled Worker ineligible elementary occupation
        (e.g. Cleaner, Housekeeper, Kitchen Porter, Catering Assistant, Receptionist, Waiter,
        Delivery Driver, Warehouse Operative, Retail Assistant, Physical Security Guard/Officer).

    Never excludes elementary-title roles where sponsorship_confirmed=True or where managerial,
    clinical, or technical qualifiers indicate a Skilled Worker-eligible SOC code.
    """
    clean = " ".join(str(title or "").split()).strip()
    if not clean:
        return False

    # Non-vacancy ATS placeholders (Talent Community, General Application, Expression of Interest, etc.)
    if _NON_VACANCY_EXPLICIT_RE.search(clean):
        return True
    if (_TALENT_POOL_TITLE_RE.search(clean) or _JOIN_PRACTICE_PREFIX_RE.search(clean)) and not _TALENT_POOL_REAL_ROLE_RE.search(clean):
        return True

    # External job seekers can never apply to internal-only NHS/corporate postings
    if _INTERNAL_ONLY_TITLE_RE.search(clean):
        return True

    if sponsorship_confirmed:
        return False

    if _UNPAID_VOLUNTEER_TITLE_RE.search(clean) and not _VOLUNTEER_PAID_STAFF_RE.search(clean):
        return True

    if _INELIGIBLE_ELEMENTARY_TITLE_RE.search(clean):
        if _ELEMENTARY_EXEMPT_QUALIFIER_RE.search(clean):
            return False
        return True

    # Ineligible elementary shift supervisors / team leaders (SOC 6240 / 9233 / 9272 / 9273 — ineligible under 2026 RQF 6 rules)
    if re.search(
        r'\b(?:'
        r'(?:cleaning|housekeeping|domestic(?:\s+services)?|laundry|kitchen|catering|bar|waiting|food\s*(?:&|and)\s*beverage|front\s+of\s+house)\s+(?:supervisors?|team\s+leaders?)|'
        r'head\s+cleaner'
        r')\b',
        clean,
        re.IGNORECASE,
    ):
        return True

    if _INELIGIBLE_PHYSICAL_SECURITY_RE.search(clean):
        if _SECURITY_EXEMPT_QUALIFIER_RE.search(clean):
            return False
        return True

    return False



