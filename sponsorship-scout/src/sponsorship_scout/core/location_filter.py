import re

# Explicit UK country / nation markers (word-boundary matched)
_UK_COUNTRY_RE = re.compile(
    r'\b(?:united kingdom|great britain|england|scotland|wales|northern ireland|u\.k\.|uk|gb)\b',
    re.IGNORECASE,
)

# Unambiguous UK cities/towns/counties/regions (word-boundary matched)
_UK_CITY_REGION_RE = re.compile(
    r'\b(?:'
    # Major UK cities & tech hubs
    r'london|manchester|birmingham|leeds|glasgow|liverpool|newcastle|sheffield|'
    r'belfast|bristol|edinburgh|cardiff|cambridge|oxford|reading|brighton|'
    r'nottingham|leicester|coventry|southampton|portsmouth|plymouth|exeter|'
    r'aberdeen|dundee|swansea|york|bath|norwich|ipswich|colchester|chelmsford|'
    r'milton keynes|luton|watford|slough|bracknell|maidenhead|guildford|woking|'
    r'farnborough|basingstoke|winchester|stevenage|st albans|hemel hempstead|'
    r'hatfield|welwyn|hitchin|harlow|camberley|crawley|gatwick|heathrow|'
    r'croydon|kingston upon thames|richmond upon thames|twickenham|uxbridge|'
    r'canary wharf|shoreditch|soho|westminster|paddington|stratford|wimbledon|'
    r'derby|chester|preston|blackpool|bolton|wigan|stockport|salford|oldham|'
    r'rochdale|warrington|crewe|stoke|wolverhampton|walsall|dudley|solihull|'
    r'warwick|leamington|rugby|northampton|peterborough|bedford|kettering|'
    r'lincoln|hull|bradford|huddersfield|wakefield|halifax|doncaster|rotherham|'
    r'barnsley|middlesbrough|sunderland|durham|darlington|carlisle|lancaster|'
    r'gloucester|cheltenham|swindon|salisbury|bournemouth|poole|taunton|truro|'
    r'worcester|hereford|shrewsbury|telford|canterbury|maidstone|tunbridge wells|'
    r'ashford|dover|chatham|rochester|gillingham|dartford|sevenoaks|tonbridge|'
    r'eastbourne|hastings|worthing|chichester|horsham|haywards heath|'
    r'high wycombe|aylesbury|amersham|banbury|abingdon|didcot|newbury|'
    r'harrogate|scarborough|inverness|stirling|perth|livingston|paisley|'
    r'newport|wrexham|bangor|derry|londonderry|lisburn|newry|'
    # UK counties & regions
    r'surrey|berkshire|hampshire|hertfordshire|essex|kent|sussex|yorkshire|'
    r'lancashire|cheshire|oxfordshire|cambridgeshire|warwickshire|devon|'
    r'cornwall|norfolk|suffolk|dorset|somerset|wiltshire|gloucestershire|'
    r'buckinghamshire|bedfordshire|northamptonshire|leicestershire|'
    r'nottinghamshire|derbyshire|staffordshire|shropshire|worcestershire|'
    r'herefordshire|cumbria|northumberland|merseyside|tyne\s+(?:and|&)\s+wear|'
    r'west midlands|east midlands|home counties|thames valley|greater london|'
    r'greater manchester'
    r')\b',
    re.IGNORECASE,
)

# UK Postcode pattern (e.g., EC2A 4NE, SW1A 1AA, M1 1AE, EH1 1YZ)
_UK_POSTCODE_RE = re.compile(
    r'\b(?:[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})\b'
)

# Explicit non-UK countries, major foreign cities, and US/CA/AU state abbreviations
_FOREIGN_RE = re.compile(
    r'\b(?:'
    # Africa (fixes Nigeria / Moniepoint, Kenya, South Africa, Ghana, Egypt leaks)
    r'nigeria|lagos|abuja|port harcourt|ibadan|kano|enugu|kaduna|'
    r'ghana|accra|kenya|nairobi|mombasa|south africa|johannesburg|cape town|pretoria|durban|'
    r'egypt|cairo|alexandria|morocco|casablanca|rwanda|kigali|uganda|kampala|tanzania|'
    # Americas
    r'usa|u\.s\.a\.|u\.s\.|united states|america|north america|latam|latin america|'
    r'canada|ontario|quebec|british columbia|alberta|nova scotia|toronto|vancouver|montreal|ottawa|calgary|waterloo|'
    r'mexico|mexico city|guadalajara|monterrey|brazil|sao paulo|são paulo|rio de janeiro|'
    r'argentina|buenos aires|colombia|bogota|bogotá|medellin|chile|santiago|peru|lima|costa rica|puerto rico|'
    r'new york|nyc|manhattan|brooklyn|san francisco|los angeles|seattle|austin|boston|'
    r'chicago|miami|denver|atlanta|dallas|houston|washington dc|pittsburgh|philadelphia|'
    r'phoenix|san diego|san jose|mountain view|menlo park|palo alto|sunnyvale|cupertino|'
    r'redwood city|santa clara|bellevue|portland|minneapolis|detroit|charlotte|raleigh|'
    r'salt lake city|nashville|tampa|orlando|las vegas|baltimore|st louis|cleveland|'
    r'california|texas|florida|illinois|massachusetts|virginia|georgia|north carolina|'
    r'ohio|michigan|pennsylvania|new jersey|arizona|colorado|washington state|maryland|'
    r'minnesota|wisconsin|indiana|missouri|tennessee|oregon|utah|nevada|connecticut|'
    r'alabama|alaska|arkansas|delaware|hawaii|idaho|iowa|kansas|kentucky|louisiana|'
    r'maine|mississippi|montana|nebraska|new hampshire|new mexico|north dakota|oklahoma|'
    r'rhode island|south carolina|south dakota|vermont|west virginia|wyoming|'
    r'district of columbia|'
    # Asia-Pacific & Middle East
    r'australia|sydney|melbourne|brisbane|perth|adelaide|canberra|nsw|queensland|victoria|'
    r'new zealand|auckland|wellington|christchurch|'
    r'india|bangalore|bengaluru|mumbai|hyderabad|pune|delhi|new delhi|gurgaon|gurugram|noida|chennai|kolkata|ahmedabad|'
    r'pakistan|karachi|lahore|islamabad|bangladesh|dhaka|sri lanka|colombo|'
    r'china|beijing|shanghai|suzhou|shenzhen|guangzhou|hangzhou|chengdu|nanjing|wuhan|'
    r'hong kong|taiwan|taipei|japan|tokyo|osaka|south korea|korea|seoul|'
    r'singapore|malaysia|kuala lumpur|indonesia|jakarta|philippines|manila|cebu|'
    r'vietnam|ho chi minh|hanoi|thailand|bangkok|'
    r'uae|united arab emirates|dubai|abu dhabi|saudi arabia|riyadh|jeddah|qatar|doha|'
    r'bahrain|kuwait|oman|israel|tel aviv|jerusalem|turkey|istanbul|ankara|'
    # Mainland Europe & Ireland
    r'ireland|dublin|cork|galway|limerick|'
    r'germany|deutschland|berlin|munich|münchen|frankfurt|hamburg|cologne|köln|dusseldorf|stuttgart|'
    r'france|paris|lyon|marseille|toulouse|nice|nantes|bordeaux|'
    r'spain|espana|españa|madrid|barcelona|valencia|seville|malaga|bilbao|'
    r'italy|italia|milan|milano|rome|roma|turin|florence|bologna|'
    r'netherlands|holland|amsterdam|rotterdam|utrecht|eindhoven|the hague|'
    r'belgium|brussels|antwerp|ghent|luxembourg|'
    r'switzerland|zurich|zürich|geneva|basel|bern|lausanne|'
    r'austria|vienna|wien|graz|salzburg|'
    r'sweden|stockholm|gothenburg|malmo|malmö|norway|oslo|bergen|'
    r'denmark|copenhagen|aarhus|finland|helsinki|espoo|tampere|'
    r'poland|warsaw|krakow|kraków|wroclaw|wrocław|gdansk|gdańsk|poznan|katowice|lodz|'
    r'portugal|lisbon|lisboa|porto|braga|'
    r'czech|czechia|czech republic|prague|brno|hungary|budapest|'
    r'romania|bucharest|cluj|timisoara|iasi|bulgaria|sofia|plovdiv|'
    r'greece|athens|thessaloniki|croatia|zagreb|serbia|belgrade|slovakia|bratislava|slovenia|ljubljana|'
    r'estonia|tallinn|latvia|riga|lithuania|vilnius|kaunas|ukraine|kyiv|lviv|cyprus|limassol|malta|valletta|'
    r'russia|moscow|emea|apac|americas|global'
    r')\b',
    re.IGNORECASE,
)

# US/CA/AU 2-3 letter state/province codes — matched ONLY as a complete standalone token!
# Never matches inside hyphenated UK towns ('STOKE-ON-TRENT', 'BARROW-IN-FURNESS'),
# work modes ('(ON-SITE)'), or UK county abbreviations ('DARLINGTON, CO DURHAM, UK').
_US_STATE_CODE_RE = re.compile(
    r'(?:,\s*|\s*[-–—/]\s*|\()(?:'
    r'AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|'
    r'MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|'
    r'SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|ON|QC|BC|AB|NS|NSW|QLD|VIC'
    r')(?=$|[,;\)/|]|\s+[-–—]\s|\s+\d{5}\b|\s+\(|\s+(?:USA?|United\s+States|Canada|Australia)\b)'
)

# Case-sensitive bare 'US' country code (e.g. 'Cambridge, US', 'London/US', 'London (US)'; never lowercase English 'us')
_BARE_US_CODE_RE = re.compile(
    r'(?:^|,\s*|\s*[-–—/]\s*|\()US(?=$|[,;\)/|]|\s+[-–—]\s|\s+\()'
)

# Detects '<city> - <STATE/US>' or '<city> / <STATE/US>' or '<US> - <city>' so slash/dash splitting never tears them apart
_DASH_SLASH_FOREIGN_CODE_RE = re.compile(
    r'(?:\s[-–—]\s|\s*/\s*)(?:'
    r'AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|'
    r'MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|'
    r'SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|ON|QC|BC|AB|NS|NSW|QLD|VIC|US|USA'
    r')(?=$|[\s,;\)|])'
    r'|^(?:US|USA)(?:\s[-–—]\s|\s*/\s*)',
)

# Ambiguous city names that exist in North America / Australia (e.g., London ON, Cambridge MA, Birmingham AL)
# Every 'on' guards against 'On-site' / 'On site' so 'Durham, On-site', 'Cambridge, On-site', 'York, On-site' stay UK!
_NON_UK_HOMONYM_RE = re.compile(
    r'(?:'
    r'london\s*,\s*(?:on(?!\s*[-]?\s*site\b)|ontario|canada|ky|kentucky|oh|ohio)\b|'
    r'cambridge\s*,\s*(?:ma|massachusetts|on(?!\s*[-]?\s*site\b)|ontario|md|mn|oh)\b|'
    r'manchester\s*,\s*(?:nh|new\s+hampshire|ct|mo|tn|ia|ky|ny|new\s+york)\b|'
    r'birmingham\s*,\s*(?:al|alabama|mi|michigan)\b|'
    r'durham\s*,\s*(?:nc|north\s+carolina|nh|new\s+hampshire|on(?!\s*[-]?\s*site\b)|ontario)\b|'
    r'worcester\s*,\s*(?:ma|massachusetts)\b|'
    r'bangor\s*,\s*(?:me|maine)\b|'
    r'oxford\s*,\s*(?:ms|oh|mi|al|nc|pa)\b|'
    r'reading\s*,\s*(?:pa|ma|oh)\b|'
    r'york\s*,\s*(?:pa|ne|sc|me|on(?!\s*[-]?\s*site\b)|ny|new\s+york)\b|'
    r'newcastle\s*,\s*(?:nsw|australia|wa|pa|de|wy)\b|'
    r'perth\s*,\s*(?:wa|australia|western australia)\b|'
    r'bristol\s*,\s*(?:ct|tn|va|pa|ri)\b|'
    r'plymouth\s*,\s*(?:ma|mn|mi|nh|in|wi)\b|'
    r'derby\s*,\s*(?:ct|ks|ny)\b|'
    r'newport\s*,\s*(?:ri|ky|or|va|nh|beach)\b|'
    r'richmond\s*,\s*(?:va|ca|bc|ky|in|tx|vic)\b|'
    r'kingston\s*,\s*(?:on(?!\s*[-]?\s*site\b)|ny|jamaica|pa|ma|wa|ri)\b|'
    r'stratford\s*,\s*(?:ct|on(?!\s*[-]?\s*site\b)|nj)\b|'
    r'bedford\s*,\s*(?:ma|nh|tx|oh|va|in|ns)\b|'
    r'lincoln\s*,\s*(?:ne|nebraska|ca|ri|ma|il)\b|'
    r'norwich\s*,\s*(?:ct|ny|vt)\b|'
    r'exeter\s*,\s*(?:nh|ca|pa)\b|'
    r'carlisle\s*,\s*(?:pa|ia|ma)\b|'
    r'lancaster\s*,\s*(?:pa|ca|oh|sc|tx|ny)\b|'
    r'chester\s*,\s*(?:pa|va|sc|nj|ny|ca)\b|'
    r'warwick\s*,\s*(?:ri|ny)\b|'
    r'salisbury\s*,\s*(?:md|nc|ma)\b|'
    r'winchester\s*,\s*(?:va|ma|ky|tn)\b|'
    r'portsmouth\s*,\s*(?:nh|va|oh|ri)\b|'
    r'halifax\s*,\s*(?:ns|nova\s+scotia|canada)\b|'
    r'new\s+south\s+wales\b|'
    r'new\s+england\b|'
    r'new\s+york\b'
    r')',
    re.IGNORECASE,
)

# Multi-office major UK hubs that unambiguously mean UK when NOT paired with non-UK homonym states
_UNAMBIGUOUS_UK_MULTI_HUB_RE = re.compile(
    r'\b(?:london|edinburgh|manchester|belfast|glasgow|cardiff|bristol|birmingham|leeds|cambridge|oxford)\b',
    re.IGNORECASE,
)

# Strong unambiguous UK hub cities (zero New York state homonym; safe anchor in comma-separated multi-hub lists)
_COMMA_UK_HUB_RE = re.compile(
    r'^(?:london|edinburgh|belfast|glasgow|cardiff|leeds|liverpool|sheffield)$',
    re.IGNORECASE,
)
_COMMA_ANY_UK_CITY_RE = re.compile(
    r'^(?:london|manchester|birmingham|leeds|glasgow|liverpool|newcastle|sheffield|'
    r'belfast|bristol|edinburgh|cardiff|cambridge|oxford|reading|brighton|'
    r'nottingham|leicester|coventry|southampton|portsmouth|plymouth|exeter|'
    r'aberdeen|dundee|swansea|york|bath|norwich|milton\s+keynes|guildford|'
    r'slough|watford|stevenage|derby|durham|warwick|swindon|bournemouth|'
    r'uk|u\.k\.|united\s+kingdom|england|scotland|wales|northern\s+ireland)$',
    re.IGNORECASE,
)
_COMMA_FOREIGN_HUB_CITY_RE = re.compile(
    r'^(?:new\s+york(?:\s+city)?|nyc|san\s+francisco|los\s+angeles|seattle|chicago|austin|boston|miami|'
    r'atlanta|denver|dallas|houston|philadelphia|washington\s+d\.?c\.?|palo\s+alto|mountain\s+view|'
    r'berlin|munich|münchen|paris|amsterdam|dublin|madrid|barcelona|milan|rome|vienna|brussels|'
    r'stockholm|zurich|zürich|geneva|copenhagen|oslo|helsinki|warsaw|krakow|lisbon|prague|'
    r'singapore|tokyo|sydney|melbourne|toronto|vancouver|montreal|dubai|bengaluru|bangalore|'
    r'mumbai|hyderabad|tel\s+aviv|hong\s+kong|seoul|frankfurt|hamburg|lyon|rotterdam|utrecht)$',
    re.IGNORECASE,
)
_COMMA_FOREIGN_COUNTRY_RE = re.compile(
    r'^(?:us|usa|u\.s\.a\.?|united\s+states|ireland|germany|france|netherlands|holland|'
    r'spain|italy|poland|sweden|norway|denmark|finland|switzerland|austria|belgium|portugal|'
    r'canada|australia|new\s+zealand|singapore|india|japan|china|hong\s+kong|south\s+korea|'
    r'uae|israel|emea|europe|apac|americas|global)$',
    re.IGNORECASE,
)
_COMMA_NEUTRAL_MODE_RE = re.compile(
    r'^(?:remote|hybrid|on[\s-]?site|onsite|flexible|in[\s-]?office)$',
    re.IGNORECASE,
)
_WORK_MODE_PARENS_RE = re.compile(
    r'\s*\(\s*(?:hybrid|remote|on[\s-]?site|onsite|flexible|in[\s-]?office)\s*\)',
    re.IGNORECASE,
)
_WORK_MODE_TRAILING_RE = re.compile(
    r'(?:,\s*|\s+[-–—]\s+)(?:hybrid|remote|on[\s-]?site|onsite|flexible|in[\s-]?office)\s*$',
    re.IGNORECASE,
)

# Safe UK place phrases whose words collide with foreign names (stripped ONLY before foreign checks)
_SAFE_UK_PHRASE_RE = re.compile(
    r'\b(?:northern\s+ireland|canada\s+water|virginia\s+water)\b|\bvictoria(?=\s*,\s*london\b)',
    re.IGNORECASE,
)

# Primary multi-location delimiters (case-sensitive on 'or'/'Or' so Oregon ', OR' NEVER splits!)
_PRIMARY_MULTI_LOC_SPLIT_RE = re.compile(
    r'[;|]+|(?<![,(\-/])\s+(?:or|Or|OR(?=\s+[A-Z][a-z]))\s+|\s+(?:and|And)\s+|\s*&\s*'
)
_SECONDARY_SLASH_SPLIT_RE = re.compile(r'\s*/\s*')
_SECONDARY_DASH_SPLIT_RE = re.compile(r'\s+[-–—]\s+')
_UK_COMPOUND_AND_RE = re.compile(
    r'\b(tyne)\s*(?:and|&)\s*(wear)\b|\b(brighton)\s*(?:and|&)\s*(hove)\b',
    re.IGNORECASE,
)

# Org-unit / reporting-group tags appended by ATS feeds (e.g. "Warsaw; Group - London")
# that describe the parent office/org rather than the job's actual physical location.
_ORG_GROUP_TAG_RE = re.compile(
    r'(?:[;|/]\s*|\(\s*)(?:group|team|hub|hq|headquarters|division|department|org|reporting\s+to)\s*[-–—:]\s*[^;|/)]+\)?',
    re.IGNORECASE,
)


def _strip_safe_uk_phrases_for_foreign(text: str) -> str:
    """Remove UK phrases containing foreign substrings ('Northern Ireland', 'Canada Water', 'Virginia Water', 'Victoria, London')."""
    return _SAFE_UK_PHRASE_RE.sub("", text or "")


def _split_multi_locations(raw: str) -> list:
    """Split multi-office location strings cleanly without tearing 2-part '<city> - / <STATE>' or 'Tyne & Wear'."""
    if not raw:
        return []
    # Preserve UK compound names ('Tyne & Wear', 'Tyne and Wear', 'Brighton & Hove') across 'and'/'&' splitting
    protected = _UK_COMPOUND_AND_RE.sub(
        lambda m: f"{m.group(1) or m.group(3)}__AND__{m.group(2) or m.group(4)}",
        raw,
    )
    primary = [p.replace("__AND__", " and ").strip() for p in _PRIMARY_MULTI_LOC_SPLIT_RE.split(protected) if p.strip()]
    out = []
    for piece in primary:
        # 1. Split on '/' — keep 2-part '<city> / <STATE/US>' intact (unless explicit UK country marker),
        #    while ALWAYS splitting 3+ slash lists like 'London / New York / Remote - US'!
        slash_parts = [s.strip() for s in _SECONDARY_SLASH_SPLIT_RE.split(piece) if s.strip()]
        if len(slash_parts) == 2:
            uk_view = _NON_UK_HOMONYM_RE.sub("", piece)
            if _DASH_SLASH_FOREIGN_CODE_RE.search(piece) and not _UK_COUNTRY_RE.search(uk_view):
                slash_parts = [piece]
        # 2. Within each slash part, split on ' - ' unless it is a '<city> - <STATE/US>' or '<US> - <city>' pair!
        for sp in slash_parts:
            if _SECONDARY_DASH_SPLIT_RE.search(sp):
                uk_view = _NON_UK_HOMONYM_RE.sub("", sp)
                if _DASH_SLASH_FOREIGN_CODE_RE.search(sp) and not _UK_COUNTRY_RE.search(uk_view):
                    out.append(sp)
                    continue
                out.extend(d.strip() for d in _SECONDARY_DASH_SPLIT_RE.split(sp) if d.strip())
            else:
                out.append(sp)
    return out


def _is_comma_multi_hub_uk(raw: str) -> bool:
    """True for comma-separated multi-office hub lists containing an unambiguous UK hub.

    Examples accepted:
      'London, New York', 'London, New York City', 'London, New York, US',
      'London (Hybrid), New York', 'London, New York (Hybrid)', 'London, New York, Remote',
      'London, Manchester, New York', 'London, Cambridge, New York',
      'Birmingham, London, New York', 'Manchester, London, New York', 'London, Manchester, Dublin'.
    Examples rejected:
      'Manchester, New York', 'York, New York', 'London, Ontario', 'London, ON',
      'London, Ontario, Remote', 'Cambridge, MA', 'London, US', 'London, US, Remote', 'Newport, OR, USA'.
    """
    parts = [_WORK_MODE_PARENS_RE.sub("", p).strip() for p in (raw or "").split(",")]
    parts = [p for p in parts if p]
    if len(parts) < 2:
        return False

    # Require at least one strong unambiguous UK hub (e.g. London, Edinburgh, Belfast, Glasgow, Cardiff, Leeds, Liverpool, Sheffield)
    if not any(_COMMA_UK_HUB_RE.match(p) for p in parts):
        return False

    # Reject if a strong UK hub is itself paired with a non-UK state/province/country
    # (e.g. 'London, Ontario, Remote', 'London, ON, Canada', 'London, US, Remote', 'London, OR, USA', 'London, Kentucky')
    # while ALLOWING multi-city lists like 'London, Manchester, New York' and 'Manchester, London, New York'!
    for i, a in enumerate(parts):
        if not _COMMA_UK_HUB_RE.match(a):
            continue
        if i + 1 < len(parts):
            b = parts[i + 1]
            pair_str = f"{a}, {b}"
            if _COMMA_FOREIGN_HUB_CITY_RE.match(b):
                continue
            if (
                _NON_UK_HOMONYM_RE.fullmatch(pair_str)
                or _US_STATE_CODE_RE.search(pair_str)
                or _BARE_US_CODE_RE.search(pair_str)
                or _COMMA_FOREIGN_COUNTRY_RE.match(b)
            ):
                return False

    # Every part must be a recognised UK city, foreign hub city, neutral work mode, OR a foreign country/code
    # following a preceding foreign hub city (e.g. 'London, New York, US' or 'London, Dublin, Ireland').
    for idx, p in enumerate(parts):
        if _COMMA_ANY_UK_CITY_RE.match(p) or _COMMA_FOREIGN_HUB_CITY_RE.match(p) or _COMMA_NEUTRAL_MODE_RE.match(p):
            continue
        if idx > 0 and _COMMA_FOREIGN_HUB_CITY_RE.match(parts[idx - 1]) and (
            _COMMA_FOREIGN_COUNTRY_RE.match(p)
            or _US_STATE_CODE_RE.search(f", {p}")
            or _BARE_US_CODE_RE.search(f", {p}")
        ):
            continue
        return False

    return True


def _single_segment_is_uk(seg: str) -> bool:
    """Return True iff one location segment is cleanly UK.

    An explicit UK country/nation marker (after stripping 'New South Wales'/'New England') or UK postcode
    always outweighs homonym town names ('Perth, UK', 'Boston, Lincolnshire, UK', 'Waterloo, London, UK',
    'Wellington, Somerset, UK', 'London, UK, EMEA', 'London, UK, Dublin, Ireland').
    """
    s = (seg or "").strip(" ,;-–—")
    if not s:
        return False
    if _is_comma_multi_hub_uk(s):
        return True

    # Strip work-mode suffixes like '(Hybrid)', '(On-site)', ', On-site' before UK/foreign matching
    s_clean = _WORK_MODE_PARENS_RE.sub("", s).strip(" ,;-–—")
    s_clean = _WORK_MODE_TRAILING_RE.sub("", s_clean).strip(" ,;-–—")
    if not s_clean:
        return False
    if _is_comma_multi_hub_uk(s_clean):
        return True

    # Strip non-UK homonyms ONLY for UK pattern detection (never erase foreign markers!)
    uk_view = _NON_UK_HOMONYM_RE.sub("", s_clean)

    # 1. Explicit UK country/nation marker or UK postcode ALWAYS wins (matching original base behaviour!)
    if _UK_COUNTRY_RE.search(uk_view):
        return True
    if _UK_POSTCODE_RE.search(uk_view):
        return True

    # 2. Without an explicit UK country marker or postcode, require zero foreign contradiction
    foreign_view = _strip_safe_uk_phrases_for_foreign(s_clean)
    has_foreign = (
        bool(_NON_UK_HOMONYM_RE.search(s_clean))
        or bool(_US_STATE_CODE_RE.search(s_clean))
        or bool(_BARE_US_CODE_RE.search(s_clean))
        or bool(_FOREIGN_RE.search(foreign_view))
    )
    if not has_foreign and _UK_CITY_REGION_RE.search(uk_view):
        return True
    return False


def is_uk_location(location: str, url: str = "", company: str = "") -> bool:
    """
    Strictly verify that a job location is in the United Kingdom.
    - Always accepts UK-only portals (jobs.nhs.uk, jobs.ac.uk).
    - Strips org-unit tags like '; Group - London' so 'Warsaw; Group - London' is not misclassified as UK.
    - Strips 'Northern Ireland', 'Canada Water', and 'Victoria, London' before foreign-marker checks.
    - Splits multi-office strings cleanly without tearing US postal codes (', OR', ' - MA', ' / NC') or 'Tyne & Wear'.
    - Rejects foreign countries/cities/US states (including 'Cambridge, US', 'London, OR', 'Durham, New Hampshire',
      'London, Kentucky', 'Bangor, Maine', 'Cambridge, MA') and ambiguous bare 'Remote' with no UK indicator.
    """
    url_lower = (url or "").lower()
    if any(
        domain in url_lower
        for domain in (
            "jobs.nhs.uk",
            "jobs.scot.nhs.uk",
            "jobs.ac.uk",
            "jobs.justice.gov.uk",
            "careers.dwp.gov.uk",
            "civilservicejobs.service.gov.uk",
            "teaching-vacancies.service.gov.uk",
        )
    ):
        return True

    raw = (location or "").strip()
    if not raw:
        return False

    # 0. Strip org/reporting group suffixes (e.g. "Warsaw; Group - London" -> "Warsaw",
    #    while "London; Group - London" -> "London")
    raw = _ORG_GROUP_TAG_RE.sub("", raw).strip(" ;|/-–—")
    if not raw:
        return False

    # 1. Whole string cleanly UK (handles 'Belfast, Northern Ireland', 'Washington, Tyne & Wear',
    #    'Canada Water, London', 'Victoria, London', 'London, New York', etc.)
    if _single_segment_is_uk(raw):
        return True

    # 2. Multi-office international posting (e.g. 'London, UK; New York', 'London or New York',
    #    'London, UK or New York, US', 'Remote, UK or US', 'London, United Kingdom & Ireland',
    #    'Reading; Dublin', 'Stevenage / Philadelphia', 'Remote - UK / EMEA')
    segments = _split_multi_locations(raw)
    if len(segments) > 1:
        for seg in segments:
            if _single_segment_is_uk(seg):
                return True

    return False
