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
    r'herefordshire|cumbria|northumberland|merseyside|tyne and wear|'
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
    r'canada|ontario|quebec|british columbia|alberta|toronto|vancouver|montreal|ottawa|calgary|waterloo|'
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

# US 2-letter state codes (matched strictly after comma or dash, e.g. ", CA", ", MA", "- NY")
# Prevents false positives on English words like "in", "or", "me", "hi", "al", "de"
_US_STATE_CODE_RE = re.compile(
    r'(?:,\s*|\s[-/]\s|\()(?:'
    r'AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|'
    r'MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|'
    r'SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|ON|QC|BC|AB|NSW|QLD|VIC'
    r')(?:\b|\))'
)

# Ambiguous city names that exist in North America / Australia (e.g., London ON, Cambridge MA, Birmingham AL)
_NON_UK_HOMONYM_RE = re.compile(
    r'(?:'
    r'london\s*,\s*(?:on|ontario|canada|ky|oh)\b|'
    r'cambridge\s*,\s*(?:ma|massachusetts|on|ontario)\b|'
    r'manchester\s*,\s*(?:nh|ct|mo|tn|ia|ky)\b|'
    r'birmingham\s*,\s*(?:al|alabama|mi)\b|'
    r'oxford\s*,\s*(?:ms|oh|mi|al|nc|pa)\b|'
    r'reading\s*,\s*(?:pa|ma|oh)\b|'
    r'york\s*,\s*(?:pa|ne|sc|me|on)\b|'
    r'newcastle\s*,\s*(?:nsw|australia|wa|pa|de|wy)\b|'
    r'perth\s*,\s*(?:wa|australia|western australia)\b|'
    r'bristol\s*,\s*(?:ct|tn|va|pa|ri)\b|'
    r'plymouth\s*,\s*(?:ma|mn|mi|nh|in|wi)\b|'
    r'derby\s*,\s*(?:ct|ks|ny)\b|'
    r'newport\s*,\s*(?:ri|ky|or|va|nh|beach)\b|'
    r'richmond\s*,\s*(?:va|ca|bc|ky|in|tx|vic)\b|'
    r'kingston\s*,\s*(?:on|ny|jamaica|pa|ma|wa|ri)\b|'
    r'stratford\s*,\s*(?:ct|on|nj)\b|'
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


# Org-unit / reporting-group tags appended by ATS feeds (e.g. "Warsaw; Group - London")
# that describe the parent office/org rather than the job's actual physical location.
_ORG_GROUP_TAG_RE = re.compile(
    r'(?:[;|/]\s*|\(\s*)(?:group|team|hub|hq|headquarters|division|department|org|reporting\s+to)\s*[-–—:]\s*[^;|/)]+\)?',
    re.IGNORECASE,
)


def is_uk_location(location: str, url: str = "", company: str = "") -> bool:
    """
    Strictly verify that a job location is in the United Kingdom.
    - Always accepts UK-only portals (jobs.nhs.uk, jobs.ac.uk).
    - Strips org-unit tags like '; Group - London' so 'Warsaw; Group - London' is not misclassified as UK.
    - Accepts explicit UK country/nation/postcode strings (including multi-office listings like 'London, UK; New York').
    - Rejects foreign countries/cities (e.g., Nigeria/Lagos/Abuja, USA, Canada, Europe, Asia, Australia)
      and ambiguous bare 'Remote' with no UK indicator.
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

    # 1. Strip known non-UK homonyms BEFORE checking UK country/nation markers so
    #    "Sydney, New South Wales, Australia" never matches "Wales" and
    #    "Boston, New England, USA" never matches "England".
    cleaned = _NON_UK_HOMONYM_RE.sub("", raw)

    # 2. Explicit UK country/nation marker (e.g. "UK", "United Kingdom", "England", "Scotland", "Wales")
    #    Safe even on multi-office roles like "London, UK; Berlin, Germany" or "Remote - UK / EMEA".
    if _UK_COUNTRY_RE.search(cleaned):
        return True

    # 3. UK postcode (e.g. "EC2A 4NE", "SW1A 1AA")
    if _UK_POSTCODE_RE.search(cleaned):
        return True

    # 4. If no foreign markers remain, require a positive UK city/county match
    has_foreign = bool(_FOREIGN_RE.search(cleaned)) or bool(_US_STATE_CODE_RE.search(cleaned))
    if not has_foreign:
        return bool(_UK_CITY_REGION_RE.search(cleaned))

    # 5. Multi-office international posting without explicit "UK" suffix (e.g. "London; New York", "Munich - London", "London / Berlin")
    #    Allow ONLY when separated into multiple locations (;, /, |, " - ", or " or ") AND one segment is an unambiguous UK hub.
    if re.search(r'[;/|]|\s[-–]\s|\bor\b', raw, re.IGNORECASE):
        segments = re.split(r'[;/|]|\s[-–]\s|\bor\b', raw, flags=re.IGNORECASE)
        for seg in segments:
            seg = seg.strip()
            if not seg or _NON_UK_HOMONYM_RE.search(seg):
                continue
            if not _FOREIGN_RE.search(seg) and not _US_STATE_CODE_RE.search(seg):
                if _UNAMBIGUOUS_UK_MULTI_HUB_RE.search(seg):
                    return True

    return False
