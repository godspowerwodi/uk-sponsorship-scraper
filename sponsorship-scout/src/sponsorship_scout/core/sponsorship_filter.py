"""
Sponsorship Scout UK — Zero-AI Sponsorship Wording, 2027 Shortage List (HC 791) & 4-Tier Verdict Engine.

Maintained in strict 1:1 parity with:
  - sponsorshipscout-web/functions/_shared/soc-matcher.js
  - sponsorshipscout-web/functions/_shared/job-signals.js
  - sponsorshipscout-web/functions/_shared/sponsorship-verdict.js
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# ==============================================================================
# 1. Official GOV.UK Statement of Changes HC 791 (10 Dec 2026, effective 1 Jan 2027)
#    28-code Temporary Shortage List (until 31 July 2028) & 32 departing 2026 TSL codes
# ==============================================================================

TSL_2027_ENTRIES: List[Dict[str, str]] = [
    {"soc": "3112", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3113", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3114", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3116", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3120", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3133", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3512", "from": "already listed", "until": "2028-07-31"},
    {"soc": "3544", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5211", "from": "2027-01-01", "until": "2028-07-31"},
    {"soc": "5212", "from": "2027-01-01", "until": "2028-07-31"},
    {"soc": "5213", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5214", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5221", "from": "2027-01-01", "until": "2028-07-31"},
    {"soc": "5223", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5235", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5241", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5242", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5249", "from": "already listed", "until": "2028-07-31", "only": "Overhead line workers only"},
    {"soc": "5313", "from": "2027-01-01", "until": "2028-07-31"},
    {"soc": "5314", "from": "2027-01-01", "until": "2028-07-31"},
    {"soc": "5315", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5316", "from": "2027-01-01", "until": "2028-07-31"},
    {
        "soc": "5319",
        "from": "already listed",
        "until": "2028-07-31",
        "only": "Building envelope specialists and curtain wall installers only",
    },
    {"soc": "5321", "from": "2027-01-01", "until": "2028-07-31"},
    {"soc": "5322", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5323", "from": "already listed", "until": "2028-07-31"},
    {"soc": "5330", "from": "already listed", "until": "2028-07-31"},
    {"soc": "8113", "from": "2027-01-01", "until": "2028-07-31"},
]

TSL_2027_MAP: Dict[str, Dict[str, str]] = {e["soc"]: e for e in TSL_2027_ENTRIES}
TSL_2027_CODES = set(TSL_2027_MAP.keys())

TSL_LEAVING_2026_CODES = {
    "1243", "1258", "3111", "3115", "3131", "3132", "3412", "3414",
    "3417", "3422", "3429", "3520", "3532", "3533", "3541", "3549",
    "3552", "3554", "3571", "3573", "4121", "4122", "4129", "4132",
    "5225", "5231", "5232", "5233", "5244", "5245", "5311", "8133",
}

_OVERHEAD_LINE_WORKER_RE = re.compile(
    r"\b(?:overhead\s+lines?(?:\s*m[ae]n|\s+(?:workers?|technicians?|fitters?|installers?|operativ(?:e|es)))|linesm[ae]n|ohl\s+(?:linesm[ae]n|workers?|fitters?|technicians?|installers?))\b",
    re.IGNORECASE,
)

_BUILDING_ENVELOPE_CURTAIN_WALL_RE = re.compile(
    r"\b(?:building\s+envelope|curtain\s+wall(?:ing)?|(?:facade|façade)\s+(?:installers?|specialists?|fixers?|cladders?|technicians?)|cladding\s+(?:installers?|specialists?|fixers?)|rainscreen\s+(?:installers?|fixers?|cladders?))\b",
    re.IGNORECASE,
)


def normalize_as_of_date(as_of: str = "") -> str:
    s = str(as_of or "").strip()[:10]
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def get_shortage_policy_epoch(as_of: str = "") -> str:
    d = normalize_as_of_date(as_of)
    if d < "2027-01-01":
        return "pre2027"
    if d <= "2028-07-22":
        return "2027tsl"
    if d <= "2028-07-31":
        return "2027tsl_postcare"
    return "post2028tsl"


def get_verdict_rules_version(as_of: str = "") -> str:
    return f"v7:{get_shortage_policy_epoch(as_of)}"


def effective_occupation_status(occ: Optional[Dict[str, Any]], title: str = "", as_of: str = "") -> Dict[str, Any]:
    d = normalize_as_of_date(as_of)
    if not occ or not occ.get("soc"):
        return {
            "status": "unknown",
            "openForNewCoS": True,
            "tslActive": False,
            "islDiscountActive": False,
            "inUkOnly": False,
            "restrictedOnly": "",
            "reason": "",
        }

    soc = str(occ["soc"])
    name = str(occ.get("name") or f"SOC {soc}")
    tier = str(occ.get("tier") or "")
    on_tsl_2026 = bool(occ.get("on_tsl") if "on_tsl" in occ else occ.get("onTsl"))
    on_isl_2026 = bool(occ.get("on_isl") if "on_isl" in occ else occ.get("onIsl"))
    clean_title = re.sub(r"\s+", " ", str(title or "").replace("_", " ")).strip()
    tsl2027 = TSL_2027_MAP.get(soc)

    # 1. Care workers & senior care workers (SOC 6135 / 6136)
    if soc in ("6135", "6136"):
        if d <= "2028-07-22":
            return {
                "status": "care_in_uk_only",
                "openForNewCoS": False,
                "tslActive": False,
                "islDiscountActive": False,
                "inUkOnly": True,
                "restrictedOnly": "In-UK transitional extensions/switches only until 22 July 2028",
                "reason": "UK visa holders only: SOC 6135/6136 care roles cannot be sponsored from abroad (in-UK extensions/switches only)",
            }
        return {
            "status": "closed_transitional_only",
            "openForNewCoS": False,
            "tslActive": False,
            "islDiscountActive": False,
            "inUkOnly": False,
            "restrictedOnly": "",
            "reason": f"SOC {soc} ({name}) transitional care sponsorship window ended after 22 July 2028",
        }

    # 2. Degree-level (RQF 6+) occupations — check tier == "higher_skilled" explicitly so SOC 3213 closes!
    if tier == "higher_skilled":
        return {
            "status": "open_higher_skilled",
            "openForNewCoS": True,
            "tslActive": False,
            "islDiscountActive": d < "2027-01-01" and on_isl_2026,
            "inUkOnly": False,
            "restrictedOnly": "",
            "reason": "",
        }

    # 3. Pre-2027 rules (through 31 December 2026)
    if d < "2027-01-01":
        if on_tsl_2026:
            return {
                "status": "open_tsl",
                "openForNewCoS": True,
                "tslActive": True,
                "islDiscountActive": on_isl_2026,
                "inUkOnly": False,
                "leavingAfter2026": soc in TSL_LEAVING_2026_CODES,
                "tslUntil": tsl2027["until"] if tsl2027 else "2026-12-31",
                "restrictedOnly": "",
                "reason": "",
            }
        if on_isl_2026:
            return {
                "status": "open_isl_pre2027",
                "openForNewCoS": True,
                "tslActive": False,
                "islDiscountActive": True,
                "inUkOnly": False,
                "joinsTsl2027": bool(tsl2027),
                "restrictedOnly": "",
                "reason": "",
            }
        return {
            "status": "closed_transitional_only",
            "openForNewCoS": False,
            "tslActive": False,
            "islDiscountActive": False,
            "inUkOnly": False,
            "joinsTsl2027": bool(tsl2027),
            "restrictedOnly": "",
            "reason": f"SOC {soc} ({name}) is below RQF Level 6 and not on the Temporary Shortage List for new applicants (extensions/transitional rules only)",
        }

    # 4. 1 January 2027 – 31 July 2028 Temporary Shortage List window (HC 791)
    if d <= "2028-07-31" and tsl2027:
        if soc == "5249":
            if clean_title and not _OVERHEAD_LINE_WORKER_RE.search(clean_title):
                return {
                    "status": "restricted_tsl_title",
                    "openForNewCoS": False,
                    "tslActive": False,
                    "islDiscountActive": False,
                    "inUkOnly": False,
                    "restrictedOnly": tsl2027["only"],
                    "reason": "From 1 January 2027, SOC 5249 is only eligible on the Temporary Shortage List for overhead line workers",
                }
            return {
                "status": "open_tsl" if clean_title else "open_tsl_restricted",
                "openForNewCoS": True,
                "tslActive": True,
                "islDiscountActive": False,
                "inUkOnly": False,
                "tslUntil": tsl2027["until"],
                "restrictedOnly": tsl2027["only"],
                "reason": "",
            }
        if soc == "5319":
            if clean_title and not _BUILDING_ENVELOPE_CURTAIN_WALL_RE.search(clean_title):
                return {
                    "status": "restricted_tsl_title",
                    "openForNewCoS": False,
                    "tslActive": False,
                    "islDiscountActive": False,
                    "inUkOnly": False,
                    "restrictedOnly": tsl2027["only"],
                    "reason": "From 1 January 2027, SOC 5319 is only eligible on the Temporary Shortage List for building envelope specialists or curtain wall installers",
                }
            return {
                "status": "open_tsl" if clean_title else "open_tsl_restricted",
                "openForNewCoS": True,
                "tslActive": True,
                "islDiscountActive": False,
                "inUkOnly": False,
                "tslUntil": tsl2027["until"],
                "restrictedOnly": tsl2027["only"],
                "reason": "",
            }
        return {
            "status": "open_tsl",
            "openForNewCoS": True,
            "tslActive": True,
            "islDiscountActive": False,
            "inUkOnly": False,
            "tslUntil": tsl2027["until"],
            "restrictedOnly": "",
            "reason": "",
        }

    # 5. Closed to new applicants
    if soc in TSL_LEAVING_2026_CODES:
        reason = f"SOC {soc} ({name}) left the Temporary Shortage List on 1 January 2027 and is closed to new Skilled Worker applicants (transitional extensions only)"
    elif tsl2027 and d > "2028-07-31":
        reason = f"SOC {soc} ({name}) Temporary Shortage List eligibility ended after 31 July 2028 for new applicants (transitional extensions only)"
    elif on_isl_2026:
        reason = f"SOC {soc} ({name}) is below RQF Level 6 and the Immigration Salary List closed to new applicants on 1 January 2027 (transitional extensions only)"
    else:
        reason = f"SOC {soc} ({name}) is below RQF Level 6 and not on the Temporary Shortage List for new applicants (transitional extensions only)"

    return {
        "status": "closed_transitional_only",
        "openForNewCoS": False,
        "tslActive": False,
        "islDiscountActive": False,
        "inUkOnly": False,
        "restrictedOnly": "",
        "reason": reason,
    }


SOC_RULES: List[Dict[str, Any]] = [
    # 1. Construction, Property & Architecture
    {"soc": "1122", "name": "Production managers and directors in construction", "tier": "higher_skilled", "rate": 53400, "lowerRate": 41400, "rx": re.compile(r"\b(?:construction\s+(?:director|operations\s+manager|production\s+manager|manager)|contracts\s+manager.*construction)\b", re.I)},
    {"soc": "2455", "name": "Construction project managers and related professionals", "tier": "higher_skilled", "rate": 44300, "lowerRate": 36600, "rx": re.compile(r"\b(?:construction\s+(?:project|programme|program)\s+manager|building\s+project\s+manager|site\s+manager|project\s+manager\s*[-–,(]?\s*construction)\b", re.I)},
    {"soc": "2453", "name": "Quantity surveyors", "tier": "higher_skilled", "rate": 48600, "lowerRate": 38500, "rx": re.compile(r"\bquantity\s+surveyors?\b", re.I)},
    {"soc": "2454", "name": "Chartered surveyors", "tier": "higher_skilled", "rate": 43800, "lowerRate": 36000, "rx": re.compile(r"\b(?:chartered\s+surveyors?|building\s+surveyors?|land\s+surveyors?)\b", re.I)},
    {"soc": "2451", "name": "Architects", "tier": "higher_skilled", "rate": 47600, "lowerRate": 37800, "rx": re.compile(r"\b(?:architectural\s+assistant|riba\s+architect|landscape\s+architect|project\s+architect|registered\s+architect|part\s+(?:ii|2|iii|3)\s+architect)\b", re.I)},
    # 2. NHS, Healthcare & Life Sciences
    {"soc": "2253", "name": "Dental practitioners", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:dentists?|orthodontists?|dental\s+surgeons?|endodontists?|periodontists?|prosthodontists?)\b", re.I)},
    {"soc": "2240", "name": "Veterinarians", "tier": "higher_skilled", "rate": 49500, "lowerRate": 38000, "rx": re.compile(r"\b(?:veterinary\s+surgeons?|vet\s+surgeons?|veterinarians?)\b", re.I)},
    {"soc": "2212", "name": "Specialist medical practitioners", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"(?:^(?!.*\b(?:buyers?|couriers?|apprentices?|co-?ordinators?|administrators?|managers?|(?<!house\s)(?<!medical\s)officers?|assistants?|clerks?|recruiters?|analysts?|technicians?|drivers?|operators?|porters?|receptionists?|secretar\w*|accountants?|estate\s+agents?)\b)(?:(?:nhs|locum|las|led|trust|fixed[\s-]?term|full[\s-]?time|part[\s-]?time)\s+){0,2}(?:st[1-8]\+?(?:\s*[-–/]\s*(?:st)?[1-8]\+?)?|ct[1-3]\+?(?:\s*[-–/]\s*(?:ct)?[1-3]\+?)?|imt[1-3]\+?(?:\s*[-–/]\s*(?:imt)?[1-3]\+?)?)\s*(?:[-–—:,/(]\s*|\bin\s+|\s+)(?:anaesthetics?|emergency\s+medicine|paediatrics?|obstetrics?|gynaecology|trauma|orthopaedics?|orthopaedic\s+surgery|psychiatry|(?:general\s+adult|old\s+age|child\s+(?:and|&)\s+adolescent|forensic|liaison)\s+psychiatry|(?:clinical\s+|interventional\s+|diagnostic\s+)?radiology|(?:medical\s+|clinical\s+)?oncology|cardiology|neurology|ophthalmology|urology|pathology|haematology|dermatology|geriatrics?|geriatric\s+medicine|(?:acute\s+internal|acute|general\s+internal|general|internal|respiratory|palliative|renal|rehabilitation|intensive\s+care|nuclear|genitourinary|occupational|tropical)\s+medicine|(?:general|vascular|colorectal|cardiothoracic|plastic|paediatric|orthopaedic|maxillofacial|breast|hepatobiliary|transplant|endocrine)\s+surgery|cardiothoracic|neurosurgery|rheumatology|endocrinology|diabetes|gastroenterology|hepatology|nephrology|intensive\s+care|neonatology|histopathology|microbiology|immunology|virology|infectious\s+diseases|otolaryngology|ent|icu)(?:\s*(?:and|&|\/)\s*(?:anaesthetics?|emergency\s+medicine|paediatrics?|obstetrics?|gynaecology|trauma|orthopaedics?|orthopaedic\s+surgery|psychiatry|(?:general\s+adult|old\s+age|child\s+(?:and|&)\s+adolescent|forensic|liaison)\s+psychiatry|(?:clinical\s+|interventional\s+|diagnostic\s+)?radiology|(?:medical\s+|clinical\s+)?oncology|cardiology|neurology|ophthalmology|urology|pathology|haematology|dermatology|geriatrics?|geriatric\s+medicine|(?:acute\s+internal|acute|general\s+internal|general|internal|respiratory|palliative|renal|rehabilitation|intensive\s+care|nuclear|genitourinary|occupational|tropical)\s+medicine|(?:general|vascular|colorectal|cardiothoracic|plastic|paediatric|orthopaedic|maxillofacial|breast|hepatobiliary|transplant|endocrine)\s+surgery|cardiothoracic|neurosurgery|rheumatology|endocrinology|diabetes|gastroenterology|hepatology|nephrology|intensive\s+care|neonatology|histopathology|microbiology|immunology|virology|infectious\s+diseases|otolaryngology|ent|icu))?(?:\s*\))?(?:\s*(?:$|[-–—(,:/])|\s+(?:doctor|registrar|fellow|trainee|post|role|rotation|programme|program|in\b))|^(?!.*\b(?:buyers?|couriers?|apprentices?|co-?ordinators?|administrators?|managers?|(?<!house\s)(?<!medical\s)officers?|assistants?|clerks?|recruiters?|analysts?|technicians?|drivers?|operators?|porters?|receptionists?|secretar\w*|accountants?|estate\s+agents?)\b)(?:(?:nhs|locum|las|led|trust|fixed[\s-]?term|full[\s-]?time|part[\s-]?time)\s+){0,2}(?:anaesthetics?|emergency\s+medicine|paediatrics?|obstetrics?|gynaecology|trauma|orthopaedics?|orthopaedic\s+surgery|psychiatry|(?:general\s+adult|old\s+age|child\s+(?:and|&)\s+adolescent|forensic|liaison)\s+psychiatry|(?:clinical\s+|interventional\s+|diagnostic\s+)?radiology|(?:medical\s+|clinical\s+)?oncology|cardiology|neurology|ophthalmology|urology|pathology|haematology|dermatology|geriatrics?|geriatric\s+medicine|(?:acute\s+internal|acute|general\s+internal|general|internal|respiratory|palliative|renal|rehabilitation|intensive\s+care|nuclear|genitourinary|occupational|tropical)\s+medicine|(?:general|vascular|colorectal|cardiothoracic|plastic|paediatric|orthopaedic|maxillofacial|breast|hepatobiliary|transplant|endocrine)\s+surgery|cardiothoracic|neurosurgery|rheumatology|endocrinology|diabetes|gastroenterology|hepatology|nephrology|intensive\s+care|neonatology|histopathology|microbiology|immunology|virology|infectious\s+diseases|otolaryngology|ent|icu)(?:\s*(?:and|&|\/)\s*(?:anaesthetics?|emergency\s+medicine|paediatrics?|obstetrics?|gynaecology|trauma|orthopaedics?|orthopaedic\s+surgery|psychiatry|(?:general\s+adult|old\s+age|child\s+(?:and|&)\s+adolescent|forensic|liaison)\s+psychiatry|(?:clinical\s+|interventional\s+|diagnostic\s+)?radiology|(?:medical\s+|clinical\s+)?oncology|cardiology|neurology|ophthalmology|urology|pathology|haematology|dermatology|geriatrics?|geriatric\s+medicine|(?:acute\s+internal|acute|general\s+internal|general|internal|respiratory|palliative|renal|rehabilitation|intensive\s+care|nuclear|genitourinary|occupational|tropical)\s+medicine|(?:general|vascular|colorectal|cardiothoracic|plastic|paediatric|orthopaedic|maxillofacial|breast|hepatobiliary|transplant|endocrine)\s+surgery|cardiothoracic|neurosurgery|rheumatology|endocrinology|diabetes|gastroenterology|hepatology|nephrology|intensive\s+care|neonatology|histopathology|microbiology|immunology|virology|infectious\s+diseases|otolaryngology|ent|icu))?\s*(?:[-–—:,/(]\s*|\s+)(?:st[1-8]\+?(?:\s*[-–/]\s*(?:st)?[1-8]\+?)?|ct[1-3]\+?(?:\s*[-–/]\s*(?:ct)?[1-3]\+?)?|imt[1-3]\+?(?:\s*[-–/]\s*(?:imt)?[1-3]\+?)?)(?![\s-]*\d[a-z]{2}\b)(?:\s*\))?(?:\s*(?:$|[-–—(,:/])|\s+(?:doctor|registrar|fellow|trainee|post|role|rotation|programme|program))|\b(?:consultant\s+(?:in\s+|physician|surgeon|anaesthetist|psychiatrist|paediatrician|radiologist|oncologist|cardiologist|neurologist|obstetrician|gynaecologist|pathologist|dermatologist|ophthalmologist|haematologist|geriatrician|gastroenterologist|rheumatologist|endocrinologist|nephrologist|urologist|histopathologist|microbiologist|virologist|neonatologist|intensivist|palliative\s+medicine)|specialty\s+doctor|specialist\s+registrar|specialty\s+trainee|core\s+(?:surgical|medical|anaesthetics?|psychiatry)\s+trainee|internal\s+medicine\s+trainee|(?:doctor|registrar|clinical\s+fellow)\b[^,\n]{0,45}\b(?:st[1-8]\+?(?:\s*[-–/]\s*(?:st)?[1-8]\+?)?|ct[1-3]\+?(?:\s*[-–/]\s*(?:ct)?[1-3]\+?)?|imt[1-3]\+?(?:\s*[-–/]\s*(?:imt)?[1-3]\+?)?)(?![\s-]*\d[a-z]{2}\b)|(?:st[1-8]\+?(?:\s*[-–/]\s*(?:st)?[1-8]\+?)?|ct[1-3]\+?(?:\s*[-–/]\s*(?:ct)?[1-3]\+?)?|imt[1-3]\+?(?:\s*[-–/]\s*(?:imt)?[1-3]\+?)?)(?![\s-]*\d[a-z]{2}\b)[^,\n]{0,45}\b(?:doctor|registrar|fellow)|registrar\s*(?:in\s+|doctor|[-–—:,/]\s*(?:anaesthetics?|emergency\s+medicine|paediatrics?|obstetrics?|gynaecology|trauma|psychiatry|radiology|oncology|cardiology|neurology|ophthalmology|urology|pathology|haematology|dermatology|geriatrics?|acute\s+medicine|general\s+medicine|internal\s+medicine|general\s+surgery|orthopaedics?|rheumatology|endocrinology|gastroenterology|nephrology|respiratory|intensive\s+care|neonatology|medicine|surgery|ent|icu))|(?:anaesthetics?|cardiology|paediatrics?|obstetrics?|gynaecology|psychiatry|radiology|oncology|neurology|ophthalmology|urology|pathology|haematology|dermatology|geriatrics?|orthopaedics?|rheumatology|endocrinology|gastroenterology|nephrology|emergency\s+medicine|general\s+medicine|general\s+surgery)\s+registrars?|(?<!dental\s)(?<!veterinary\s)(?<!vet\s)(?<!tree\s)surgeon|anaesthetist|psychiatrist|radiologist|paediatrician)\b)", re.I)},
    {"soc": "2211", "name": "Generalist medical practitioners", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:general\s+practitioner|salaried\s+gp\b|gp\s+partner|foundation\s+(?:doctor|trainee|year\s*[12])|(?:foundation|doctor|clinical\s+fellow|sho)\b[^,\n]{0,25}\bfy[12](?:\s*[-–/]\s*(?:fy)?[12])?\b(?![\s-]*\d[a-z]{2}\b)|fy[12](?:\s*[-–/]\s*(?:fy)?[12])?\b(?![\s-]*\d[a-z]{2}\b)[^,\n]{0,25}\b(?:foundation|doctor|fellow|sho)|(?:senior|pre[\s-]?registration|junior)\s+house\s+officers?|(?:resident|senior|specialty|staff\s+grade)\s+medical\s+officers?|clinical\s+fellow|junior\s+doctor|locum\s+doctor|sho\b|trust\s+grade\s+doctor|resident\s+doctor|\bdoctor\b(?!.*\b(?:who|of\s+philosophy)\b))\b", re.I)},
    {"soc": "2231", "name": "Midwifery nurses", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bmidwi(?:fe|ves|fery)\b", re.I)},
    {"soc": "2235", "name": "Registered mental health nurses", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:mental\s+health\s+nurses?|rmn\b|psychiatric\s+nurses?)\b", re.I)},
    {"soc": "2236", "name": "Registered children’s nurses", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:children['’]?s\s+nurses?|paediatric\s+nurses?|pediatric\s+nurses?|neonatal\s+nurses?|rscn\b)\b", re.I)},
    {"soc": "2234", "name": "Registered nurse practitioners", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:advanced\s+nurse\s+practitioners?|nurse\s+practitioners?|anp\b)\b", re.I)},
    {"soc": "2233", "name": "Registered specialist nurses", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:clinical\s+nurse\s+specialists?|specialist\s+nurses?|theatre\s+nurses?|icu\s+nurses?|oncology\s+nurses?|scrub\s+nurses?)\b", re.I)},
    {"soc": "2232", "name": "Registered community nurses", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:community\s+nurses?|district\s+nurses?|health\s+visitors?|school\s+nurses?|practice\s+nurses?)\b", re.I)},
    {"soc": "3240", "name": "Veterinary nurses", "tier": "medium_transitional", "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"\bveterinary\s+nurses?\b", re.I)},
    {"soc": "6133", "name": "Dental nurses", "tier": "medium_transitional", "rate": 0, "lowerRate": 0, "rx": re.compile(r"\bdental\s+nurses?\b", re.I)},
    {"soc": "3213", "name": "Medical and dental technicians", "tier": "medium_transitional", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:dental\s+hygienists?|dental\s+therapists?|dental\s+technicians?)\b", re.I)},
    {"soc": "3232", "name": "Early education and childcare practitioners", "tier": "medium_transitional", "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"\b(?:nursery\s+(?:nurses?|practitioners?)|early\s+years\s+(?:practitioners?|educators?))\b", re.I)},
    {"soc": "2237", "name": "Other registered nursing professionals", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:registered\s+nurses?|staff\s+nurses?|charge\s+nurses?|rgn\b|ward\s+sisters?|matrons?|\bnurses?\b(?!\s+(?:assistants?|auxiliar(?:y|ies)|aides?)))\b", re.I)},
    {"soc": "2221", "name": "Physiotherapists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bphysiotherapists?\b", re.I)},
    {"soc": "2222", "name": "Occupational therapists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\boccupational\s+therapists?\b", re.I)},
    {"soc": "2223", "name": "Speech and language therapists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bspeech\s+and\s+language\s+therapists?\b", re.I)},
    {"soc": "2224", "name": "Psychotherapists and cognitive behaviour therapists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:psychotherapists?|cbt\s+therapists?|cognitive\s+behavio(?:u)?r(?:al)?\s+therapists?)\b", re.I)},
    {"soc": "2225", "name": "Clinical psychologists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bclinical\s+psychologists?\b", re.I)},
    {"soc": "2226", "name": "Other psychologists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:counselling|educational|forensic|health|occupational|sports?)\s+psychologists?\b", re.I)},
    {"soc": "2259", "name": "Other health professionals not elsewhere classified.", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:audiologists?|operating\s+department\s+practitioners?|\bodp\b|(?:cardiac|respiratory|neuro|clinical)\s+physiologists?|orthotists?|prosthetists?|medical\s+physicists?|nuclear\s+medicine\s+scientists?)\b", re.I)},
    {"soc": "2254", "name": "Medical radiographers", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:radiographers?|sonographers?)\b", re.I)},
    {"soc": "2255", "name": "Paramedics", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bparamedics?\b", re.I)},
    {"soc": "2256", "name": "Podiatrists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bpodiatrists?\b", re.I)},
    {"soc": "2229", "name": "Therapy professionals not elsewhere classified.", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\b(?:dietitians?|dieticians?|orthoptists?|art\s+therapists?|music\s+therapists?)\b", re.I)},
    {"soc": "2251", "name": "Pharmacists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\bpharmacists?\b", re.I)},
    {"soc": "2252", "name": "Optometrists", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": True, "rx": re.compile(r"\boptometrists?\b", re.I)},
    {"soc": "6136", "name": "Senior care workers", "tier": "isl", "onIsl": True, "rate": 33400, "lowerRate": 25000, "health": True, "inUkOnly": True, "rx": re.compile(r"\b(?:senior\s+(?:night\s+|day\s+|bank\s+|residential\s+|home\s+)?(?:care\s*(?:&|and)\s*support\s+workers?|care\s+support\s+workers?|care\s+workers?|care\s+assistants?|care\s+practitioners?|carers?|healthcare\s+assistants?)|senior\s+(?:residential|healthcare|health\s+care|social\s+care|domiciliary|supported\s+living|waking\s+night|adult\s+care|dementia|learning\s+disabilit(?:y|ies))\s+support\s+workers?)\b", re.I)},
    {"soc": "6135", "name": "Care workers and home carers", "tier": "isl", "onIsl": True, "rate": 33400, "lowerRate": 25000, "health": True, "inUkOnly": True, "rx": re.compile(r"\b(?:care\s*(?:&|and)\s*support\s+workers?|care\s+support\s+workers?|care\s+workers?|healthcare\s+assistants?|care\s+assistants?|care\s+practitioners?|personal\s+care\s+(?:assistants?|workers?)|(?:home|night|day|bank|domiciliary|live[\s-]?in|waking\s+night)\s+carers?|waking\s+night\s+(?:care\s+workers?|support\s+workers?)|domiciliary\s+care\s+workers?|supported\s+living\s+(?:workers?|support\s+workers?)|(?:residential|healthcare|health\s+care|mental\s+health|clinical|social\s+care|domiciliary|community|adult\s+care|dementia|autism|learning\s+disabilit(?:y|ies))\s+support\s+workers?)\b", re.I)},
    {"soc": "6131", "name": "Nursing auxiliaries and assistants", "tier": "isl", "onIsl": True, "rate": 25000, "lowerRate": 25000, "rx": re.compile(r"\b(?:phlebotomists?|nursing\s+(?:assistants?|auxiliar(?:y|ies)|aides?)|maternity\s+support\s+workers?)\b", re.I)},
    {"soc": "2113", "name": "Biochemists and biomedical scientists", "tier": "higher_skilled", "rate": 45900, "lowerRate": 35100, "rx": re.compile(r"\b(?:biomedical\s+scientists?|biochemists?|molecular\s+biolog(?:ists?|y)|clinical\s+biochemists?)\b", re.I)},
    {"soc": "2112", "name": "Biological scientists", "tier": "higher_skilled", "onIsl": True, "rate": 40300, "lowerRate": 30700, "rx": re.compile(r"\b(?:microbiologists?|bioinformatics\s+scientists?|bioinformaticians?|immunologists?|geneticists?|pharmacologists?|biologists?|clinical\s+trial\s+(?:managers?|scientists?)|pharmacovigilance)\b", re.I)},
    # 3. Core Physical Engineering Disciplines
    {"soc": "2121", "name": "Civil engineers", "tier": "higher_skilled", "rate": 50400, "lowerRate": 39200, "rx": re.compile(r"\b(?:civil\s+engineers?|structural\s+engineers?|geotechnical\s+engineers?|highways\s+engineers?|bridge\s+engineers?|transport\s+engineers?)\b", re.I)},
    {"soc": "2126", "name": "Aerospace engineers", "tier": "higher_skilled", "rate": 52400, "lowerRate": 43400, "rx": re.compile(r"\b(?:aerospace\s+engineers?|aeronautical\s+engineers?|avionics\s+engineers?|propulsion\s+engineers?|flight\s+systems\s+engineers?)\b", re.I)},
    {"soc": "2122", "name": "Mechanical engineers", "tier": "higher_skilled", "rate": 46800, "lowerRate": 38400, "rx": re.compile(r"\b(?:mechanical\s+engineers?|mechanical\s+design\s+engineers?|automotive\s+engineers?|robotics\s+engineers?|mechatronics\s+engineers?)\b", re.I)},
    {"soc": "2125", "name": "Production and process engineers", "tier": "higher_skilled", "rate": 45000, "lowerRate": 36500, "rx": re.compile(r"\b(?:manufacturing\s+engineers?|process\s+engineers?|production\s+engineers?|industrial\s+engineers?)\b", re.I)},
    {"soc": "2123", "name": "Electrical engineers", "tier": "higher_skilled", "rate": 58700, "lowerRate": 47100, "rx": re.compile(r"\b(?:electrical\s+engineers?|power\s+systems\s+engineers?|high\s+voltage\s+engineers?|hvdc\s+engineers?)\b", re.I)},
    {"soc": "2124", "name": "Electronics engineers", "tier": "higher_skilled", "rate": 52000, "lowerRate": 41200, "rx": re.compile(r"\b(?:electronics\s+engineers?|hardware\s+engineers?|rtl\s+design\s+engineers?|fpga\s+engineers?|pcb\s+design\s+engineers?|asic\s+(?:engineers?|designers?)|silicon\s+verification\s+engineers?|embedded\s+hardware\s+engineers?)\b", re.I)},
    {"soc": "2127", "name": "Engineering project managers and project engineers", "tier": "higher_skilled", "rate": 51900, "lowerRate": 40600, "rx": re.compile(r"\b(?:project\s+engineers?|(?:civil|mechanical|electrical|electronics|aerospace|manufacturing|process|structural|energy|nuclear|rail|marine)\s+engineering\s+managers?)\b", re.I)},
    # 4. Software, Data, AI, Cyber & IT
    {"soc": "2136", "name": "IT quality and testing professionals", "tier": "higher_skilled", "rate": 41200, "lowerRate": 34500, "rx": re.compile(r"\b(?:qa\s+(?:engineers?|analysts?|leads?|automation|testers?|managers?)|quality\s+assurance\s+engineers?|sdet\b|software\s+developers?\s+in\s+test|software\s+test(?:ers?|\s+engineers?)|automation\s+test(?:ers?|\s+engineers?)|performance\s+test\s+engineers?|test\s+(?:analysts?|automation\s+engineers?|managers?))\b", re.I)},
    {"soc": "5245", "name": "Security system installers and repairers", "tier": "tsl", "onTsl": True, "rate": 36300, "lowerRate": 28800, "rx": re.compile(r"\b(?:security\s+systems?\s+(?:installers?|repairers?|engineers?|technicians?)|fire\s+(?:and|&)\s+security\s+(?:installers?|engineers?|technicians?)|cctv\s+(?:installers?|technicians?)|intruder\s+alarm\s+(?:installers?|engineers?|technicians?))\b", re.I)},
    {"soc": "2135", "name": "Cyber security professionals", "tier": "higher_skilled", "rate": 48500, "lowerRate": 35300, "rx": re.compile(r"\b(?:cyber\s*security|infosec|information\s+security|security\s+engineers?|security\s+analysts?|soc\s+analysts?|penetration\s+test|appsec|devsecops|ciso\b)\b", re.I)},
    {"soc": "2137", "name": "IT network professionals", "tier": "higher_skilled", "rate": 45600, "lowerRate": 38100, "rx": re.compile(r"\b(?:network\s+engineers?|network\s+architects?|network\s+administrators?|network\s+specialists?)\b", re.I)},
    {"soc": "2134", "name": "Programmers and software development professionals", "tier": "higher_skilled", "rate": 54700, "lowerRate": 40000, "rx": re.compile(r"\b(?:software\s+engineers?|software\s+developers?|backend\s+(?:engineers?|developers?)|back-end\s+(?:engineers?|developers?)|frontend\s+(?:engineers?|developers?)|front-end\s+(?:engineers?|developers?)|full[\s-]?stack\s+(?:engineers?|developers?)|mobile\s+(?:engineers?|developers?)|ios\s+(?:engineers?|developers?)|android\s+(?:engineers?|developers?)|platform\s+engineers?|site\s+reliability\s+engineers?|sre\b|devops\s+engineers?|cloud\s+engineers?|embedded\s+software\s+engineers?|firmware\s+engineers?|compiler\s+engineers?|data\s+engineers?|analytics\s+engineers?|ml\s+engineers?|machine\s+learning\s+engineers?|ai\s+engineers?|web\s+developers?|(?:python|java|javascript|typescript|react|node\.?js|golang|rust|ruby|php|\.net|c\+\+|c#|salesforce|sap|sql|application)\s+developers?)\b", re.I)},
    {"soc": "2133", "name": "IT business analysts, architects and systems designers", "tier": "higher_skilled", "rate": 54900, "lowerRate": 42400, "rx": re.compile(r"\b(?:solutions\s+architects?|cloud\s+architects?|enterprise\s+architects?|technical\s+architects?|software\s+architects?|data\s+architects?|it\s+business\s+analysts?|systems\s+analysts?|systems\s+designers?)\b", re.I)},
    {"soc": "2131", "name": "IT project managers", "tier": "higher_skilled", "rate": 58200, "lowerRate": 42600, "rx": re.compile(r"\b(?:it\s+project\s+managers?|it\s+programme\s+managers?|technical\s+program(?:me)?\s+managers?|technical\s+project\s+managers?|software\s+project\s+managers?|digital\s+delivery\s+managers?|agile\s+delivery\s+managers?|scrum\s+masters?|technical\s+product\s+managers?)\b", re.I)},
    {"soc": "2132", "name": "IT managers", "tier": "higher_skilled", "rate": 55000, "lowerRate": 43000, "rx": re.compile(r"\b(?:it\s+managers?|software\s+engineering\s+managers?|head\s+of\s+software\s+engineering|head\s+of\s+it\b|infrastructure\s+managers?|it\s+operations\s+managers?|head\s+of\s+engineering)\b", re.I)},
    {"soc": "2141", "name": "Web design professionals", "tier": "higher_skilled", "rate": 43800, "lowerRate": 31300, "rx": re.compile(r"\b(?:ux\s+designers?|ui\s+designers?|ui/ux\s+designers?|web\s+designers?|interaction\s+designers?|digital\s+product\s+designers?)\b", re.I)},
    {"soc": "2433", "name": "Actuaries, economists and statisticians", "tier": "higher_skilled", "rate": 55100, "lowerRate": 40700, "rx": re.compile(r"\b(?:actuar(?:y|ies|ial)|economists?|statisticians?|data\s+scientists?|quantitative\s+(?:analysts?|researchers?|developers?|strategists?)|quant\s+(?:analysts?|researchers?|traders?))\b", re.I)},
    {"soc": "3544", "name": "Data analysts", "tier": "tsl", "onTsl": True, "rate": 34900, "lowerRate": 28600, "rx": re.compile(r"\b(?:data\s+analysts?|bi\s+analysts?|business\s+intelligence\s+analysts?|insights\s+analysts?)\b", re.I)},
    {"soc": "3133", "name": "Database administrators and web content technicians", "tier": "tsl", "onTsl": True, "rate": 34600, "lowerRate": 29200, "rx": re.compile(r"\b(?:database\s+administrators?|dba\b|web\s+content\s+(?:technicians?|editors?|managers?))\b", re.I)},
    {"soc": "3131", "name": "IT operations technicians", "tier": "tsl", "onTsl": True, "rate": 35200, "lowerRate": 27700, "rx": re.compile(r"\b(?:systems\s+administrators?|sysadmins?|it\s+operations\s+(?:engineers?|analysts?|technicians?))\b", re.I)},
    {"soc": "3132", "name": "IT user support technicians", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 27700, "rx": re.compile(r"\b(?:it\s+support\s+(?:engineers?|analysts?|technicians?|specialists?)|it\s+user\s+support\s+technicians?|service\s+desk\s+(?:analysts?|technicians?|engineers?)|desktop\s+support\s+(?:engineers?|technicians?|analysts?)|helpdesk\s+(?:analysts?|technicians?|engineers?))\b", re.I)},
    # 5. 2027 Temporary Shortage List Technicians, Marine & Skilled Trades + Departing 2026 TSL Trades
    {"soc": "3111", "name": "Laboratory technicians", "tier": "tsl", "onTsl": True, "onIsl": True, "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"\b(?:(?:biological|chemical|medical|clinical|research|food|qc|pathology|science)\s+lab(?:oratory)?\s+technicians?|lab(?:oratory)?\s+technicians?|health\s+physics\s+monitors?)\b", re.I)},
    {"soc": "3115", "name": "Quality assurance technicians", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 26500, "rx": re.compile(r"\b(?:quality\s+assurance\s+technicians?|qa\s+technicians?|quality\s+control\s+technicians?|qc\s+technicians?)\b", re.I)},
    {"soc": "3112", "name": "Electrical and electronics technicians", "tier": "tsl", "onTsl": True, "rate": 39300, "lowerRate": 30800, "rx": re.compile(r"\b(?:electrical\s+technicians?|electronics?\s+technicians?|electrical\s+(?:&|and)\s+electronics?\s+technicians?)\b", re.I)},
    {"soc": "3114", "name": "Building and civil engineering technicians", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 27900, "rx": re.compile(r"\b(?:civil\s+engineering\s+technicians?|building\s+engineering\s+technicians?|structural\s+technicians?)\b", re.I)},
    {"soc": "3113", "name": "Engineering technicians", "tier": "tsl", "onTsl": True, "rate": 42500, "lowerRate": 34700, "rx": re.compile(r"\b(?:engineering\s+technicians?|mechanical\s+engineering\s+technicians?)\b", re.I)},
    {"soc": "3116", "name": "Planning, process and production technicians", "tier": "tsl", "onTsl": True, "rate": 34800, "lowerRate": 28700, "rx": re.compile(r"\b(?:process\s+technicians?|production\s+technicians?|planning\s+technicians?)\b", re.I)},
    {"soc": "3120", "name": "CAD, drawing and architectural technicians", "tier": "tsl", "onTsl": True, "rate": 33800, "lowerRate": 28700, "rx": re.compile(r"\b(?:cad\s+technicians?|architectural\s+technicians?|architectural\s+technologists?|bim\s+technicians?|draughtsm[ae]n)\b", re.I)},
    {"soc": "3512", "name": "Ship and hovercraft officers", "tier": "tsl", "onTsl": True, "rate": 58300, "lowerRate": 39100, "rx": re.compile(r"\b(?:ship['’]?s?\s+officers?|deck\s+officers?|marine\s+engineer\s+officers?|hovercraft\s+officers?)\b", re.I)},
    {"soc": "5249", "name": "Electrical and electronic trades not elsewhere classified.", "tier": "tsl", "onTsl": True, "rate": 45800, "lowerRate": 35600, "rx": re.compile(r"\b(?:overhead\s+lines?(?:\s*m[ae]n|\s+(?:workers?|technicians?|fitters?|installers?|operativ(?:e|es)))|linesm[ae]n|ohl\s+(?:linesm[ae]n|workers?|fitters?|technicians?|installers?)|(?:broadcast|railway\s+signal(?:ling)?)\s+(?:and\s+communications?\s+)?(?:technicians?|workers?|installers?|maintainers?)|signal\s+workers?)\b", re.I)},
    {"soc": "5231", "name": "Vehicle technicians, mechanics and electricians", "tier": "tsl", "onTsl": True, "rate": 35500, "lowerRate": 27900, "rx": re.compile(r"\b(?:vehicle\s+(?:technicians?|mechanics?|electricians?)|auto\s+electricians?|motor\s+mechanics?|hgv\s+(?:technicians?|mechanics?)|mot\s+testers?|motorcycle\s+technicians?|motorsport\s+technicians?|roadside\s+assistance\s+technicians?)\b", re.I)},
    {"soc": "5232", "name": "Vehicle body builders and repairers", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 27600, "rx": re.compile(r"\b(?:vehicle\s+body\s+(?:builders?|repairers?|technicians?)|panel\s+beaters?(?!\s+sheet\s+metal)|auto\s+body\s+repairers?)\b", re.I)},
    {"soc": "5233", "name": "Vehicle paint technicians", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 29600, "rx": re.compile(r"\b(?:vehicle\s+paint\s+(?:technicians?|sprayers?)|car\s+paint\s+sprayers?|automotive\s+paint\s+technicians?)\b", re.I)},
    {"soc": "5225", "name": "Air-conditioning and refrigeration installers and repairers", "tier": "tsl", "onTsl": True, "rate": 41100, "lowerRate": 35500, "rx": re.compile(r"\b(?:air[-\s]?conditioning\s+(?:(?:and|&)\s+refrigeration\s+)?(?:installers?|repairers?|engineers?|technicians?|mechanics?)|refrigeration\s+(?:installers?|repairers?|engineers?|technicians?|mechanics?))\b", re.I)},
    {"soc": "5244", "name": "Computer system and equipment installers and servicers", "tier": "tsl", "onTsl": True, "rate": 35100, "lowerRate": 26700, "rx": re.compile(r"\b(?:computer\s+(?:systems?|equipment|hardware)\s+(?:installers?|servicers?|repair\s+technicians?)|epos\s+installers?|atm\s+(?:engineers?|technicians?|servicers?))\b", re.I)},
    {"soc": "5241", "name": "Electricians and electrical fitters", "tier": "tsl", "onTsl": True, "rate": 38800, "lowerRate": 31500, "rx": re.compile(r"\b(?:electricians?|electrical\s+fitters?|approved\s+electricians?|maintenance\s+electricians?|industrial\s+electricians?|installation\s+electricians?)\b", re.I)},
    {"soc": "5242", "name": "Telecoms and related network installers and repairers", "tier": "tsl", "onTsl": True, "rate": 36700, "lowerRate": 31700, "rx": re.compile(r"\b(?:telecoms?\s+(?:installers?|technicians?|fitters?|engineers?)|fibre\s+(?:splicers?|jointers?|installers?)|cable\s+jointers?)\b", re.I)},
    {"soc": "5211", "name": "Sheet metal workers", "tier": "medium_transitional", "rate": 33400, "lowerRate": 26800, "rx": re.compile(r"\b(?:sheet\s+metal\s+workers?|panel\s+beaters?\s+sheet\s+metal|metal\s+fabricators?\s+sheet)\b", re.I)},
    {"soc": "5212", "name": "Metal plate workers, smiths, moulders and related occupations", "tier": "medium_transitional", "rate": 36700, "lowerRate": 29200, "rx": re.compile(r"\b(?:metal\s+plate\s+workers?|platers?|boilermakers?|blacksmiths?|die\s+casters?|moulders?)\b", re.I)},
    {"soc": "5213", "name": "Welding trades", "tier": "tsl", "onTsl": True, "onIsl": True, "rate": 34900, "lowerRate": 29500, "rx": re.compile(r"\b(?:welders?|tig\s+welders?|mig\s+welders?|coded\s+welders?|welder\s+fabricators?)\b", re.I)},
    {"soc": "5214", "name": "Pipe fitters", "tier": "tsl", "onTsl": True, "rate": 46000, "lowerRate": 40400, "rx": re.compile(r"\b(?:pipe\s*fitters?)\b", re.I)},
    {"soc": "5221", "name": "Metal machining setters and setter-operators", "tier": "medium_transitional", "rate": 34600, "lowerRate": 28500, "rx": re.compile(r"\b(?:cnc\s+(?:machinists?|setters?|turners?|millers?|programmers?)|metal\s+machining\s+setters?|toolroom\s+machinists?)\b", re.I)},
    {"soc": "5223", "name": "Metal working production and maintenance fitters", "tier": "tsl", "onTsl": True, "rate": 39300, "lowerRate": 29900, "rx": re.compile(r"\b(?:maintenance\s+fitters?|mechanical\s+fitters?|plant\s+fitters?)\b", re.I)},
    {"soc": "5235", "name": "Boat and ship builders and repairers", "tier": "tsl", "onTsl": True, "onIsl": True, "rate": 33700, "lowerRate": 29600, "rx": re.compile(r"\b(?:boat\s+builders?|shipbuilders?|shipwrights?|marine\s+fitters?)\b", re.I)},
    {"soc": "5330", "name": "Construction and building trades supervisors", "tier": "tsl", "onTsl": True, "rate": 41800, "lowerRate": 34600, "rx": re.compile(r"\b(?:construction\s+trades?\s+supervisors?|building\s+trades?\s+supervisors?|site\s+forem[ae]n|general\s+forem[ae]n)\b", re.I)},
    {"soc": "5313", "name": "Bricklayers", "tier": "isl", "onIsl": True, "rate": 33400, "lowerRate": 25600, "rx": re.compile(r"\b(?:bricklayers?)\b", re.I)},
    {"soc": "5314", "name": "Roofers, roof tilers and slaters", "tier": "isl", "onIsl": True, "rate": 33400, "lowerRate": 25300, "rx": re.compile(r"\b(?:roofers?|roof\s+tilers?|slaters?)\b", re.I)},
    {"soc": "5315", "name": "Plumbers and heating and ventilating installers and repairers", "tier": "tsl", "onTsl": True, "rate": 38100, "lowerRate": 31400, "rx": re.compile(r"\b(?:plumbers?|heating\s+(?:&|and)\s+ventilating\s+(?:installers?|engineers?)|hvac\s+(?:installers?|fitters?|technicians?)|gas\s+heating\s+installers?)\b", re.I)},
    {"soc": "5316", "name": "Carpenters and joiners", "tier": "isl", "onIsl": True, "rate": 33400, "lowerRate": 27800, "rx": re.compile(r"\b(?:carpenters?|bench\s+joiners?|site\s+joiners?|shopfitting\s+joiners?|architectural\s+joiners?|(?<!new\s)(?<!graduate\s)joiners?(?!\s*,?\s*movers?\b)(?!\s+(?:programme|program|onboarding|induction|cohort|scheme|welcome|training)))\b", re.I)},
    {"soc": "5311", "name": "Steel erectors", "tier": "tsl", "onTsl": True, "rate": 35000, "lowerRate": 29500, "rx": re.compile(r"\b(?:steel\s+erectors?|structural\s+steel\s+erectors?)\b", re.I)},
    {"soc": "5319", "name": "Construction and building trades not elsewhere classified.", "tier": "tsl", "onTsl": True, "onIsl": True, "rate": 33400, "lowerRate": 27300, "rx": re.compile(r"\b(?:building\s+envelope(?:\s+(?:specialists?|installers?|technicians?))?|curtain\s+wall(?:ing)?\s+(?:installers?|fixers?|specialists?)|(?:cladding|facade|façade|rainscreen)\s+(?:installers?|specialists?|fixers?|cladders?)|steel\s+fixers?|fence\s+erectors?|underpinners?|industrial\s+climbers?|commercial\s+divers?|rov\s+operators?|remotely\s+operated\s+vehicle\s+operators?|general\s+builders?)\b", re.I)},
    {"soc": "5321", "name": "Plasterers", "tier": "medium_transitional", "rate": 34200, "lowerRate": 29500, "rx": re.compile(r"\b(?:plasterers?|dry\s*liners?)\b", re.I)},
    {"soc": "5322", "name": "Floorers and wall tilers", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25400, "rx": re.compile(r"\b(?:floor\s*layers?|floorers?|wall\s+tilers?|carpet\s+fitters?)\b", re.I)},
    {"soc": "5323", "name": "Painters and decorators", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 27800, "rx": re.compile(r"\b(?:painters?\s+(?:&|and)\s+decorators?|industrial\s+painters?)\b", re.I)},
    {"soc": "8113", "name": "Chemical and related process operatives", "tier": "medium_transitional", "rate": 33400, "lowerRate": 26700, "rx": re.compile(r"\b(?:chemical\s+process\s+operatives?|chemical\s+plant\s+operatives?|process\s+plant\s+operatives?)\b", re.I)},
    {"soc": "8133", "name": "Energy plant operatives", "tier": "tsl", "onTsl": True, "rate": 41500, "lowerRate": 30100, "rx": re.compile(r"\b(?:energy\s+plant\s+operatives?|power\s+plant\s+operatives?|boiler\s+operatives?|compressor\s+operatives?|nuclear\s+decommissioning\s+operatives?)\b", re.I)},
    # 6. Finance, Tax, Consulting, Legal, HR, Marketing, Sales, Supply Chain, Education, Protective & Medium-Skilled Roles
    {"soc": "2423", "name": "Taxation experts", "tier": "higher_skilled", "rate": 48500, "lowerRate": 35400, "rx": re.compile(r"\b(?:tax\s+(?:managers?|advis(?:ers?|ors?)|consultants?|directors?|specialists?|analysts?|accountants?)|transfer\s+pricing\s+(?:managers?|consultants?|analysts?)|vat\s+managers?)\b", re.I)},
    {"soc": "2421", "name": "Chartered and certified accountants", "tier": "higher_skilled", "rate": 49200, "lowerRate": 36900, "rx": re.compile(r"\b(?:accountants?|external\s+audit(?:ors?)?|internal\s+audit(?:ors?)?|audit\s+(?:managers?|seniors?|associates?)|financial\s+controllers?|fp&a\s+(?:managers?|analysts?))\b", re.I)},
    {"soc": "2422", "name": "Finance and investment analysts and advisers", "tier": "higher_skilled", "rate": 45800, "lowerRate": 34200, "rx": re.compile(r"\b(?:investment\s+analysts?|financial\s+analysts?|credit\s+analysts?|equity\s+research\s+analysts?|portfolio\s+analysts?|risk\s+analysts?|wealth\s+advis(?:ers?|ors?)|financial\s+advis(?:ers?|ors?))\b", re.I)},
    {"soc": "3532", "name": "Insurance underwriters", "tier": "tsl", "onTsl": True, "rate": 36500, "lowerRate": 29800, "rx": re.compile(r"\b(?:underwriters?|underwriting\s+(?:managers?|analysts?|assistants?))\b", re.I)},
    {"soc": "2431", "name": "Management consultants and business analysts", "tier": "higher_skilled", "rate": 50200, "lowerRate": 36000, "rx": re.compile(r"\b(?:business\s+analysts?|management\s+consultants?|strategy\s+consultants?|functional\s+consultants?)\b", re.I)},
    {"soc": "2440", "name": "Business and financial project management professionals", "tier": "higher_skilled", "rate": 56500, "lowerRate": 43300, "rx": re.compile(r"\b(?:(?:business|financial|finance|change|transformation|commercial)\s+(?:project|programme|program)\s+managers?|pmo\s+managers?)\b", re.I)},
    {"soc": "2412", "name": "Solicitors and lawyers", "tier": "higher_skilled", "rate": 51600, "lowerRate": 39000, "rx": re.compile(r"\b(?:solicitors?|legal\s+counsel|(?<!cost\s)(?<!costs\s)lawyers?|in-house\s+counsel|barristers?(?!['’]?s?\s+clerks?))\b", re.I)},
    {"soc": "3520", "name": "Legal associate professionals", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 26400, "rx": re.compile(r"\b(?:paralegals?|licensed\s+conveyancers?|conveyancing\s+(?:professionals?|executives?|assistants?|paralegals?)|costs?\s+lawyers?|barrister['’]?s?\s+clerks?|judge['’]?s?\s+clerks?|litigation\s+(?:officers?|executives?)|probate\s+(?:managers?|practitioners?)|will\s+writers?|legal\s+(?:associate\s+professionals?|executives?))\b", re.I)},
    {"soc": "2432", "name": "Marketing and commercial managers", "tier": "higher_skilled", "rate": 50100, "lowerRate": 39900, "rx": re.compile(r"\b(?:marketing\s+managers?|growth\s+marketing\s+managers?|brand\s+managers?|performance\s+marketing\s+managers?|seo\s+managers?|paid\s+media\s+managers?|commercial\s+managers?)\b", re.I)},
    {"soc": "3556", "name": "Sales accounts and business development managers", "tier": "higher_skilled", "rate": 55200, "lowerRate": 40500, "rx": re.compile(r"\b(?:business\s+development\s+managers?|account\s+executives?|enterprise\s+sales\s+managers?|sales\s+managers?|key\s+account\s+managers?)\b", re.I)},
    {"soc": "1136", "name": "Human resource managers and directors", "tier": "higher_skilled", "rate": 52900, "lowerRate": 41200, "rx": re.compile(r"\b(?:hr\s+managers?|hr\s+directors?|human\s+resources\s+managers?|head\s+of\s+(?:hr|people)|hr\s+business\s+partners?|people\s+partners?|people\s+managers?)\b", re.I)},
    {"soc": "3571", "name": "Human resources and industrial relations officers", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 27100, "rx": re.compile(r"\b(?:talent\s+acquisition\s+(?:specialists?|partners?|advis(?:ers?|ors?)|leads?)|technical\s+recruiters?|(?:hr|human\s+resources)\s+(?:advis(?:ers?|ors?)|officers?|generalists?|coordinators?))\b", re.I)},
    {"soc": "1134", "name": "Purchasing managers and directors", "tier": "higher_skilled", "rate": 54700, "lowerRate": 42500, "rx": re.compile(r"\b(?:supply\s+chain\s+managers?|procurement\s+managers?|purchasing\s+managers?|head\s+of\s+(?:procurement|supply\s+chain))\b", re.I)},
    {"soc": "1243", "name": "Managers in logistics", "tier": "tsl", "onTsl": True, "rate": 44900, "lowerRate": 37300, "rx": re.compile(r"\b(?:logistics\s+managers?|managers?\s+in\s+logistics|distribution\s+centre\s+managers?|transport\s+(?:&|and)\s+logistics\s+managers?|freight\s+operations?\s+managers?)\b", re.I)},
    {"soc": "1258", "name": "Directors in consultancy services", "tier": "tsl", "onTsl": True, "rate": 70100, "lowerRate": 44600, "rx": re.compile(r"\b(?:(?:design|environmental|management|surveying)\s+consultancy\s+directors?|directors?\s+in\s+consultancy\s+services)\b", re.I)},
    {"soc": "3412", "name": "Authors, writers and translators", "tier": "tsl", "onTsl": True, "rate": 36100, "lowerRate": 29800, "rx": re.compile(r"\b(?:copywriters?|translators?|(?<!compiler and )(?<!compiler )interpreters?(?!\s+(?:engineers?|developers?))|literary\s+editors?|script\s+writers?)\b", re.I)},
    {"soc": "3414", "name": "Dancers and choreographers", "tier": "tsl", "onTsl": True, "onIsl": True, "rate": 33400, "lowerRate": 28500, "rx": re.compile(r"\b(?:choreographers?|professional\s+dancers?|ballet\s+dancers?|contemporary\s+dancers?)\b", re.I)},
    {"soc": "3417", "name": "Photographers, audio-visual and broadcasting equipment operators", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25400, "rx": re.compile(r"\b(?:photographers?|videographers?|camera\s+operators?|audio[-\s]?visual\s+(?:technicians?|operators?)|av\s+technicians?|sound\s+engineers?|lighting\s+technicians?)\b", re.I)},
    {"soc": "3422", "name": "Clothing, fashion and accessories designers", "tier": "tsl", "onTsl": True, "rate": 36500, "lowerRate": 29100, "rx": re.compile(r"\b(?:fashion\s+designers?|clothing\s+designers?|textile\s+designers?|footwear\s+designers?|jewellery\s+designers?)\b", re.I)},
    {"soc": "3429", "name": "Design occupations not elsewhere classified.", "tier": "tsl", "onTsl": True, "rate": 39300, "lowerRate": 29800, "rx": re.compile(r"\b(?:industrial\s+designers?|packaging\s+designers?|set\s+designers?|performance\s+make[-\s]?up\s+artists?|visual\s+merchandis(?:ing\s+(?:managers?|designers?)|ers?))\b", re.I)},
    {"soc": "3533", "name": "Financial and accounting technicians", "tier": "tsl", "onTsl": True, "rate": 48700, "lowerRate": 32900, "rx": re.compile(r"\b(?:accounting\s+technicians?|accounts?\s+technicians?|financial\s+control\s+technicians?|financial\s+(?:and|&)\s+accounting\s+technicians?)\b", re.I)},
    {"soc": "3541", "name": "Estimators, valuers and assessors", "tier": "tsl", "onTsl": True, "rate": 35300, "lowerRate": 28600, "rx": re.compile(r"\b(?:estimators?|loss\s+adjusters?|vehicle\s+damage\s+assessors?|energy\s+(?:advis(?:ers?|ors?)\s+and\s+)?assessors?|property\s+valuers?)\b", re.I)},
    {"soc": "3549", "name": "Business associate professionals not elsewhere classified.", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25500, "rx": re.compile(r"\b(?:clinical\s+coders?|contract\s+administrators?|clinical\s+trials?\s+(?:administrators?|coordinators?)|research\s+coordinators?|business\s+support\s+officers?)\b", re.I)},
    {"soc": "3552", "name": "Business sales executives", "tier": "tsl", "onTsl": True, "rate": 36700, "lowerRate": 29300, "rx": re.compile(r"\b(?:business\s+sales\s+executives?|b2b\s+sales\s+executives?|sales\s+executives?)\b", re.I)},
    {"soc": "3554", "name": "Advertising and marketing associate professionals", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 26300, "rx": re.compile(r"\b(?:marketing\s+executives?|advertising\s+executives?|digital\s+marketing\s+(?:executives?|coordinators?|officers?|assistants?)|marketing\s+(?:coordinators?|officers?|assistants?)|market\s+research\s+executives?|fundraisers?|fundraising\s+(?:officers?|executives?))\b", re.I)},
    {"soc": "3573", "name": "Information technology trainers", "tier": "tsl", "onTsl": True, "rate": 40000, "lowerRate": 32100, "rx": re.compile(r"\b(?:information\s+technology\s+trainers?|it\s+trainers?|software\s+trainers?|digital\s+skills\s+trainers?)\b", re.I)},
    {"soc": "4121", "name": "Credit controllers", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25200, "rx": re.compile(r"\b(?:credit\s+controllers?)\b", re.I)},
    {"soc": "4122", "name": "Book-keepers, payroll managers and wages clerks", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25400, "rx": re.compile(r"\b(?:book[-\s]?keepers?|payroll\s+(?:managers?|officers?|administrators?|clerks?|specialists?)|wages?\s+clerks?|accounting\s+clerks?)\b", re.I)},
    {"soc": "4129", "name": "Financial administrative occupations not elsewhere classified.", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"\b(?:mortgage\s+administrators?|treasury\s+assistants?|grants?\s+officers?|box\s+office\s+assistants?|revenue\s+assistants?|finance\s+administrators?)\b", re.I)},
    {"soc": "4132", "name": "Pensions and insurance clerks and assistants", "tier": "tsl", "onTsl": True, "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"\b(?:claims?\s+handlers?|pensions?\s+(?:administrators?|clerks?|assistants?)|insurance\s+(?:administrators?|clerks?|assistants?))\b", re.I)},
    {"soc": "2311", "name": "Higher education teaching professionals", "tier": "higher_skilled", "rate": 52600, "lowerRate": 40600, "rx": re.compile(r"\b(?:lecturers?|senior\s+lecturers?|associate\s+professors?|professors?|postdoctoral\s+(?:research(?:ers?)?|fellows?)|research\s+fellows?|teaching\s+fellows?|academic\s+fellows?)\b", re.I)},
    {"soc": "2315", "name": "Nursery education teaching professionals", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": False, "rx": re.compile(r"\b(?:nursery|early\s+years)\s+teachers?\b", re.I)},
    {"soc": "2316", "name": "Special and additional needs education teaching professionals", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": False, "rx": re.compile(r"\b(?:(?:sen|send|special\s+(?:educational\s+)?needs)\s+(?:teachers?|co-?ordinators?)|send?co|teachers?\s+of\s+the\s+(?:deaf|blind|visually\s+impaired))\b", re.I)},
    {"soc": "2314", "name": "Primary education teaching professionals", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": False, "rx": re.compile(r"\b(?:primary\s+(?:school\s+)?teachers?|eyfs\s+teachers?|reception(?:\s+class)?\s+teachers?|year\s+[1-6](?:\s*[/\-&]\s*[1-6])?\s+teachers?|key\s+stage\s+[12]\s+teachers?|ks[12]\s+teachers?)\b", re.I)},
    {"soc": "6112", "name": "Teaching assistants", "tier": "medium_transitional", "rate": 0, "lowerRate": 0, "rx": re.compile(r"\b(?:(?:sen\s+|send\s+|primary\s+|secondary\s+|classroom\s+)?teaching\s+assistants?|learning\s+support\s+assistants?)\b", re.I)},
    {"soc": "2313", "name": "Secondary education teaching professionals", "tier": "higher_skilled", "rate": 0, "lowerRate": 0, "nationalPayScale": True, "health": False, "rx": re.compile(r"^(?!.*\b(?:tefl|efl|esol|celta)\b).*\b(?:secondary\s+(?:school\s+)?teachers?|(?:maths?|mathematics|science|physics|chemistry|biology|english|history|geography|humanities|computer\s+science|computing|ict|economics|psychology|sociology|politics|law|philosophy|classics|latin|media\s+studies|film\s+studies|food\s+technology|food\s+(?:and|&)\s+nutrition|textiles|product\s+design|engineering|art(?:\s+(?:and|&)\s+design)?|drama|music|pe|physical\s+education|re|religious\s+(?:education|studies)|design\s+(?:and|&)\s+technology|dt|business(?:\s+studies)?|accounting|french|spanish|german|mandarin|mfl|(?:modern\s+(?:foreign\s+)?)?languages|citizenship|pshe|health\s+(?:and|&)\s+social\s+care|year\s+(?:7|8|9|10|11|12|13)(?:\s*[/\-&]\s*(?:7|8|9|10|11|12|13))?|ks[3-5]|key\s+stage\s+[3-5]|gcse|a[\s-]?level|sixth\s+form|supply|subject)\s+teachers?|teachers?\s+of\s+(?:maths?|mathematics|science|physics|chemistry|biology|english|history|geography|humanities|computer\s+science|computing|ict|economics|psychology|sociology|politics|law|philosophy|classics|latin|media\s+studies|film\s+studies|food\s+technology|food\s+(?:and|&)\s+nutrition|textiles|product\s+design|engineering|art(?:\s+(?:and|&)\s+design)?|drama|music|pe|physical\s+education|re|religious\s+(?:education|studies)|design\s+(?:and|&)\s+technology|dt|business(?:\s+studies)?|accounting|french|spanish|german|mandarin|mfl|(?:modern\s+(?:foreign\s+)?)?languages|citizenship|pshe|health\s+(?:and|&)\s+social\s+care))\b", re.I)},
    {"soc": "3314", "name": "Prison service officers (below principal officer)", "tier": "medium_transitional", "rate": 38800, "lowerRate": 31600, "rx": re.compile(r"\b(?:(?<!principal\s)(?<!senior\s)prison\s+(?:service\s+)?officers?|prison\s+custody\s+officers?)\b", re.I)},
    {"soc": "1253", "name": "Hairdressing and beauty salon managers and proprietors", "tier": "medium_transitional", "rate": 33400, "lowerRate": 27000, "rx": re.compile(r"\b(?:(?:hairdressing|beauty\s+salon|hair\s+salon|barber\s*shop|salon)\s+(?:managers?|proprietors?))\b", re.I)},
    {"soc": "5434", "name": "Chefs", "tier": "medium_transitional", "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"\b(?:head\s+chefs?|sous\s+chefs?|executive\s+chefs?|chefs?\s+de\s+partie|pastry\s+chefs?|commis\s+chefs?|chefs?)\b", re.I)},
    {"soc": "4159", "name": "Other administrative occupations not elsewhere classified.", "tier": "medium_transitional", "rate": 33400, "lowerRate": 25000, "rx": re.compile(r"^(?!.*\b(?:systems?|database|dba|network|salesforce|linux|windows|unix|cloud|azure|aws|gcp|m365|office\s*365|sharepoint|sap|erp|crm|it|ict|cyber|infosec|security|web|platform|server|storage|middleware|vmware|citrix|jira|atlassian|servicenow|workday|netsuite|dynamics|oracle|sql|kubernetes|devops|infrastructure|application|software|data|bi|gis|cad|bim|hpc|telecoms?|voip|fund|trust|insolvency|pension|actuarial|investment|portfolio|treasury|corporate\s+actions?|loan|credit|tax|audit|legal|patent|ip|trademark|clinical\s+trials?|educational|academic|university|research\s+grants?)\b).*\b(?:administrators?|administrative\s+(?:assistants?|officers?|clerks?)|admin\s+(?:assistants?|officers?|clerks?))\b", re.I)},
]


_PRACTITIONER_GUARDED_SOCS = {"2211", "2212", "2237", "2313", "2314", "2315", "2316"}
_DOCTOR_GUARDED_SOCS = {"2211", "2212"}
_NON_PRACTITIONER_ROLE_RE = re.compile(
    r"\b(?:recruiters?|recruitment\s+(?:co-?ordinator|manager|officer|admin\w*|clerk|consultant|advis(?:er|or)|specialist|partner|lead|assistant|executive|resourcer)|talent\s+acquisition|(?:rota|roster|medical\s+staffing)\s+(?:co-?ordinator|manager|officer|admin\w*|clerk|lead|specialist|planner|analyst|scheduler)|secretar(?:y|ial)|medical\s+secretar\w*|receptionists?|front\s+desk\s+(?:staff|clerk|assistant|admin\w*|co-?ordinator|manager|officer)|personal\s+assistants?|\bpa\s+to\b|\bea\s+to\b|executive\s+assistants?)\b",
    re.I,
)
_DOCTOR_ADMIN_SUFFIX_RE = re.compile(
    r"\b(?:doctors?|gp|sho|(?:senior|pre[\s-]?registration|junior)\s+house\s+officers?|(?:resident|senior|specialty|staff\s+grade)\s+medical\s+officers?)(?:\s+(?:mess|relationship|practice|surgery|support|admin(?:istration)?|rota|staffing)){0,2}\s+(?:liaison|co-?ordinators?|administrators?|admin\w*|assistants?|managers?|officers?|clerks?|support\s+workers?|receptionists?)\b",
    re.I,
)


def match_soc_for_title(title: str, as_of: str = "") -> Optional[Dict[str, Any]]:
    t = re.sub(r"\s+", " ", str(title or "").replace("_", " ")).strip()
    if not t:
        return None
    is_non_practitioner_admin = bool(_NON_PRACTITIONER_ROLE_RE.search(t))
    is_doctor_admin_title = bool(_DOCTOR_ADMIN_SUFFIX_RE.search(t))
    for rule in SOC_RULES:
        if is_non_practitioner_admin and rule["soc"] in _PRACTITIONER_GUARDED_SOCS:
            continue
        if is_doctor_admin_title and rule["soc"] in _DOCTOR_GUARDED_SOCS:
            continue
        if rule["rx"].search(t):
            occ_status = effective_occupation_status(rule, t, as_of)
            general_floor = 33400 if occ_status["islDiscountActive"] else 41700
            if rule.get("nationalPayScale"):
                binding_rate = 0
            elif rule.get("health"):
                binding_rate = max(25000, int(rule.get("lowerRate") or 25000))
            else:
                binding_rate = max(general_floor, int(rule.get("rate") or general_floor))
            return {
                "soc": rule["soc"],
                "name": rule["name"],
                "tier": rule["tier"],
                "onTsl": bool(rule.get("onTsl")),
                "onIsl": bool(rule.get("onIsl")),
                "standardRate": int(rule.get("rate") or 0),
                "lowerRate": int(rule.get("lowerRate") or 0),
                "bindingRate": binding_rate,
                "nationalPayScale": bool(rule.get("nationalPayScale")),
                "health": bool(rule.get("health")),
                "inUkOnly": occ_status["status"] == "care_in_uk_only",
                "occupationStatus": occ_status["status"],
                "openForNewCoS": occ_status["openForNewCoS"],
                "islDiscountActive": occ_status["islDiscountActive"],
                "tslActive": occ_status["tslActive"],
                "restrictedOnly": occ_status.get("restrictedOnly") or "",
                "statusReason": occ_status.get("reason") or "",
            }
    return None


def evaluate_soc_going_rate(title: str, max_annual_salary: int, as_of: str = "") -> Optional[Dict[str, Any]]:
    soc_info = match_soc_for_title(title, as_of)
    if not soc_info:
        return None
    sal = int(max_annual_salary or 0)
    meets = None
    if sal > 0 and not soc_info["nationalPayScale"] and soc_info["bindingRate"] > 0:
        meets = sal >= soc_info["bindingRate"]
    return {**soc_info, "meetsGoingRate": meets}


# ==============================================================================
# 2. Line-Preserved Sentence Sponsorship Wording Reader (1:1 with job-signals.js)
# ==============================================================================

_IMMIGRATION_CONTEXT_RE = re.compile(
    r"\b(?:visas?|certificates?\s+of\s+sponsorship|sponsorship|skilled\s+worker|health\s+(?:and|&)\s+care\s+worker|tier\s*2|sponsor(?:ing|s|ed)?\s+(?:visas?|candidates?|applicants?|you|your|the\s+right|international|overseas|skilled|(?:this|the|a|any)\s+(?:role|post|position|vacancy|job))|(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|do\s+not|don't|does\s+not|doesn't|unable\s+to|never|no\s+longer|not)\s+(?:(?:be\s+able\s+to|be)\s+)?sponsor(?:ed|ing)?|(?:no[-\s]one|nobody)\s+(?:will|can|would)\s+be\s+sponsored|none\s+of\s+(?:our|these|the)\s+(?:current\s+|open\s+|advertised\s+|uk\s+)?(?:roles?|posts?|positions?|vacancies|jobs?)\s+(?:are|is|will\s+be|can\s+be)\s+(?:(?:currently|presently)\s+)?sponsored|(?:licensed|registered)\s+sponsor|sponsor\s+licen[cs]e|to\s+sponsor)\b",
    re.IGNORECASE,
)

_STRICT_NON_IMMIGRATION_RE = re.compile(
    r"\b(?:sponsorship\s+deals?|(?:executive|project|programme|program|study|clinical\s+trial|corporate|event|brand|commercial)\s+sponsors?|advis\w+\s+clients\s+on\s+visa|marketing\s+sponsorship)\b",
    re.IGNORECASE,
)

_WEAK_NON_IMMIGRATION_RE = re.compile(
    r"\b(?:sports?\s+clubs?|football|charit(?:y|ies|able))\b",
    re.IGNORECASE,
)

_EXPLICIT_IMMIGRATION_TERM_RE = re.compile(
    r"\b(?:visas?|skilled\s+worker|health\s+(?:and|&)\s+care\s+worker|tier\s*2|certificates?\s+of\s+sponsorship|sponsor(?:ship)?\s+licen[cs]e|home\s+office|right[\s-]+to[\s-]+work|without\s+(?:requiring\s+|needing\s+)?sponsorship|sponsorship\s+for\s+(?:this|the)\s+(?:role|post|position|vacancy|job)|(?:offer\w*|provid\w*)\s+(?:any\s+|uk\s+|work\s+)?sponsorship\b|sponsor(?:ing)?\s+(?:you|visas?|candidates?|applicants?|this\s+(?:role|post|position|vacancy|job)))\b",
    re.IGNORECASE,
)


def _is_non_immigration_sentence(sentence: str) -> bool:
    if _STRICT_NON_IMMIGRATION_RE.search(sentence):
        return True
    if _WEAK_NON_IMMIGRATION_RE.search(sentence) and not _EXPLICIT_IMMIGRATION_TERM_RE.search(sentence):
        return True
    return False


_QUESTION_PROMPT_RE = re.compile(
    r"(?:\?\s*(?:\(|yes\s+or\s+no|yes\s*/)|\b(?:do|will|would)\s+you\s+(?:now\s+|currently\s+)?(?:or\s+in\s+the\s+future\s+)?(?:require|need)\b)",
    re.IGNORECASE,
)

_BARE_FORM_OPTION_ANSWER_RE = re.compile(
    r"^(?:\(|(?:yes\s*/\s*no|no\s*/\s*yes|yes\s+or\s+no|no\s+or\s+yes)\b|(?:yes|no)\s*[.!?)]*$)",
    re.IGNORECASE,
)

_NON_AVAILABILITY_Q_RE = re.compile(
    r"\b(?:cost|costs|pay|fee|fees|charge|charges|affect|disadvantage|penali[sz]e|questions?\s+about|(?:do|will|would)\s+you\s+(?:now\s+|currently\s+)?(?:or\s+in\s+the\s+future\s+)?(?:have|hold|require|need)\b|are\s+you\s+(?:currently\s+)?(?:eligible|authorised|authorized|entitled|permitted|legally\s+entitled|on\s+a\s+visa|in\s+the\s+uk)\b|(?:for|on|in|across)\s+(?:all|every)\s+(?:of\s+our\s+|our\s+)?(?:[a-z][a-z0-9+-]*\s+){0,2}(?:roles?|posts?|positions?|vacancies|jobs?))\b",
    re.IGNORECASE,
)

_POLAR_AVAILABILITY_Q_RE = re.compile(
    r"\b(?:(?:do|can|will|would)\s+(?:you|we|the\s+(?:company|trust|employer|organisation|organization|firm|university))\s+(?:currently\s+)?(?:offer|provide|support|sponsor|issue|grant|arrange)\b|are\s+(?:you|we)\s+(?:currently\s+)?(?:able|willing|prepared|happy|licensed|licenced|registered)\s+to\s+(?:sponsor|offer|provide)\b|is\s+(?:there\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|visa\s+)?(?:sponsorship|certificates?\s+of\s+sponsorship)\b|does\s+(?:this|the)\s+(?:role|post|position|vacancy|job|company|trust|employer)\s+(?:offer|provide|include|attract|qualify\s+for|support)\b|(?:visa\s+)?sponsorship\s+(?:available|offered|provided)\s*\?)",
    re.IGNORECASE,
)

_FAQ_YES_ANSWER_RE = re.compile(
    r"^(?:(?:yes|absolutely|certainly)(?=\s*(?:[!.]*\s*$|,?\s*(?:for|on|in)\s+(?:this|the)\s+(?:role|post|position|vacancy|job)\s*[!.]*$|,\s*we\s+(?:do|can|will|offer|provide|sponsor)(?!\s*(?:not\b|n't\b|no\b|never\b|no\s+longer\b))(?=\s*(?:[.,;!?—–-]|so\b|(?:for|on|in|at)\s+(?:this|the|present|this\s+time|the\s+moment)\b|right\s+now\b|$))))|we\s+(?:do|can|will|offer|provide|sponsor)(?!\s*(?:not\b|n't\b|no\b|never\b|no\s+longer\b))(?=\s*(?:[.,;!?—–-]|so\b|(?:for|on|in|at)\s+(?:this|the|present|this\s+time|the\s+moment)\b|right\s+now\b|$)))",
    re.IGNORECASE,
)

_FAQ_NO_ANSWER_RE = re.compile(
    r"^(?:(?:(?:unfortunately|regrettably|sadly),?\s+)*no\b(?!,?\s+(?:cost|costs|fee|fees|charge|charges|problem|issue|obligation|need\s+to\s+worry)\b)|(?:unfortunately|regrettably|sadly),?\s+not\b|not\s+(?:at\s+this\s+time|currently|presently|for\s+this|available|offered|provided|eligible)\b|none\b|n/a\b|(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:we|the\s+(?:company|trust|employer))\s+(?:(?:currently|presently|unfortunately|regrettably)\s+)?(?:do\s+not|don't|cannot|can\s+not|can't|will\s+not|won't|(?:are|is)\s+(?:not\s+able|unable)(?:\s+to)?|no\s+longer\s+do(?:\s+so)?)(?=\s*(?:[.,;!?—–-]|so\b|(?:for|on|in|at)\s+(?:this|the|present|this\s+time|the\s+moment)\b|right\s+now\b|$)))",
    re.IGNORECASE,
)

_KNOWN_NEXT_FIELD_LABEL_SRC = (
    r"(?:location|salary|pay|compensation|remuneration|job\s+type|contract(?:\s+type)?|employment\s+type|"
    r"work(?:ing)?\s+(?:pattern|hours?|type|arrangement)|hours?|duration|department|team|category|sector|"
    r"grade|band|level|start\s+date|closing\s+date|deadline|reference|ref|benefits?|perks?|company|employer|visa|sponsorship)\s*:"
)

_END_PUNCT_OR_META_SRC = rf"(?:\s*(?=$|[.!,;–—()|/•·\]-])|\s+(?={_KNOWN_NEXT_FIELD_LABEL_SRC}))"

_ROLE_TIME_UNIT_SRC = (
    r"(?:(?:for|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]?term|temporary|part[-\s]?time|contract|permanent|new|junior|entry[-\s]?level)\s+)?(?:role|post|position|vacancy|job|opportunity|contract)|for\s+this|"
    r"at\s+(?:this\s+time|present|the\s+moment)|right\s+now|under\s+any\s+circumstances|currently|presently|"
    r"by\s+(?:the\s+|this\s+|our\s+)?(?:trust|employer|company|organisation|organization|hospital|council|school|university)|"
    r"(?:to|for)\s+(?:(?:overseas|international|non[-\s]?uk|visa[-\s]?requiring)\s+(?:applicants?|candidates?|hires?|workers?|staff|individuals?|residents?|nationals?|citizens?)|"
    r"(?:applicants?|candidates?|individuals?|people)\s+(?:from\s+)?outside\s+(?:the\s+)?(?:uk|united\s+kingdom))|"
    r"to\s+(?:be\s+)?sponsor(?:ed)?|sorry|apologies|unfortunately|regrettably|sadly)"
)

_OPEN_REASON_TAIL_SRC = (
    r"(?:due\s+to|because\s+(?:of|this|the|it|our|we|there|role|post|position|contract|funding|budget|salary)|owing\s+to|"
    r"since\s+(?:this|the|it|our|we|there|funding|budget|salary)|"
    r"as\s+(?:a\s+result\s+of|this|the|it|our|we|there|a\s+(?:temporary|fixed[-\s]?term|part[-\s]?time|small|charity|contract)|an?\s+(?:unlicensed|non[-\s]?licensed)|funding|budget|salary))\b"
)

_HAS_KV_DELIM_RE = re.compile(r"[:?–—-]")
_LEADIN_ADVERB_RE = re.compile(r"^(?:unfortunately|regrettably|sadly),?\s+", re.IGNORECASE)
_CURRENTLY_PREFIX_RE = re.compile(r"^(?:currently|presently)\s+", re.IGNORECASE)
_NEG_ANSWER_FIRST_WORD_RE = re.compile(
    r"^(?:no|not|none|never|n/a|false|unavailable|ineligible|unable|currently|presently|cannot|can\s+not|can't|will\s+not|won't|this|it|is|are|we|the|unfortunately|regrettably|sadly)\b",
    re.IGNORECASE,
)

_END_PUNCT_OR_META_OR_REASON_RE = re.compile(
    rf"^(?:{_END_PUNCT_OR_META_SRC}|\s+{_OPEN_REASON_TAIL_SRC})",
    re.IGNORECASE,
)
_ROLE_TIME_UNIT_STEP_RE = re.compile(rf"^\s*,?\s+{_ROLE_TIME_UNIT_SRC}\b", re.IGNORECASE)


def _matches_role_time_reason_tail(text: str) -> bool:
    rest = text
    if _END_PUNCT_OR_META_OR_REASON_RE.search(rest):
        return True
    for _ in range(3):
        m = _ROLE_TIME_UNIT_STEP_RE.search(rest)
        if not m:
            return False
        rest = rest[m.end():]
        if _END_PUNCT_OR_META_OR_REASON_RE.search(rest):
            return True
    return False


_COMPLETE_NEG_OPT_WORD_RE = re.compile(
    r"^\s+(?:(?:been\s+)?(?:available|offered|provided|supported|eligible|possible|applicable|included|on\s+offer|sponsoring|considered|guaranteed))\b",
    re.IGNORECASE,
)


def _matches_complete_neg_tail(text: str) -> bool:
    m = _COMPLETE_NEG_OPT_WORD_RE.search(text)
    return _matches_role_time_reason_tail(text[m.end():] if m else text)


_NO_NUM_RANK_BODY_SRC = (
    r"\d{1,3}(?=\s+(?:rated|ranked|award[-\s]?winning|leading|best|most\s+[a-z]+|employer\b|workplace\b|place\s+to\s+work\b|"
    r"(?:care|healthcare|private\s+healthcare|home\s+care|domiciliary\s+care|social\s+care|nursery|day\s+nursery|recruitment|staffing|tech|software|fintech|energy|property|retail|hospitality|insurance|financial)\s+"
    r"(?:provider|group|home\s+group|company|employer|brand|agency|firm|leader|network|chain)s?\b|"
    r"day\s+nurser(?:y|ies)(?:\s+group)?\b|(?:house|home)builder\b|"
    r"(?:uk|british)\s+(?:employer|workplace|(?:care|healthcare)\s+provider|provider|company\s+(?:to\s+work\s+for|in\s+the\s+uk)|brand|choice|leader|rated|ranked|best|leading|housebuilder|retailer|nursery|group)\b|"
    r"for\s+(?:wellbeing|culture|diversity|graduates?|apprentices?|training|progression|career|staff|employees?|work|working|patients?|residents?|care|innovation|sustainability|customer)\b|"
    r"in\s+(?:the\s+(?:uk|united\s+kingdom|sunday\s+times|times|country|world|region|sector|industry|nhs)|europe|britain|england|scotland|wales|london)\b))"
)

_NO_NUM_RANK_EXEMPT_SRC = rf"(?:\s*{_NO_NUM_RANK_BODY_SRC})"

_NO_NUM_RANK_EXEMPT_RE = re.compile(rf"^no\.{_NO_NUM_RANK_EXEMPT_SRC}", re.IGNORECASE)

_NO_NUM_DEFINITE_REFUSAL_SRC = (
    r"\s*\d{1,3}(?:(?:\s*[,.;:!)]|\s*(?:[-–—]\s*\d{1,2})?[-\s]?(?:years?|yrs?|months?|mos?|weeks?|wks?|days?(?!\s+(?:nurser(?:y|ies)|care|cent(?:re|er)s?|schools?)\b)|hours?|hrs?|fte\b|%|x\b))|"
    r"\s+[^.\n]{0,60}\b(?:uk\s+(?:only|applicants?|residents?|citizens?|nationals?|based\b[^.\n]{0,20}\bonly|work\s+permits?)|"
    r"british\s+(?:citizens?|nationals?|passports?)|right\s+to\s+work|"
    r"(?:cannot|can\s+not|can't|does\s+not|doesn't|do\s+not|don't|will\s+not|won't|prevents?|excludes?|prohibits?)\s+(?:allow\s+|permit\s+)?(?:visa\s+)?sponsorship|"
    r"(?:cannot|can\s+not|can't|does\s+not|doesn't|will\s+not|won't)\s+sponsor)\b)"
)

_NO_ABBREV_FOLLOW_SRC = r"(?:of\b|(?:vacancies|positions|employees)\s*(?::\s*|\s+)\d{1,3}(?:,\d{3}|\d{0,3})(?!\d|\.\d|\s*[–—/-]\s*\d|\s*\([a-z]+\)\s*(?:years?|yrs?|months?|weeks?|days?|hours?|experience)\b)(?=\s*(?:$|[,.;:!()|/•·\]]|[–—-]\s+[a-z]))|required\s*(?::\s*|\s+)\d{1,3}(?:,\d{3}|\d{0,3})(?!\d|\.\d|\s*[–—/-]\s*\d|[^.;!\n]{0,45}\b(?:years?|yrs?|months?|mos?|weeks?|wks?|days?|hours?|hrs?|minutes?|mins?|experience|exp\b|%|per\s+(?:week|month|year|annum|day|hour)|fte\b))(?=\s*(?:$|[,.;:!()|/•·\]]|[–—-]\s+[a-z])))"
_NO_DOT_REFUSAL_SRC = rf"\.(?:(?!\s*(?:\d|{_NO_ABBREV_FOLLOW_SRC}))|{_NO_NUM_DEFINITE_REFUSAL_SRC})"

_UNABLE_EXPLICIT_VISA_RE = re.compile(
    r"^(?:unable|not\s+(?:currently\s+|presently\s+)?able)\s+to\s+(?:sponsor\s+(?:visas?|candidates?|applicants?|you|international|overseas|(?:this|the)\s+(?:role|post|position|vacancy|job))\b|"
    r"(?:offer|provide|support|issue|grant|arrange)\s+(?:(?:a\s+|an\s+|any\s+|uk\s+|work\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|visa\s+){0,4}(?:visas?|sponsorship|cos|certificates?\s+of\s+sponsorship)\b|"
    r"(?:overseas|international|non[-\s]?uk|visa[-\s]?requiring)\s+(?:applicants?|candidates?|hires?|workers?|staff|individuals?|residents?|nationals?|citizens?)\b))",
    re.IGNORECASE,
)
_UNABLE_BARE_HEAD_RE = re.compile(
    r"^(?:unable|not\s+(?:currently\s+|presently\s+)?able)(?:\s+to\s+(?:sponsor|(?:offer|provide|support|issue|grant|arrange)(?:\s+(?:this|it))?))?(?=\s|$|[.!,;:–—()|/•·\]-])",
    re.IGNORECASE,
)


def _matches_unable_refusal(text: str) -> bool:
    if not re.match(r"^(?:unable|not\s+(?:currently\s+|presently\s+)?able)\b", text, re.IGNORECASE):
        return False
    if _UNABLE_EXPLICIT_VISA_RE.search(text):
        return True
    m = _UNABLE_BARE_HEAD_RE.search(text)
    return bool(m and _matches_role_time_reason_tail(text[m.end():]))


_KV_NEG_NOT_CORE_RE = re.compile(
    r"^not\s+(?:at\s+(?:this\s+time|present|the\s+moment)\b|on\s+this\s+occasion\b|"
    r"(?:currently|presently)(?:\s+(?:available|offered|provided|supported|eligible|possible|sponsoring|in\s+place|on\s+offer)\b|\s*(?=$|[.!,;:–—()|/•·\]-]))|"
    r"for\s+(?:(?:this|the)\s+(?:(?:fixed[-\s]?term|temporary|part[-\s]?time|contract|permanent)\s+)?(?:role|post|position|vacancy|job|opportunity|contract)|(?:overseas|international|non[-\s]?uk|visa[-\s]?requiring)\s+(?:applicants?|candidates?|hires?|workers?|residents?|nationals?|citizens?))\b|for\s+this\b|"
    r"available(?!\s+for\s+(?:100%\s+|fully\s+)?(?:remote|home|hybrid)\b)\b|offered\b|provided\b|supported\b|"
    r"eligible(?!\s+for\s+(?:100%\s+|fully\s+)?(?:remote|home|hybrid|bonus)\b)\b|applicable\b|included\b|possible\b|on\s+offer\b)",
    re.IGNORECASE,
)

_KV_INLINE_NOT_HEAD_RE = re.compile(
    r"^not\s+(?:at\s+(?:this\s+time|present|the\s+moment)\b|on\s+this\s+occasion\b|"
    r"(?:currently|presently)\b(?!\s+in\s+the\s+(?:uk|united\s+kingdom)\s*\?)|"
    r"for\s+(?:(?:this|the)\s+(?:(?:fixed[-\s]?term|temporary|part[-\s]?time|contract|permanent)\s+)?(?:role|post|position|vacancy|job|opportunity|contract)|(?:overseas|international|non[-\s]?uk|visa[-\s]?requiring)\s+(?:applicants?|candidates?|hires?|workers?|residents?|nationals?|citizens?))\b|for\s+this\b|"
    r"available(?!\s+for\s+(?:100%\s+|fully\s+)?(?:remote|home|hybrid)\b)\b|offered\b|provided\b|supported\b|"
    r"eligible(?!\s+for\s+(?:100%\s+|fully\s+)?(?:remote|home|hybrid|bonus)\b)\b|applicable\b|included\b|possible\b|on\s+offer\b)",
    re.IGNORECASE,
)

_KV_NEG_CANNOT_BE_INLINE_HEAD_RE = re.compile(
    r"^(?:(?:cannot|can\s+not|can't|will\s+not|won't)\s+be\s+(?:offered|provided|supported|granted|issued|arranged|sponsored)\b|"
    r"(?:(?:this|it)\s+)?(?:is|are)\s+not\s+(?:currently\s+|presently\s+)?(?:available(?!\s+for\s+(?:100%\s+|fully\s+)?(?:remote|home|hybrid)\b)|offered|provided|supported|eligible(?!\s+for\s+(?:100%\s+|fully\s+)?(?:remote|home|hybrid|bonus)\b)|possible|applicable|included|on\s+offer)\b)",
    re.IGNORECASE,
)

_KV_NEG_CANNOT_BE_BULLET_HEAD_RE = re.compile(
    r"^(?:(?:cannot|can\s+not|can't|will\s+not|won't)\s+be\s+(?:offered|provided|supported|granted|issued|arranged|sponsored)|"
    r"(?:(?:this|it)\s+)?(?:is|are)\s+not\s+(?:currently\s+|presently\s+)?(?:available|offered|provided|supported|eligible|possible|applicable|included|on\s+offer))\b",
    re.IGNORECASE,
)

_WE_CANNOT_PREFIX_RE = re.compile(
    r"^(?:(?:we|the\s+(?:company|trust|employer))\s+(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|(?:are|is)\s+(?:unable|not\s+able)(?:\s+to)?)|(?:cannot|can\s+not|can't|will\s+not|won't))"
    r"(?:\s+(?:currently|presently|at\s+(?:this\s+time|present|the\s+moment)))?(?=\s|$|[.!,;:–—()|/•·\]-])",
    re.IGNORECASE,
)
_WE_CANNOT_EXPLICIT_VISA_RE = re.compile(
    r"^\s+(?:sponsor\s+(?:visas?|candidates?|applicants?|you|international|overseas|(?:this|the)\s+(?:role|post|position|vacancy|job))\b|"
    r"(?:offer|provide|support|issue|grant|arrange)\s+(?:(?:a\s+|an\s+|any\s+|uk\s+|work\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|visa\s+){0,4}(?:visas?|sponsorship|cos|certificates?\s+of\s+sponsorship)\b|"
    r"(?:overseas|international|non[-\s]?uk|visa[-\s]?requiring)\s+(?:applicants?|candidates?|hires?|workers?|staff|individuals?|residents?|nationals?|citizens?)\b))",
    re.IGNORECASE,
)
_WE_CANNOT_BARE_VERB_RE = re.compile(
    r"^\s+(?:do\s+so|sponsor|(?:offer|provide|support|issue|grant|arrange)(?:\s+(?:this|it))?)(?=\s|$|[.!,;:–—()|/•·\]-])",
    re.IGNORECASE,
)


def _matches_we_cannot_refusal(text: str) -> bool:
    pm = _WE_CANNOT_PREFIX_RE.search(text)
    if not pm:
        return False
    after = text[pm.end():]
    if _WE_CANNOT_EXPLICIT_VISA_RE.search(after):
        return True
    vm = _WE_CANNOT_BARE_VERB_RE.search(after)
    return _matches_role_time_reason_tail(after[vm.end():] if vm else after)


_HR_RESPONSE_DISCLAIMER_SRC = (
    r"(?:all\s+(?:applicants?|candidates?|submissions?|applications?)|every\s+(?:applicant|candidate|application))\s+"
    r"(?:will|can|may|are\s+able\s+to)\s+(?:receive\s+(?:a\s+)?(?:response|reply|feedback)|be\s+(?:contacted|shortlisted|notified)|hear\s+back)\b"
)

_LEADIN_NOT_REFUSAL_RE = re.compile(
    rf"^not\b(?!\s+(?:only|just|merely|simply|a\s+problem|an\s+issue|a\s+barrier|required|needed|necessary|{_HR_RESPONSE_DISCLAIMER_SRC})\b)",
    re.IGNORECASE,
)

_KV_NEG_NONE_RE = re.compile(
    r"^none(?:\s+(?:whatsoever|at\s+(?:this\s+time|present|the\s+moment)|currently|presently|right\s+now|"
    r"available|offered|provided|for\s+(?:this|the)\s+(?:role|post|position|vacancy|job))\b|\s*(?=$|[.!,;–—()|/•·\]-]))",
    re.IGNORECASE,
)

_KV_NO_STD_EXEMPT_SRC = (
    r",?\s+(?:cost|costs|fee|fees|charge|charges|problem|issue|obligation|need\s+to\s+worry)\b"
)
_KV_NO_STD_EXEMPT_RE = re.compile(rf"^{_KV_NO_STD_EXEMPT_SRC}", re.IGNORECASE)

_KV_NO_STD_EXEMPT_AFTER_PUNCT_SRC = (
    r"\s+(?:cost|costs|fee|fees|charge|charges|problem|issue|obligation|need\s+to\s+worry)\b"
)

_NATIONALITY_ONLY_SRC = (
    r"\b(?:uk[-\s]+(?:only|applicants?\s+only|residents?\s+only|citizens?\s+only|nationals?\s+only|based(?:\s+(?:applicants?|candidates?|residents?|workers?|staff|nationals?|citizens?))?\s+only|work\s+permits?\s+(?:only|required|needed|mandatory|essential))|"
    r"british\s+(?:only|applicants?\s+only|residents?\s+only|citizens?\s+only|nationals?\s+only|passports?\s+(?:only|required|needed|mandatory|essential))|"
    r"must\s+be\s+(?:a\s+)?(?:uk|british)\s+(?:citizen|national|resident)s?)\b"
)
_NEGATED_UK_BE_OBJ_SRC = (
    r"(?:(?:a\s+)?(?:uk|british)\s+(?:citizen|national|resident|passport\s+holder)s?|(?:british|irish))\b"
)
_NEGATED_UK_HAVE_OBJ_SRC = (
    r"(?:(?:(?:a|an)\s+)?(?:(?:valid|current|full|existing)\s+)?(?:uk|british)\s+(?:passport|work\s+permit)s?\b|"
    r"(?:a\s+|the\s+|valid\s+|full\s+|current\s+|existing\s+)?right\s+to\s+work\b)"
)
_NEGATED_UK_VERB_OBJ_SRC = rf"(?:be\s+{_NEGATED_UK_BE_OBJ_SRC}|(?:have|hold|possess)\s+{_NEGATED_UK_HAVE_OBJ_SRC})"
_NEGATED_UK_RESTRICTION_RE = re.compile(
    rf"^\s*(?:(?:this|the)(?:\s+(?:role|post|position|vacancy|job|opportunity))?\s+is\s+not\s+(?:a\s+uk[-\s]+only\b|only\s+(?:open\s+to|for)\s+(?:uk|british)\b|(?:limited|restricted)\s+to\s+(?:uk|british)\b)|(?:we|applications?)\s+(?:are|is)\s+not\s+(?:limited|restricted)\s+to\s+(?:uk|british)\b|no\s+requirement\s+that\s+(?:you|applicants?|candidates?)\s+(?:must\s+)?be\s+(?:a\s+)?(?:uk|british)\b|(?:you|applicants?|candidates?)\s+(?:(?:do|does)\s+not|don't|doesn't)\s+(?:need|have)\s+to\s+(?:already\s+)?{_NEGATED_UK_VERB_OBJ_SRC}|(?:you|applicants?|candidates?)\s+need\s+not\s+(?:already\s+)?{_NEGATED_UK_VERB_OBJ_SRC}|there\s+is\s+no\s+need\s+(?:for\s+(?:you|applicants?|candidates?)\s+)?to\s+(?:already\s+)?{_NEGATED_UK_VERB_OBJ_SRC})",
    re.IGNORECASE,
)
_SCOPED_CLEARANCE_ROLE_HARMLESS_RE = re.compile(
    r"^\s*(?:for\s+|(?:some|certain|selected)\s+)(?:sc[-\s]?cleared|dv[-\s]?cleared|security[-\s]?cleared|defence)\s+(?:[a-z0-9-]+\s+){0,2}(?:roles?|posts?|positions?)\b",
    re.IGNORECASE,
)
_LOCAL_HARMLESS_GOVERNOR_RE = re.compile(
    r"^\s*(?:your\s+(?:referees?|guarantors?)\s+must\s+(?:be\s+(?:a\s+)?(?:uk|british)\s+(?:citizen|national|resident)s?\b|be\s+(?:based|living|residing|located)\s+in\s+the\s+(?:uk|united\s+kingdom)\b)|relocation\s+support\s*(?:\(\s*uk[-\s]+only\s*\)|[:–—-]\s*(?:uk[-\s]+only|uk[-\s]+residents?\s+only)\b|(?:is\s+)?(?:for\s+)?(?:uk[-\s]+only|uk[-\s]+residents?\s+only)\b)|(?:the\s+)?cycle\s+to\s+work(?:\s+scheme)?\s*(?:[:–—-]\s*(?:uk[-\s]+(?:residents?|employees?|staff|based\s+staff)\s+only|uk[-\s]+only)\b|(?:is\s+)?(?:available\s+to\s+|for\s+)?(?:uk[-\s]+(?:residents?|employees?|staff|based\s+staff)\s+only|uk[-\s]+only)\b)|company\s+car\s*(?:\(\s*uk[-\s]+only\s*\)|[:–—-]\s*uk[-\s]+only\b|(?:is\s+)?(?:for\s+)?uk[-\s]+only\b)|travel\s*(?:\(\s*uk[-\s]+only\s*\)|[:–—-]\s*(?:within\s+the\s+)?uk[-\s]+only\b|(?:is\s+)?(?:within\s+the\s+)?uk[-\s]+only\b)|location\s*:\s*(?:uk[-\s]+only\s*\.?$|(?:remote|hybrid|on[-\s]?site|uk|[a-z][a-z\s,/&-]{0,30})\s*\(\s*uk[-\s]+only\s*\)\s*\.?$)|remote(?:\s+working)?\s*[\(-]\s*uk[-\s]+only\b|(?:uk\s+work\s+permits?|british\s+passports?)\s+required\b[^.;\n]{0,45}\b(?:are\s+paid\s+for\s+by\s+us|are\s+covered\s+by\s+us|we\s+(?:pay|cover|fund|reimburse))\b|(?:(?:this|the)\s+(?:role|post|position)\s+is\s+)?uk[-\s]+only\s*,?\s*(?:with\s+)?no\s+(?:overseas|international)\s+travel\b|(?:(?:this|it)\s+is\s+a\s+)?uk[-\s]+based\s+(?:role|office|team|position)\s+only\b)",
    re.IGNORECASE,
)
_HARMLESS_OVERSEAS_OBJECT_RE = re.compile(
    r"^\s+(?:(?:remote\s+)?work(?:ing)?|(?:remote\s+)?home[-\s]?work(?:ing)?|remote\s+workers?|travel(?:ling|ing)?|relocation(?:\s+(?:packages?|support|assistance))?|assignments?|secondments?|contractors?|agencies|freelancers?|vendors?|suppliers?)\b",
    re.IGNORECASE,
)
_CHAINED_HARMLESS_OVERSEAS_OBJECT_RE = re.compile(
    r"^\s*(?:,\s*(?:and|or)?|\/|\band\b|\bor\b)\s*(?:(?:overseas|international)\s+)?(?:(?:remote\s+)?work(?:ing)?|(?:remote\s+)?home[-\s]?work(?:ing)?|remote\s+workers?|travel(?:ling|ing)?|relocation(?:\s+(?:packages?|support|assistance))?|assignments?|secondments?|contractors?|agencies|freelancers?|vendors?|suppliers?)\b",
    re.IGNORECASE,
)
_COORDINATED_OVERSEAS_PERSON_TAIL_RE = re.compile(
    r"^\s*(?:,\s*(?:and|or)?|\/|\band\b|\bor\b)\s*(?:(?:overseas|international)\s+)?(?:applicants?|candidates?|remote\s+candidates?|nationals?|citizens?|hires?|students?|graduates?|postgraduates?|individuals?|people|entrants?|talent|workers?|staff|employees?|personnel|jobseekers?|job\s+seekers?|professionals?|practitioners?|specialists?|consultants?|recruits?|trainees?|apprentices?|fellows?|interns?|sponsorship|visa\s+holders?|work\s+permit\s+holders?|working\s+visa\s+holders?|nurses?|doctors?|midwives|midwife|carers?|care\s+workers?|clinicians?|physicians?|surgeons?|pharmacists?|dentists?|therapists?|teachers?|lecturers?|tutors?|engineers?|developers?|programmers?|architects?|scientists?|researchers?|analysts?|accountants?|auditors?|lawyers?|solicitors?|managers?|directors?|officers?|assistants?|technicians?|chefs?|drivers?)\b",
    re.IGNORECASE,
)
_UK_OR_IRISH_SRC = (
    r"(?:(?:uk|british)(?:(?:\s+and\s*\/\s*or\s+|\s+(?:or|and|&)\s+|\s*\/\s*)irish)?|irish(?:\s+and\s*\/\s*or\s+|\s+(?:or|and|&)\s+|\s*\/\s*)(?:uk|british))"
)
_OVERSEAS_APPLICANT_NOUN_SRC = (
    r"(?:overseas|international)(?:\s+(?:applicants?|candidates?|remote\s+candidates?|nationals?|citizens?|hires?|students?|graduates?|postgraduates?|individuals?|people|entrants?|talent|workers?|staff|employees?|personnel|jobseekers?|job\s+seekers?|professionals?|practitioners?|specialists?|consultants?|recruits?|trainees?|apprentices?|fellows?|interns?|sponsorship|visa\s+holders?|work\s+permit\s+holders?|working\s+visa\s+holders?|nurses?|doctors?|midwives|midwife|carers?|care\s+workers?|clinicians?|physicians?|surgeons?|pharmacists?|dentists?|therapists?|teachers?|lecturers?|tutors?|engineers?|developers?|programmers?|architects?|scientists?|researchers?|analysts?|accountants?|auditors?|lawyers?|solicitors?|managers?|directors?|officers?|assistants?|technicians?|chefs?|drivers?)\b|(?=\s*(?:[,.;:!?)—–-]|$)))"
)
_OVERSEAS_APPLICANT_OR_PERSON_AFTER_RE = re.compile(
    r"^(?:\s*(?:[,.;:!?)—–-]|$)|\s+(?:applicants?|candidates?|remote\s+candidates?|nationals?|citizens?|hires?|students?|graduates?|postgraduates?|individuals?|people|entrants?|talent|workers?|staff|employees?|personnel|jobseekers?|job\s+seekers?|professionals?|practitioners?|specialists?|consultants?|recruits?|trainees?|apprentices?|fellows?|interns?|sponsorship|visa\s+holders?|work\s+permit\s+holders?|working\s+visa\s+holders?|nurses?|doctors?|midwives|midwife|carers?|care\s+workers?|clinicians?|physicians?|surgeons?|pharmacists?|dentists?|therapists?|teachers?|lecturers?|tutors?|engineers?|developers?|programmers?|architects?|scientists?|researchers?|analysts?|accountants?|auditors?|lawyers?|solicitors?|managers?|directors?|officers?|assistants?|technicians?|chefs?|drivers?)\b)",
    re.IGNORECASE,
)
_ANY_NOT_OPEN_OVERSEAS_RE = re.compile(
    r"\b(?:not(?:\s+(?:currently|presently|usually|normally))?|(?:isn't|aren't|won't\s+be)(?:\s+(?:currently|presently))?)\s+(?:open|available)\s+to\s+(?:overseas|international)\b",
    re.IGNORECASE,
)
_DIRECT_OVERSEAS_EXCLUSION_RE = re.compile(
    r"\b(?:(?:not(?:\s+(?:currently|presently|usually|normally))?|(?:isn't|aren't|won't\s+be)(?:\s+(?:currently|presently))?)\s+(?:open|available)\s+to\s+(?:(?:applicants?|candidates?|people|individuals?|workers?|staff|nurses?|doctors?|teachers?|engineers?|students?|graduates?|professionals?|consultants?)\s+(?:from\s+|based\s+)?(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom))|foreign\s+(?:nationals?|citizens?|applicants?|candidates?|workers?)|non[-\s]?uk\s+(?:nationals?|citizens?|applicants?|candidates?|residents?|workers?)|(?:graduate|psw|post[-\s]?study\s+work|student|skilled\s+worker)\s+visa\s+holders?)|(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|are\s+(?:unable|not\s+able)\s+to|unable\s+to)\s+(?:accept|consider|entertain|process|progress|hire|recruit|employ)\s+(?:applications?\s+from\s+)?(?:(?:overseas|international|non[-\s]?uk|foreign)\s+(?:applications?|applicants?|candidates?|nationals?|citizens?|workers?|staff|employees?|students?|graduates?|individuals?|people|visa\s+holders?|nurses?|doctors?|teachers?|engineers?|carers?|professionals?|consultants?)\b|(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom))(?=\s*(?:[,.;:!?)—–-]|(?:for|at|currently|presently|unfortunately|regrettably|sadly)\b|$))|(?:applications?|applicants?|candidates?)\s+(?:from\s+|based\s+)?(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom))(?=\s*(?:[,.;:!?)—–-]|(?:for|at|currently|presently|unfortunately|regrettably|sadly)\b|$)))|(?:(?:are|is)\s+not|'re\s+not)\s+(?:accepting|considering|entertaining|hiring|recruiting)\s+(?:applications?\s+from\s+)?(?:(?:overseas|international|non[-\s]?uk|foreign)\s+(?:applications?|applicants?|candidates?|nationals?|citizens?|workers?|staff|employees?|students?|graduates?|individuals?|people|visa\s+holders?|nurses?|doctors?|teachers?|engineers?|carers?|professionals?|consultants?)\b|(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom))(?=\s*(?:[,.;:!?)—–-]|(?:for|at|currently|presently|unfortunately|regrettably|sadly)\b|$))|(?:applications?|applicants?|candidates?)\s+(?:from\s+|based\s+)?(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom))(?=\s*(?:[,.;:!?)—–-]|(?:for|at|currently|presently|unfortunately|regrettably|sadly)\b|$)))|(?:(?:overseas|international|non[-\s]?uk|foreign)\s+(?:applications?|applicants?|candidates?|nationals?|citizens?|workers?|staff|employees?|students?|graduates?|individuals?|people|nurses?|doctors?|teachers?|engineers?|carers?|professionals?|consultants?)|(?:graduate|psw|post[-\s]?study\s+work|student|skilled\s+worker)\s+visa\s+holders?|(?:applications?|applicants?|candidates?)\s+(?:from\s+|based\s+)?(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom)))\b[^,.;:\n]{0,35}\b(?:need\s+not\s+apply|(?:do\s+not|don't|cannot|can\s+not|can't|will\s+not|won't)\s+apply|(?:(?:are|is)\s+not|(?:will\s+not|won't|cannot|can\s+not|can't)\s+be)\s+(?:eligible|considered|accepted|shortlisted|progressed|hired|recruited|employed))\b|(?:overseas|international|non[-\s]?uk)\b[^.;:\n]{0,25},\s*need\s+not\s+apply\b)|(?:^|[.;:!?—–(\[]\s*)(?:(?:sorry|unfortunately|regrettably|regretfully|sadly|please\s+note),?\s+)?no\s+(?:(?:overseas|international|non[-\s]?uk)\s+(?:applicants?|candidates?|applications?)|applications?\s+from\s+(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom)))(?:\s*,?\s*(?:please|sorry))?(?=\s*(?:[,.;:!?)—–-]|(?:for|at|currently|presently|unfortunately|regrettably|sadly)\b|(?:,\s*(?:and|or)?|\/|\band\b|\bor\b)\s*(?:no\s+)?(?:(?:recruitment|employment|staffing|executive\s+search)\s+(?:agenc(?:y|ies)|consultants?|firms?)|agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies))\b|$))",
    re.IGNORECASE,
)

_OVERSEAS_RTW_OR_NATIONALITY_CONDITION_RE = re.compile(
    r"\b(?:right\s+to\s+work|work\s+permits?|(?:uk|british|irish)\s+(?:passports?|citizens?|nationals?|applicants?|candidates?|residents?)|british\s+only|uk\s+only|settled\s+status|pre[-\s]?settled|indefinite\s+leave|ilr|existing\s+(?:uk\s+)?visas?|valid\s+(?:uk\s+)?visas?|already\s+(?:living|residing|based|working|in)\s+the\s+uk|non[-\s]?uk\s+(?:residents?|citizens?|nationals?|applicants?|candidates?)|foreign\s+(?:nationals?|citizens?))\b",
    re.IGNORECASE,
)
_OVERSEAS_CONDITIONAL_BEFORE_RE = re.compile(
    r"\b(?:without|with\s+no|unless|until|if|where|when|except|lacking|prior\s+to|before|must|failing|only\s+if|provided\s+that|subject\s+to|after\s+the\s+closing)\b",
    re.IGNORECASE,
)
_OVERSEAS_CONDITIONAL_INSIDE_RE = re.compile(
    r"\b(?:without|with\s+no|unless|until|except|lacking|who\s+(?:do\s+not|don't|have\s+not|haven't|lack|fail|are\s+not|aren't)|failing\s+to|prior\s+to|before\s+(?:obtaining|passing|gaining|achieving|completing|receiving|holding)|must\s+(?:hold|have|pass|possess)|or\s+they)\b",
    re.IGNORECASE,
)
_OVERSEAS_STRICT_OTHER_DISQUALIFIER_RE = re.compile(
    r"\b(?:other|another|different|separate|some|most|certain|selected)\b",
    re.IGNORECASE,
)
_OVERSEAS_OTHER_ROLE_DISQUALIFIER_RE = re.compile(
    r"\b(?:other|another|different|separate|some|most|certain|selected|internship|internships|apprenticeship|apprenticeships|placement|placements|programme|program|scheme|cohort|intake|glasgow|edinburgh|manchester|birmingham|leeds|bristol|cardiff|belfast|liverpool|sheffield|cambridge|oxford|newcastle|nottingham|brighton|reading|scotland|wales|northern\s+ireland|regional|us|usa|american|eu|european|global|international|overseas|dubai|singapore|australia|canada|india|germany|france|ireland|dublin|new\s+york|paris|berlin|amsterdam)\b",
    re.IGNORECASE,
)
_OVERSEAS_PLAIN_AFTER_RE = re.compile(
    r"^(?:[,.;:!?—–)-]*|(?:[,;\s]*(?:for\s+(?:(?:this|these)\s+(?:[a-z0-9&/'-]+\s+){0,4}(?:roles?|posts?|positions?|vacanc(?:y|ies)|jobs?|opportunit(?:y|ies)|employment|appointments?|contracts?|sponsorship|visas?)(?:\s+in\s+[a-z][a-z\s-]{1,25})?|the\s+(?:roles?|posts?|positions?|vacanc(?:y|ies)|jobs?|opportunit(?:y|ies)|employment|appointments?)|employment|consideration|shortlisting|interview|apply(?:ing)?|sponsorship)|(?:,\s*(?:and|or)?|\/|\band\b|\bor\b)\s*(?:no\s+)?(?:(?:recruitment|employment|staffing|executive\s+search)\s+(?:agenc(?:y|ies)|consultants?|firms?)|agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies))|as\s+(?:a\s+)?(?:risk|barrier|disadvantage)\b[^.;\n]{0,60}|at\s+(?:this\s+time|present|the\s+moment)|currently|presently|right\s+now|under\s+any\s+circumstances|unfortunately|regrettably|regretfully|sadly|sorry|please)){1,3}[,.;:!?—–)-]*)$",
    re.IGNORECASE,
)
_RECOGNISED_HARMLESS_OVERSEAS_QUALIFIER_RE = re.compile(
    r"(?:\b(?:without|with\s+no|lacking|unless|until|who\s+(?:do\s+not|don't|have\s+not|haven't|lack|fail)|must\s+(?:hold|have|pass|possess))\b[^.;\n]{0,55}\b(?:nmc|gmc|hcpc|gdc|gphc|pin|cbt|osce|ielts|oet|plab|mrcp|frcs|english\s+(?:language\s+)?(?:test|exam|proficiency|qualification)|professional\s+registration|uk\s+registration|driving\s+licen[cs]e|dbs)\b|\b(?:through|via|from)\s+(?:recruitment\s+|employment\s+|staffing\s+)?(?:agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies)|intermediaries)\b|\b(?:after\s+the\s+closing\s+date|from\s+(?:countries\s+on\s+the\s+)?who\s+red\s+list)\b)",
    re.IGNORECASE,
)
_HARMLESS_OVERSEAS_PERK_ITEM_SRC = (
    r"(?:(?:the|a|an|our|any|free)\s+)?(?:£\d[\d,.]*k?\s+)?(?:relocation(?:\s+(?:support|package|assistance|allowance|bonus|expenses?|costs?))?|"
    r"welcome\s+bonus|sign[-\s]?on\s+bonus|joining\s+bonus|bonus(?:\s+scheme)?|cycle\s+to\s+work(?:\s+scheme)?|"
    r"pension(?:\s+scheme)?|car\s+allowance|company\s+car|season\s+ticket(?:\s+loan)?|gym\s+membership|"
    r"healthcare|private\s+medical|staff\s+discount|employee\s+discount|accommodation(?:\s+(?:support|allowance|assistance))?|"
    r"bursary|grant|allowance|stipend|parking|expenses?)"
)
_RECOGNISED_HARMLESS_OVERSEAS_PERK_TAIL_RE = re.compile(
    rf"^\s*(?:for|to\s+(?:receive|claim|access))\s+{_HARMLESS_OVERSEAS_PERK_ITEM_SRC}(?:\s*(?:,\s*(?:and|or)?|\band\b|\bor\b|&)\s*(?:(?:for|to\s+(?:receive|claim|access))\s+)?{_HARMLESS_OVERSEAS_PERK_ITEM_SRC}){{0,2}}\s*[,.;:!?—–)-]*$",
    re.IGNORECASE,
)


_OVERSEAS_BEFORE_CLAUSE_BREAK_RE = re.compile(r"(?:[;—–]|,\s*and\b|\b(?:but|however|yet|(?:al)?though)\b)", re.IGNORECASE)
_OVERSEAS_AFTER_CLAUSE_BREAK_RE = re.compile(r"(?:[;—–]|,\s*and\b|\b(?:but|however|yet|(?:al)?though)\b)", re.IGNORECASE)
_OVERSEAS_NOT_OPEN_MATCH_RE = re.compile(
    r"^(?:not(?:\s+(?:currently|presently|usually|normally))?|(?:isn't|aren't|won't\s+be)(?:\s+(?:currently|presently))?)\s+(?:open|available)\s+to\b",
    re.IGNORECASE,
)
_OVERSEAS_ANAPHORIC_NOT_OPEN_START_RE = re.compile(
    r"^(?:(?:however|but|yet|(?:al)?though|unfortunately|regrettably|regretfully|sadly|sorry|currently|presently|also|therefore|please\s+note(?:\s+that)?),?\s+){0,2}(?:(?:it|this|they|these)\s+)?(?:(?:is|are|will\s+be|can\s+be)\s+)?(?:(?:unfortunately|regrettably|regretfully|sadly|sorry|currently|presently|therefore),?\s+)?(?:not(?:\s+(?:currently|presently|usually|normally))?|(?:isn't|aren't|won't\s+be)(?:\s+(?:currently|presently))?)\s+(?:open|available)\s+to\b",
    re.IGNORECASE,
)
_OVERSEAS_SUBJECT_COPULA_END_RE = re.compile(
    r"\s+(?:is|are|will\s+be|can\s+be)(?:\s+(?:currently|presently|unfortunately|regrettably|regretfully|sadly|therefore|also))?$",
    re.IGNORECASE,
)
_OVERSEAS_BARE_ANAPHORIC_BEFORE_RE = re.compile(
    r"^(?:(?:however|but|yet|(?:al)?though|unfortunately|regrettably|regretfully|sadly|sorry|currently|presently|also|therefore|please\s+note(?:\s+that)?),?\s+){0,2}(?:(?:it|this|they|these)\s*)?(?:is|are|will\s+be|can\s+be)?(?:\s+(?:currently|presently|unfortunately|regrettably|regretfully|sadly|therefore|also))?$",
    re.IGNORECASE,
)
_OVERSEAS_TRAILING_ADVERB_RE = re.compile(
    r"(?:^|[\s,:—–|/*•…-]+)(?:unfortunately|regrettably|regretfully|sadly|sorry|currently|presently|therefore|also|please\s+note(?:\s+that)?|at\s+(?:this\s+time|present|the\s+moment))[\s,:]*$",
    re.IGNORECASE,
)
_OVERSEAS_TRAILING_SEP_RE = re.compile(r"[:—–(\[,|/*•…-]+$")
_OVERSEAS_COORDINATED_PREDICATE_END_RE = re.compile(
    r"\s+(?:is|are|will\s+be|can\s+be)\b[^.;]{1,90}\s+and$",
    re.IGNORECASE,
)
_OVERSEAS_SUBJECT_LEADING_OPENER_RE = re.compile(
    r"^(?:(?:unfortunately|regrettably|regretfully|sadly|sorry|also|therefore|please\s+note(?:\s+that)?|note\s+that|nb|important|however|but|yet|(?:al)?though|and|plus|with|includes?|including|we\s+(?:also\s+)?(?:offer|provide|include|give))\b(?:\s*[,:—–-]\s*|\s+)|£\d[\d,.]*k?\s+)+",
    re.IGNORECASE,
)
_THIS_ROLE_OR_SPONSORSHIP_SUBJECT_RE = re.compile(
    r"^(?:(?:this|the|these)\s+(?!other\b)(?:[a-z0-9&/'-]+\s+){0,5}(?:roles?|posts?|positions?|vacanc(?:y|ies)|jobs?|opportunit(?:y|ies)|employment|appointments?|contracts?)(?:\s+(?:itself|in\s+[a-z][a-z\s-]{1,25}))?|(?:role|post|position|vacancy|job|opportunity|roles|posts|positions|vacancies|jobs)|our\s+(?:role|post|position|vacancy|job|opportunity)|(?:the|our)\s+(?:company|employer|trust|organisation|organization|business|firm|team|university|council|service|practice|hospital|clinic|agency|group)|(?:eligibility|who\s+(?:can|should|may)\s+apply(?:\s+for\s+(?:this|the)\s+(?:[a-z0-9&/'-]+\s+){0,4}(?:roles?|posts?|positions?|vacanc(?:y|ies)|jobs?|opportunit(?:y|ies)))?|how\s+to\s+apply|can\s+(?:we|you)\s+sponsor|requirements?|(?:candidate|applicant)\s+(?:eligibility|requirements?)|application\s+(?:criteria|eligibility|requirements?)|visa\s+(?:&|and)\s+sponsorship|sponsorship\s+(?:&|and)\s+visa)|applications?(?:\s+for\s+(?:this|the|these)\s+(?:[a-z0-9&/'-]+\s+){0,3}(?:roles?|posts?|positions?|vacanc(?:y|ies)|jobs?))?|it|this|these|they|we|candidates?|applicants?|(?:(?:full|uk|work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|visa)\s+){0,3}(?:sponsorship|visas?|certificates?\s+of\s+sponsorship))$",
    re.IGNORECASE,
)
_OVERSEAS_VERB_SUBJECT_MATCH_RE = re.compile(
    r"^(?:(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|are\s+(?:unable|not\s+able)\s+to|unable\s+to)\s+(?:accept|consider|entertain|process|progress|hire|recruit|employ)\b|(?:(?:are|is)\s+not|'re\s+not)\s+(?:accepting|considering|entertaining|hiring|recruiting)\b)",
    re.IGNORECASE,
)
_OVERSEAS_REASON_PREFIX_RE = re.compile(
    r"^(?:(?:due\s+to|because\s+of|owing\s+to|following|under|in\s+line\s+with|in\s+accordance\s+with|per|as\s+per)\b|for\s+(?:immigration|legal|compliance|regulatory|security|vetting|licensing|home\s+office|ukvi|visa|sponsorship|contractual|operational|funding|payroll|tax)\s+(?:reasons?|purposes?|requirements?|rules?|regulations?|compliance|grounds?)\b|at\s+(?:this\s+time|present|the\s+moment)\b)",
    re.IGNORECASE,
)
_OVERSEAS_SCOPE_PREP_PREFIX_RE = re.compile(
    r"^(?:for|on|in|regarding|with\s+regard\s+to|in\s+respect\s+of|concerning|re:?)\s+",
    re.IGNORECASE,
)
_OVERSEAS_TRAILING_EMPLOYER_SUBJ_RE = re.compile(
    r"[,:]\s*(?:(?:unfortunately|regrettably|regretfully|sadly|currently|presently),?\s+)?(?:we|(?:the|our)\s+(?:company|employer|trust|organisation|organization|business|firm|team|university|council|service))$",
    re.IGNORECASE,
)
_OVERSEAS_CONTRASTIVE_BREAK_RE = re.compile(r"(?:[;—–]|\b(?:but|however|yet|(?:al)?though)\b)", re.IGNORECASE)
_LEADING_MATCH_SCOPE_DELIM_RE = re.compile(r"^\s*([;:—–])")
_TRAILING_COLON_RE = re.compile(r":\s*$")
_UPPER_NOT_OPEN_START_RE = re.compile(r"^Not\s+(?:currently\s+|presently\s+)?(?:open|available)\s+to\b")
_META_PERIOD_ABBREV_END_RE = re.compile(r"\bp\.[amw]\.\s*$", re.IGNORECASE)
_WORKING_ARRANGEMENT_SUBJECT_RE = re.compile(
    r"^(?:(?:the|a|an|our|any)\s+)?(?:(?:hybrid|remote|flexible|home|on[-\s]?site)\s+working|working\s+from\s+home)\.?$",
    re.IGNORECASE,
)
_EXTRA_HARMLESS_OVERSEAS_SUBJECT_RE = re.compile(
    r"^(?:(?:the|a|an|our|any|free)\s+)?(?:welcome\s+bonus|sign[-\s]?on\s+bonus|joining\s+bonus|golden\s+hello|part[-\s]?time\s+hours?|flexible\s+hours?|overtime|shift\s+enhancements?|staff\s+discount|employee\s+discount|accommodation(?:\s+(?:support|allowance|assistance))?|car\s+scheme|refer[-\s]?a[-\s]?friend(?:\s+(?:scheme|bonus|reward))?|referral\s+(?:scheme|bonus|reward)|reward|bursary|grant|stipend|expenses?|travel\s+expenses?|relocation\s+expenses?)\.?$",
    re.IGNORECASE,
)
_NON_SUBJECT_METADATA_SEG_RE = re.compile(
    r"^(?:£\d[\d,.]*k?(?:\s*(?:[-–—]|to)\s*£?\d[\d,.]*k?)?(?:\s*(?:p\.?a\.?|p\.?w\.?|p\.?m\.?|per\s+(?:annum|year|month|week|day|hour)|a\s+(?:year|month|week)|/(?:yr|mo|wk|hr)|basic|salary|ote))?(?:\s*(?:\+|plus)\s*(?:bonus|commission|ote|benefits|pension))?|\+\s*(?:bonus|commission|ote|benefits|pension|allowance)|\d+(?:\.\d+)?\s*(?:hours?|hrs?|days?|weeks?|months?|years?)(?:\s*(?:per\s+week|a\s+week|pw|/wk))?|(?:uk[-\s]?based|full[-\s]?time|part[-\s]?time|permanent|fixed[-\s]?term|temporary|contract|hybrid|remote|on[-\s]?site|london|manchester|birmingham|leeds|bristol|edinburgh|glasgow|cardiff|belfast|cambridge|oxford|reading|sheffield|liverpool|newcastle|nottingham|brighton|york|salary|competitive\s+salary)(?:\s+(?:permanent|fixed[-\s]?term|temporary|full[-\s]?time|part[-\s]?time|uk[-\s]?based|role|post|position|contract|basis|only)){0,3})\.?$",
    re.IGNORECASE,
)
_OVERSEAS_HARMLESS_AFTER_ADV_RE = re.compile(
    r"^(?:less\s+favo(?:u)?rably|unfavo(?:u)?rably|unfairly|any\s+(?:less|differently)|differently|adversely|at\s+a\s+disadvantage)\b",
    re.IGNORECASE,
)
_OVERSEAS_HARMLESS_AFTER_NOUN_COMP_RE = re.compile(
    r"^(?:as\s+(?:a\s+)?(?:risk|barrier|disadvantage)|a\s+(?:risk|barrier|disadvantage))\b",
    re.IGNORECASE,
)
_OVERSEAS_NEUTRAL_EVAL_VERB_END_RE = re.compile(r"\b(?:considered|viewed|treated|seen|regarded)\s*$", re.IGNORECASE)
_KNOWN_BRITISH_PROPER_NOUN_AFTER_SRC = (
    r"(?:sign\s+language|council|gas|telecom|airways|rail|standards?|heart|red\s+cross|psychological|medical|dental|veterinary|pharmacopoeia|association|society|institute|academy|board|museum|library|forces|army|navy|cycling|gymnastics|swimming|athletics|rowing|safety|chambers?)\b"
)
_BARE_BRITISH_OR_IRISH_CLAUSE_END_SRC = (
    rf"(?:british|irish)(?!\s+{_KNOWN_BRITISH_PROPER_NOUN_AFTER_SRC})(?=\s*(?:$|[,.;:!?)—–\/(-]|\b(?:or|and|to|for|due|because|under|by|in|at|as|when|if|on|with|from|living|based|residing|only|citizens?|nationals?|residents?|passport|applicants?|candidates?)\b))"
)
_AMBIGUOUS_MUST_BE_BRITISH_NOUN_RE = re.compile(
    rf"\b(?:must|need\s+to)\s+be\s+(?:british|irish)\s+(?!{_KNOWN_BRITISH_PROPER_NOUN_AFTER_SRC})[a-z]",
    re.IGNORECASE,
)
_WHOLE_ADVERT_EXCLUSION_PREFILTER_RE = re.compile(
    r"\b(?:uk|united\s+kingdom|british|irish|overseas|international|foreign|abroad|non[-\s]?uk|citizens?|nationals?|nationality|subjects?|residents?|passports?|right\s+to\s+work|visa\s+holders?)\b",
    re.IGNORECASE,
)
_PURPOSE_CLAUSE_VERBS_SRC = (
    r"(?:(?:in\s+order\s+)?to\s+(?:qualify\s+for|be\s+eligible\s+for|receive|claim|access|get|obtain|join|enter|participate\s+in|use|benefit\s+from|take\s+part\s+in|apply\s+for)|for)"
)
_TRAILING_PURPOSE_CLAUSE_RE = re.compile(rf"^{_PURPOSE_CLAUSE_VERBS_SRC}\s+(.+)$", re.IGNORECASE)
_AFTER_PURPOSE_CLAUSE_RE = re.compile(rf"^\s*,?\s*{_PURPOSE_CLAUSE_VERBS_SRC}\s+([^.;!\n]+?)\s*[.!?]*$", re.IGNORECASE)
_PURPOSE_ROLE_OR_REASON_NOUN_RE = re.compile(
    r"\b(?:roles?|positions?|jobs?|opportunit(?:y|ies)|work|working|tasks?|duties|operations?|administration|admin|investigation|funding|reasons?|purposes?|grounds?|compliance|security|vetting|clearance|project|projects|delivery|team|teams|department|departments|unit|units|division|divisions|service|services|practice|employment|appointment|appointments|contract|contracts|client|clients|customer|customers|programme|program|intake|cohort|years?|months?|weeks?|days?)\b",
    re.IGNORECASE,
)
_RESTRICTION_LABEL_PREFIX_RE = re.compile(
    r"^(?:residency|residence|nationality|citizenship|passport|security(?:\s+(?:clearance|vetting|requirements?))?|vetting|clearance|right\s+to\s+work|visa(?:\s+(?:&|and)\s+sponsorship)?|sponsorship(?:\s+(?:&|and)\s+visa)?|location|work\s+authori[sz]ation|eligibility|requirements?)$",
    re.IGNORECASE,
)
_FOR_EXPLICIT_ROLE_OPENER_RE = re.compile(
    r"^\s*(?:\(\s*for\s+(?:this|the|all|our|uk)\s+[^)]{1,30}\)\s*|(?:for|in)\s+(?:(?:this|the|all|our)\s+(?:[a-z0-9&/'-]+\s+){0,3}(?:roles?|posts?|positions?|vacancies|jobs?|opportunities)|uk[-\s]?based\s+(?:roles?|posts?|positions?)|security\s+reasons)\b|(?:residency|residence|nationality|citizenship|passport|security(?:\s+(?:clearance|vetting|requirements?))?|clearance|vetting|eligibility|requirements?|right\s+to\s+work|work\s+authori[sz]ation|visa(?:\s+(?:&|and)\s+sponsorship|\s+sponsorship)?|sponsorship(?:\s+(?:&|and)\s+visa)?)\s*:)",
    re.IGNORECASE,
)
_CONDITIONAL_UK_RESIDENT_LEAD_RE = re.compile(
    r"^\s*(?:if|where|when)\s+(?:you|applicants?|candidates?)\s+(?:are(?:\s+already)?|already\s+(?:live|reside|are))\s+(?:a\s+)?(?:uk|british)\s+(?:resident|citizen|national|passport\s+holder)s?\b",
    re.IGNORECASE,
)
_CONDITIONAL_TAIL_NEGATED_RE = re.compile(
    r"\b(?:(?:not|no|never)\s+(?:a\s+)?(?:uk|british|irish)[-\s]+only|(?:not|no)\s+(?:limited|restricted)\s+to)\b",
    re.IGNORECASE,
)
_CONDITIONAL_TAIL_BLANKET_EXCLUSION_RE = re.compile(
    r"\b(?:(?:sole\s+)?(?:uk|british|irish)[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|based(?:\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))?)\s+only|only\s+(?:open\s+to\s+)?(?:sole\s+)?(?:uk|british|irish)[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)|we\s+(?:(?:can|will)\s+only\s+(?:accept|consider|hire|recruit|employ)|(?:are|'re)\s+only\s+(?:able\s+to\s+(?:accept|consider|hire|recruit|employ)|accepting|considering|hiring|recruiting|employing)|only\s+(?:accept|consider|hire|recruit|employ))\s+(?:applications?\s+from\s+)?(?:sole\s+)?(?:uk|british|irish)[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))|(?:uk|british)[-\s]+only(?=\s*(?:$|[,.;:!?)—–-])))\b",
    re.IGNORECASE,
)
_HARD_ALT_OR_LIMIT_RE = re.compile(
    r"\b(?:settled(?:\s+status)?|pre[-\s]?settled|indefinite\s+leave|ilr|(?:existing|current)\s+right\s+to\s+work|already\s+(?:have|hold)\s+(?:the\s+|a\s+)?right\s+to\s+work|right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+already|to\s+work\s+immediately|(?:before|prior\s+to|when|upon|on|while)\s+(?:applying|application|your\s+interview)|(?:in\s+order\s+)?to\s+apply|at\s+(?:the\s+)?(?:time|point)\s+of\s+(?:applying|application)|without\s+(?:a\s+)?(?:visa|sponsorship)|no\s+(?:visa|sponsorship)|(?:sc|dv|security)\s+clearance|or\s+(?:irish|british|uk)(?=\s*(?:$|[,.;:!?)—–-]))|(?:uk|british|irish)\s+(?:citizens?|nationals?|passports?|residents?))\b",
    re.IGNORECASE,
)
_HARMLESS_ALT_TAIL_RE = re.compile(
    r"^\s*(?:,\s*(?:a\s+|an\s+|the\s+|other\s+|valid\s+|current\s+)?(?:brp|biometric\s+residence\s+permit|e[-\s]?visa|share\s+code)\s*)?(?:,?\s*or\s+(?:(?:be\s+)?(?:(?:willing|able|prepared|planning|happy|ready)\s+to\s+(?:relocate|move)|relocat(?:e|ing)|mov(?:e|ing)\s+to\s+the\s+(?:uk|united\s+kingdom))|(?:an?\s+)?(?:overseas|international)\s+(?:applicants?|candidates?|nurses?|doctors?|workers?|clinicians?|engineers?|professionals?|graduates?|students?|talent|hires?|staff)\b|(?:(?:have|hold|provide|show|present)\s+)?(?:(?:a|an|the|other|valid)\s+){0,2}(?:(?:proof|evidence)\s+of\s+(?:the\s+)?right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?|brp|biometric\s+residence\s+permit|e[-\s]?visa|share\s+code|national\s+id(?:entity)?\s+card)\b))\b",
    re.IGNORECASE,
)
_UNRECOGNISED_OR_ALT_TAIL_RE = re.compile(r"^\s*,?\s*or\s+[a-z]", re.IGNORECASE)
_UNRECOGNISED_TIME_TAIL_RE = re.compile(
    r"^\s+(?:by|on|at|from|upon|before|after|when|once|while|during)\s+(?!the\s+closing\s+date\b|apply(?:ing)?\b|application\b|submitting\b)[a-z]",
    re.IGNORECASE,
)
_PRE_QUESTION_DELIM_RE = re.compile(r"[;—–]|-\s+|\(|\[")
_INLINE_Q_TAIL_RE = re.compile(
    r"[,:]\s*(?:(?:any|got(?:\s+any)?|have(?:\s+you)?(?:\s+got)?|do\s+you\s+have)\s+(?:questions?|queries|enquiries|inquiries)|questions?|queries|enquiries|inquiries|interested|sounds?\s+good|keen|thoughts|ready\s+to\s+apply|want\s+to\s+(?:know\s+more|apply|find\s+out\s+more)|(?:can|could|may|will|would|do|does|did|are|is|should|must|have|has|what|when|where|who|how|why)\s+[^,:]{1,80})$",
    re.IGNORECASE,
)
_REAL_QUESTION_START_RE = re.compile(
    r"^(?:(?:can|could|may|might|will|would|shall|should|do|does|did|are|is|am|was|were|have|has|had)\s+(?!not\b|n't\b|only\b|unable\b)|(?:who|what|when|where|why|how|which|whose)\b|(?:must|need)\s+(?:i|we|you|they|he|she|applicants?|candidates?|all\s+(?:applicants?|candidates?)|one)\b|if\s+you\b[^,]{1,45},\s*(?:can|could|may|will|would|do|does|are|is|must|need)\b|for\s+(?:this|the)\s+role\s*,\s*(?:can|could|may|will|would|do|does|are|is|must|need)\b)",
    re.IGNORECASE,
)


def _extract_question_split_candidates(raw_cand: str, require_prefilter: bool = True) -> List[Tuple[str, bool]]:
    s = str(raw_cand or "").strip()
    if not s:
        return []
    if "?" not in s:
        return [(s, False)]
    out: List[Tuple[str, bool]] = []
    seen: set = set()

    def _push(txt: str, unsplit_pre_q: bool) -> None:
        t = str(txt or "").strip()
        if not t or "?" in t:
            return
        key = (unsplit_pre_q, t)
        if key in seen:
            return
        seen.add(key)
        out.append((t, unsplit_pre_q))

    q_idx = s.rfind("?")
    pre_q = s[:q_idx].strip()
    post_q = s[q_idx + 1:].strip()
    if pre_q and (not require_prefilter or _WHOLE_ADVERT_EXCLUSION_PREFILTER_RE.search(pre_q)):
        last_close_paren = pre_q.rfind(")")
        last_close_bracket = pre_q.rfind("]")
        start = 0
        has_split = False
        for m in _PRE_QUESTION_DELIM_RE.finditer(pre_q):
            tok = m.group(0)
            if tok == "(" and m.start() < last_close_paren:
                continue
            if tok == "[" and m.start() < last_close_bracket:
                continue
            if m.start() > start:
                seg = pre_q[start: m.start()].strip()
                if seg:
                    _push(seg, False)
                    has_split = True
            start = m.end()
        tail_seg = pre_q[start:].strip() if start < len(pre_q) else ""
        if tail_seg:
            tail_offset = max(0, len(tail_seg) - 160)
            qm = _INLINE_Q_TAIL_RE.search(tail_seg[tail_offset:])
            if qm and tail_offset + qm.start() > 0:
                _push(tail_seg[: tail_offset + qm.start()], False)
            elif not _REAL_QUESTION_START_RE.search(tail_seg):
                _push(tail_seg, True)
    if post_q:
        _push(post_q, False)
    return out
_UK_APPLICANTS_ONLY_SUBJ_RE = re.compile(
    r"^(?:uk|british|irish)[-\s]+(?:(?:applicants?|candidates?|residents?|citizens?|nationals?|based)\s+)?only\b",
    re.IGNORECASE,
)
_CONTRACTION_NOT_OPEN_START_RE = re.compile(r"^(?:isn't|aren't|won't\s+be)\b", re.IGNORECASE)
_PREV_CLAUSE_PREDICATE_STRIP_RE = re.compile(r"\s+(?:is|are|will\s+be|can\s+be|was|were)\b[\s\S]*$", re.IGNORECASE)
_PREV_CLAUSE_SPONSOR_RE = re.compile(r"\b(?:visa\s+sponsorship|sponsorship)\b", re.IGNORECASE)
_BARE_BREAK_WORD_RE = re.compile(r"^(?:however|but|yet|(?:al)?though|and)$", re.IGNORECASE)
_AVAILABLE_WORD_RE = re.compile(r"\bavailable\b", re.IGNORECASE)


def _is_recognised_harmless_subject(subj: str, matched: str = "") -> bool:
    if not subj:
        return False
    if _WORKING_ARRANGEMENT_SUBJECT_RE.search(subj):
        return (not matched) or bool(_AVAILABLE_WORD_RE.search(matched))
    return bool(_PERK_OR_BENEFIT_PREFIX_RE.search(subj) or _EXTRA_HARMLESS_OVERSEAS_SUBJECT_RE.search(subj))


def _is_recognised_role_or_context_subject(subj: str) -> bool:
    if not subj:
        return True
    if _WORKING_ARRANGEMENT_SUBJECT_RE.search(subj):
        return False
    if _OVERSEAS_STRICT_OTHER_DISQUALIFIER_RE.search(subj):
        return False
    is_singular_this = bool(re.match(r"^this\s+", subj, re.IGNORECASE))
    if not is_singular_this and _OVERSEAS_OTHER_ROLE_DISQUALIFIER_RE.search(subj):
        return False
    if _THIS_ROLE_OR_SPONSORSHIP_SUBJECT_RE.search(subj):
        return True
    if _STANDALONE_ROLE_CONTEXT_PREFIX_RE.search(subj):
        return True
    if _UK_APPLICANTS_ONLY_SUBJ_RE.search(subj):
        return True
    return False


def _get_local_overseas_before(before: str) -> str:
    local = before
    for m in _OVERSEAS_BEFORE_CLAUSE_BREAK_RE.finditer(before):
        local = before[m.end():]
    return local.strip()


def _get_preceding_clause_before_break(full_before: str) -> str:
    s = str(full_before or "")
    parts = _OVERSEAS_BEFORE_CLAUSE_BREAK_RE.split(s)
    if len(parts) < 2:
        return ""
    for i in range(len(parts) - 2, -1, -1):
        p = parts[i].strip(" ,:—–-\t\r\n")
        if p and not _BARE_BREAK_WORD_RE.match(p):
            return p
    return ""


def _get_local_overseas_after(after: str) -> str:
    m = _OVERSEAS_AFTER_CLAUSE_BREAK_RE.search(after)
    return (after[: m.start()] if m else after).strip()


def _strip_trailing_adverbs_and_seps(text: str) -> str:
    b = str(text or "").strip()
    for _ in range(3):
        prev = b
        b = _OVERSEAS_TRAILING_SEP_RE.sub("", _OVERSEAS_TRAILING_ADVERB_RE.sub("", b)).strip()
        if b == prev:
            break
    return b


def _classify_subject_text(raw_subj: str, matched: str = "") -> str:
    subj = _strip_trailing_adverbs_and_seps(
        _CROSS_SENTENCE_ROLE_OPENER_RE.sub(
            "", _OVERSEAS_SUBJECT_LEADING_OPENER_RE.sub("", str(raw_subj or ""))
        ).strip()
    )
    if not subj:
        return "role"
    if _WORKING_ARRANGEMENT_SUBJECT_RE.search(subj):
        return "harmless" if ((not matched) or _AVAILABLE_WORD_RE.search(matched)) else "none"
    if _is_recognised_harmless_subject(subj, matched):
        return "harmless"
    if _is_recognised_role_or_context_subject(subj):
        return "role"
    last_comma = subj.rfind(",")
    if last_comma >= 0:
        after_comma = _strip_trailing_adverbs_and_seps(
            _OVERSEAS_SUBJECT_LEADING_OPENER_RE.sub("", subj[last_comma + 1:]).strip()
        )
        if after_comma:
            if _WORKING_ARRANGEMENT_SUBJECT_RE.search(after_comma):
                return "harmless" if ((not matched) or _AVAILABLE_WORD_RE.search(matched)) else "none"
            if _is_recognised_harmless_subject(after_comma, matched):
                return "harmless"
            if _is_recognised_role_or_context_subject(after_comma):
                return "role"
    return "none"


def _classify_prev_clause_subject(prev_clause: str, matched: str = "") -> str:
    p = str(prev_clause or "").strip()
    if not p:
        return "role"
    if _POSITIVE_OFFER_RE.search(p) or _PREV_CLAUSE_SPONSOR_RE.search(p):
        return "role"
    head_subj = _PREV_CLAUSE_PREDICATE_STRIP_RE.sub("", p).strip()
    return _classify_subject_text(head_subj or p, matched)


def _classify_not_open_subject(full_before: str, local_before: str, matched: str = "") -> str:
    b = _strip_trailing_adverbs_and_seps(str(local_before or "").lstrip(",: \t\r\n").strip())
    if not b or _OVERSEAS_BARE_ANAPHORIC_BEFORE_RE.search(b):
        prev_clause = _get_preceding_clause_before_break(full_before)
        if prev_clause:
            return _classify_prev_clause_subject(prev_clause, matched)
        return "role"
    if _CONTRACTION_NOT_OPEN_START_RE.search(matched or ""):
        return _classify_subject_text(b, matched)
    cm = _OVERSEAS_SUBJECT_COPULA_END_RE.search(b)
    if cm:
        return _classify_subject_text(b[: cm.start()], matched)
    coord_m = _OVERSEAS_COORDINATED_PREDICATE_END_RE.search(b)
    if coord_m:
        return _classify_subject_text(b[: coord_m.start()], matched)
    return _classify_subject_text(b, matched)


def _get_last_overseas_break_token(full_before: str) -> str:
    last_tok = ""
    for m in _OVERSEAS_BEFORE_CLAUSE_BREAK_RE.finditer(str(full_before or "")):
        last_tok = m.group(0)
    return last_tok


def _classify_overseas_scope_or_subject(full_before: str, local_before: str, matched: str = "") -> str:
    if _OVERSEAS_NOT_OPEN_MATCH_RE.search(matched):
        return _classify_not_open_subject(full_before, local_before, matched)
    raw_local = str(local_before or "").strip()
    b = _strip_trailing_adverbs_and_seps(raw_local.lstrip(",: \t\r\n").strip())
    if _OVERSEAS_VERB_SUBJECT_MATCH_RE.search(matched):
        if not b or _OVERSEAS_BARE_ANAPHORIC_BEFORE_RE.search(b):
            prev_clause = _get_preceding_clause_before_break(full_before)
            if prev_clause:
                return _classify_prev_clause_subject(prev_clause, matched)
            return "role"
        if _OVERSEAS_REASON_PREFIX_RE.search(b):
            return "role"
        em = _OVERSEAS_TRAILING_EMPLOYER_SUBJ_RE.search(b)
        if em:
            scope_raw = _strip_trailing_adverbs_and_seps(b[: em.start()])
            if not scope_raw or _OVERSEAS_REASON_PREFIX_RE.search(scope_raw):
                return "role"
            scope_core = _OVERSEAS_SCOPE_PREP_PREFIX_RE.sub("", scope_raw).strip()
            if re.search(r"\b(?:visas?|sponsorship|immigration|right\s+to\s+work)\b", scope_core, re.IGNORECASE):
                return "role"
            return _classify_subject_text(scope_core, matched)
        return _classify_subject_text(b, matched)
    if _LEADING_MATCH_SCOPE_DELIM_RE.search(matched or "") and b:
        if _OVERSEAS_REASON_PREFIX_RE.search(b):
            return "role"
        if _DIRECT_OVERSEAS_EXCLUSION_RE.search(b) or _OVERSEAS_CONDITIONAL_BEFORE_RE.search(b):
            return "role"
        return _classify_prev_clause_subject(b, matched)
    if not b or _OVERSEAS_BARE_ANAPHORIC_BEFORE_RE.search(b):
        last_break = _get_last_overseas_break_token(full_before)
        if last_break and _OVERSEAS_CONTRASTIVE_BREAK_RE.search(last_break):
            prev_clause = _get_preceding_clause_before_break(full_before)
            if prev_clause and not _DIRECT_OVERSEAS_EXCLUSION_RE.search(prev_clause) and not _OVERSEAS_CONDITIONAL_BEFORE_RE.search(prev_clause):
                return _classify_prev_clause_subject(prev_clause, matched)
        return "role"
    if _OVERSEAS_REASON_PREFIX_RE.search(b):
        return "role"
    if _TRAILING_COLON_RE.search(raw_local) or _OVERSEAS_SCOPE_PREP_PREFIX_RE.search(b):
        scope_core = _strip_trailing_adverbs_and_seps(_OVERSEAS_SCOPE_PREP_PREFIX_RE.sub("", b).strip())
        if scope_core:
            return _classify_subject_text(scope_core, matched)
    return "role"


def _classify_overseas_match(full_str: str, before: str, matched: str, after: str) -> str:
    local_before = _get_local_overseas_before(before)
    local_after = _get_local_overseas_after(after)
    subj_cls = _classify_overseas_scope_or_subject(before, local_before, matched)
    if subj_cls == "harmless":
        return "harmless"
    if subj_cls == "none":
        return "none"
    if _OVERSEAS_HARMLESS_AFTER_ADV_RE.search(local_after) or (
        _OVERSEAS_HARMLESS_AFTER_NOUN_COMP_RE.search(local_after) and _OVERSEAS_NEUTRAL_EVAL_VERB_END_RE.search(matched)
    ):
        return "harmless"
    if (
        _OVERSEAS_RTW_OR_NATIONALITY_CONDITION_RE.search(matched)
        or _OVERSEAS_RTW_OR_NATIONALITY_CONDITION_RE.search(local_after)
    ):
        return "no"
    after_disqualified = bool(
        _OVERSEAS_STRICT_OTHER_DISQUALIFIER_RE.search(local_after)
        or (not re.match(r"^for\s+this\b", local_after, re.IGNORECASE) and _OVERSEAS_OTHER_ROLE_DISQUALIFIER_RE.search(local_after))
    )
    if (
        not _OVERSEAS_CONDITIONAL_INSIDE_RE.search(matched)
        and not _OVERSEAS_CONDITIONAL_BEFORE_RE.search(local_before)
        and not after_disqualified
        and _OVERSEAS_PLAIN_AFTER_RE.search(local_after)
    ):
        return "no"
    local_clause = f"{local_before} {matched} {local_after}".strip()
    if (
        not _OVERSEAS_RTW_OR_NATIONALITY_CONDITION_RE.search(local_clause)
        and (
            _RECOGNISED_HARMLESS_OVERSEAS_QUALIFIER_RE.search(local_clause)
            or _RECOGNISED_HARMLESS_OVERSEAS_PERK_TAIL_RE.search(local_after)
        )
    ):
        return "harmless"
    return "none"


def _classify_overseas_clause(text: str) -> str:
    s = str(text or "")
    if not s:
        return ""
    saw_ambiguous = False
    saw_harmless = False
    for m in _DIRECT_OVERSEAS_EXCLUSION_RE.finditer(s):
        before = s[max(0, m.start() - 220): m.start()].strip()
        after = s[m.end(): m.end() + 220].strip()
        cls = _classify_overseas_match(s, before, m.group(0), after)
        if cls == "no":
            return "no"
        if cls == "none":
            saw_ambiguous = True
        elif cls == "harmless":
            saw_harmless = True
    for m in _ANY_NOT_OPEN_OVERSEAS_RE.finditer(s):
        before = s[max(0, m.start() - 220): m.start()].strip()
        after = s[m.end(): m.end() + 220]
        hm = _HARMLESS_OVERSEAS_OBJECT_RE.search(after)
        if hm:
            rest = after[hm.end():]
            for _ in range(6):
                cm = _CHAINED_HARMLESS_OVERSEAS_OBJECT_RE.search(rest)
                if not cm:
                    break
                rest = rest[cm.end():]
            coord_m = _COORDINATED_OVERSEAS_PERSON_TAIL_RE.search(rest)
            if coord_m:
                post_coord = rest[coord_m.end():].strip()
                cls = _classify_overseas_match(
                    s,
                    before,
                    f"{m.group(0)}{after[: len(after) - len(rest) + coord_m.end()]}",
                    post_coord,
                )
                if cls == "no":
                    return "no"
                if cls == "none":
                    saw_ambiguous = True
                elif cls == "harmless":
                    saw_harmless = True
            continue
        pm = _OVERSEAS_APPLICANT_OR_PERSON_AFTER_RE.search(after)
        if pm:
            post_person = after[pm.end():].strip()
            cls = _classify_overseas_match(s, before, f"{m.group(0)}{pm.group(0)}", post_person)
            if cls == "no":
                return "no"
            if cls == "none":
                saw_ambiguous = True
            elif cls == "harmless":
                saw_harmless = True
            continue
        saw_ambiguous = True
    if saw_ambiguous:
        return "none"
    if saw_harmless:
        return "harmless"
    return ""


def _eval_not_open_overseas(text: str) -> str:
    cls = _classify_overseas_clause(text)
    return "" if cls == "harmless" else cls


_PERSON_RECIPIENT_NOUN_SRC = (
    r"(?:applicants?|candidates?|workers?|staff|employees?|personnel|individuals?|people|those|anyone|hires?|recruits?|"
    r"professionals?|practitioners?|specialists?|consultants?|carers?|assistants?|nurses?|doctors?|midwives|midwife|"
    r"clinicians?|therapists?|pharmacists?|dentists?|surgeons?|physicians?|teachers?|lecturers?|engineers?|developers?|"
    r"analysts?|managers?|leads?|leaders?|co-?ordinators?|officers?|administrators?|technicians?|chefs?|drivers?|"
    r"graduates?|students?|trainees?|apprentices?|interns?|fellows?|visa\s+holders?|switchers?|holders?)"
)

_IN_UK_OFFER_IMMEDIATE_TAIL_RE = re.compile(
    rf"^\s*(?:(?:(?:a|an|uk|work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|visa)\s+){{0,4}}(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)\s+)?(?:(?:only\s+)?(?:for|to)\s+(?!(?:our|the|my|its)\s+(?:[a-z0-9&/'-]+\s+){{0,2}}(?:staff|employees?|personnel|workers?)\b)(?:(?:[a-z0-9&/'-]+\s+){{0,4}}{_PERSON_RECIPIENT_NOUN_SRC}\s+(?:(?:who\s+are|already|currently|presently)\s+){{0,2}}(?:(?:already|currently|presently)\s+(?:(?:working|living|residing|based|located|studying|employed|present|physically)\s+)?(?:in|within)\s+the\s+(?:uk|united\s+kingdom)|(?:working|living|residing|based|located)\s+(?:in|within)\s+the\s+(?:uk|united\s+kingdom)|who\s+are\s+(?:in|within)\s+the\s+(?:uk|united\s+kingdom)|switch(?:ers?|ing)?\s+(?:from\s+(?:a\s+|an\s+|their\s+)?(?:student|graduate|psw|post[-\s]?study\s+work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|uk|existing|current)(?:\s*(?:,|\/|\bor\b|\band\b)\s*(?:student|graduate|psw|post[-\s]?study\s+work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2))*\s+visas?|visas?|in[-\s]?country|within\s+the\s+uk))|(?:(?:all|eligible|qualified|registered|existing|current|suitable)\s+){{0,2}}(?:(?:student|graduate|psw|post[-\s]?study\s+work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|uk)(?:\s*(?:,|\/|\bor\b|\band\b)\s*(?:student|graduate|psw|post[-\s]?study\s+work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2))*\s+visa\s+holders?|(?:existing|current)\s+(?:uk\s+)?visa\s+holders?)(?:\s+(?:(?:already|currently|presently|living|residing|based|working)\s+)?(?:in|within)\s+the\s+(?:uk|united\s+kingdom))?\b)|only\s+(?:for|to)\s+(?!(?:our|the|my|its)\s+(?:[a-z0-9&/'-]+\s+){{0,2}}(?:staff|employees?|personnel|workers?)\b)(?:[a-z0-9&/'-]+\s+){{0,4}}{_PERSON_RECIPIENT_NOUN_SRC}\s+(?:in|within)\s+the\s+(?:uk|united\s+kingdom)\b|if\s+(?:you|applicants?|candidates?)\s+(?:are\s+)?(?:already|currently|presently)\s+(?:(?:working|living|residing|based|located|studying|employed)\s+)?(?:in|within)\s+the\s+(?:uk|united\s+kingdom))",
    re.IGNORECASE,
)

_OVERSEAS_SPONSOR_PERSON_SRC = (
    r"(?:(?:overseas|international|non[-\s]?uk)\s+(?:applicants?|candidates?|workers?|staff|nurses?|doctors?|carers?|individuals?|people)|"
    r"(?:applicants?|candidates?|workers?|individuals?|people)\s+(?:from\s+|based\s+)?(?:overseas|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom)))"
)
_OVERSEAS_SPONSOR_TIME_TAIL_SRC = (
    r"(?:\s*,?\s+(?:for\s+(?:this|the)\s+(?:role|post|position|vacancy|job)|at\s+(?:this\s+time|present|the\s+moment)|currently|presently|right\s+now|unfortunately|regrettably|sadly|sorry)){0,3}\s*\.?$"
)
_IN_UK_OVERSEAS_ONLY_SPONSOR_REFUSAL_RE = re.compile(
    rf"^\s*(?:(?:unfortunately|regrettably|sadly|sorry|please\s+note|note\s+that|due\s+to\s+(?:home\s+office|ukvi|immigration|uk)\s+rules),?\s+){{0,2}}(?:(?:we|the\s+(?:company|trust|employer|organisation|organization))\s+(?:(?:unfortunately|regrettably|sadly|currently|presently)\s+)?(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|(?:are|is)\s+(?:not\s+able|unable)\s+to)\s+(?:(?:currently|presently|unfortunately|regrettably)\s+)?(?:sponsor|(?:offer|provide|grant|issue|arrange)\s+(?:(?:uk|work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|visa)\s+){{0,3}}(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)\s+(?:to|for))\s+{_OVERSEAS_SPONSOR_PERSON_SRC}|(?:(?:uk|work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|visa)\s+){{0,3}}(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)\s+(?:(?:is|are)\s+(?:not|no\s+longer)|isn't|aren't|(?:cannot|can\s+not|can't|will\s+not|won't)\s+be)\s+(?:(?:currently|presently|unfortunately|regrettably)\s+)?(?:available|offered|provided|supported|granted|issued|arranged)\s+(?:to|for)\s+{_OVERSEAS_SPONSOR_PERSON_SRC}|{_OVERSEAS_SPONSOR_PERSON_SRC}\s+(?:(?:cannot|can\s+not|can't|will\s+not|won't)\s+be|(?:are|is)\s+(?:not|unable\s+to\s+be))\s+(?:(?:currently|presently)\s+)?sponsored){_OVERSEAS_SPONSOR_TIME_TAIL_SRC}",
    re.IGNORECASE,
)


def _is_in_uk_overseas_only_sponsor_refusal(text: str) -> bool:
    s = str(text or "").strip()
    if not s or "?" in s:
        return False
    return bool(
        _IN_UK_OVERSEAS_ONLY_SPONSOR_REFUSAL_RE.search(s)
        and not _NATIONALITY_HARD_LIMIT_RE.search(s)
        and not _has_strict_preexisting_rtw(s)
    )
_IN_UK_OFFER_SCOPE_RE = re.compile(
    r"\b(?:in[-\s]?country(?:\s+(?:switch(?:ers?|ing)?|applicants?|candidates?|extensions?|sponsorship|only))?|in[-\s]?uk(?:\s+(?:switch(?:ers?|ing)?|applicants?|candidates?|extensions?|only))?|switch(?:ers?|ing)?\s+(?:from\s+(?:a\s+|an\s+|their\s+)?(?:student|graduate|psw|skilled\s+worker|health\s+and\s+care|tier\s*2|uk|existing|current)(?:\s*(?:,|\/|\bor\b|\band\b)\s*(?:student|graduate|psw|skilled\s+worker|health\s+and\s+care|tier\s*2))*\s+visas?|visas?|in[-\s]?country|within\s+the\s+uk)|transfer(?:ring)?\s+(?:of\s+)?(?:uk\s+)?(?:visa\s+)?sponsorship)\b",
    re.IGNORECASE,
)
_OFFER_INCLUDES_OVERSEAS_RE = re.compile(
    r"\b(?:(?:offer\w*|provid\w*|available|sponsor(?:s|ing)?|welcom(?:e|ing))\s+(?:(?:full\s+|uk\s+|skilled\s+worker\s+|work\s+|visa\s+){0,3}(?:sponsorship|visas?)\s+)?(?:for|to)\s+(?:both\s+)?(?:overseas|international)\s+(?:applicants?|candidates?|workers?|nurses?|doctors?|talent|hires?|students?|graduates?|professionals?|relocators?)|(?:and|or|as\s+well\s+as|including|plus)\s+(?:applying\s+from\s+)?(?:(?:overseas|international)\s+(?:applicants?|candidates?|workers?|nurses?|doctors?|talent|hires?|students?|graduates?|professionals?|relocators?)|overseas\b)|(?:overseas|international)\s+(?:applicants?|candidates?|workers?|nurses?|doctors?|talent|hires?|students?|graduates?|professionals?|relocators?)\s+(?:and|or)\s+(?:applicants?|candidates?|workers?|those)\s+(?:already|currently|switching))\b",
    re.IGNORECASE,
)
_EXPLICIT_IN_UK_ONLY_OFFER_RE = re.compile(
    r"\b(?:only\s+(?:for|to|available\s+(?:for|to))\s+[^.;\n]{0,45}\b(?:in\s+the\s+uk|in[-\s]?country|in[-\s]?uk|switch(?:ers?|ing)?)|(?:already|currently|based|residing|living)\s+in\s+the\s+(?:uk|united\s+kingdom)\s+only|in[-\s]?country(?:\s+(?:switch(?:ers?|ing)?|applicants?|candidates?|extensions?|sponsorship))?\s+only|in[-\s]?uk(?:\s+(?:switch(?:ers?|ing)?|applicants?|candidates?|extensions?))?\s+only)\b",
    re.IGNORECASE,
)
_NATIONALITY_HARD_LIMIT_RE = re.compile(
    rf"\b(?:{_UK_OR_IRISH_SRC}\s+(?:citizens?|citizenship|nationals?|nationality|subjects?|passports?|passport\s+holders?|work\s+permits?)|of\s+{_UK_OR_IRISH_SRC}\s+nationality\b|british[-\s]+(?:only|applicants?|candidates?|residents?|workers?)|sole\s+(?:uk|british)\s+(?:citizens?|nationals?)|(?:must|need\s+to)\s+be\s+{_BARE_BRITISH_OR_IRISH_CLAUSE_END_SRC}|foreign\s+(?:nationals?|citizens?)|settled\s+status|indefinite\s+leave|ilr|(?:graduate|psw|post[-\s]?study\s+work|student|skilled\s+worker|work(?:ing)?\s+)?visa\s+holders?)\b",
    re.IGNORECASE,
)
_IN_UK_CONSISTENT_FOLLOWUP_RE = re.compile(
    r"\b(?:overseas|international|abroad|outside\s+(?:of\s+)?the\s+(?:uk|united\s+kingdom)|uk[-\s]+based(?:\s+(?:applicants?|candidates?|residents?|workers?|staff))?\s+only|uk[-\s]+residents?\s+only|(?:applicants?|candidates?)\s+(?:must\s+be\s+)?(?:already\s+)?(?:based|living|residing|located)\s+in\s+the\s+(?:uk|united\s+kingdom)|must\s+be\s+(?:a\s+)?uk\s+resident)\b",
    re.IGNORECASE,
)
_IN_UK_CONSISTENT_EXCLUSION_SHAPE_RE = re.compile(
    r"\b(?:uk[-\s]+(?:based(?:\s+(?:applicants?|candidates?|residents?|workers?|staff))?|residents?)\s+only|(?:applicants?|candidates?)\s+(?:must\s+be\s+)?(?:already\s+)?(?:based|living|residing|located)\s+in\s+the\s+(?:uk|united\s+kingdom)|must\s+be\s+(?:a\s+)?uk\s+resident)\b",
    re.IGNORECASE,
)


def _is_in_uk_consistent_followup(text: str) -> bool:
    s = str(text or "")
    if not s or "?" in s or _NATIONALITY_HARD_LIMIT_RE.search(s) or _has_strict_preexisting_rtw(s):
        return False
    if _classify_restriction_sponsor_mention(s) != "no_mention":
        return False
    if not _IN_UK_CONSISTENT_FOLLOWUP_RE.search(s):
        return False
    return bool(_eval_not_open_overseas(s) or _IN_UK_CONSISTENT_EXCLUSION_SHAPE_RE.search(s))


_YES_KV_TAIL_RE = re.compile(
    r"\b(?:visa\s+)?sponsorship(?:\s+(?:available|offered|provided|supported|eligible|included|status|eligibility|options?))?\s*[:–—-]\s*(?:yes|true|available|offered|provided|supported|eligible)\b",
    re.IGNORECASE,
)
_TAIL_SEP_CONJ_RE = re.compile(
    r"\s*(?:,\s*(?:however|but|although|though|yet)\b\s*|(?:\b(?:however|but|although|though|yet)\b)\s*|\s+-\s+|(?:^|\s+)\/\s+)",
    re.IGNORECASE,
)
_LEADING_TAIL_CONJ_RE = re.compile(r"^(?:and|for|to)\s+", re.IGNORECASE)
_OUTER_PAREN_BRACKET_RE = re.compile(r"^(?:\(([^()]+)\)|\[([^\[\]]+)\])\.?$")
_TRAILING_PAREN_BRACKET_RE = re.compile(r"\s*(?:\(([^()]{2,200})\)|\[([^\[\]]{2,200})\])\.?$")
_OFFER_SCOPE_STOP_RE = re.compile(
    r"(?:[;—–(\[]|,\s*(?:however|but|although|though|yet)\b|\b(?:however|but)\b|\bnot\s+(?:open|available)\b)",
    re.IGNORECASE,
)


def _unwrap_outer_parens(text: str) -> str:
    s = str(text or "").strip()
    for _ in range(3):
        m = _OUTER_PAREN_BRACKET_RE.match(s)
        if not m:
            break
        s = (m.group(1) or m.group(2) or "").strip()
    return s


_LOC_COLON_END_RE = re.compile(r"\blocation$", re.IGNORECASE)
_OPEN_BRACKET_RE = re.compile(r"[(\[]")


def _split_top_level_tail(raw_tail: str) -> List[str]:
    s = str(raw_tail or "")
    out: List[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(s):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            if depth > 0:
                depth -= 1
        elif depth == 0:
            is_loc_colon = ch == ":" and bool(_LOC_COLON_END_RE.search(s[start:i].strip()))
            is_thousands_comma = ch == "," and i > 0 and i + 1 < len(s) and s[i - 1].isdigit() and s[i + 1].isdigit()
            if ch in ";—–" or (ch == "," and not is_thousands_comma) or (ch == ":" and not is_loc_colon):
                piece = s[start:i].strip()
                if piece:
                    out.append(piece)
                start = i + 1
    last = s[start:].strip()
    if last:
        out.append(last)
    refined: List[str] = []
    for chunk in out:
        if "(" not in chunk and "[" not in chunk:
            for sub in _TAIL_SEP_CONJ_RE.split(chunk):
                t = sub.strip()
                if t:
                    refined.append(t)
        else:
            m_open = _OPEN_BRACKET_RE.search(chunk)
            first_open = m_open.start() if m_open else len(chunk)
            head = chunk[:first_open]
            tail = chunk[first_open:]
            head_parts = _TAIL_SEP_CONJ_RE.split(head)
            if len(head_parts) > 1:
                for p in head_parts[:-1]:
                    t = p.strip()
                    if t:
                        refined.append(t)
                joined = f"{head_parts[-1]}{tail}".strip()
                if joined:
                    refined.append(joined)
            else:
                refined.append(chunk)
    return refined


def _get_offer_spans(yes_s: str) -> List[Tuple[int, int]]:
    s = str(yes_s or "")
    matches: List[Tuple[int, int]] = []
    for m in _POSITIVE_OFFER_RE.finditer(s):
        matches.append((m.start(), m.end()))
    for m in _YES_KV_TAIL_RE.finditer(s):
        matches.append((m.start(), m.end()))
    matches.sort(key=lambda x: (x[0], -x[1]))
    merged: List[List[int]] = []
    for st, en in matches:
        if not merged or st >= merged[-1][1]:
            merged.append([st, en])
        elif en > merged[-1][1]:
            merged[-1][1] = en
    return [(a, b) for a, b in merged]


def _extract_post_offer_tail_clauses(yes_s: str) -> List[Dict[str, Any]]:
    s = str(yes_s or "")
    merged = _get_offer_spans(s)
    if not merged:
        return []
    out: List[Dict[str, Any]] = []
    for i, (_, start) in enumerate(merged):
        end = merged[i + 1][0] if i + 1 < len(merged) else len(s)
        raw_tail = s[start:end]
        if not raw_tail.strip():
            continue
        tail_segs = _split_top_level_tail(raw_tail)
        for j, seg in enumerate(tail_segs):
            cleaned = re.sub(r"^\s*[,.;:/—–-]+", "", seg).strip()
            if not cleaned or len(cleaned) < 4:
                continue
            is_anaph_not_open = bool(_OVERSEAS_ANAPHORIC_NOT_OPEN_START_RE.search(cleaned[:120]))
            is_direct_overseas = (not is_anaph_not_open) and bool(_DIRECT_OVERSEAS_EXCLUSION_RE.search(cleaned))
            if (is_anaph_not_open or is_direct_overseas) and j > 0:
                prev_clean = re.sub(r"^\s*[,.;:/—–-]+", "", tail_segs[j - 1]).strip()
                prev_starts_scope_prep = bool(_OVERSEAS_SCOPE_PREP_PREFIX_RE.search(prev_clean))
                prev_core_base = (
                    _OVERSEAS_SCOPE_PREP_PREFIX_RE.sub("", prev_clean)
                    if (is_direct_overseas and prev_starts_scope_prep)
                    else prev_clean
                )
                prev_core = _PREV_CLAUSE_PREDICATE_STRIP_RE.sub(
                    "", _OVERSEAS_SUBJECT_LEADING_OPENER_RE.sub("", prev_core_base)
                ).strip()
                blocked_by_prep = (
                    bool(re.match(r"^(?:for|to|if)\b", prev_clean, re.IGNORECASE))
                    if is_anaph_not_open
                    else (
                        bool(re.match(r"^(?:to|if)\b", prev_clean, re.IGNORECASE))
                        or (
                            prev_starts_scope_prep
                            and bool(
                                re.search(
                                    r"\b(?:candidates?|applicants?|nurses?|doctors?|workers?|staff|employees?|graduates?|students?|people|individuals?)\b",
                                    prev_core,
                                    re.IGNORECASE,
                                )
                            )
                        )
                    )
                )
                if (
                    prev_clean
                    and prev_core
                    and not blocked_by_prep
                    and not re.search(r"\b(?:visas?|sponsorship|already\s+in\s+the\s+uk|switching)\b", prev_clean, re.IGNORECASE)
                    and not _NON_SUBJECT_METADATA_SEG_RE.search(prev_clean)
                    and not _NON_SUBJECT_METADATA_SEG_RE.search(prev_core)
                    and (_is_recognised_harmless_subject(prev_core, cleaned) or _classify_subject_text(prev_core, cleaned) == "none")
                ):
                    stitched = f"{prev_clean}, {cleaned}" if prev_starts_scope_prep else f"{prev_clean}; {cleaned}"
                    out.append({"clean": stitched, "from_paren": False})
                    continue
            stripped_lead = _LEADING_TAIL_CONJ_RE.sub("", cleaned).strip()
            candidate = (
                stripped_lead
                if stripped_lead and (_is_harmless_uk_context_sentence(stripped_lead, True) or _is_harmless_uk_context_sentence(stripped_lead, False))
                else cleaned
            )
            if _is_harmless_uk_context_sentence(candidate, True):
                continue
            pm = _TRAILING_PAREN_BRACKET_RE.search(candidate)
            if pm and pm.start() > 0:
                inner = (pm.group(1) or pm.group(2) or "").strip()
                before_paren = candidate[: pm.start()].strip()
                before_subj = _OVERSEAS_SUBJECT_LEADING_OPENER_RE.sub("", before_paren).strip()
                if (
                    inner
                    and not _is_recognised_harmless_subject(before_subj)
                    and not _OVERSEAS_OTHER_ROLE_DISQUALIFIER_RE.search(before_subj)
                    and _classify_trailing_group_only_prefix(before_paren) == "role"
                ):
                    out.append({"clean": inner, "from_paren": True})
                    before_clean = _LEADING_TAIL_CONJ_RE.sub("", before_paren).strip() or before_paren
                    if len(before_clean) >= 4:
                        out.append({"clean": before_clean, "from_paren": False})
                    continue
            out.append({"clean": stripped_lead or cleaned, "from_paren": False})
    return out


def _check_is_in_uk_scoped_offer(yes_s: str) -> bool:
    s = str(yes_s or "")
    merged = _get_offer_spans(s)
    if not merged:
        return False
    has_in_uk_scope = bool(_IN_UK_OFFER_SCOPE_RE.search(s))
    offer_context_parts: List[str] = []
    for i, (st, en) in enumerate(merged):
        next_st = merged[i + 1][0] if i + 1 < len(merged) else len(s)
        raw_tail = s[en:next_st]
        sm = _OFFER_SCOPE_STOP_RE.search(raw_tail)
        scope_tail = raw_tail[: sm.start()] if sm else raw_tail
        if _IN_UK_OFFER_IMMEDIATE_TAIL_RE.search(scope_tail):
            has_in_uk_scope = True
        offer_context_parts.append(f"{s[st:en]}{scope_tail}")
    if not has_in_uk_scope:
        return False
    if _OFFER_INCLUDES_OVERSEAS_RE.search(" ".join(offer_context_parts)):
        return False
    return True


_PERK_OR_BENEFIT_PREFIX_RE = re.compile(
    r"^(?:(?:the|a|an|our|free|subsidised|enhanced|competitive|generous|comprehensive|company|workplace|contributory|optional|paid|annual|discretionary|performance|flexible)\s+){0,2}(?:relocation(?:\s+(?:support|package|assistance|allowance|bonus|expenses?|costs?))?|cycle\s+to\s+work(?:\s+scheme)?|bike\s+to\s+work(?:\s+scheme)?|company\s+car|car\s+allowance|(?:electric\s+vehicle|ev)\s+(?:scheme|lease|leasing|salary\s+sacrifice)|private\s+(?:health\w*|medical|dental)(?:\s+(?:cover|insurance|plan|care))?|(?:health\w*|medical|dental|optical|eye\s*care|life|critical\s+illness|income\s+protection)\s+(?:cover|insurance|plan|cash\s+plan|assurance|vouchers?)|life\s+assurance|income\s+protection|pension(?:\s+(?:scheme|plan|contributions?))?|bonus(?:\s+scheme)?|season\s+ticket(?:\s+loan)?|commuter\s+(?:loan|benefits?|pass|card|scheme)|(?:gym|fitness|health\s+club)\s+(?:membership|discounts?|subsidy|pass|allowance)|share\s*(?:save|incentive|options?|purchase)(?:\s*(?:scheme|plan))?|salary\s+sacrifice(?:\s+scheme)?|tech(?:nology)?\s+scheme|holiday\s+(?:buy|purchase|trading)(?:\s+scheme)?|childcare\s+vouchers?|eye\s*care\s+vouchers?|wellbeing\s+(?:allowance|budget|stipend|portal|app)|wellness\s+(?:allowance|budget|stipend)|home\s+(?:office|working)\s+(?:stipend|allowance|equipment|budget)|learning\s+(?:stipend|budget|allowance)|(?:parking|lunch(?:es)?|snacks|meals|breakfast|canteen)|on[-\s]?site\s+(?:parking|canteen|gym)|travel\s+card|rail\s*card|(?:maternity|paternity|parental)\s+(?:leave|pay)|sabbatical\s+leave)\.?$",
    re.IGNORECASE,
)
_OCCUPATION_TITLE_NOUN_RE = re.compile(
    r"\b(?:brokers?|administrators?|admins?|managers?|directors?|officers?|advis[eo]rs?|analysts?|specialists?|co-?ordinators?|consultants?|engineers?|developers?|technicians?|assistants?|associates?|executives?|leads?|heads?|clerks?|representatives?|agents?|underwriters?|actuaries|actuary|planners?|architects?|nurses?|doctors?|midwives|midwife|carers?|drivers?|chefs?|teachers?|lecturers?|workers?|handlers?|processors?|controllers?|supervisors?|auditors?|accountants?|solicitors?|lawyers?|partners?|counsels?|trainers?|instructors?|inspectors?|surveyors?|scientists?|researchers?|therapists?|pharmacists?|practitioners?|clinicians?|surgeons?|dentists?|operators?|operatives?|mechanics?|electricians?|plumbers?|carpenters?|receptionists?|secretaries|secretary|cashiers?|tellers?|curators?|librarians?|editors?|writers?|designers?|producers?|strategists?|recruiters?|buyers?|merchandisers?)\b",
    re.IGNORECASE,
)
_ROLE_OR_APPLICANT_PREFIX_RE = re.compile(
    r"\b(?:(?:this|the|all|our|your)\s+(?:role|post|position|vacancy|job|opportunity|vacancies|roles|positions|jobs|team|office|programme|program|scheme|contract|intake|cohort)|role|position|vacancy|vacancies|job|opportunity|(?:for\s+(?:this|the)\s+)?post\s*$|applicants?|candidates?|hiring|recruit(?:ing|ment)|applications?|apply|applying|sorry|unfortunately|regrettably|sadly|not\s+open|eligib(?:le|ility)|must\b|requirements?|cover\s+letter|graduate|apprentice\w*|trainee\w*|training|intern(?:ship)?s?|rotation(?:al)?|fellowship|placement|intake|cohort|fixed[-\s]?term|permanent|temporary|maternity\s+cover|paternity\s+cover|parental\s+cover|sickness\s+cover|holiday\s+cover|locum\s+cover|bank\s+cover|contract|(?:if|where|when)\s+(?:you|applicants?|candidates?))\b",
    re.IGNORECASE,
)
_STANDALONE_ROLE_CONTEXT_PREFIX_RE = re.compile(
    r"^(?:(?:great|friendly|growing|dynamic|supportive|uk|our)\s+team|(?:london|uk|manchester|birmingham|leeds|bristol|edinburgh|glasgow|cardiff|belfast|cambridge|oxford|head)\s+office|london|manchester|birmingham|leeds|bristol|edinburgh|glasgow|cardiff|belfast|cambridge|oxford|hybrid(?:\s+working)?|remote(?:\s+working)?(?:\s*-\s*uk[-\s]+only)?|on[-\s]?site(?:\s+working)?)$",
    re.IGNORECASE,
)
_CLAUSE_OR_OPENER_PREFIX_RE = re.compile(
    r"(?:^\s*(?:(?:under|due\s+to|per|as\s+per|for|in\s+line\s+with|pursuant\s+to|following|because|given|note|fyi)\b|(?:location|eligibility|sponsorship|visa|right\s+to\s+work|requirements?)\s*:)|\b(?:you|we|they|it|there|is|are|was|were|be|been|have|has|had|do|does|did|can|could|will|would|shall|should|may|might|include[sd]?|provide[sd]?|offer(?:s|ed|ing)?|available|unavailable|covered|included|excluded|required|needed)\b)",
    re.IGNORECASE,
)
_GROUP_ONLY_TRAILING_RE = re.compile(
    rf"^[,:—–(-]\s*(?:{_UK_OR_IRISH_SRC}[-\s]+(?:(?:applicants?|candidates?|residents?|based(?:\s+(?:applicants?|candidates?|residents?|workers?))?)\s+only|only)|only\s+{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|residents?|workers?))\b",
    re.IGNORECASE,
)
_CONDITIONAL_NO_SPONSORSHIP_START_RE = re.compile(
    r"^\s*(?:if|where|when)\s+(?:you|applicants?|candidates?)\s+(?:do\s+not|don't)\s+(?:need|require)\s+(?:a\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+)?(?:visa\s+)?sponsorship\b",
    re.IGNORECASE,
)
_CONDITIONAL_NO_SPONSORSHIP_NEEDED_RE = re.compile(
    rf"^\s*(?:if|where|when)\s+(?:you|applicants?|candidates?)\s+(?:do\s+not|don't)\s+(?:need|require)\s+(?:a\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+)?(?:visa\s+)?sponsorship\s*,\s*(?:you|applicants?|candidates?)\s+(?:must|will\s+need\s+to|need\s+to|should)\s+(?:already\s+)?(?:(?:have|hold|possess|provide|show|demonstrate)\s+(?:(?:a|an|the|valid|current|full|existing)\s+)?(?:{_UK_OR_IRISH_SRC}\s+(?:passport|work\s+permit)s?|right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?|settled(?:\s+status)?|pre[-\s]?settled(?:\s+status)?|indefinite\s+leave(?:\s+to\s+remain)?|ilr)|be\s+(?:a\s+)?{_UK_OR_IRISH_SRC}\s+(?:citizen|national|resident|passport\s+holder)s?)(?:\s+(?:or|and)\s+(?:(?:have|hold|possess)\s+)?(?:(?:a|an|the|valid|current|full|existing)\s+)?(?:{_UK_OR_IRISH_SRC}\s+(?:passport|work\s+permit)s?|settled(?:\s+status)?|pre[-\s]?settled(?:\s+status)?|indefinite\s+leave(?:\s+to\s+remain)?|ilr|right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?))*\s*\.?$",
    re.IGNORECASE,
)
_TRAILING_COMMA_BLANKET_EXCLUSION_RE = re.compile(
    rf"[,;:—–(-]\s*(?:(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\s+only\b|only\s+(?:open\s+to\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)\b|{_UK_OR_IRISH_SRC}\s+(?:passport\s+holders?|passports?|citizenship)\s+(?:only|(?:is\s+|are\s+)?(?:required|needed|mandatory|essential))\b|we\s+(?:(?:can|will)\s+only\s+(?:accept|consider|hire|recruit|employ)|(?:are|'re)\s+only\s+(?:accepting|considering|hiring|recruiting|employing)|only\s+(?:accept|consider|hire|recruit|employ))\s+(?:applications?\s+from\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\b)",
    re.IGNORECASE,
)
_TRAILING_NATIONALITY_EXCLUSION_RE = re.compile(
    rf"(?:[,.;:—–(-]\s*|\b(?:but|however|although|though|yet)\b,?\s*)(?:(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\s+only\b|only\s+(?:open\s+to\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)\b|{_UK_OR_IRISH_SRC}\s+(?:passport\s+holders?|passports?|citizenship)\s+(?:only|(?:is\s+|are\s+)?(?:required|needed|mandatory|essential))\b|not\s+(?:open|available)\s+to\s+{_OVERSEAS_APPLICANT_NOUN_SRC}|(?:(?:all\s+|successful\s+)?(?:applicants?|candidates?)\s+|you\s+)?(?:must|need\s+to)\s+(?:be\s+(?:(?:a\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}\s+(?:citizen|national|resident|subject|passport\s+holder)s?|of\s+{_UK_OR_IRISH_SRC}\s+nationality\b|{_BARE_BRITISH_OR_IRISH_CLAUSE_END_SRC})|(?:already\s+)?(?:have|hold|possess)\s+(?:(?:a|an)\s+)?(?:(?:valid|current|full|existing)\s+)?{_UK_OR_IRISH_SRC}\s+(?:passports?|work\s+permits?|citizenship)\b)|we\s+(?:(?:can|will)\s+only\s+(?:accept|consider|hire|recruit|employ)|(?:are|'re)\s+only\s+(?:able\s+to\s+(?:accept|consider|hire|recruit|employ)|accepting|considering|hiring|recruiting|employing)|only\s+(?:accept|consider|hire|recruit|employ))\s+(?:applications?\s+from\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\b)",
    re.IGNORECASE,
)
_TRAILING_APPLICANT_EXCLUSION_RE = re.compile(
    rf"(?:[,.;:—–(-]\s*|\b(?:but|however|although|though|yet)\b,?\s*)(?:(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\s+only\b|only\s+(?:open\s+to\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)\b|{_UK_OR_IRISH_SRC}\s+(?:passport\s+holders?|passports?|citizenship)\s+(?:only|(?:is\s+|are\s+)?(?:required|needed|mandatory|essential))\b|not\s+(?:open|available)\s+to\s+{_OVERSEAS_APPLICANT_NOUN_SRC}|(?:(?:all\s+|successful\s+)?(?:applicants?|candidates?)\s+|you\s+)?(?:must|need\s+to)\s+(?:be\s+(?:(?:a\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}\s+(?:citizen|national|resident|subject|passport\s+holder)s?|of\s+{_UK_OR_IRISH_SRC}\s+nationality\b|{_BARE_BRITISH_OR_IRISH_CLAUSE_END_SRC})|(?:already\s+)?(?:have|hold|possess)\s+(?:(?:a|an)\s+)?(?:(?:valid|current|full|existing)\s+)?(?:{_UK_OR_IRISH_SRC}\s+(?:passports?|work\s+permits?|citizenship)|(?:a\s+|the\s+|valid\s+|full\s+|current\s+|existing\s+)?right\s+to\s+work)\b)|we\s+(?:(?:can|will)\s+only\s+(?:accept|consider|hire|recruit|employ)|(?:are|'re)\s+only\s+(?:able\s+to\s+(?:accept|consider|hire|recruit|employ)|accepting|considering|hiring|recruiting|employing)|only\s+(?:accept|consider|hire|recruit|employ))\s+(?:applications?\s+from\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\b)",
    re.IGNORECASE,
)
_TRAILING_HARD_CLAUSE_EXCLUSION_RE = re.compile(
    rf"[;—–]\s*(?:(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?)\s+only\b|only\s+(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?)\b)",
    re.IGNORECASE,
)
_STRIP_VISA_FEES_PHRASE_RE = re.compile(
    r"\b(?:no\s+)?(?:visa|sponsorship)\s+(?:fees?|costs?|charges?|clawbacks?|repayments?)\b",
    re.IGNORECASE,
)
_ANY_SPONSOR_OR_VISA_MENTION_RE = re.compile(
    r"\b(?:visas?|sponsorship|sponsor\w*|willing\s+to\s+relocate\s+to\s+the\s+uk)\b",
    re.IGNORECASE,
)
_NEGATED_EXCLUSION_FRAME_RE = re.compile(
    rf"\b(?:not\s+(?:open\s+to|eligible|available|accepting|considering)\b[^.;\n]{{0,45}}\b(?:visas?|sponsorship|sponsor\w*|{_OVERSEAS_APPLICANT_NOUN_SRC})|(?:visas?|sponsorship|sponsor\w*|overseas|international|non[-\s]?uk|outside\s+the\s+uk)\b[^,.;:\n]{{0,35}}\b(?:need\s+not\s+apply|(?:do\s+not|don't|cannot|can\s+not|can't|will\s+not|won't)\s+apply|(?:(?:are|is)\s+not|(?:will\s+not|won't|cannot|can\s+not|can't)\s+be|not)\s+(?:eligible|open|accepted|considered))|(?:overseas|international|non[-\s]?uk)\b[^.;:\n]{{0,25}},\s*need\s+not\s+apply\b|(?:cannot|can\s+not|can't|will\s+not|won't)\s+(?:accept|consider)\s+(?:visa\s+holders?|{_OVERSEAS_APPLICANT_NOUN_SRC})|(?:nobody|no[-\s]one|excluding)\b[^.;\n]{{0,45}}\b(?:visas?|sponsorship|sponsor\w*)|without\s+(?:a\s+)?(?:visa|sponsorship)\b|no\s+(?:visas?|sponsorship)\b)",
    re.IGNORECASE,
)
_PRE_ALT_NEG_RELATIVE_RE = re.compile(
    r"\b(?:not\s+(?:open\s+to|eligible|available|accepting|considering)|no\s+(?:visas?|sponsorship)|(?:those|anyone|applicants?|candidates?|people)\s+who\b[^.;\n]{0,45})$",
    re.IGNORECASE,
)
_SPONSOR_OR_UNLESS_ALT_RE = re.compile(
    r"(?:\bunless\s+(?:you|applicants?|candidates?)\s+(?:require|need|seek)\s+(?:a\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+)?(?:visa\s+)?(?:sponsorship|visa)\b|\b(?:or|unless)\s+(?:(?:be\s+)?eligible\s+for\s+(?:a\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+)?(?:visa\s+)?(?:sponsorship|visa)\b|(?:hold|have)\s+a\s+valid\s+(?:uk\s+)?(?:work\s+)?visa\b|(?:require|need)\s+(?:a\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+)?(?:visa\s+)?(?:sponsorship|visa)\b|willing\s+to\s+relocate\s+to\s+the\s+uk\b)|,\s*(?:have|hold)\s+(?:settled|pre[-\s]?settled|indefinite|a\s+valid)\b[^.;\n]{0,35}\s+or\s+(?:(?:be\s+)?eligible\s+for\s+|require\s+|need\s+)?(?:visa\s+)?sponsorship\b)",
    re.IGNORECASE,
)
_PRE_MATCH_NEGATION_RE = re.compile(
    r"(?:\b(?:(?:do|does|did|will|would|should)\s+not|don't|doesn't|didn't|won't|wouldn't|no\s+need\s+(?:for\s+(?:you|applicants?|candidates?)\s+)?to|need\s+not|not\s+(?:need(?:ed)?\s+to|required\s+to|necessary\s+to|have\s+to|necessarily))|\b(?:not|no))\s*$",
    re.IGNORECASE,
)
_RESIDENCE_START_DATE_TAIL_RE = re.compile(
    r"^\s+(?:(?:by|before|prior\s+to|upon|at|on|from)\s+(?:your\s+|their\s+|the\s+)?(?:time\s+of\s+)?(?:start(?:\s+date|ing)?|joining|commencement|commencing|employment|appointment|day\s+one|first\s+day)|by\s+the\s+time\s+(?:you|they|candidates?|applicants?)\s+(?:start|join|begin|commence)|before\s+joining|on\s+day\s+one|for\s+tax\s+purposes|(?:once|after|when|while)\s+(?:employed|hired|appointed|in\s+post|working|(?:you|they|candidates?|applicants?)\s+(?:start|join|begin|commence|are\s+employed))|upon\s+(?:employment|appointment|starting|joining)|during\s+(?:your\s+|their\s+)?employment)\b",
    re.IGNORECASE,
)
_RESIDENCE_START_DATE_SENTENCE_RE = re.compile(
    r"\b(?:residents?|based|living|residing|located)\b[^.;\n]{0,35}\b(?:(?:by|before|prior\s+to|upon|at|on|from)\s+(?:your\s+|their\s+|the\s+)?(?:time\s+of\s+)?(?:start(?:\s+date|ing)?|joining|commencement|commencing|employment|appointment|day\s+one|first\s+day)|by\s+the\s+time\s+(?:you|they|candidates?|applicants?)\s+(?:start|join|begin|commence)|before\s+joining|on\s+day\s+one|for\s+tax\s+purposes|(?:once|after|when|while)\s+(?:employed|hired|appointed|in\s+post|working|(?:you|they|candidates?|applicants?)\s+(?:start|join|begin|commence|are\s+employed))|upon\s+(?:employment|appointment|starting|joining)|during\s+(?:your\s+|their\s+)?employment)\b",
    re.IGNORECASE,
)
_ONLY_VERB_NOT_APPLY_RE = re.compile(
    r"^\s+(?:need\s+(?!(?:to\s+)?apply\b|to\s+submit\s+an?\s+application\b)|have\s+to\s+(?!apply\b)|require\s+to\s+(?!apply\b)|pay\b|get\b|receive\b|provide\b|submit\s+(?!an?\s+application\b)|show\b|bring\b|complete\b|attend\b|(?:(?:will|shall|may|can|would)\s+be|(?:are|is))\s+(?:(?:interviewed|assessed|tested)\s+(?:in\s+person|face[-\s]?to[-\s]?face|on[-\s]?site)|reimbursed|paid\s+(?:travel|expenses)|(?:asked|required)\s+to\s+attend\s+(?:in\s+person|on[-\s]?site))\b|for\s+(?:the\s+)?(?:(?:sc[-\s]?cleared|dv[-\s]?cleared|security[-\s]?cleared|defence)\s+(?:[a-z0-9-]+\s+){0,2}(?:team|roles?|posts?|positions?|projects?|work))\b)",
    re.IGNORECASE,
)
_BARE_LABEL_UK_OR_RTW_MENTION_RE = re.compile(r"\b(?:uk|united\s+kingdom|british|right\s+to\s+work)\b", re.IGNORECASE)
_BARE_LABEL_ELIGIBILITY_CUE_RE = re.compile(
    r"\b(?:british|right\s+to\s+work|only|must|need|needs|require|required|requires|open|consider\w*|accept\w*|eligib\w*|citizen\w*|national\w*|passport\w*|permit\w*|resident\w*|residing|living|based|located|restrict\w*|limit\w*|settled|indefinite|prefer\w*|expected|apply|applicants?|candidates?)\b",
    re.IGNORECASE,
)
_UK_DRIVING_LICENCE_ONLY_RE = re.compile(r"\buk\s+driving\s+licen[cs]e\b", re.IGNORECASE)
_ROUTINE_HARMLESS_RTW_OR_WELCOME_RE = re.compile(
    r"\b(?:right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+(?:checks?\b|(?:is\s+|are\s+)?not\s+(?:needed|required|necessary)\b|holders?\s+(?:are\s+)?(?:also\s+)?welcome\b)|(?:uk|british)[-\s]+(?:applicants?|candidates?|residents?|citizens?|nationals?|passport\s+holders?)\s+(?:and\s+(?:international|overseas)\s+(?:applicants?|candidates?)\s+)?(?:are\s+)?(?:also\s+)?welcome\b)",
    re.IGNORECASE,
)
_ONLY_VERB_HARMLESS_SENTENCE_RE = re.compile(
    r"\b(?:uk|british)[-\s]+(?:applicants?|candidates?|residents?|citizens?|nationals?)\s+only\s+(?:need\s+(?!(?:to\s+)?apply\b|to\s+submit\s+an?\s+application\b)|have\s+to\s+(?!apply\b)|require\s+to\s+(?!apply\b)|pay\b|get\b|receive\b|provide\b|submit\s+(?!an?\s+application\b)|show\b|bring\b|complete\b|attend\b|(?:(?:will|shall|may|can|would)\s+be|(?:are|is))\s+(?:(?:interviewed|assessed|tested)\s+(?:in\s+person|face[-\s]?to[-\s]?face|on[-\s]?site)|reimbursed|paid\s+(?:travel|expenses)|(?:asked|required)\s+to\s+attend\s+(?:in\s+person|on[-\s]?site))\b|for\s+(?:the\s+)?(?:(?:sc[-\s]?cleared|dv[-\s]?cleared|security[-\s]?cleared|defence)\s+(?:[a-z0-9-]+\s+){0,2}(?:team|roles?|posts?|positions?|projects?|work))\b)",
    re.IGNORECASE,
)


_SECONDARY_TAIL_LEADIN_RE = re.compile(
    r"^\s*[)\]]*\s*(?:[,.;:—–-]\s*|\b(?:and|or|but|however|although|though|yet)\b\s*)*",
    re.IGNORECASE,
)


def _has_secondary_exclusion_tail(after: str, allow_rtw: bool = False) -> bool:
    s = str(after or "")
    if not s.strip():
        return False
    if (_TRAILING_NATIONALITY_EXCLUSION_RE if allow_rtw else _TRAILING_APPLICANT_EXCLUSION_RE).search(s):
        return True
    tail_core = _SECONDARY_TAIL_LEADIN_RE.sub("", s).strip()
    if not tail_core:
        return False
    if _eval_not_open_overseas(tail_core):
        return True
    if _CROSS_SENTENCE_EXCLUSION_SHAPE_RE.search(tail_core):
        return True
    if _AMBIGUOUS_BARE_LABEL_RESTRICTION_RE.search(tail_core):
        return True
    if not allow_rtw and _has_strict_preexisting_rtw(tail_core):
        return True
    return False


def _classify_trailing_group_only_prefix(prefix: str) -> str:
    p = str(prefix or "").strip()
    if not p:
        return "role"
    if re.search(r"[)\]]$", p):
        return "role"
    if (
        _CLAUSE_OR_OPENER_PREFIX_RE.search(p)
        or _ROLE_OR_APPLICANT_PREFIX_RE.search(p)
        or _OCCUPATION_TITLE_NOUN_RE.search(p)
        or _STANDALONE_ROLE_CONTEXT_PREFIX_RE.search(p)
    ):
        return "role"
    if _PERK_OR_BENEFIT_PREFIX_RE.search(p):
        return "perk"
    return "unknown"


def _is_perk_group_only_sentence(text: str, allow_rtw: bool = False) -> bool:
    s = str(text or "").strip()
    tm = _TRAILING_NATIONALITY_EXCLUSION_RE.search(s)
    if not tm or tm.start() == 0 or not _GROUP_ONLY_TRAILING_RE.search(tm.group(0)):
        return False
    prefix = s[: tm.start()].strip()
    after = s[tm.end():]
    if _has_secondary_exclusion_tail(after, allow_rtw):
        return False
    return _classify_trailing_group_only_prefix(prefix) == "perk"


def _is_harmless_uk_context_sentence(text: str, allow_rtw: bool = False) -> bool:
    s = str(text or "")
    if _SCOPED_CLEARANCE_ROLE_HARMLESS_RE.search(s):
        return True
    if _eval_not_open_overseas(s):
        return False
    if _is_perk_group_only_sentence(s, allow_rtw):
        return True
    if (_TRAILING_NATIONALITY_EXCLUSION_RE if allow_rtw else _TRAILING_APPLICANT_EXCLUSION_RE).search(s):
        return False
    return bool(_NEGATED_UK_RESTRICTION_RE.search(s) or _LOCAL_HARMLESS_GOVERNOR_RE.search(s))


def _classify_restriction_sponsor_mention(text: str) -> str:
    s = str(text or "")
    if not s:
        return "no_mention"
    cleaned = _STRIP_VISA_FEES_PHRASE_RE.sub(" ", s)
    if not _ANY_SPONSOR_OR_VISA_MENTION_RE.search(cleaned):
        return "no_mention"
    if _TRAILING_HARD_CLAUSE_EXCLUSION_RE.search(s):
        return "negated_mention"
    if _classify_overseas_clause(s) == "no":
        return "negated_mention"
    if _CONDITIONAL_NO_SPONSORSHIP_START_RE.search(s) and _TRAILING_COMMA_BLANKET_EXCLUSION_RE.search(s):
        return "negated_mention"
    if _NEGATED_EXCLUSION_FRAME_RE.search(cleaned):
        return "negated_mention"
    if _CONDITIONAL_NO_SPONSORSHIP_NEEDED_RE.search(s):
        return "positive_yes"
    if _POSITIVE_OFFER_RE.search(s):
        if _has_unnegated_positive_offer(s):
            return "positive_yes"
        parts = re.split(r",?\s*\b(?:or|but|however|unless|otherwise)\b", s, flags=re.IGNORECASE)
        for part in parts[1:]:
            p = part.strip()
            if p and _POSITIVE_OFFER_RE.search(p) and _has_unnegated_positive_offer(p):
                return "positive_yes"
    m = _SPONSOR_OR_UNLESS_ALT_RE.search(s)
    if m and not _PRE_ALT_NEG_RELATIVE_RE.search(s[: m.start()]):
        return "positive_yes"
    return "ambiguous_none"


_CROSS_SENTENCE_ROLE_OPENER_RE = re.compile(
    r"^\s*(?:(?:\d{1,4}\s*[–—-]\s*|\(\s*for\s+(?:this|the|all|our|uk)\s+[^)]{1,30}\)\s*|(?:for|in)\s+(?:(?:this|the|all|our)\s+(?:(?:uk[-\s]?based|uk|permanent|fixed[-\s]?term|temporary|full[-\s]?time|part[-\s]?time)\s+)?(?:roles?|posts?|positions?|vacancies|jobs?|opportunities)|uk[-\s]?based\s+(?:roles?|posts?|positions?)|security\s+reasons)|(?:residency|residence|nationality|citizenship|passport|security(?:\s+(?:clearance|vetting|requirements?))?|clearance|vetting|eligibility|requirements?|right\s+to\s+work|work\s+authori[sz]ation|visa(?:\s+(?:&|and)\s+sponsorship|\s+sponsorship)?|sponsorship(?:\s+(?:&|and)\s+visa)?)(?=\s*:)|(?:please\s+)?note(?:\s+that)?|nb|important|sorry|strictly|open\s+to|unfortunately|regrettably|sadly|no(?=\s*[,:—–-]))(?:\s*[:,—–-]\s*|\s+|$))+",
    re.IGNORECASE,
)
_CROSS_SENTENCE_EXCLUSION_SHAPE_RE = re.compile(
    rf"^(?:[(\[]\s*)?(?:(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|residents?|citizens?|nationals?|passport\s+holders?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\s+only\b|(?:applicants?|candidates?)\s+from\s+the\s+(?:uk|united\s+kingdom)\s+only\b|{_UK_OR_IRISH_SRC}(?:,\s*irish)?(?:[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?))?(?:,|\s)+or\s+(?:(?:hold|have|with)\s+)?(?:settled|pre[-\s]?settled|indefinite\s+leave|ilr)\b[^.;\n]{{0,30}}\bonly\b|only\s+(?:(?:for|open\s+to|available\s+(?:to|for))\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)(?=\s*(?:$|[,.;:!—–-]|(?:will|can|may|should|(?:are\s+)?welcome|need\s+apply|need\s+to\s+apply|are\s+eligible)\b))|(?:(?:this|the)\s+(?:role|post|position|vacancy|job|opportunity)\s+is\s+)?(?:only\s+open\s+to|(?:restricted|limited)\s+to)\s+(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)\b|(?:(?:this|the)\s+(?:role|post|position|vacancy|job|opportunity)\s+is\s+)?not\s+(?:open|available)\s+to\s+{_OVERSEAS_APPLICANT_NOUN_SRC}|{_UK_OR_IRISH_SRC}\s+(?:passport\s+holders?|passports?|citizenship)\s+(?:only|(?:is\s+|are\s+)?(?:required|needed|mandatory|essential))\b|(?:{_UK_OR_IRISH_SRC}[-\s]+(?:only|based\s+only))(?=\s*(?:[)\]]|$|(?:role|post|position)\b|[,.;:!—–(-]\s*(?:$|sorry\b|unfortunately\b|regrettably\b|sadly\b|please\b|not\b|we\b|overseas\b|international\b|applicants?\b|candidates?\b|existing\b|right\b|must\b|valid\b|strictly\b|essential\b|mandatory\b|required\b|no\s+(?:sponsorship|visas?|exceptions?|overseas\s+(?:applicants?|candidates?))\b)))|(?:(?:all\s+|successful\s+)?(?:applicants?|candidates?)\s+|you\s+)?(?:must|need\s+to)\s+(?:be\s+(?:(?:a\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}\s+(?:citizen|national|resident|subject|passport\s+holder)s?|of\s+{_UK_OR_IRISH_SRC}\s+nationality\b|{_BARE_BRITISH_OR_IRISH_CLAUSE_END_SRC})|(?:already\s+)?(?:have|hold|possess)\s+(?:(?:a|an)\s+)?(?:(?:valid|current|full|existing)\s+)?{_UK_OR_IRISH_SRC}\s+(?:passports?|work\s+permits?|citizenship)\b)|we\s+(?:(?:can|will)\s+only\s+(?:accept|consider|hire|recruit|employ)|(?:are|'re)\s+only\s+(?:able\s+to\s+(?:accept|consider|hire|recruit|employ)|accepting|considering|hiring|recruiting|employing)|only\s+(?:accept|consider|hire|recruit|employ))\s+(?:applications?\s+from\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\b|(?:(?:this|the)\s+)?(?:role|post|position|vacancy|job|opportunity|this|the\s+role)\s+is\s+(?:(?:a\s+)?{_UK_OR_IRISH_SRC}[-\s]+only\s+(?:role|post|position|vacancy|job)\b|(?:open\s+to\s+|for\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|residents?|citizens?|nationals?|passport\s+holders?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))\s+only\b|{_UK_OR_IRISH_SRC}[-\s]+only(?=\s*(?:$|[,.;:!—–-]))))",
    re.IGNORECASE,
)
_AMBIGUOUS_BARE_LABEL_RESTRICTION_RE = re.compile(
    rf"\b(?:(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:(?:applicants?|candidates?|residents?|citizens?|nationals?|passport\s+holders?|based(?:\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?))?)\s+only|only\b|(?:work\s+permits?|passport\s+holders?|passports?|citizenship)\s+(?:only|(?:is\s+|are\s+)?(?:required|needed|mandatory|essential)))|(?:applicants?|candidates?)\s+from\s+the\s+(?:uk|united\s+kingdom)\s+only\b|{_UK_OR_IRISH_SRC}(?:,\s*irish)?(?:[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?))?(?:,|\s)+or\s+(?:(?:hold|have|with)\s+)?(?:settled|pre[-\s]?settled|indefinite\s+leave|ilr)\b[^.;\n]{{0,30}}\bonly\b|only\s+(?:open\s+to\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)\b|only\s+(?:applicants?|candidates?|people|individuals?)\s+with\s+(?:the\s+|a\s+|valid\s+|existing\s+)?right\s+to\s+work\b|(?:restricted|limited)\s+to\s+(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?)\b|not\s+(?:open|available)\s+to\s+{_OVERSEAS_APPLICANT_NOUN_SRC}|(?:must|need\s+to)\s+(?:already\s+)?(?:have|hold|possess)\s+(?:(?:a|an)\s+)?(?:(?:valid|current|full|existing)\s+)?{_UK_OR_IRISH_SRC}\s+(?:passports?|work\s+permits?|citizenship)\b|(?:must|need\s+to)\s+be\s+(?:(?:a\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}\s+(?:citizen|national|resident|subject|passport\s+holder)s?|of\s+{_UK_OR_IRISH_SRC}\s+nationality\b|{_BARE_BRITISH_OR_IRISH_CLAUSE_END_SRC})|only\s+(?:able\s+to\s+)?(?:accept|consider|hire|recruit|employ|accepting|considering|hiring|recruiting|employing)\s+(?:applications?\s+from\s+)?(?:sole\s+)?{_UK_OR_IRISH_SRC}[-\s]+(?:applicants?|candidates?|citizens?|residents?|nationals?|passport\s+holders?|workers?|based\s+(?:applicants?|candidates?|residents?|workers?|nationals?|citizens?)))\b",
    re.IGNORECASE,
)


def _classify_purpose_target(raw_target: str) -> str:
    target = re.sub(r"[,.;:!?)—–-]+$", "", str(raw_target or "")).strip()
    if not target:
        return "role"
    if _PERK_OR_BENEFIT_PREFIX_RE.search(target) or _EXTRA_HARMLESS_OVERSEAS_SUBJECT_RE.search(target):
        return "perk"
    if (
        _ROLE_OR_APPLICANT_PREFIX_RE.search(target)
        or _THIS_ROLE_OR_SPONSORSHIP_SUBJECT_RE.search(target)
        or _OCCUPATION_TITLE_NOUN_RE.search(target)
        or _PURPOSE_ROLE_OR_REASON_NOUN_RE.search(target)
        or _RESTRICTION_LABEL_PREFIX_RE.search(target)
    ):
        return "role"
    return "unknown"


def _classify_trailing_purpose_prefix(prefix: str, matched_head: str) -> str:
    p = str(prefix or "").strip()
    if not p:
        return ""
    pm = _TRAILING_PURPOSE_CLAUSE_RE.search(p)
    if pm:
        return _classify_purpose_target(pm.group(1))
    if re.match(r"^:\s*", matched_head or "") and len(p) <= 50 and not _CLAUSE_OR_OPENER_PREFIX_RE.search(p):
        if _PERK_OR_BENEFIT_PREFIX_RE.search(p) or _EXTRA_HARMLESS_OVERSEAS_SUBJECT_RE.search(p):
            return "perk"
        if (
            _ROLE_OR_APPLICANT_PREFIX_RE.search(p)
            or _THIS_ROLE_OR_SPONSORSHIP_SUBJECT_RE.search(p)
            or _STANDALONE_ROLE_CONTEXT_PREFIX_RE.search(p)
            or _RESTRICTION_LABEL_PREFIX_RE.search(p)
        ):
            return "role"
        return "unknown"
    return ""


def _classify_after_purpose_tail(after_match: str) -> str:
    am = _AFTER_PURPOSE_CLAUSE_RE.search(str(after_match or ""))
    if not am:
        return ""
    return _classify_purpose_target(am.group(1))


def _is_restriction_tail_harmless(matched_text: str, after_match: str, allow_rtw: bool = False) -> bool:
    if (_TRAILING_NATIONALITY_EXCLUSION_RE if allow_rtw else _TRAILING_APPLICANT_EXCLUSION_RE).search(after_match):
        return False
    if re.search(r"\bonly$", matched_text, re.IGNORECASE) and _ONLY_VERB_NOT_APPLY_RE.search(after_match):
        return True
    if re.search(r"residents?$", matched_text, re.IGNORECASE) and _RESIDENCE_START_DATE_TAIL_RE.search(after_match):
        return True
    return False


def _eval_cross_sentence_nationality_exclusion(text: str) -> str:
    s = _unwrap_outer_parens(text)
    if not s or _is_harmless_uk_context_sentence(s, True):
        return ""
    cond_m = _CONDITIONAL_UK_RESIDENT_LEAD_RE.search(s)
    overseas_cls = (
        "no"
        if cond_m and _eval_not_open_overseas(s[cond_m.end():]) == "no"
        else _classify_overseas_clause(s)
    )
    if overseas_cls == "no":
        mention = _classify_restriction_sponsor_mention(s)
        if mention == "positive_yes":
            return ""
        if mention == "ambiguous_none":
            return "none"
        return "no"
    if overseas_cls == "harmless" and not _NATIONALITY_HARD_LIMIT_RE.search(s) and not _has_strict_preexisting_rtw(s):
        return ""
    if overseas_cls == "none" and not _NATIONALITY_HARD_LIMIT_RE.search(s) and not _has_strict_preexisting_rtw(s):
        return "none"
    overseas_verdict = "" if overseas_cls == "harmless" else overseas_cls
    if cond_m:
        after_cond = s[cond_m.end():]
        cond_tail = re.sub(r"^[^,;:—–-]{0,60}[,;:—–-]\s*", "", after_cond).strip() or after_cond.strip()
        if not _CONDITIONAL_TAIL_NEGATED_RE.search(after_cond):
            if _is_harmless_uk_context_sentence(cond_tail, True):
                return overseas_verdict
            if _CONDITIONAL_TAIL_BLANKET_EXCLUSION_RE.search(after_cond):
                mention = _classify_restriction_sponsor_mention(s)
                if mention == "positive_yes":
                    return ""
                if mention == "ambiguous_none":
                    return "none"
                return "no"
        if _eval_not_open_overseas(after_cond) != "no":
            return overseas_verdict or "none"
    had_explicit_role_context = bool(_FOR_EXPLICIT_ROLE_OPENER_RE.search(s))
    core = _CROSS_SENTENCE_ROLE_OPENER_RE.sub("", s).strip()
    if not core:
        return overseas_verdict
    m = _CROSS_SENTENCE_EXCLUSION_SHAPE_RE.search(core)
    ambiguous_group_prefix = False
    if m:
        after_match = core[m.end():]
    else:
        tm = _TRAILING_NATIONALITY_EXCLUSION_RE.search(core)
        if not tm or tm.start() == 0:
            am = _AMBIGUOUS_MUST_BE_BRITISH_NOUN_RE.search(core)
            if am and not _PRE_MATCH_NEGATION_RE.search(core[max(0, am.start() - 40): am.start()]):
                if _classify_restriction_sponsor_mention(s) != "positive_yes":
                    return "none"
            return overseas_verdict
        if _PRE_MATCH_NEGATION_RE.search(core[max(0, tm.start() - 40): tm.start()]):
            return overseas_verdict
        m = tm
        after_match = core[tm.end():]
        if not _has_secondary_exclusion_tail(after_match, True):
            prefix_str = core[: tm.start()].strip()
            if _GROUP_ONLY_TRAILING_RE.search(tm.group(0)):
                prefix_cls = _classify_trailing_group_only_prefix(prefix_str)
                if prefix_cls == "perk":
                    return overseas_verdict
                if prefix_cls == "unknown":
                    ambiguous_group_prefix = True
                elif prefix_cls == "role":
                    had_explicit_role_context = True
            elif re.search(r"(?:must|need\s+to)\s+(?:already\s+)?(?:be|have|hold|possess)\b", tm.group(0), re.IGNORECASE):
                purpose_cls = _classify_trailing_purpose_prefix(prefix_str, tm.group(0))
                if purpose_cls == "perk":
                    return overseas_verdict
                if purpose_cls == "unknown":
                    ambiguous_group_prefix = True
                elif purpose_cls == "role":
                    had_explicit_role_context = True
    if _is_restriction_tail_harmless(m.group(0), after_match, True):
        return overseas_verdict
    if not _HARD_ALT_OR_LIMIT_RE.search(after_match) and not _has_strict_preexisting_rtw(after_match) and not _has_secondary_exclusion_tail(after_match, True):
        if _HARMLESS_ALT_TAIL_RE.search(after_match):
            return overseas_verdict
        if (
            _UNRECOGNISED_OR_ALT_TAIL_RE.search(after_match)
            or (re.search(r"(?:residents?|passports?)$", m.group(0), re.IGNORECASE) and _UNRECOGNISED_TIME_TAIL_RE.search(after_match))
        ):
            ambiguous_group_prefix = True
    if not had_explicit_role_context and not _has_secondary_exclusion_tail(after_match, True):
        after_purpose_cls = _classify_after_purpose_tail(after_match)
        if after_purpose_cls == "perk":
            return overseas_verdict
        if after_purpose_cls == "unknown":
            ambiguous_group_prefix = True
    mention = _classify_restriction_sponsor_mention(s)
    if mention == "positive_yes":
        return ""
    if mention == "ambiguous_none":
        return "none"
    if ambiguous_group_prefix and mention == "no_mention":
        return "none"
    return "no"


def _eval_ambiguous_bare_label_restriction(text: str) -> str:
    s = _unwrap_outer_parens(text)
    if not s or _is_harmless_uk_context_sentence(s):
        return ""
    cond_m = _CONDITIONAL_UK_RESIDENT_LEAD_RE.search(s)
    overseas_cls = (
        "no"
        if cond_m and _eval_not_open_overseas(s[cond_m.end():]) == "no"
        else _classify_overseas_clause(s)
    )
    if overseas_cls == "no":
        mention = _classify_restriction_sponsor_mention(s)
        if mention == "positive_yes":
            return ""
        if mention == "ambiguous_none":
            return "none"
        return "no"
    has_rtw = _has_strict_preexisting_rtw(s)
    if overseas_cls == "harmless" and not has_rtw and not _NATIONALITY_HARD_LIMIT_RE.search(s):
        return ""
    if overseas_cls == "none" and not has_rtw and not _NATIONALITY_HARD_LIMIT_RE.search(s):
        return "none"
    overseas_verdict = "" if overseas_cls == "harmless" else overseas_cls
    if cond_m:
        after_cond = s[cond_m.end():]
        cond_tail = re.sub(r"^[^,;:—–-]{0,60}[,;:—–-]\s*", "", after_cond).strip() or after_cond.strip()
        if not _CONDITIONAL_TAIL_NEGATED_RE.search(after_cond):
            if _is_harmless_uk_context_sentence(cond_tail, False):
                return overseas_verdict
            if _CONDITIONAL_TAIL_BLANKET_EXCLUSION_RE.search(after_cond):
                mention = _classify_restriction_sponsor_mention(s)
                if mention == "positive_yes":
                    return ""
                if mention == "ambiguous_none":
                    return "none"
                return "no"
        if _eval_not_open_overseas(after_cond) != "no":
            return overseas_verdict or "none"
    had_explicit_role_context = bool(_FOR_EXPLICIT_ROLE_OPENER_RE.search(s))
    ambiguous_group_prefix = False
    if not has_rtw:
        m = _AMBIGUOUS_BARE_LABEL_RESTRICTION_RE.search(s)
        if not m:
            return overseas_verdict
        if _PRE_MATCH_NEGATION_RE.search(s[max(0, m.start() - 40): m.start()]):
            return overseas_verdict
        after_m = s[m.end():]
        if _is_restriction_tail_harmless(m.group(0), after_m):
            return overseas_verdict
        if not _HARD_ALT_OR_LIMIT_RE.search(after_m) and not _has_strict_preexisting_rtw(after_m) and not _has_secondary_exclusion_tail(after_m, False):
            if _HARMLESS_ALT_TAIL_RE.search(after_m):
                return overseas_verdict
            if (
                _UNRECOGNISED_OR_ALT_TAIL_RE.search(after_m)
                or (re.search(r"(?:residents?|passports?)$", m.group(0), re.IGNORECASE) and _UNRECOGNISED_TIME_TAIL_RE.search(after_m))
            ):
                ambiguous_group_prefix = True
        tm = _TRAILING_NATIONALITY_EXCLUSION_RE.search(s)
        if tm and tm.start() > 0 and not _has_secondary_exclusion_tail(s[tm.end():], False):
            prefix_str = s[: tm.start()].strip()
            if _GROUP_ONLY_TRAILING_RE.search(tm.group(0)):
                prefix_cls = _classify_trailing_group_only_prefix(prefix_str)
                if prefix_cls == "perk":
                    return overseas_verdict
                if prefix_cls == "unknown":
                    ambiguous_group_prefix = True
                elif prefix_cls == "role":
                    had_explicit_role_context = True
            elif re.search(r"(?:must|need\s+to)\s+(?:already\s+)?(?:be|have|hold|possess)\b", tm.group(0), re.IGNORECASE):
                purpose_cls = _classify_trailing_purpose_prefix(prefix_str, tm.group(0))
                if purpose_cls == "perk":
                    return overseas_verdict
                if purpose_cls == "unknown":
                    ambiguous_group_prefix = True
                elif purpose_cls == "role":
                    had_explicit_role_context = True
        if not had_explicit_role_context and not _has_secondary_exclusion_tail(after_m, False):
            after_purpose_cls = _classify_after_purpose_tail(after_m)
            if after_purpose_cls == "perk":
                return overseas_verdict
            if after_purpose_cls == "unknown":
                ambiguous_group_prefix = True
    mention = _classify_restriction_sponsor_mention(s)
    if mention == "positive_yes":
        return ""
    if mention == "ambiguous_none":
        return "none"
    if ambiguous_group_prefix and mention == "no_mention":
        return "none"
    return "no"


def _is_perk_scoped_purpose_sentence(text: str) -> bool:
    s = _unwrap_outer_parens(text)
    if not s or _FOR_EXPLICIT_ROLE_OPENER_RE.search(s):
        return False
    tm = _TRAILING_NATIONALITY_EXCLUSION_RE.search(s)
    if tm and tm.start() > 0 and not _has_secondary_exclusion_tail(s[tm.end():], False):
        if re.search(r"(?:must|need\s+to)\s+(?:already\s+)?(?:be|have|hold|possess)\b", tm.group(0), re.IGNORECASE):
            if _classify_trailing_purpose_prefix(s[: tm.start()].strip(), tm.group(0)) == "perk":
                return True
    m = _AMBIGUOUS_BARE_LABEL_RESTRICTION_RE.search(s)
    if m and not _PRE_MATCH_NEGATION_RE.search(s[max(0, m.start() - 40): m.start()]):
        after_m = s[m.end():]
        if not _has_secondary_exclusion_tail(after_m, False) and _classify_after_purpose_tail(after_m) == "perk":
            return True
    return False


def _is_ambiguous_bare_label_uk_or_rtw_fallback(text: str) -> bool:
    s = str(text or "").strip()
    if not s or not _BARE_LABEL_UK_OR_RTW_MENTION_RE.search(s):
        return False
    if not _BARE_LABEL_ELIGIBILITY_CUE_RE.search(s):
        return False
    if (
        _UK_DRIVING_LICENCE_ONLY_RE.search(s)
        and not re.search(
            r"\b(?:british|right\s+to\s+work|only|citizen\w*|national\w*|passport\w*|permit\w*|resident\w*|based|live|living|residing|located|relocate|settled|indefinite|applicants?|candidates?)\b",
            s,
            re.IGNORECASE,
        )
    ):
        return False
    if _classify_restriction_sponsor_mention(s) == "positive_yes":
        return False
    if (
        _is_harmless_uk_context_sentence(s)
        or _is_perk_scoped_purpose_sentence(s)
        or _is_label_reassurance_next_line(s)
        or (bool(_ROUTINE_HARMLESS_RTW_OR_WELCOME_RE.search(s)) and not _TRAILING_APPLICANT_EXCLUSION_RE.search(s))
        or (bool(_RESIDENCE_START_DATE_SENTENCE_RE.search(s)) and not _TRAILING_APPLICANT_EXCLUSION_RE.search(s))
        or (bool(_ONLY_VERB_HARMLESS_SENTENCE_RE.search(s)) and not _TRAILING_APPLICANT_EXCLUSION_RE.search(s))
        or (
            bool(re.search(r"\bright\s+to\s+work\b", s, re.IGNORECASE))
            and bool(_START_DATE_RTW_RE.search(s))
            and not re.search(r"\b(?:citizen|national|passport)\b", s, re.IGNORECASE)
        )
    ):
        return False
    return True


_STRICT_PREEXISTING_RTW_SRC = (
    r"\b(?:(?:already\s+(?:have|hold)|must\s+(?:already\s+)?(?:have|hold)|need\s+to\s+(?:already\s+)?(?:have|hold))\s+(?:a\s+|the\s+|valid\s+|full\s+|current\s+|existing\s+)?right\s+to\s+work(?!\s+(?:checks?|verif|documents?|evidence|proof|process|status\s+check))|"
    r"(?:existing|current)\s+right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?(?:\s+(?:is\s+|are\s+)?(?:required|essential|mandatory|needed)(?!\s+checks?)|(?=\s*(?:$|[,.;!)]))))\b"
)
_RESTRICTIVE_UK_RTW_RE = re.compile(
    rf"(?:{_NATIONALITY_ONLY_SRC}|{_STRICT_PREEXISTING_RTW_SRC}|\bright\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+(?:is\s+)?(?!not\s+)(?:required|essential|mandatory|needed)(?!\s+checks?)\b)",
    re.IGNORECASE,
)
_STRICT_PREEXISTING_RTW_RE = re.compile(_STRICT_PREEXISTING_RTW_SRC, re.IGNORECASE)
_START_DATE_RTW_RE = re.compile(
    r"\b(?:(?:before|by|prior\s+to|upon|at)\s+(?:your\s+|the\s+)?start(?:\s+date|ing)?|before\s+(?:you\s+start|joining)|on\s+day\s+one)\b",
    re.IGNORECASE,
)


def _has_strict_preexisting_rtw(text: str) -> bool:
    s = str(text or "")
    if _START_DATE_RTW_RE.search(s):
        return False
    m = _STRICT_PREEXISTING_RTW_RE.search(s)
    if not m:
        return False
    return not _PRE_MATCH_NEGATION_RE.search(s[max(0, m.start() - 40): m.start()])


_LEADING_NO_RTW_NEEDED_RE = re.compile(
    r"^no\s+(?:(?:existing|current)\s+)?right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+(?:is\s+)?(?:needed|necessary)\b",
    re.IGNORECASE,
)


def _has_restrictive_uk_rtw(text: str) -> bool:
    s = str(text or "")
    nl = s.find("\n")
    head = _LEADING_NO_RTW_NEEDED_RE.sub("", (s[:nl] if nl >= 0 else s)[:140])
    return bool(_RESTRICTIVE_UK_RTW_RE.search(head))


_NO_PUNCT_CONT_SRC = (
    r"(?:sorry|apologies|unfortunately|regrettably|sadly|longer(?!\s+than\b)|"
    r"british\s+(?:citizens?|nationals?|passports?)|"
    r"uk\s+(?:only|applicants?|residents?|citizens?|passports?|work\s+permits?)|work\s+permits?|"
    r"(?:existing\s+|current\s+)?right\s+to\s+work|applicants?\s+must|candidates?\s+must|you\s+must|must\s+have|cannot|can\s+not|can't|"
    r"do\s+not|don't|will\s+not|won't|we|this|for|currently|presently|at\s+(?:this|present|the\s+moment)|not|"
    r"available|offered|provided|cos|certificate|unable|ineligible|"
    r"(?:visa\s+)?sponsorship(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|needed|required|experience)\b)|"
    r"visas?(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|needed|required|experience)\b))\b"
)

_NO_SPACE_CONT_SRC = (
    r"(?:sorry|apologies|unfortunately|regrettably|sadly|longer(?!\s+than\b)|"
    r"british\s+(?:citizens?|nationals?|passports?)|"
    r"uk\s+(?:only|applicants?|residents?|citizens?|passports?|work\s+permits?)|work\s+permits?|"
    r"applicants?\s+must|candidates?\s+must|you\s+must|must\s+have|cannot|can\s+not|can't|"
    r"do\s+not|don't|will\s+not|won't|we|this|for|currently|presently|at\s+(?:this|present|the\s+moment)|not|"
    r"available|offered|provided|cos|certificate|unable|ineligible|"
    r"(?:visa\s+)?sponsorship(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|needed|required|experience)\b)|"
    r"visas?(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|needed|required|experience)\b))\b"
)

_COLON_FIELD_LOOKAHEAD_SRC = (
    r"(?!(?:(?:visa|sponsorship)\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|needed|required|experience)\b|"
    r"(?:existing\s+|current\s+)?right\s+to\s+work\b))(?=[a-z0-9/&()-]+(?:\s+[a-z0-9/&()-]+){0,4}\s*:)"
)

_NOT_CONT_COLON_FIELD_SRC = (
    rf"(?!(?:\s*:|\s+(?!{_KNOWN_NEXT_FIELD_LABEL_SRC})[a-z0-9/&()-]+(?:\s+(?!{_KNOWN_NEXT_FIELD_LABEL_SRC})[a-z0-9/&()-]+){{0,2}}\s*:))"
)

_DASH_REASSURANCE_TAIL_RE = re.compile(
    rf"^(?:no\.\s*{_NO_ABBREV_FOLLOW_SRC}|(?:no\.{_NO_NUM_RANK_EXEMPT_SRC}|"
    r"no-(?:fee|fees|cost|costs|charge|charges|nonsense|obligation|hassle|pressure|strings|ego|blame|bias|jargon|faff|tie|clawback|deposit|commission|micromanagement)\b|"
    r"no\s+(?:longer\s+than\b|(?:(?:prior|previous|formal|existing|uk|industry|clinical|commercial|relevant)\s+){0,3}"
    r"(?:degree|degrees|qualifications?|experience|background|training)\s+(?:is\s+|are\s+)?(?:required|needed|necessary|essential)\b|"
    r"(?:(?:upfront|hidden|extra|additional|application|relocation|visa|sponsorship)\s+){0,2}"
    r"(?:fees?|costs?|charges?|clawbacks?|repayments?|deductions?|tie[-\s]?ins?|weekend\s+work|weekends|night\s+shifts?|nights|"
    r"shift\s+work|shifts|on[-\s]?call|overtime|travel|commute|commuting|micromanagement|"
    r"agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies)|problem|issue|barrier|obligation|need\s+to\s+worry)\b|"
    r"(?:visa|sponsorship)\s+(?:needed|required|experience)\b|"
    rf"(?:existing\s+|current\s+)?right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+(?:is\s+)?(?:needed|necessary)\b)){_NOT_CONT_COLON_FIELD_SRC})",
    re.IGNORECASE,
)

_NO_VISA_OR_ABBREV_HEAD_RE = re.compile(
    rf"^no(?:\s+(?:(?:upfront|hidden|extra|additional|application|relocation|visa|sponsorship)\s+){{0,2}}(?:fees?|costs?|charges?|clawbacks?|repayments?)|\s+(?:visa|sponsorship)\s+(?:needed|required|experience)|\.\s*{_NO_ABBREV_FOLLOW_SRC})",
    re.IGNORECASE,
)


def _is_dash_reassurance_tail(after_lead: str) -> bool:
    return bool(_DASH_REASSURANCE_TAIL_RE.search(after_lead)) and not _has_restrictive_uk_rtw(after_lead)


_KV_INLINE_NONE_SRC = (
    r"none\b(?!\s+of\s+(?:the\s+|our\s+)?(?:visa|sponsorship|relocation|application)\s+(?:fees?|costs?|charges?)\b)"
)
_KV_INLINE_NONE_RE = re.compile(rf"^{_KV_INLINE_NONE_SRC}", re.IGNORECASE)

_DASH_NO_REFUSAL_RE = re.compile(
    rf"^no(?:\s*$|\s*(?:[!,;:–—)|/•·\]]|{_NO_DOT_REFUSAL_SRC})(?!{_KV_NO_STD_EXEMPT_AFTER_PUNCT_SRC})|"
    rf"\s*\((?!{_KV_NO_STD_EXEMPT_AFTER_PUNCT_SRC})|\s+-\s+|"
    r"\s+right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+(?:is\s+)?(?:required|essential|mandatory)\b|"
    rf"\s+{_NO_SPACE_CONT_SRC}|\s+{_COLON_FIELD_LOOKAHEAD_SRC})",
    re.IGNORECASE,
)


def _is_dash_no_refusal(after_lead: str) -> bool:
    if _DASH_NO_REFUSAL_RE.search(after_lead):
        return True
    return bool(_NO_VISA_OR_ABBREV_HEAD_RE.search(after_lead)) and _has_restrictive_uk_rtw(after_lead)

_BARE_COLON_NO_AGENCY_EXEMPT_RE = re.compile(
    r"^\s+(?:agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies))\b(?!(?:\s+[a-z0-9/&()-]+){0,4}\s*:)",
    re.IGNORECASE,
)


def _matches_kv_neg_non_no(text: str) -> bool:
    if not _NEG_ANSWER_FIRST_WORD_RE.search(text):
        return False
    lm = _LEADIN_ADVERB_RE.search(text)
    rest = text[lm.end():] if lm else text
    if lm and _LEADIN_NOT_REFUSAL_RE.search(rest):
        return True
    if _matches_we_cannot_refusal(rest):
        return True
    if re.match(r"^never\b", rest, re.IGNORECASE) and _matches_complete_neg_tail(rest[5:]):
        return True
    if _KV_NEG_CANNOT_BE_INLINE_HEAD_RE.search(rest):
        return True
    if _KV_INLINE_NONE_RE.search(rest) or re.match(r"^(?:n/a|false)\b", rest, re.IGNORECASE):
        return True
    cm = _CURRENTLY_PREFIX_RE.search(rest)
    after_cur = rest[cm.end():] if cm else rest
    if re.match(r"^(?:unavailable|ineligible)\b", after_cur, re.IGNORECASE):
        return True
    ny = re.match(r"^not\s+yet\b", after_cur, re.IGNORECASE)
    if ny and _matches_complete_neg_tail(after_cur[ny.end():]):
        return True
    if _KV_INLINE_NOT_HEAD_RE.search(after_cur):
        return True
    if _matches_unable_refusal(after_cur):
        return True
    return False

_UNANSWERED_YES_NO_OPTION_RE = re.compile(
    r"\b(?:(?:uk|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|work)\s+)?(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)(?:\s+(?:(?:is|are)\s+)?(?:available|offered|provided|supported|included|eligible|status|eligibility|options?))?\s*[:?–—-]\s*\(?\s*(?:yes\s*/\s*no|no\s*/\s*yes|yes\s+or\s+no|no\s+or\s+yes)\s*\)?",
    re.IGNORECASE,
)

_BARE_YES_NO_OPTION_ANSWER_RE = re.compile(
    r"^\(?\s*(?:yes\s*/\s*no|no\s*/\s*yes|yes\s+or\s+no|no\s+or\s+yes)\s*\)?[.!]?$",
    re.IGNORECASE,
)

_YES_KEY_VALUE_RE = re.compile(
    r"(^|[,;|(/]|\s+-\s+|\s+[—–]\s+|\b(?:location|salary|pay|compensation|remuneration|job\s+type|contract(?:\s+type)?|employment\s+type|work(?:ing)?\s+(?:pattern|hours?|type|arrangement)|hours?|duration|department|team|category|sector|grade|band|level|experience|start\s+date|closing\s+date|deadline|reference|ref|benefits?|perks?|relocation|remote|hybrid|permanent|full[-\s]?time|part[-\s]?time|fixed[-\s]?term|temporary)\s+|£\d[\d,.]{0,12}k?(?:\s*(?:[–—-]|to)\s*£?\d[\d,.]{0,12}k?)?(?:\s*(?:p\.?a\.?|per\s+(?:annum|year|hour)|/(?:yr|hr)))?\s+)\s*(?:(?:uk|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|work)\s+)?(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)(?:\s+(?:(?:is|are)\s+)?(?:available|offered|provided|supported|included|eligible|status|eligibility|options?))?\s*[:?–—-]\s*(?:yes|true)\b(?!\s*/\s*no\b|\s+or\s+no\b|\s*,?\s*(?:to|for)\s+(?:no\s+one|nobody)\b)",
    re.IGNORECASE,
)

_YES_KV_CLAUSE_BOUNDARY_RE = re.compile(r"[;|(\n]|\s+[–—-]\s+")

_YES_KV_APPLICANT_CLAUSE_RE = re.compile(
    r"(?:^\s*check|\b(?:(?:visas?|sponsorship|work\s+permits?)\s+(?:required|needed)|need|needs|needing|require|requires|requiring|seek|seeks|seeking|want|wants|wanting|looking\s+for|have|has|had|having|reliant\s+on|rely(?:ing)?\s+on|dependent\s+on|select|selected|choose|chosen|tick|ticked|(?:please|to|if|and|or)\s+check|checked|answer|answered|reply|replied|enter|entered|mark|marked))\b(?:(?:\s*[,/&-]\s*|\s+)(?:a|an|the|any|my|your|their|current|future|uk|work|skilled|worker|health|care|tier\s*2|visa|visas|sponsorship|permanent|temporary|full[-\s]?time|part[-\s]?time|fixed[-\s]?term|contract|relocation|employer|company|employment|right|to|permission|authorisation|authorization|status|certificate|certificates|of|cos|or|and)\b){0,12}(?:\s*[,/& -])?\s*$",
    re.IGNORECASE,
)


def _matches_yes_key_value(sentence: str) -> bool:
    for m in _YES_KEY_VALUE_RE.finditer(sentence):
        label_start = m.start() + len(m.group(1) or "")
        up_to_label = sentence[:label_start]
        clause_start = 0
        for bm in _YES_KV_CLAUSE_BOUNDARY_RE.finditer(up_to_label):
            clause_start = bm.end()
        clause_before = up_to_label[clause_start:]
        if not _YES_KV_APPLICANT_CLAUSE_RE.search(clause_before):
            return True
    return False


_SPONSOR_KEY_BASE_SRC = (
    r"\b(?:(?:uk|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|work)\s+)?"
    r"(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)"
)
_SPONSOR_KEY_PRED_SRC = (
    r"(?:\s+(?:(?:is|are)\s+)?(?:available|offered|provided|supported|included|eligible|status|eligibility|options?))"
)
_SPONSOR_KEY_FULL_SRC = f"{_SPONSOR_KEY_BASE_SRC}{_SPONSOR_KEY_PRED_SRC}?"

_SPONSOR_KEY_DELIM_RE = re.compile(
    rf"{_SPONSOR_KEY_BASE_SRC}({_SPONSOR_KEY_PRED_SRC})?\s*([:?–—-])\s*",
    re.IGNORECASE,
)


_COLON_NO_ABBREV_EXEMPT_RE = re.compile(r"^\.\s*of\b", re.IGNORECASE)


def _matches_no_key_value(sentence: str) -> bool:
    if not _HAS_KV_DELIM_RE.search(sentence):
        return False
    for m in _SPONSOR_KEY_DELIM_RE.finditer(sentence):
        has_pred = bool(m.group(1))
        delim = m.group(2)
        after = sentence[m.end():]
        if _matches_kv_neg_non_no(after):
            return True
        lm = _LEADIN_ADVERB_RE.search(after)
        after_lead = after[lm.end():] if lm else after
        if re.match(r"^no\b", after_lead, re.IGNORECASE):
            if delim in (":", "?"):
                tail = after_lead[2:]
                if (
                    not (_COLON_NO_ABBREV_EXEMPT_RE.search(tail) and not _has_restrictive_uk_rtw(tail))
                    and not _KV_NO_STD_EXEMPT_RE.search(tail)
                    and (has_pred or not _BARE_COLON_NO_AGENCY_EXEMPT_RE.search(tail))
                ):
                    return True
            elif not _is_dash_reassurance_tail(after_lead) and _is_dash_no_refusal(after_lead):
                return True
    return False

_REFUSAL_NOT_A_SPONSOR_RE = re.compile(
    r"\b(?:(?:are|is|am)\s+not\s+(?:currently\s+)?a\s+(?:uk\s+|home\s+office\s+)?(?:licensed\s+|registered\s+)?sponsor|(?:do\s+not|don't|does\s+not|doesn't|cannot|can\s+not|can't)\s+(?:currently\s+|presently\s+)?(?:hold|have)\s+(?:a\s+|an\s+|the\s+|any\s+)?(?:uk\s+|home\s+office\s+|skilled\s+worker\s+)?(?:sponsor(?:ship)?\s+licen[cs]e|(?:ability|capacity|permission|budget|option|plans?|means)\s+to\s+(?:sponsor|offer|provide|support))|(?:have|has|hold|holds)\s+no\s+(?:uk\s+|home\s+office\s+|skilled\s+worker\s+)?(?:sponsor(?:ship)?\s+licen[cs]e|(?:ability|capacity|permission|budget|option|plans?|means)\s+to\s+(?:sponsor|offer|provide|support)))\b",
    re.IGNORECASE,
)

_REFUSAL_DIRECT_SPONSOR_VERB_RE = re.compile(
    r"(?:\b(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|shall\s+not|shan't|do\s+not|don't|does\s+not|doesn't|did\s+not|didn't|(?:have|has|had)\s+not|haven't|hasn't|hadn't|(?:are|is|am|was|were)\s+not|aren't|isn't|wasn't|weren't|unable|never|no\s+longer|(?<!\bmay\s)(?<!\bmight\s)not)|['’](?:re|s|m)\s+not)\s+(?:(?:currently|presently|usually|normally|typically|generally|routinely|ordinarily|unfortunately|regrettably|sadly|ever|yet|be|been|being|to)\s+)*(?:(?:able|unable|possible|in\s+a\s+position|looking|planning|willing|prepared|permitted|allowed|authorised|authorized|eligible|licensed|licenced)\s+to\s+)?(?:(?:currently|presently|usually|normally|typically|generally|routinely|ordinarily|yet)\s+)?sponsor(?:ing|ed)?\b",
    re.IGNORECASE,
)

_REFUSAL_OFFER_VERB_WITH_VISA_OBJ_RE = re.compile(
    r"(?:\b(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|shall\s+not|shan't|do\s+not|don't|does\s+not|doesn't|did\s+not|didn't|(?:have|has|had)\s+not|haven't|hasn't|hadn't|(?:are|is|am|was|were)\s+not|aren't|isn't|wasn't|weren't|unable|never|no\s+longer|(?<!\bmay\s)(?<!\bmight\s)not)|['’](?:re|s|m)\s+not)\s+(?:(?:currently|presently|usually|normally|typically|generally|routinely|ordinarily|unfortunately|regrettably|sadly|ever|yet|be|been|being|to)\s+)*(?:(?:able|unable|possible|in\s+a\s+position|looking|planning|willing|prepared|permitted|allowed|authorised|authorized)\s+to\s+)?(?:(?:currently|presently|usually|normally|typically|generally|routinely|ordinarily|yet)\s+)?(?:offer\w*|provid\w*|support\w*|grant\w*|issu\w*|assign\w*|includ\w*|attract\w*|facilitat\w*|extend\w*|arrange\w*|qualif\w*\s+for|eligib\w*\s+for|suitab\w*\s+for|open\s+to|availab\w*\s+(?:for|to)|meet\w*\s+(?:the\s+)?(?:criteria|requirements?|eligibility|threshold)\s+for)\s+(?:(?:you|candidates?|applicants?|employees?|staff|new\s+hires?)\s+)?(?:any\s+(?:form|type|kind)\s+of\s+|any\s+|a\s+|an\s+|uk\s+|work\s+|employment\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|relocation\s+(?:or|and)\s+|relocation\s*,\s*|accommodation\s*,\s*(?:or\s+)?|accommodation\s+(?:or|and)\s+){0,6}(?:visas?|work\s+visas?|(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship|(?:candidates?|applicants?|individuals?|people|those)\s+(?:who\s+)?(?:currently\s+|now\s+|or\s+in\s+the\s+future\s+)*(?:require|requiring|need|needing|seek|seeking)\s+(?:a\s+|uk\s+|visa\s+|work\s+|skilled\s+worker\s+){0,2}(?:visas?|sponsorship|certificates?\s+of\s+sponsorship))\b",
    re.IGNORECASE,
)

_REFUSAL_INELIGIBLE_OR_NEITHER_RE = re.compile(
    r"\b(?:(?:in|non[-\s]?)eligible\s+(?:for|to\s+(?:receive|obtain|attract|be\s+offered))\s+(?:any\s+|a\s+|an\s+|uk\s+|work\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|visa\s+){0,4}(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)|neither\b[^.?!;\n]{0,60}\bnor\b[^.?!;\n]{0,40}\b(?:visas?|work\s+visas?|(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)|neither\b[^.?!;\n]{0,30}\b(?:visas?|(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)\b[^.?!;\n]{0,60}\bnor\b|(?:must|should)\s+not\s+(?:currently\s+|now\s+|or\s+in\s+the\s+future\s+)?(?:require|need)\b[^.?!;\n]{0,45}\b(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)|(?:please\s+)?(?:do\s+not|don't)\s+apply\s+if\s+you\s+(?:currently\s+|now\s+|or\s+in\s+the\s+future\s+)?(?:require|need)\b[^.?!;\n]{0,45}\b(?:visas?|sponsorship|certificates?\s+of\s+sponsorship))\b",
    re.IGNORECASE,
)

_REFUSAL_HIRING_VISA_CANDIDATES_RE = re.compile(
    r"(?:(?:\b(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|do\s+not|don't|does\s+not|doesn't|(?:are|is|am|was|were)\s+not|aren't|isn't|unable\s+to|no\s+longer|(?<!\bmay\s)(?<!\bmight\s)not)|['’](?:re|s|m)\s+not)\s+(?:(?:currently|presently|usually|normally|typically|generally|be|able\s+to|in\s+a\s+position\s+to)\s+)*(?:consider\w*|accept\w*|hir\w*|recruit\w*|shortlist\w*|progress\w*|proceed\w*|interview\w*|employ\w*)\s+(?!\s*(?:any\s+|unsolicited\s+|speculative\s+)?(?:(?:applications?|cvs?|submissions?)\s+from\s+)?(?:recruitment\s+|employment\s+|staffing\s+)?(?:agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies))\b)(?:any\s+|applications?\s+from\s+)?(?:overseas\s+|international\s+)?(?:candidates?|applicants?|individuals?|people|those)?[^.?!;\n]{0,75}\b(?:(?:require|requiring|need|needing|seek|seeking)\b[^.?!;\n]{0,45}\b(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)|who\s+do\s+not\s+(?:already\s+)?(?:have|hold)\s+(?:a\s+|the\s+)?(?:valid\s+|existing\s+)?(?:right|permit|permission)\s+to\s+work)|\b(?:(?:applicants?|candidates?|applications?|individuals?|people|those|anyone)\b[^.?!;\n]{0,75}\b(?:require|requiring|need|needing|seek|seeking|who\s+do\s+not\s+(?:already\s+)?(?:have|hold))\b[^.?!;\n]{0,50}\b(?:visas?|sponsorship|certificates?\s+of\s+sponsorship|right[\s-]+to[\s-]+work)|(?:if|where)\s+you\s+(?:currently\s+|now\s+|or\s+in\s+the\s+future\s+)*(?:require|need)\s+(?:a\s+|uk\s+|work\s+|skilled\s+worker\s+)?(?:visas?|sponsorship|certificates?\s+of\s+sponsorship))[^.?!;\n]{0,50}\b(?:(?:will\s+not|won't|would\s+not|wouldn't|cannot|can\s+not|can't|(?:are|is)\s+not|aren't|isn't|unable\s+to)\s+(?:be\s+)?(?:considered|accepted|eligible|shortlisted|progressed|proceed\w*|supported|sponsored|able)|(?:should|must|need)\s+not\s+apply)\b|\bonly\s+(?:candidates?|applicants?|individuals?|people|those)\s+who\s+(?:do\s+not|don't)\s+(?:currently\s+|now\s+|or\s+in\s+the\s+future\s+)*(?:require|need)\b[^.?!;\n]{0,45}\b(?:visas?|sponsorship|certificates?\s+of\s+sponsorship)\b)",
    re.IGNORECASE,
)

_REFUSAL_COORDINATED_VERB_RE = re.compile(
    r"(?:\b(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|do\s+not|don't|does\s+not|doesn't|(?:are|is|am)\s+not|aren't|isn't|unable|never|no\s+longer)|['’](?:re|s|m)\s+not)\s+(?:(?:currently|presently|usually|normally|typically|generally|unfortunately|regrettably|be|able|to)\s+){0,4}(?:offer\w*|provid\w*|cover\w*|fund\w*|pay\w*|support\w*|assist\w*|help\w*|arrange\w*)\s+(?!([^.;!?\n]{0,45}\b(?:agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies)|consultanc(?:y|ies)|search\s+firms?)\b))[^.;!?\n]{1,45}?(?:,?\s+(?:and|or|nor)\s+)(?:(?:offer\w*|provid\w*|support\w*|grant\w*|issu\w*|assign\w*|extend\w*|arrange\w*)\s+(?:any\s+(?:form|type|kind)\s+of\s+|any\s+|a\s+|an\s+|uk\s+|work\s+|skilled\s+worker\s+){0,4}(?:visas?|work\s+visas?|(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)|sponsor(?:ing)?\s+(?:visas?|candidates?|applicants?|you|your|work))\b",
    re.IGNORECASE,
)

_REFUSAL_COORDINATED_OBJ_RE = re.compile(
    r"(?:^\s*(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:(?:cannot|can\s+not|can't|will\s+not|won't|unable|not\s+(?:currently\s+|presently\s+)?able)\s+(?:(?:currently|presently|usually|normally|typically|generally|unfortunately|regrettably|be|to)\s+){0,3}(?:offer\w*|provid\w*|support\w*|grant\w*|issu\w*|includ\w*|arrange\w*)|not\s+(?:currently\s+|presently\s+)?(?:offering|providing|supporting|availab\w*\s+(?:for|to)|eligib\w*\s+for))|\b(?:we|the\s+(?:company|trust|employer|organisation|organization|firm|university)|(?:this|the)\s+(?:role|post|position|vacancy|job))\s+(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|do\s+not|don't|does\s+not|doesn't|(?:are|is)\s+(?:not|unable)|aren't|isn't|never|no\s+longer)\s+(?:(?:currently|presently|usually|normally|typically|generally|unfortunately|regrettably|be|able|to)\s+){0,3}(?:offer\w*|provid\w*|support\w*|grant\w*|issu\w*|includ\w*|arrange\w*|availab\w*\s+(?:for|to)|eligib\w*\s+for))\s+(?![^.;!?\n]{0,45}\b(?:agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies)|consultanc(?:y|ies)|search\s+firms?)\b)[^.;!?\n]{1,40}?(?:,\s*|\s+)(?:or|nor)\s+(?:(?:any\s+|a\s+|an\s+|uk\s+|work\s+|skilled\s+worker\s+|tier\s*2\s+){0,3}(?:work\s+visas?|visa\s+sponsorship|certificates?\s+of\s+sponsorship|cos\b(?!\s*-?\s*play\b))(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|requirements?|documents?|needs?|status|details?|queries|questions?|history|information|info|forms?|letters?|records?|evidence|proof|checks?|is|are|will|can)\b)\b|(?:any\s+|uk\s+|work\s+|skilled\s+worker\s+|tier\s*2\s+){0,2}sponsorship(?=\s*(?:$|[,.;:!)|/•·\]—–-]|\s+(?:(?:for|on|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]?term|temporary|part[-\s]?time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|(?:for|to)\s+(?:overseas|international|non[-\s]?uk|foreign|visa[-\s]?requiring)\s+(?:applicants?|candidates?|workers?|staff|hires?)\b|for\s+(?:a\s+)?(?:uk\s+|work\s+|skilled\s+worker\s+)?visas?\b|at\s+(?:this\s+time|present|the\s+moment)\b|currently\b|presently\b|right\s+now\b|in\s+the\s+uk\b|under\s+any\s+circumstances\b))))",
    re.IGNORECASE,
)

_REFUSAL_STOPPED_OR_NO_ONE_RE = re.compile(
    r"\b(?:(?:paused|frozen|halted|stopped|ceased|discontinued|suspended|ended|withdrawn|withdrew)\s+(?:(?:offering|providing|supporting|issuing|granting|assigning|sponsoring)\s+)?(?:any\s+|a\s+|an\s+|new\s+|uk\s+|work\s+|skilled\s+worker\s+){0,4}(?:visas?|(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)|(?:offer\w*|provid\w*|grant\w*|issu\w*|assign\w*|sponsor\w*)\s+(?:no\s+(?:visas?(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?)\b)|candidates?|applicants?|roles?|posts?|positions?|sponsorship(?!\s+(?:fees?|costs?|charges?|clawbacks?|repayments?)\b))|(?:(?:any\s+|uk\s+|work\s+|skilled\s+worker\s+){0,3}(?:visas?|(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)\s+(?:to|for)\s+)?(?:no[-\s]one|nobody))|(?:no[-\s]one|nobody)\s+(?:will|can|would)\s+be\s+sponsored\b|none\s+of\s+(?:our|these|the)\s+(?:current\s+|open\s+|advertised\s+|uk\s+)?(?:roles?|posts?|positions?|vacancies|jobs?)\s+(?:are|is|will\s+be|can\s+be|qualify\s+for)\s+(?:(?:currently|presently)\s+)?(?:sponsored|eligible\s+for\s+(?:visa\s+)?sponsorship|(?:visa\s+)?sponsorship)\b|(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)\s+(?:is|are|will\s+be|can\s+be)\s+(?:available|offered|provided|supported)\s+(?:to|for)\s+(?:no[-\s]one|nobody)|(?:under|in)\s+no\s+circumstances\b[^.?!;\n]{0,60}\b(?:sponsor|sponsorship|visas?)|(?:sponsor|sponsorship|visas?)\b[^.?!;\n]{0,35}\b(?:under|in)\s+no\s+circumstances)\b",
    re.IGNORECASE,
)

_REFUSAL_INVERTED_NOR_RE = re.compile(
    r"\bnor\s+(?:do|does|did|can|could|will|would|are|is)\s+(?:we|the\s+(?:company|trust|employer|organisation|organization|firm)|this\s+(?:role|post|position|vacancy|job)|(?:uk\s+|work\s+|skilled\s+worker\s+)?(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)\b[^.?!;\n]{0,60}\b(?:sponsor\w*|sponsorship|visas?|available|offered|provided|eligible)\b",
    re.IGNORECASE,
)

_NON_IMMIGRATION_BENEFIT_TOPIC_RE = re.compile(
    r"\b(?:relocation|accommodation|housing|remote\s+work\w*|hybrid\s+work\w*|part[-\s]?time|travel\s+expenses?|parking|bonus|commission)\b",
    re.IGNORECASE,
)

_REFUSAL_ELLIPTICAL_THIS_ROLE_RE = re.compile(
    r"\b(?:(?:but|however|though|although|whereas|yet|unfortunately|regrettably|sadly),?\s+(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:(?:we\s+|the\s+(?:company|trust|employer)\s+)?(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:not\s+(?:for\s+|on\s+|in\s+)?(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|(?:are|is)\s+(?:not\s+able|unable)\s+to|no\s+longer\s+do(?:\s+so)?)(?:\s+(?:do\s+so|(?:offer|provide|grant|issue|assign|extend|support|sponsor)\s+(?:this|it|that)))?\s*(?:so\b|(?:for|on|in|at)\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|at\s+(?:present|this\s+time|the\s+moment)\b|right\s+now\b|(?=[.?!]|$)))|(?:for|on|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\s*,?\s*(?:we|the\s+(?:company|trust|employer))\s+(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|(?:are|is)\s+(?:not\s+able|unable)(?:\s+to)?)(?:\s+(?:do\s+so|(?:offer|provide|grant|issue|assign|extend|support|sponsor)\s+(?:this|it|that)))?\b|(?:this|it)\s+(?:(?:is|will\s+be)\s+(?:not|no\s+longer)|isn't|won't\s+be|no\s+longer)\s+(?:available|offered|provided|possible|eligible|supported)(?=\s*(?:(?:for|on|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|[,.;!?—–-]|(?:as|because|since|due\s+to|owing\s+to)\b|$))|(?:this|it)\s+(?:does\s+not|doesn't|will\s+not|won't|cannot|can\s+not|can't)\s+(?:apply|extend)\s+to\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|(?:this|it)\s+is\s+(?:unavailable|ineligible)(?=\s*(?:[,.;!?—–-]|(?:as|because|since|due\s+to|owing\s+to)\b|$)))|(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract)\s+(?:(?:does\s+not|doesn't|will\s+not|won't|cannot|can\s+not|can't)\s+(?:qualify|meet\s+(?:the\s+)?(?:minimum\s+|salary\s+)*(?:threshold|criteria|requirements?|eligibility))|(?:is\s+not|isn't|will\s+not\s+be|won't\s+be)\s+(?:eligible|suitable))(?=\s*(?:[,.;!?—–-]|(?:as|because|since|due\s+to|owing\s+to)\b|$))|(?:cannot|can\s+not|can't|will\s+not|won't|unable\s+to|not\s+able\s+to)\s+(?:do\s+so|(?:offer|provide|grant|issue|assign|extend|support)\s+(?:this|it|that))\s+(?:here|(?:for|on|in|at)\s+(?:this|the)\b))",
    re.IGNORECASE,
)

_REFUSAL_CROSS_SENTENCE_ROLE_RE = re.compile(
    r"^\s*(?:(?:but|however|though|although|whereas|yet|unfortunately|regrettably|sadly|please\s+note),?\s+(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:(?:we\s+|the\s+(?:company|trust|employer)\s+)?(?:not|(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|(?:are|is)\s+(?:not\s+able|unable)\s+to|no\s+longer\s+do(?:\s+so)?)(?:\s+(?:do\s+so|(?:offer|provide|grant|issue|assign|extend|support|sponsor)\s+(?:this|it|that)))?)\s+(?:for|on|in|at)\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|(?:for|on|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\s*,?\s*(?:we|the\s+(?:company|trust|employer))\s+(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:cannot|can\s+not|can't|do\s+not|don't|will\s+not|won't|(?:are|is)\s+(?:not\s+able|unable)(?:\s+to)?)(?:\s+(?:do\s+so|(?:offer|provide|grant|issue|assign|extend|support|sponsor)\s+(?:this|it|that)))?\b|(?:this|it)\s+(?:(?:is|will\s+be)\s+(?:not|no\s+longer)|isn't|won't\s+be)\s+(?:available|offered|provided|possible|eligible|supported)\s+(?:for|on|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b|(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract)\s+(?:(?:does\s+not|doesn't|will\s+not|won't|cannot|can\s+not|can't)\s+(?:qualify|meet\s+(?:the\s+)?(?:minimum\s+|salary\s+)*(?:threshold|criteria|requirements?|eligibility))|(?:is\s+not|isn't|will\s+not\s+be|won't\s+be)\s+(?:eligible|suitable))(?=\s*(?:[,.;!?—–-]|(?:as|because|since|due\s+to|owing\s+to)\b|$)))|(?:(?:but|however|though|although|whereas|yet|unfortunately|regrettably|sadly|please\s+note),?\s+(?:(?:unfortunately|regrettably|sadly),?\s+)?)?(?:this|it)\s+(?:does\s+not|doesn't|will\s+not|won't|cannot|can\s+not|can't)\s+(?:apply|extend)\s+to\s+(?:this|the)\s+(?:(?:fixed[-\s]term|temporary|part[-\s]time)\s+)?(?:role|post|position|vacancy|job|contract|opportunity)\b)",
    re.IGNORECASE,
)

_REFUSAL_SUBJECT_SPONSORSHIP_RE = re.compile(
    r"\b(?:(?:uk|work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|employment)\s+)?(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship|work\s+visas?)\s+(?:for\s+this\s+(?:role|post|position|vacancy|job)\s+)?(?:(?:is|are|will|can|would)\s+(?:currently\s+|presently\s+|usually\s+|normally\s+|typically\s+|generally\s+|unfortunately\s+|regrettably\s+)*(?:not\b(?!\s+(?:only|just|merely|simply|guaranteed|required|needed|necessary|mandatory|essential|a\s+problem|an\s+issue|a\s+barrier|an\s+obstacle|a\s+concern|cost\w*|delay\w*|affect\w*|disadvantage\w*|impact\w*|prevent\w*|hurt\w*|harm\w*|be\s+(?:a\s+problem|an\s+issue|a\s+barrier|an\s+obstacle|a\s+concern|disadvantaged|penali[sz]ed|charged|billed|treated\s+less))\b)|never\b|no\s+longer\b|unavailable\b|ineligible\b)|(?:currently\s+|presently\s+|usually\s+|normally\s+|typically\s+|generally\s+|unfortunately\s+|regrettably\s+)*(?:not\s+(?:available|offered|provided|supported|possible|eligible|included|granted|issued|considered|on\s+offer|an\s+option|applicable)\b|isn't\b(?!\s+(?:only|just|merely|simply|guaranteed|required|needed|necessary|mandatory|essential|a\s+problem|an\s+issue|a\s+barrier)\b)|aren't\b(?!\s+(?:only|just|merely|simply|required|needed|necessary|mandatory|essential)\b)|cannot\b|can\s+not\b|can't\b|(?:will\s+not|won't)\b(?!\s+(?:cost\w*|delay\w*|affect\w*|disadvantage\w*|impact\w*|prevent\w*|hurt\w*|harm\w*|be\s+(?:a\s+problem|an\s+issue|a\s+barrier|an\s+obstacle|a\s+concern|disadvantaged|penali[sz]ed|charged|billed|treated\s+less))\b)|no\s+longer\s+(?:available|offered|provided|supported|possible|eligible|included)\b|unavailable\b|ineligible\b))",
    re.IGNORECASE,
)

_CANDIDATE_OBJECT_BEFORE_SPONSORSHIP_RE = re.compile(
    r"(?:\b(?:require|requires|requiring|need|needs|needing|seek|seeks|seeking|request|requests|requesting|apply(?:ing)?\s+for|hold|holds|holding|offer\w*|provid\w*|grant\w*|includ\w*|about|regarding|concerning|into)|(?:candidates?|applicants?|individuals?|people|those|anyone)\s+(?:on|with))\s+(?:(?:a|an|any|current\s+or\s+future|current|future|employer|company|uk|work|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2)\s+){0,3}$",
    re.IGNORECASE,
)


def _matches_subject_sponsorship_refusal(clause: str) -> bool:
    for m in _REFUSAL_SUBJECT_SPONSORSHIP_RE.finditer(clause):
        before = clause[max(0, m.start() - 80): m.start()]
        if not _CANDIDATE_OBJECT_BEFORE_SPONSORSHIP_RE.search(before):
            return True
    return False


_REFUSAL_NO_OR_WITHOUT_NOUN_RE = re.compile(
    r"\b(?:no|without(?:\s+(?:requiring|needing|the\s+need\s+for))?)\s+(?:any\s+|current\s+or\s+future\s+|current\s+|future\s+|uk\s+|employer\s+|company\s+|work\s+|skilled\s+worker\s+|tier\s*2\s+|relocation\s+(?:or|and)\s+){0,4}(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship|work\s+visas?)(?!\s+(?:fees?|costs?|charges?|experience|background|knowledge|skills?|history|barriers?|issues?|problems?|clawbacks?|repayments?|tie[-\s]?ins?|deductions?|caps?|limits?|quotas?|restrictions?|delays?|penalt(?:y|ies)|obligations?)\b)\b",
    re.IGNORECASE,
)

_CONDITIONAL_OR_RELATIVE_WITHOUT_BEFORE_RE = re.compile(
    r"(?:(?:(?:if|when|where)\s+(?:you|candidates?|applicants?)|(?:candidates?|applicants?|individuals?|people|those|anyone)\s+who)\s+(?:cannot|can\s+not|can't|(?:are|is)\s+(?:not\s+able|unable)\s+to|do\s+not|don't)\b[^,.;!?\n]{0,70}|\b(?:candidates?|applicants?|individuals?|people|those|anyone)\s+(?:currently\s+)?)$",
    re.IGNORECASE,
)


def _matches_no_or_without_refusal(clause: str) -> bool:
    for m in _REFUSAL_NO_OR_WITHOUT_NOUN_RE.finditer(clause):
        if re.match(r"^without\b", m.group(0), re.IGNORECASE):
            before = clause[max(0, m.start() - 95): m.start()]
            if _CONDITIONAL_OR_RELATIVE_WITHOUT_BEFORE_RE.search(before):
                continue
        return True
    return False


_PARENTHETICAL_CONTRAST_AFTER_NEG_RE = re.compile(
    r"(\b(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|do\s+not|don't|does\s+not|doesn't|(?:have|has|had)\s+not|haven't|hasn't|hadn't|(?:are|is|am)\s+not|aren't|isn't|not\s+(?:able|possible)|unable|never|not))\s*,\s*(?:however|though|nevertheless|nonetheless)\s*,\s*",
    re.IGNORECASE,
)

_COMMA_SPLICED_CONTRAST_NORM_RE = re.compile(
    r"\s*,\s*(however|though|nevertheless|nonetheless)\s*,\s*",
    re.IGNORECASE,
)

_PARENTHETICAL_ADVERB_RE = re.compile(
    r"\s*(?:,\s*(?:unfortunately|regrettably|sadly|at\s+this\s+time|at\s+present|at\s+the\s+moment|right\s+now|for\s+the\s+moment|for\s+now|for\s+this\s+(?:role|post|position|vacancy|job)|currently|presently|as\s+a\s+rule|in\s+general|in\s+most\s+cases|we\s+(?:regret|believe|think|feel|fear|are\s+afraid)|we're\s+afraid|as\s+stated|please\s+note)\s*,|[—–]\s*(?:unfortunately|regrettably|sadly|at\s+this\s+time|at\s+present|at\s+the\s+moment|right\s+now|for\s+the\s+moment|for\s+now|for\s+this\s+(?:role|post|position|vacancy|job)|currently|presently|as\s+a\s+rule|in\s+general|in\s+most\s+cases|we\s+(?:regret|believe|think|feel|fear|are\s+afraid)|we're\s+afraid|as\s+stated|please\s+note)\s*[—–])\s*",
    re.IGNORECASE,
)

_PARENTHETICAL_CONCESSIVE_AFTER_NEG_RE = re.compile(
    r"(\b(?:cannot|can\s+not|can't|will\s+not|won't|would\s+not|wouldn't|do\s+not|don't|does\s+not|doesn't|(?:have|has|had)\s+not|haven't|hasn't|hadn't|(?:are|is|am)\s+not|aren't|isn't|not\s+(?:able|possible)|unable|never|not))\s*(?:,\s*(?:(?:although|even\s+though|while|whilst)\s+[^,.;!?]{3,80}|(?:due\s+to|because\s+of|owing\s+to)\s+[^,.;!?]{2,60}),|[—–]\s*[^—–.;!?]{2,60}\s*[—–])\s*",
    re.IGNORECASE,
)

_PARTIAL_UNIVERSAL_SCOPE_RE = re.compile(
    r"\b(?:(?:for|on|in|across)|sponsor(?:ing)?)\s+(?:all|every)\s+(?:of\s+our\s+|our\s+)?(?:[a-z][a-z0-9+-]*\s+){0,2}(?:roles?|posts?|positions?|vacancies|jobs?)\b",
    re.IGNORECASE,
)

_PARTIAL_UNIVERSAL_NEGATOR_RE = re.compile(r"\b(?:not|n't|cannot|unable)\b", re.IGNORECASE)

_REFUSAL_CLAUSE_SPLIT_RE = re.compile(
    r"\s*;\s*|\s+[—–]\s+|,\s*(?:but|however|although|though|while|whilst|whereas|yet)\s+|\s+(?:but|however|whereas)\s+|,\s*(?:and|so)\s+(?=(?:we(?:'re|'ll|\s)|welcome\w*\b|encourage\w*\b|invite\w*\b|(?:the\s+(?:company|trust|employer|organisation|organization|firm|university|school|team)|our\s+(?:company|trust|team|organisation|organization)|(?:full\s+|uk\s+|skilled\s+worker\s+)?(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)\b))|\s+and\s+(?=(?:welcome\w*\b|encourage\w*\b|invite\w*\b|(?:international\s+|overseas\s+)?(?:candidates?|applicants?)\b[^,.;!?\n]{0,55}\bare\s+welcome\b))",
    re.IGNORECASE,
)


def _strip_parenthetical_inserts(sentence: str) -> str:
    s = str(sentence or "")
    if "," not in s and "—" not in s and "–" not in s:
        return s
    s = _PARENTHETICAL_CONTRAST_AFTER_NEG_RE.sub(r"\1 ", s)
    s = _PARENTHETICAL_ADVERB_RE.sub(" ", s)
    s = _COMMA_SPLICED_CONTRAST_NORM_RE.sub(r", \1 ", s)
    s = _PARENTHETICAL_CONCESSIVE_AFTER_NEG_RE.sub(r"\1 ", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_partial_universal_negation(clause: str) -> bool:
    m = _PARTIAL_UNIVERSAL_SCOPE_RE.search(clause)
    if not m:
        return False
    return bool(_PARTIAL_UNIVERSAL_NEGATOR_RE.search(clause[: m.start()]))


def _is_explicit_sponsorship_refusal(sentence: str, inherit_immigration_context: bool = False) -> bool:
    deparen = _strip_parenthetical_inserts(sentence)
    ell_m = _REFUSAL_ELLIPTICAL_THIS_ROLE_RE.search(deparen)
    if ell_m:
        if inherit_immigration_context:
            return True
        before_ell = deparen[: ell_m.start()]
        last_imm_end = -1
        for im in _IMMIGRATION_CONTEXT_RE.finditer(before_ell):
            last_imm_end = im.end()
        if last_imm_end != -1:
            between = before_ell[last_imm_end:]
            if not _NON_IMMIGRATION_BENEFIT_TOPIC_RE.search(between):
                return True
    if _REFUSAL_INVERTED_NOR_RE.search(deparen) or _matches_no_key_value(deparen):
        return True
    for raw_clause in _REFUSAL_CLAUSE_SPLIT_RE.split(deparen):
        clause = raw_clause.strip()
        if not clause:
            continue
        if (
            _matches_no_key_value(clause)
            or _REFUSAL_NOT_A_SPONSOR_RE.search(clause)
            or _REFUSAL_INELIGIBLE_OR_NEITHER_RE.search(clause)
            or _REFUSAL_STOPPED_OR_NO_ONE_RE.search(clause)
            or _REFUSAL_HIRING_VISA_CANDIDATES_RE.search(clause)
            or _matches_no_or_without_refusal(clause)
        ):
            return True
        if _is_partial_universal_negation(clause):
            continue
        if (
            _REFUSAL_DIRECT_SPONSOR_VERB_RE.search(clause)
            or _REFUSAL_OFFER_VERB_WITH_VISA_OBJ_RE.search(clause)
            or _REFUSAL_COORDINATED_VERB_RE.search(clause)
            or _REFUSAL_COORDINATED_OBJ_RE.search(clause)
            or _matches_subject_sponsorship_refusal(clause)
        ):
            return True
    return False


_POSITIVE_OFFER_RE = re.compile(
    r"\b(?:(?:offer\w*|provid\w*|issu\w*|grant\w*|includ\w*|arrange\w*|facilitat\w*|receiv\w*|get(?:s|ting)?)\s+(?:full\s+|uk\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|work\s+|a\s+|an\s+|relocation\s+(?:and|&)\s+|competitive\s+salary\s+(?:and|&)\s+|salary\s+(?:and|&)\s+){0,5}(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship|skilled\s+worker\s+visas?|work\s+visas?)|(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)(?:\s+(?:can\s+be\s+|will\s+be\s+|is\s+|are\s+)?(?:offered|provided|available|included|supported|arranged|issued)|(?:\s+(?:status|eligibility|options?))?\s*:\s*(?:offered|provided|available|included|supported|arranged|issued|eligible))|relocation(?:\s+(?:help|support|assistance|package))?\s+(?:and|&)\s+(?:full\s+|uk\s+|skilled\s+worker\s+)?(?:visa\s+)?sponsorship|(?:full\s+|uk\s+|skilled\s+worker\s+)?(?:visa\s+)?sponsorship\s+(?:and|&)\s+relocation|(?:benefits?|perks?|what\s+we\s+offer)(?:\s+includ(?:e|ing))?\s*:\s*(?:full\s+|uk\s+|skilled\s+worker\s+)?visa\s+sponsorship|support\w*\s+(?:your\s+|a\s+|uk\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|work\s+){0,3}(?:visa|sponsorship)\b|sponsor(?:s|ing)?\s+(?:visas?|your\b|the\s+right\b|skilled\b|health\s+(?:and|&)\s+care|tier\s*2|you\b|candidates?|applicants?|international|overseas)|(?:able|happy|pleased|willing|ready)\s+to\s+sponsor\b|(?:can|will)\s+sponsor\b|eligible\s+for\s+(?:a\s+|uk\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|tier\s*2\s+|work\s+|visa\s+){0,3}sponsorship|welcome\s+(?:applications?\s+from\s+)?(?:applicants?|candidates?)\s+(?:who\s+)?(?:require|requiring|need|needing)\s+(?:uk\s+|skilled\s+worker\s+|visa\s+)?sponsorship|(?:applicants?|candidates?)\s+(?:who\s+)?(?:require|requiring|need|needing)\s+(?:uk\s+|skilled\s+worker\s+|visa\s+)?sponsorship\s+are\s+welcome)\b",
    re.IGNORECASE,
)

_CONTRAST_CLAUSE_SPLIT_RE = re.compile(
    r";|\b(?:but|however|although|though|while|whilst|whereas|nevertheless|nonetheless)\b|,\s*\byet\b",
    re.IGNORECASE,
)
_LEADING_CONCESSIVE_RE = re.compile(
    r"^\s*(?:(?:however|but|yet|important|unfortunately|regrettably|sadly|please\s+(?:note|be\s+aware)(?:\s+that)?|note\s+that)(?:\s*[,:—–-]\s*|\s+))*(?:although|even\s+though|though|while|whilst|despite|in\s+spite\s+of)\b",
    re.IGNORECASE,
)
_NON_ASSERTIVE_OFFER_GOVERNOR_RE = re.compile(
    r"\b(?:(?:may|might|could)(?:\s+(?:potentially|possibly|also))?|would\s+(?:love|like)\s+to|wish\s+we\s+could|(?:hope|hopes|hoping|plan|plans|planning|aim|aims|aiming|intend|intends|intending|aspire|aspires|aspiring|applying\s+for\s+a\s+(?:sponsor\s+)?licen[cs]e)\s+(?:in\s+the\s+future\s+)?to|(?:used\s+to|previously|formerly)\b|(?:whether|if)\s+(?:we\s+(?:will\s+|would\s+)?need\s+to|you\s+(?:will\s+|would\s+)?(?:require|need)\s+us\s+to))\s*$",
    re.IGNORECASE,
)
_PRE_OFFER_NEGATOR_RE = re.compile(
    r"\b(?:not|no|never|neither|nor|cannot|can\s+not|can't|won't|wouldn't|shan't|don't|doesn't|didn't|haven't|hasn't|hadn't|isn't|aren't|wasn't|weren't|unable|ineligible|non(?=-|\s)|without|hardly|rarely|seldom|unlikely|refus\w*|declin\w*|fail\w*|lack\w*|stop(?:ped|ping)?|paus\w*|froz\w*|freez\w*|ceas\w*|discontinu\w*|suspend\w*|halt\w*|end(?:ed|ing)|withdraw\w*|withdrew|no\s+one|nobody)\b",
    re.IGNORECASE,
)
_NEGATED_MATRIX_VERB_TAIL_RE = re.compile(
    r"^\s*(?:currently\s+|ever\s+)?(?:assume|think|believe|expect|say|claim|suggest|guarantee|promise|mean|imply|confirm)\b",
    re.IGNORECASE,
)
_POST_OFFER_DIRECT_RE = re.compile(
    rf"^(?:(?:to|for)\s+(?:no\s+one|nobody|none)|no(?:\s*$|[.!]\s*$|\s+(?:one|body|visas?|candidates?|applicants?|roles?|posts?|positions?|sponsorship))|nobody|{_KV_INLINE_NONE_SRC}|(?:under|in)\s+no\s+circumstances|at\s+no\s+(?:time|point))",
    re.IGNORECASE,
)
_POST_OFFER_DELIM_RE = re.compile(r"^([:–—-])\s*")


def _matches_post_offer_negator(suffix: str) -> bool:
    s = str(suffix or "").lstrip()
    if not s:
        return False
    if _POST_OFFER_DIRECT_RE.search(s):
        return True
    dm = _POST_OFFER_DELIM_RE.search(s)
    if not dm:
        return False
    delim = dm.group(1)
    after = s[dm.end():]
    if _matches_kv_neg_non_no(after):
        return True
    lm = _LEADIN_ADVERB_RE.search(after)
    after_lead = after[lm.end():] if lm else after
    if re.match(r"^no\b", after_lead, re.IGNORECASE):
        if delim == ":":
            tail = after_lead[2:]
            return not (_COLON_NO_ABBREV_EXEMPT_RE.search(tail) and not _has_restrictive_uk_rtw(tail)) and not _KV_NO_STD_EXEMPT_RE.search(tail)
        return not _is_dash_reassurance_tail(after_lead)
    return False
_POST_OFFER_SERVICE_NOUN_RE = re.compile(
    r"^\s*(?:(?:and|&)\s+right\s+to\s+work\s+)?(?:advice|guidance|compliance|administration|management|reporting|audit(?:ing|s)?|monitoring|training|co-?ordination|operations?|queries|enquiries|processing|polic(?:y|ies)|documentation|records?|tracking|matters?|cases?|services?|casework)\b",
    re.IGNORECASE,
)
_LOCAL_CLAUSE_RESET_RE = re.compile(
    r"(?:(?:\s+-\s+|\((?!\s*(?:tier\s*2|cos|skilled\s+worker)\s*\))|[|/]|\s*;\s*|\s*[—–]\s*)|(?:,\s*(?:(?:and|so)\s+)?|\s+(?:and|so)\s+)(?:we(?:'re|'ll|\s)|they(?:'re|'ll|\s)|our\s+(?:company|trust|client|hr\s+team|team)\b|the\s+(?:company|trust|employer)\b)|\b(?:a|an|the)\s+(?:team|company|trust|employer|organisation|organization|firm|business)\s+(?:that|which)\s+)",
    re.IGNORECASE,
)
_SELF_CONTAINED_CLAUSE_DELIM_RE = re.compile(
    r"(?:,|\s+-\s+|\((?!\s*(?:tier\s*2|cos|skilled\s+worker)\s*\))|[|/]|:\s*|\s*;\s*|\s*[—–]\s*)",
    re.IGNORECASE,
)
_STRONG_NON_LIST_DELIM_RE = re.compile(
    r"(?:\s+-\s+|\((?!\s*(?:tier\s*2|cos|skilled\s+worker)\s*\))|[|/]|\s*;\s*|\s*[—–]\s*)",
    re.IGNORECASE,
)
_EMPLOYER_ANNOUNCEMENT_RE = re.compile(
    r"\b(?:(?:we\s+(?:are|['’]re)\s+)?(?:happy|pleased|delighted|glad|proud|excited)\s+(?:to\s+(?:inform|advise|confirm|let|announce|share|say|note)\b|that\b)|please\s+(?:note|be\s+advised|be\s+aware)(?:\s+that)?\b|(?:note|be\s+advised|be\s+aware)\s+that\b|(?:good|great)\s+news\b|we\s+(?:can\s+|would\s+like\s+to\s+)?(?:confirm|advise|inform\s+you|announce|share|note|say)(?:\s+that)?\b)",
    re.IGNORECASE,
)
_EMPLOYER_CAUSAL_SO_GOVERNOR_RE = re.compile(
    r"^\s*(?:we(?:'re|'ll|'ve)?|they(?:'re|'ll)?|our\s+(?:company|trust|client|hr\s+team|organisation|organization|firm|university|school|college|hospital|business|group|team)|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|college|hospital|council|charity|group|business))\b[^,.;!?]{1,95}\bso\s+(?:full\s+|uk\s+|skilled\s+worker\s+(?:\(\s*tier\s*2\s*\)\s+)?|health\s+(?:and|&)\s+care(?:\s+worker)?\s+|tier\s*2\s+|work\s+|employer\s+|company\s+|a\s+|an\s+){0,4}$",
    re.IGNORECASE,
)
_EXISTENTIAL_OR_POSSESSIVE_SPONSOR_RE = re.compile(
    r"^\s*(?:there\s+(?:is|are|will\s+be|can\s+be)|(?:we|the\s+(?:company|trust|employer|organisation|organization)|our\s+(?:company|trust|client))\s+(?:have|has|will\s+have|can\s+have))\s+(?:full\s+|uk\s+|skilled\s+worker\s+(?:\(\s*tier\s*2\s*\)\s+)?|health\s+(?:and|&)\s+care(?:\s+worker)?\s+|tier\s*2\s+|work\s+|employer\s+|company\s+|a\s+|an\s+){0,4}$",
    re.IGNORECASE,
)
_ROLE_RELATIVE_CLAUSE_GOVERNOR_RE = re.compile(
    r"\b(?:this|it)\s+is\s+(?:a|an)\s+(?:[a-z0-9+-]+\s+){0,2}(?:role|post|position|vacancy|job|opportunity)\s+(?:where|that|which|in\s+which|for\s+which)\b",
    re.IGNORECASE,
)
_FRONTED_ADJUNCT_OR_CONDITIONAL_RE = re.compile(
    r"^\s*(?:(?:if|where)\s+(?:required|needed|applicable|necessary)|for\s+(?:the\s+right\s+(?:candidate|person|applicant)|(?:this|the)\s+(?:role|post|position|vacancy|job|opportunity)|(?:eligible|qualified|suitable|international|overseas)\s+(?:candidates?|applicants?))|in\s+addition|additionally|furthermore|moreover|plus|also)\s+(?:full\s+|uk\s+|skilled\s+worker\s+(?:\(\s*tier\s*2\s*\)\s+)?|health\s+(?:and|&)\s+care(?:\s+worker)?\s+|tier\s*2\s+|work\s+|employer\s+|company\s+|a\s+|an\s+){0,4}$",
    re.IGNORECASE,
)
_PURE_SPONSOR_MODIFIERS_ONLY_RE = re.compile(
    r"^\s*(?:full\s+|uk\s+|skilled\s+worker\s+(?:\(\s*tier\s*2\s*\)\s+)?|health\s+(?:and|&)\s+care(?:\s+worker)?\s+|tier\s*2\s+|work\s+|employer\s+|company\s+|international\s+|overseas\s+|all\s+|a\s+|an\s+)*$",
    re.IGNORECASE,
)
_BARE_PHRASE_BENEFIT_LEAD_RE = re.compile(
    r"^\s*(?:(?:fully\s+managed\s+|full\s+|generous\s+|competitive\s+|free\s+|private\s+)?(?:relocation(?:\s+(?:help|support|assistance|package))?|salary|pension|benefits?|perks?|package|parking|healthcare|health\s+insurance|life\s+insurance|flexible\s+working|hybrid\s+working|bonus|equity|training)\s+(?:and|&|with|\+)\s+)+(?:full\s+|uk\s+|skilled\s+worker\s+(?:\(\s*tier\s*2\s*\)\s+)?|health\s+(?:and|&)\s+care(?:\s+worker)?\s+|work\s+|employer\s+|company\s+|a\s+|an\s+)*$",
    re.IGNORECASE,
)
_BARE_SEG_BENEFIT_HEADING_RE = re.compile(
    r"^\s*(?:our\s+|your\s+|key\s+|great\s+|excellent\s+|employee\s+|staff\s+|company\s+)?(?:benefits?|perks?|package|rewards?|compensation|what\s+we\s+offer|we\s+offer|on\s+offer|why\s+join\s+us|the\s+package|salary\s*(?:&|and)\s*benefits?)\s*$",
    re.IGNORECASE,
)
_BARE_SEG_PAY_RE = re.compile(
    r"^\s*(?:we\s+offer\s+(?:a\s+|an\s+)?)?(?:(?:competitive|generous|attractive|excellent|great|negotiable|market[-\s]?rate|starting|base|basic|annual)\s+){0,2}(?:salary|pay(?:\s+rate)?|remuneration|package)(?:\s*(?:up\s+to|from|circa|c\.?|of)?\s*£\d[\d,.\sk£–-]*(?:\s*(?:per\s+(?:annum|year|hour|day)|p\.?a\.?|pa|ph|\/yr|\/hr|pro\s+rata|basic|base))?)?\s*$|^\s*(?:up\s+to\s+|from\s+|circa\s+|c\.?\s*)?£\d[\d,.\sk£–-]*(?:\s*(?:per\s+(?:annum|year|hour|day)|p\.?a\.?|pa|ph|\/yr|\/hr|pro\s+rata|basic|base))?\s*$",
    re.IGNORECASE,
)
_BARE_SEG_PERK_OR_PATTERN_RE = re.compile(
    r"^\s*(?:we\s+offer\s+(?:a\s+|an\s+)?)?(?:(?:generous|competitive|great|excellent|full|fully\s+(?:funded|managed)|free|private|flexible|hybrid|remote|permanent|full[-\s]?time|part[-\s]?time|enhanced|strong|clear|\d{1,2}\+?)\s+){0,2}(?:pension(?:\s+scheme)?|holidays?|days?\s+(?:annual\s+leave|holiday)|annual\s+leave|remote(?:\s+working)?|hybrid(?:\s+working)?|on[-\s]?site|full[-\s]?time|part[-\s]?time|permanent|fixed[-\s]?term|parking|healthcare|health\s+insurance|life\s+insurance|bonus(?:\s+scheme)?|equity|relocation(?:\s+(?:support|package|assistance|help))?|career\s+progression|progression|training|development|hours?\s+per\s+week|monday\s+to\s+friday)\s*$",
    re.IGNORECASE,
)
_BARE_SEG_LOCATION_OR_ADJUNCT_RE = re.compile(
    r"^\s*(?:london|central\s+london|greater\s+london|city\s+of\s+london|manchester|birmingham|leeds|glasgow|edinburgh|bristol|cambridge|oxford|liverpool|sheffield|newcastle|nottingham|cardiff|belfast|reading|brighton|southampton|coventry|leicester|aberdeen|dundee|york|bath|exeter|norwich|milton\s+keynes|guildford|watford|slough|croydon|uk|united\s+kingdom|england|scotland|wales|northern\s+ireland|uk[-\s]?wide|hybrid|remote|for\s+(?:this|the)\s+(?:role|post|position|vacancy|job|opportunity)|for\s+(?:the\s+right|eligible|qualified|suitable|international|overseas)\s+(?:candidate|person|applicant)s?|(?:if|where)\s+(?:required|needed|applicable|necessary)|in\s+addition|additionally|furthermore|moreover|plus|also)\s*$",
    re.IGNORECASE,
)
_BARE_SEG_WELCOME_RE = re.compile(
    r"^\s*(?:(?:international|overseas|global)\s+)?(?:applicants?|candidates?|graduates?)\s+(?:are\s+)?welcome\s*$",
    re.IGNORECASE,
)
_BARE_AVAIL_DUTY_VERB_START_RE = re.compile(
    r"^\s*(?:manage|managing|oversee|overseeing|coordinate|coordinating|co-ordinate|co-ordinating|lead\s+on|leading\s+on|administer|administering|audit|auditing|review|reviewing|track|tracking|supervise|supervising|handle|handling|process|processing|maintain|maintaining|advise|advising|deliver|delivering|monitor|monitoring|report\s+on|reporting\s+on|reconcile|reconciling|inspect|inspecting|evaluate|evaluating|document|documenting|ensure|ensuring|check|checking|verify|verifying)\b",
    re.IGNORECASE,
)
_TITLE_COMPOUND_SAFE_RE = re.compile(
    r"^\s*(?:(?:senior|lead|principal|assistant|deputy|head|associate|graduate|junior|enhanced|standard)\s+)?(?:(?:managing|process|audit|document|track)\s+(?:directors?|partners?|consultants?|editors?|engineers?|technicians?|managers?|seniors?|associates?|controllers?|specialists?|analysts?|leads?|officers?)|dbs\s+checks?)\s*$",
    re.IGNORECASE,
)
_EMPLOYER_START_SUBJECT_RE = re.compile(
    r"^\s*(?:we(?:'re|'ll|'ve)?|they(?:'re|'ll)?|our\s+(?:company|trust|client|hr\s+team|organisation|organization|firm|university|school|college|hospital|business|group|team)|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|college|hospital|council|charity|group|business))\b",
    re.IGNORECASE,
)
_ROLE_NOUN_WITH_DUTY_PREDICATE_RE = re.compile(
    r"\b(?:advis(?:er|or)s?|officers?|managers?|co-?ordinators?|specialists?|administrators?|assistants?|partners?|leads?|executives?|analysts?|consultants?|directors?|heads?|post\s*holders?|role\s*holders?|job\s*holders?|incumbents?|recruiters?|generalists?|representatives?|clerks?|supervisors?|associates?|practitioners?|solicitors?|lawyers?|paralegals?|clients?|the\s+(?:hr|human\s+resources|people|immigration|global\s+mobility|compliance)\s+team)\s+(?:(?:also|directly|actively|closely|regularly|primarily|independently)\s+)?(?:will|would|shall|must|is\s+responsible|are\s+responsible|manages?|oversees?|coordinates?|co-ordinates?|handles?|processes?|administers?|audits?|tracks?|reviews?|maintains?|advises?|supports?|issues?|provides?|arranges?|leads?|delivers?|monitors?|ensures?|checks?|verifies?|owns?|runs?|prepares?)\b",
    re.IGNORECASE,
)
_BARE_ELIGIBLE_SUBJECT_LEAD_RE = re.compile(
    r"^\s*(?:(?:this|the)\s+(?:(?:full[-\s]?time|part[-\s]?time|permanent|fixed[-\s]?term|london|uk)\s+)?(?:role|post|position|vacancy|job|opportunity)|(?:this|it)\s+is\s+(?:a|an)\s+(?:[a-z0-9+-]+\s+){0,2}(?:role|post|position|vacancy|job|opportunity)\s+(?:that|which)|you|successful\s+(?:candidates?|applicants?)|the\s+(?:successful\s+)?(?:candidate|applicant)|candidates?|applicants?)\s+(?:is|are|will\s+be|can\s+be)\s+(?:also\s+)?$",
    re.IGNORECASE,
)
_ZERO_THAT_DIRECTIVE_RE = re.compile(
    r"\b(?:make\s+sure|ensur(?:e|es|ing)|confirm(?:s|ing)?|verif(?:y|ies|ying)|check(?:s|ing)?)\b",
    re.IGNORECASE,
)
_INDEPENDENT_AND_MODIFIER_END_RE = re.compile(
    r"\band\s+(?:full\s+|uk\s+|skilled\s+worker\s+(?:\(\s*tier\s*2\s*\)\s+)?|health\s+(?:and|&)\s+care(?:\s+worker)?\s+|tier\s*2\s+|work\s+|employer\s+|company\s+|a\s+|an\s+){0,4}$",
    re.IGNORECASE,
)
_SELF_CONTAINED_OFFER_START_RE = re.compile(
    r"^(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship|relocation(?:\s+(?:help|support|assistance|package))?\s+(?:and|&)\s+|(?:benefits?|perks?|what\s+we\s+offer)(?:\s+includ(?:e|ing))?\s*:|eligible\s+for\b|(?:applicants?|candidates?)\b|(?:able|happy|pleased|willing|ready)\s+to\s+sponsor\b|receiv\w*\s+|get(?:s|ting)?\s+)",
    re.IGNORECASE,
)
_FINITE_SPONSOR_CLAUSE_IN_MATCH_RE = re.compile(
    r"\b(?:is|are|will\s+be|can\s+be)\b|^(?:benefits?|perks?|what\s+we\s+offer)(?:\s+includ(?:e|ing))?\s*:",
    re.IGNORECASE,
)
_ADJ_SPONSOR_PREDICATE_MATCH_RE = re.compile(r"^(?:able|happy|pleased|willing|ready)\s+to\s+sponsor\b", re.IGNORECASE)
_EMPLOYER_COPULA_PREFIX_RE = re.compile(
    r"^\s*(?:(?:we(?:'re|\s+(?:are|will\s+be|would\s+be|may\s+be))|they(?:'re|\s+(?:are|will\s+be|would\s+be))|our\s+(?:company|trust|client|hr\s+team|organisation|organization|firm|university|school|college|hospital|business|group|team)\s+(?:is|will\s+be|would\s+be)|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|college|hospital|council|charity|group|business|practice|studio|nhs\s+trust)\s+(?:is|will\s+be|would\s+be))\s+(?:(?:also|always|very|more\s+than|currently)\s+)*)?$",
    re.IGNORECASE,
)
_RECEIVER_VERB_START_RE = re.compile(r"^(?:receiv\w*|get(?:s|ting)?)\b", re.IGNORECASE)
_APPLICANT_RECEIVER_SUBJECT_RE = re.compile(
    r"^\s*(?:you|the\s+(?:successful\s+(?:candidate|applicant)|candidate|applicant|post\s*holder|role\s*holder)|successful\s+(?:candidates?|applicants?)|candidates?|applicants?|employees?|new\s+(?:hires?|starters?|joiners?))\s+(?:(?:will|would|can|may|'ll|also)\s+)*$",
    re.IGNORECASE,
)
_REQUIREMENT_ELIGIBLE_PREFIX_RE = re.compile(
    r"\b(?:must|should|need\s+to|needs\s+to|required\s+to|have\s+to|expected\s+to)\s+(?:also\s+)?be\s+$",
    re.IGNORECASE,
)
_PASSIVE_RECIPIENT_PREFIX_RE = re.compile(
    r"\b(?:you|the\s+(?:successful\s+(?:candidate|applicant)|candidate|applicant|post\s*holder|role\s*holder|job\s*holder|incumbent)|successful\s+(?:candidates?|applicants?))\s+(?:will|would|may|can|'ll)\s+(?:also\s+)?be\s+$",
    re.IGNORECASE,
)
_PASSIVE_RECIPIENT_MATCH_RE = re.compile(r"^(?:offered|provided|eligible\s+for)\b", re.IGNORECASE)
_OFFER_VERB_START_RE = re.compile(r"^offer(?:s|ing)?\b", re.IGNORECASE)
_PASSIVE_OFFERED_OR_PROVIDED_RE = re.compile(r"^(?:offered|provided)\b", re.IGNORECASE)
_PASSIVE_AUX_END_RE = re.compile(r"\b(?:is|are|was|were|be|been|being)\s+(?:also\s+)?$", re.IGNORECASE)
_DUTY_HEADING_OR_FRAME_RE = re.compile(
    r"\b(?:(?:main\s+|key\s+|core\s+|primary\s+|day[-\s]to[-\s]day\s+)?(?:duties|responsibilities|accountabilities|tasks)\s*(?::|(?:will\s+)?includ\w*\b)|(?:the|your|this)\s+(?:role|position|job)\s+(?:involves?|will\s+includ\w*)\b|(?:experience|knowledge|understanding|background|track\s+record|skills?)\s+(?:of|in|with)\b|(?:looking\s+for|seeking|hiring|recruiting|need(?:ing)?|require|requiring)\s+[^,;]{0,45}\b(?:to|who(?:\s+(?:can|will|is\s+able\s+to))?)\s+$|(?:responsible|accountable)\s+for\s+(?:(?:also|directly|actively)\s+)?$|the\s+(?:successful\s+(?:candidate|applicant)|post\s*holder|role\s*holder|job\s*holder|incumbent)\s+(?:will|would|shall)\b|(?:work(?:ing)?\s+with|liais(?:e|es|ing)\s+with|help(?:ing)?|assist(?:ing)?|support(?:ing)?|advis(?:e|es|ing))\b[^,.;!?]{0,45}\b(?:to|in|with)\s+$)",
    re.IGNORECASE,
)
_ACTIVE_YOU_DUTY_PREFIX_RE = re.compile(r"\byou\s+(?:will|would|shall|must|'ll)\b", re.IGNORECASE)
_ROLE_NOUN_SUBJECT_RE = re.compile(
    r"\b(?:advis(?:er|or)s?|officers?|managers?|co-?ordinators?|specialists?|administrators?|assistants?|partners?|leads?|executives?|analysts?|consultants?|directors?|heads?|post\s*holders?|role\s*holders?|job\s*holders?|incumbents?|recruiters?|generalists?|representatives?|clerks?|supervisors?|associates?|practitioners?|solicitors?|lawyers?|paralegals?|clients?|the\s+(?:hr|human\s+resources|people|immigration|global\s+mobility|compliance)\s+team)\b",
    re.IGNORECASE,
)
_HAPPY_TO_INFINITIVE_END_RE = re.compile(
    r"\b(?:happy|able|pleased|willing|ready|glad|delighted|proud|open|licensed|licenced|authorised|authorized|eligible)\s+to\s+$",
    re.IGNORECASE,
)
_GERUND_ADMIN_MATCH_RE = re.compile(r"^(?:provid|issu|grant|includ|arrang|facilitat|support|sponsor)ing\b", re.IGNORECASE)
_BE_PROGRESSIVE_END_RE = re.compile(r"\b(?:is|are|'re|'s|currently|actively)\s+$", re.IGNORECASE)
_EMPLOYER_OR_BENEFIT_SUBJECT_RE = re.compile(
    r"\b(?:we(?:'re|'ll|'ve)?|they(?:'re|'ll)?|our\s+(?:company|trust|client|hr\s+team|organisation|organization|firm|university|school|college|hospital|business|group|team)|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|college|hospital|council|charity|group|business|practice|studio|nhs\s+trust)|(?:benefits?|perks?|package|rewards?)\b|(?:this|the)\s+(?:role|post|position|vacancy|job|opportunity)(?=\s+(?:(?:also|will|can)\s+)?$)|(?:a|an|the)\s+(?:team|company|trust|employer|organisation|organization|firm|business)\s+(?:that|which)\b)",
    re.IGNORECASE,
)
_PROPER_NOUN_COMPANY_SUBJECT_RE = re.compile(
    r"^\s*(?:[A-Z][A-Za-z0-9&'.-]*)(?:\s+(?:(?:of|and|&|for|the)\s+)?[A-Z][A-Za-z0-9&'.-]*){0,4}\s+(?:(?:can|will|is\s+able\s+to|is\s+happy\s+to|is\s+pleased\s+to|is\s+willing\s+to|is|also|proudly|happily|gladly)\s+)*$"
)


def _is_allowed_finite_clause_prefix(cat1_prefix: str) -> bool:
    if _PURE_SPONSOR_MODIFIERS_ONLY_RE.search(cat1_prefix):
        return True
    if _EXISTENTIAL_OR_POSSESSIVE_SPONSOR_RE.search(cat1_prefix):
        return True
    if _FRONTED_ADJUNCT_OR_CONDITIONAL_RE.search(cat1_prefix):
        return True
    if _INDEPENDENT_AND_MODIFIER_END_RE.search(cat1_prefix):
        return True
    if _ROLE_RELATIVE_CLAUSE_GOVERNOR_RE.search(cat1_prefix):
        return True
    if re.search(r"\b(?:when|whether|if|where)\b", cat1_prefix, re.IGNORECASE):
        return False
    if _EMPLOYER_ANNOUNCEMENT_RE.search(cat1_prefix):
        return True
    if _EMPLOYER_CAUSAL_SO_GOVERNOR_RE.search(cat1_prefix):
        return True
    return False


def _is_allowed_bare_list_segment(seg: str) -> bool:
    s = str(seg or "").strip()
    if not s:
        return True
    if _BARE_SEG_BENEFIT_HEADING_RE.search(s):
        return True
    if _BARE_SEG_PAY_RE.search(s):
        return True
    if _BARE_SEG_PERK_OR_PATTERN_RE.search(s):
        return True
    if _BARE_SEG_LOCATION_OR_ADJUNCT_RE.search(s):
        return True
    if _BARE_SEG_WELCOME_RE.search(s):
        return True
    return False


def _is_allowed_predicative_avail_segment(seg: str) -> bool:
    s = str(seg or "").strip()
    if not s:
        return True
    if len(s) > 90:
        return False
    if _TITLE_COMPOUND_SAFE_RE.search(s):
        return True
    if _ACTIVE_YOU_DUTY_PREFIX_RE.search(s):
        return False
    if _ZERO_THAT_DIRECTIVE_RE.search(s):
        return False
    if _ROLE_NOUN_WITH_DUTY_PREDICATE_RE.search(s) and not _EMPLOYER_START_SUBJECT_RE.search(s):
        return False
    if _DUTY_HEADING_OR_FRAME_RE.search(s) and not re.search(r"\b(?:required|essential|desirable|preferred)\s*$", s, re.IGNORECASE):
        return False
    if _BARE_AVAIL_DUTY_VERB_START_RE.search(s):
        return False
    return True


def _is_allowed_bare_phrase_prefix(full_prefix_before_match: str, match_text: str, suffix: str = "") -> bool:
    span = full_prefix_before_match
    for dm in _STRONG_NON_LIST_DELIM_RE.finditer(full_prefix_before_match):
        span = full_prefix_before_match[dm.end():]
    is_predicative_available = bool(
        re.search(r"\bavailable\b", match_text, re.IGNORECASE)
        and not re.search(r"^\s*(?:to|for)\s+(?:staff|employees|hires|new\s+(?:hires|starters|joiners))\b", suffix or "", re.IGNORECASE)
    )
    parts = re.split(r"(?:,(?!\d{3}\b)|:)", span)
    tail = span
    if len(parts) > 1:
        head_segments = parts[:-1]
        tail = parts[-1]
        if not any(s.strip() for s in head_segments):
            return False
        for seg in head_segments:
            if is_predicative_available:
                if not _is_allowed_predicative_avail_segment(seg):
                    return False
            elif not _is_allowed_bare_list_segment(seg):
                return False
    if _PURE_SPONSOR_MODIFIERS_ONLY_RE.search(tail):
        return True
    if _EXISTENTIAL_OR_POSSESSIVE_SPONSOR_RE.search(tail):
        return True
    if _BARE_PHRASE_BENEFIT_LEAD_RE.search(tail):
        return True
    if _FRONTED_ADJUNCT_OR_CONDITIONAL_RE.search(tail):
        return True
    if re.match(r"^eligible\s+for\b", match_text, re.IGNORECASE) and _BARE_ELIGIBLE_SUBJECT_LEAD_RE.search(tail):
        return True
    return False


def _is_job_duty_or_compliance_offer(
    prefix: str,
    match_text: str,
    prev_piece_had_employer_subject: bool,
    in_duty_section: bool = False,
    suffix: str = "",
) -> bool:
    local_prefix = prefix
    for rm in _LOCAL_CLAUSE_RESET_RE.finditer(prefix):
        m_txt = rm.group(0)
        is_delim = bool(re.match(r"^(?:\s+-\s+|\(|[|/]|\s*;\s*|\s*[—–]\s*)", m_txt))
        local_prefix = prefix[rm.end() if is_delim else rm.start():]

    is_passive_recipient = bool(
        _PASSIVE_RECIPIENT_PREFIX_RE.search(local_prefix) and _PASSIVE_RECIPIENT_MATCH_RE.search(match_text)
    )
    if _SELF_CONTAINED_OFFER_START_RE.search(match_text) or is_passive_recipient:
        if re.search(
            r"\b(?:main\s+|key\s+|core\s+|primary\s+|day[-\s]to[-\s]day\s+)?(?:duties|responsibilities|accountabilities|tasks)\s*(?::|(?:will\s+)?includ\w*\b)",
            prefix,
            re.IGNORECASE,
        ):
            return True
        if re.search(r"\b(?:responsible|accountable)\s+for\s+(?:(?:also|directly|actively)\s+)?$", local_prefix, re.IGNORECASE):
            return True
        cat1_prefix = prefix
        for dm in _SELF_CONTAINED_CLAUSE_DELIM_RE.finditer(prefix):
            cat1_prefix = prefix[dm.end():]
        if re.match(r"^eligible\s+for\b", match_text, re.IGNORECASE) and _REQUIREMENT_ELIGIBLE_PREFIX_RE.search(cat1_prefix):
            return True
        if _RECEIVER_VERB_START_RE.search(match_text):
            return not _APPLICANT_RECEIVER_SUBJECT_RE.search(cat1_prefix)
        if is_passive_recipient:
            return False
        if _ADJ_SPONSOR_PREDICATE_MATCH_RE.search(match_text):
            if _ROLE_NOUN_SUBJECT_RE.search(cat1_prefix) and not _EMPLOYER_COPULA_PREFIX_RE.search(cat1_prefix):
                return True
            if _EMPLOYER_COPULA_PREFIX_RE.search(cat1_prefix) or _PROPER_NOUN_COMPANY_SUBJECT_RE.search(cat1_prefix):
                return False
            if (
                _EMPLOYER_OR_BENEFIT_SUBJECT_RE.search(cat1_prefix)
                and not _DUTY_HEADING_OR_FRAME_RE.search(cat1_prefix)
                and not _ACTIVE_YOU_DUTY_PREFIX_RE.search(cat1_prefix)
                and re.search(
                    r"\band\s+(?:(?:we|they)(?:'re|\s+are)|are|is)\s+(?:(?:also|always|very|more\s+than)\s+)*$",
                    cat1_prefix,
                    re.IGNORECASE,
                )
            ):
                return False
            return True
        if _FINITE_SPONSOR_CLAUSE_IN_MATCH_RE.search(match_text):
            return not _is_allowed_finite_clause_prefix(cat1_prefix)
        if in_duty_section:
            return True
        return not _is_allowed_bare_phrase_prefix(prefix, match_text, suffix)

    if _PASSIVE_OFFERED_OR_PROVIDED_RE.search(match_text) and _PASSIVE_AUX_END_RE.search(local_prefix):
        return True

    if (
        _ZERO_THAT_DIRECTIVE_RE.search(local_prefix)
        and not _EMPLOYER_ANNOUNCEMENT_RE.search(local_prefix)
        and not _INDEPENDENT_AND_MODIFIER_END_RE.search(local_prefix)
    ):
        return True
    if _DUTY_HEADING_OR_FRAME_RE.search(local_prefix):
        return True
    if _ACTIVE_YOU_DUTY_PREFIX_RE.search(local_prefix):
        return True
    if re.search(r"\bto\s+$", local_prefix, re.IGNORECASE) and not _HAPPY_TO_INFINITIVE_END_RE.search(local_prefix):
        return True
    if _ROLE_NOUN_SUBJECT_RE.search(local_prefix) and not _EMPLOYER_OR_BENEFIT_SUBJECT_RE.search(local_prefix):
        return True

    if _OFFER_VERB_START_RE.search(match_text):
        return False

    trimmed_prefix = local_prefix.strip()
    if _GERUND_ADMIN_MATCH_RE.search(match_text):
        has_emp = bool(
            _EMPLOYER_OR_BENEFIT_SUBJECT_RE.search(local_prefix)
            or _PROPER_NOUN_COMPANY_SUBJECT_RE.search(local_prefix)
            or (not trimmed_prefix and prev_piece_had_employer_subject)
        )
        if not has_emp or (
            not _BE_PROGRESSIVE_END_RE.search(local_prefix)
            and not _EMPLOYER_OR_BENEFIT_SUBJECT_RE.search(local_prefix)
        ):
            return True
        return False
    if _EMPLOYER_OR_BENEFIT_SUBJECT_RE.search(local_prefix):
        return False
    if _HAPPY_TO_INFINITIVE_END_RE.search(local_prefix):
        return False
    if _PROPER_NOUN_COMPANY_SUBJECT_RE.search(local_prefix):
        return False
    if not trimmed_prefix and (
        prev_piece_had_employer_subject or bool(re.match(r"^(?:can|will)\s+(?:provide|sponsor)\b", match_text, re.IGNORECASE))
    ):
        return False
    return True


def _piece_has_employer_subject(piece: str) -> bool:
    if _DUTY_HEADING_OR_FRAME_RE.search(piece):
        return False
    if _EMPLOYER_OR_BENEFIT_SUBJECT_RE.search(piece):
        return True
    lead = re.split(r"\b(?:cannot|can't|do\s+not|don't|will\s+not|won't)\b", piece, maxsplit=1, flags=re.IGNORECASE)[0]
    if _PROPER_NOUN_COMPANY_SUBJECT_RE.search(lead):
        return not _ROLE_NOUN_SUBJECT_RE.search(piece)
    return False
_POSITIVE_OFFER_SUBJECT_START_RE = re.compile(
    r"^(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship|(?:applicants?|candidates?)\s+(?:who\s+)?(?:require|requiring|need|needing))",
    re.IGNORECASE,
)
_EXPLICIT_FINITE_BE_RE = re.compile(r"\b(?:is|are|will\s+be|can\s+be)\b", re.IGNORECASE)
_CLAUSE_JOINER_END_RE = re.compile(r"(?:,|—|–|\band\b|\bso\b)\s+(?:full\s+|uk\s+|skilled\s+worker\s+)?$", re.IGNORECASE)
_FRESH_SUBJECT_AFTER_BOUNDARY_RE = re.compile(
    r"(?:,|—|–|\band\b|\bso\b)\s+(?:we(?:'re|'ll|\s+are|\s+will|\s+can|\s+would|\s+do)?|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|team)|our\s+(?:company|trust|team|organisation|organization)|this\s+(?:role|post|position|vacancy|job)\s+(?:is|will\s+be|can\s+be))\s+(?:(?:also|always|gladly|happily|proudly|still|currently|actively|can|will|are|is|be)\s+)*$",
    re.IGNORECASE,
)
_AGENCY_TO_WELCOME_RESET_RE = re.compile(
    r"\b(?:agenc(?:y|ies)|recruiters?|headhunters?|third[-\s]?part(?:y|ies)|consultanc(?:y|ies)|search\s+firms?)\b[^,;]{0,45}(?:,?\s*\band\s+|[-–—:]\s*(?:we(?:'re|'ll|\s+can|\s+will|\s+are)?\s+)?)(?:(?:can|will|may|are|is|do|also|always|gladly|happily|full|uk|skilled\s+worker)\s+)*$",
    re.IGNORECASE,
)
_FRESH_CLAUSE_COORDINATED_VERB_RE = re.compile(
    r"(?:,\s*(?:and|so)|[—–])\s+(?:we(?:'re|'ll|\s+are|\s+will|\s+can|\s+would|\s+do)?|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|team)|our\s+(?:company|trust|team|organisation|organization))\s+[^,;—–]{2,60}\band\s+$",
    re.IGNORECASE,
)
_CONDITIONAL_OPENER_RE = re.compile(r"^\s*(?:if|when|where|even\s+if|whether)\b", re.IGNORECASE)
_FRESH_SUBJECT_CONDITIONAL_TAIL_RE = re.compile(
    r"\s+(?:we(?:'re|'ll|\s+are|\s+will|\s+can|\s+would|\s+do)?|the\s+(?:company|trust|employer|organisation|organization|firm|university|school|team)|our\s+(?:company|trust|team|organisation|organization))\s+(?:(?:also|always|gladly|happily|proudly|still|currently|actively|can|will|are|is|be)\s+)*$",
    re.IGNORECASE,
)
_CONCESSIVE_PREPOSED_ADJUNCT_RE = re.compile(
    r"^\s*(?:as\s+(?:a|an|the)\b|for\b|at\b|in\b|on\b|with\b|across\b|within\b|during\b|under\b|by\b)",
    re.IGNORECASE,
)


def _find_next_concessive_delimiter(text: str, start_idx: int) -> int:
    for idx in range(start_idx, len(text)):
        if text[idx] in (",", "—", "–"):
            return idx
    return -1


def _has_unnegated_positive_offer(sentence: str, in_duty_section: bool = False) -> bool:
    text = _strip_parenthetical_inserts(sentence)
    lead_m = _LEADING_CONCESSIVE_RE.search(text)
    if lead_m:
        delim_idx = _find_next_concessive_delimiter(text, lead_m.end())
        if delim_idx == -1:
            return False
        first_span = text[lead_m.end(): delim_idx]
        if _CONCESSIVE_PREPOSED_ADJUNCT_RE.search(first_span):
            next_delim = _find_next_concessive_delimiter(text, delim_idx + 1)
            if next_delim != -1:
                delim_idx = next_delim
        text = text[delim_idx + 1:].strip()
        if not text:
            return False

    prev_piece_had_employer_subject = False
    for raw_piece in _CONTRAST_CLAUSE_SPLIT_RE.split(text):
        piece = raw_piece.strip()
        if not piece:
            continue
        all_neg_matches = list(_PRE_OFFER_NEGATOR_RE.finditer(piece))
        for m in _POSITIVE_OFFER_RE.finditer(piece):
            suffix = piece[m.end():]
            if _matches_post_offer_negator(suffix):
                continue
            if _POST_OFFER_SERVICE_NOUN_RE.search(suffix):
                continue

            prefix = piece[: m.start()]
            if _is_job_duty_or_compliance_offer(prefix, m.group(0), prev_piece_had_employer_subject, in_duty_section, suffix):
                continue
            if _NON_ASSERTIVE_OFFER_GOVERNOR_RE.search(prefix[max(0, len(prefix) - 85):]):
                continue

            last_neg = None
            for nm in all_neg_matches:
                if nm.start() < m.start():
                    last_neg = nm
                else:
                    break
            if last_neg is None:
                return True

            tail = prefix[last_neg.end():]
            if last_neg.group(0).lower() in ("neither", "nor") and not re.search(r",\s*(?:and|so)\b", tail, re.IGNORECASE):
                continue
            if _NEGATED_MATRIX_VERB_TAIL_RE.search(tail):
                continue

            if (
                _POSITIVE_OFFER_SUBJECT_START_RE.search(m.group(0))
                and _EXPLICIT_FINITE_BE_RE.search(m.group(0))
                and _CLAUSE_JOINER_END_RE.search(tail)
            ):
                return True
            if (
                _FRESH_SUBJECT_AFTER_BOUNDARY_RE.search(tail)
                or _FRESH_CLAUSE_COORDINATED_VERB_RE.search(tail)
                or _AGENCY_TO_WELCOME_RESET_RE.search(tail)
            ):
                return True
            if (
                _CONDITIONAL_OPENER_RE.search(piece)
                and "," not in prefix[: last_neg.start()]
                and "," not in tail
                and _FRESH_SUBJECT_CONDITIONAL_TAIL_RE.search(tail)
            ):
                return True
        prev_piece_had_employer_subject = _piece_has_employer_subject(piece)
    return False

_SOFT_OR_CONDITIONAL_SENTENCE_RE = re.compile(
    r"\b(?:may\s+be\s+(?:able\s+to|eligible|available|considered|possible)|might\s+be\s+(?:able\s+to|eligible|available)|(?:may|might|could)\s+(?:potentially\s+|possibly\s+|also\s+)?(?:offer\w*|provid\w*|sponsor\w*|support\w*|issu\w*|grant\w*|arrang\w*|consider\w*)\b|(?:certain|some|selected|eligible)\s+(?:roles|posts|positions|vacancies)|case[-\s]by[-\s]case|depending\s+on\b|subject\s+to\b|where\s+applicable\b|in\s+exceptional\b|selectively\b|(?:for|on)\s+(?:[a-z0-9+-]+\s+){1,3}(?:roles?|posts?|positions?|vacancies)\s+only\b|(?<!\bnot\s)only\s+(?:for|on)\s+(?:certain|some|selected|senior|permanent|specific)\b|not\s+all\b|not\s+every\b|may\s+not\b|might\s+not\b|not\s+guaranteed|check\s+(?:if|whether))\b",
    re.IGNORECASE,
)

_NHS_BAND_2_TO_4_SENTENCE_RE = re.compile(r"\bbands?\s*[234]\b", re.IGNORECASE)
_THIS_BAND_2_TO_4_ROLE_RE = re.compile(r"\bthis\s+band\s*[234]\s+(?:role|post|position|vacancy|job)\b", re.IGNORECASE)
_JUNIOR_NHS_BAND_RE = re.compile(r"\bband\s*[234]\b", re.IGNORECASE)
_NHS_WELCOME_BOILERPLATE_RE = re.compile(r"\bapplications?\s+from\s+job\s*seekers?\s+who\s+require\b", re.IGNORECASE)
_NO_NEED_REASSURANCE_RE = re.compile(r"\b(?:do\s+not\s+need\s+to|don't\s+need\s+to|no\s+need\s+to)\b", re.IGNORECASE)

_CONDITIONAL_SPONSORSHIP_DISCLAIMER_RE = re.compile(
    r"\b(?:"
    r"not\s+all\s+(?:of\s+our\s+)?(?:roles|posts|positions|jobs|vacancies)\s+(?:are|will\s+be)\s+eligible\s+for\s+(?:uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+)?(?:visa\s+)?sponsorship|"
    r"not\s+every\s+(?:role|post|position|job|vacancy)\s+(?:is|will\s+be)\s+eligible\s+for\s+(?:visa\s+)?sponsorship|"
    r"(?:this\s+)?(?:role|post|position|job|vacancy)\s+(?:may|might)\s+not\s+(?:be\s+eligible|qualify|meet\s+the\s+(?:criteria|requirements?))\s+for\s+(?:a\s+|uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+)?(?:visa\s+|certificate\s+of\s+)?sponsorship|"
    r"(?:salary\s+(?:for\s+(?:this|the)\s+(?:role|post|position|job)\s+)?)(?:may|might)\s+not\s+meet\s+(?:the\s+)?(?:minimum\s+)?(?:salary\s+)?(?:threshold|criteria|requirements?)\s+(?:required\s+)?for\s+(?:visa\s+)?sponsorship|"
    r"(?:may|might)\s+not\s+be\s+eligible\s+for\s+(?:a\s+|uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+|tier\s*2\s+|work\s+)?(?:visa\s+)?sponsorship|"
    r"(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\s+(?:is\s+)?not\s+guaranteed|"
    r"check\s+(?:if|whether)\s+(?:this\s+)?(?:role|post|position|job|you)\s+(?:is|are)\s+eligible\s+for\s+(?:visa\s+)?sponsorship"
    r")\b",
    re.IGNORECASE,
)

_FORM_HTML_TAG_RE = re.compile(r"<(?:\/?[a-zA-Z][a-zA-Z0-9:-]*(?=[\s/>])|![-a-zA-Z])[^<>]*>")
_HTML_BLOCK_BREAK_RE = re.compile(
    r"<\s*(?:/?(?:p|div|h[1-6]|section|article|ul|ol|dl|table)|br|/?(?:li|dt|dd|tr|td|th))\b[^<>]*>",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(
    r"(?<=[.!?])\s+(?!(?:yes|no)(?:\s*(?:[,./)]|or\s+no\b)|\s*$))|\n+",
    re.IGNORECASE,
)


_ENC_LT_SRC = r"(?:&(?:amp;|#0*38;|#x0*26;)?lt;|&(?:amp;|#0*38;|#x0*26;)?#(?:0*60|x0*3c);?)"
_ENC_GT_SRC = r"(?:&(?:amp;|#0*38;|#x0*26;)?gt;|&(?:amp;|#0*38;|#x0*26;)?#(?:0*62|x0*3e);?)"
_ENTITY_ENCODED_HTML_RE = re.compile(
    rf"{_ENC_LT_SRC}/?(?:p|div|br|ul|ol|li|dl|dt|dd|h[1-6]|tr|td|th|table|strong|b|em|i|span|a|font)(?:\s*/?{_ENC_GT_SRC}|\s+[a-z][a-z0-9:_-]*\s*=[^<>]{{1,200}}?{_ENC_GT_SRC})",
    re.IGNORECASE,
)
_SIGNAL_MOJIBAKE_TRIGGER_RE = re.compile(r"[\u00e2\u00c2\u00c3\u00ef]")
_SIGNAL_MOJIBAKE_REPLACEMENTS = (
    (re.compile(r"\u00e2\u20ac\u2122|\u00e2\u0080\u0099"), "’"),
    (re.compile(r"\u00e2\u20ac\u02dc|\u00e2\u0080\u0098"), "‘"),
    (re.compile(r"\u00e2\u20ac\u0153|\u00e2\u0080\u009c"), "“"),
    (re.compile(r"\u00e2\u20ac[\u009d\u009e]|\u00e2\u0080\u009d"), "”"),
    (re.compile(r"\u00e2\u20ac\u201c|\u00e2\u0080\u0093"), "–"),
    (re.compile(r"\u00e2\u20ac\u201d|\u00e2\u0080\u0094"), "—"),
    (re.compile(r"\u00e2\u20ac\u00a2|\u00e2\u0080\u00a2"), "•"),
    (re.compile(r"\u00e2\u20ac\u00a6|\u00e2\u0080\u00a6"), "…"),
    (re.compile(r"\u00e2\u201a\u00ac"), "€"),
    (re.compile(r"\u00c2\u00a3"), "£"),
    (re.compile(r"\u00c2\u00b7"), "·"),
    (re.compile(r"\u00c2\u00a0|\u00c2(?=\s)"), " "),
    (re.compile(r"\u00ef\u00bf\u00bd"), ""),
)
_VISA_SHY_SPONSORSHIP_RE = re.compile(r"\b(visa)\u00AD+(sponsorship)\b", re.IGNORECASE)
_UNICODE_SPACES_RE = re.compile(r"[\u00A0\u2002-\u200A\u202F\u205F\u3000]")


def _decode_basic_html_entities(text: Any) -> str:
    s = str(text or "")
    if not s:
        return ""
    if "&" in s:
        for _ in range(2):
            prev = s
            s = html.unescape(s)
            if s == prev:
                break
    if _SIGNAL_MOJIBAKE_TRIGGER_RE.search(s):
        for pat, rep in _SIGNAL_MOJIBAKE_REPLACEMENTS:
            s = pat.sub(rep, s)
    s = _VISA_SHY_SPONSORSHIP_RE.sub(r"\1 \2", s).replace("\u00AD", "")
    s = _UNICODE_SPACES_RE.sub(" ", s)
    return s


def _unwrap_entity_encoded_html(raw: str) -> str:
    if _ENTITY_ENCODED_HTML_RE.search(raw):
        return _decode_basic_html_entities(raw)
    return raw


def html_to_line_preserved_text(raw: Any) -> str:
    s = _unwrap_entity_encoded_html(str(raw or ""))
    if not s:
        return ""
    if "<" in s:
        s = _HTML_BLOCK_BREAK_RE.sub("\n", s)
        s = _FORM_HTML_TAG_RE.sub(" ", s)
    s = _decode_basic_html_entities(s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("’", "'").replace("‘", "'")
    s = re.sub(r"[ \t\f\v]+", " ", s)
    s = re.sub(r"\n[ \t]+", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


_LEADING_BULLET_MARKER_RE = re.compile(r"^(?:[•●○▪▫▸▹▻►✓✔➤➢*]+|-(?!\d)|[–—])\s+")
_DUTY_SECTION_HEADING_RE = re.compile(
    r"^(?:(?:main|key|core|primary|your|the|role|job|day[-\s]to[-\s]day)\s+){0,3}(?:detailed\s+job\s+description\s+and\s+main\s+responsibilities|in\s+this\s+role,?\s+you(?:'ll|\s+will)|what\s+you(?:'ll|\s+will)\s+(?:do|be\s+doing)|(?:duties|roles?|responsibilities|accountabilities|tasks|deliverables)(?:\s*(?:and|&)\s*(?:main\s+)?(?:duties|responsibilities|accountabilities|tasks|deliverables))?(?:\s+of\s+the\s+(?:role|job|post|position))?)(?:\s+(?:will\s+|may\s+)?includ(?:e|es|ing))?\s*:?$",
    re.IGNORECASE,
)
_SPONSORSHIP_LABEL_ONLY_LINE_RE = re.compile(
    r"^(?:(?:uk|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|work)\s+)?(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)(?:\s+(?:(?:is|are)\s+)?(?:available|offered|provided|supported|included|eligible|status|eligibility|options?))?\s*:?$",
    re.IGNORECASE,
)
_BARE_KV_POS_ANSWER_RE = re.compile(
    r"^(?:yes|true|available|offered|provided|supported|eligible)[.!]?$",
    re.IGNORECASE,
)

_BULLET_NO_CONT_RE = re.compile(
    rf"^no(?:\s*[.!]?$|\s*(?:[!,;:–—]|{_NO_DOT_REFUSAL_SRC}|\s+-)(?!{_KV_NO_STD_EXEMPT_AFTER_PUNCT_SRC})|\s*(?:[|/•·\]]|\([^)]{{1,40}}\)[.!]?$)|\s+(?:for|in)\s+(?:this|the)\s+(?:(?:fixed[-\s]?term|temporary|part[-\s]?time|contract|permanent)\s+)?(?:role|post|position|vacancy|job|opportunity|contract)\b|\s+(?={_KNOWN_NEXT_FIELD_LABEL_SRC}))",
    re.IGNORECASE,
)
_BULLET_NO_LONGER_EXPLICIT_RE = re.compile(
    r"^no(?:\s+|-)longer\s+(?:sponsor(?:s|ing)?|offer(?:ing)?|provid(?:ing)?|accept(?:ing)?|issu(?:ing)?|grant(?:ing)?)\s+(?:a\s+|an\s+|any\s+|uk\s+|work\s+|skilled\s+worker\s+|visa\s+|sponsored\s+|overseas\s+|international\s+|non[-\s]?uk\s+|visa[-\s]?requiring\s+){0,3}(?:visas?|sponsorship|cos|certificates?\s+of\s+sponsorship|applicants?|candidates?|hires?|workers?|residents?|nationals?|citizens?)\b",
    re.IGNORECASE,
)
_BULLET_NO_LONGER_HEAD_RE = re.compile(
    r"^no(?:\s+|-)longer(?:\s+(?:available|offered|provided|supported|eligible|possible|sponsoring))?(?=\s|$|[.!,;:–—()|/•·\]-])",
    re.IGNORECASE,
)
_BULLET_NO_VISA_REASSURANCE_GUARD_RE = re.compile(
    r"^no\s+(?:visa|sponsorship)\s+(?:needed|required|experience)\b",
    re.IGNORECASE,
)
_SIMPLE_BULLET_HEAD_RE = re.compile(r"^(?:unavailable|ineligible|n/a|false)\b", re.IGNORECASE)


def _is_bullet_kv_neg_answer(text: str) -> bool:
    s = str(text or "")
    if not _NEG_ANSWER_FIRST_WORD_RE.search(s):
        return False
    if _BULLET_NO_VISA_REASSURANCE_GUARD_RE.search(s) and not _has_restrictive_uk_rtw(s):
        return False
    lm = _LEADIN_ADVERB_RE.search(s)
    rest = s[lm.end():] if lm else s
    if lm and re.match(r"^not[.!]?$", rest, re.IGNORECASE):
        return True
    if re.match(r"^no\b", rest, re.IGNORECASE):
        if _BULLET_NO_CONT_RE.search(rest):
            return True
        if _NO_VISA_OR_ABBREV_HEAD_RE.search(rest) and _has_restrictive_uk_rtw(rest):
            return True
        if _BULLET_NO_LONGER_EXPLICIT_RE.search(rest):
            return True
        nlm = _BULLET_NO_LONGER_HEAD_RE.search(rest)
        if nlm and _matches_role_time_reason_tail(rest[nlm.end():]):
            return True
    if _matches_we_cannot_refusal(rest):
        return True
    nm = _KV_NEG_NONE_RE.search(rest)
    if nm and _matches_role_time_reason_tail(rest[nm.end():]):
        return True
    cm = _CURRENTLY_PREFIX_RE.search(rest)
    after_cur = rest[cm.end():] if cm else rest
    ny = re.match(r"^not\s+yet\b", after_cur, re.IGNORECASE)
    if ny and _matches_complete_neg_tail(after_cur[ny.end():]):
        return True
    if re.match(r"^never\b", after_cur, re.IGNORECASE) and _matches_complete_neg_tail(after_cur[5:]):
        return True
    ncm = _KV_NEG_NOT_CORE_RE.search(after_cur)
    if ncm and _matches_role_time_reason_tail(after_cur[ncm.end():]):
        return True
    sm = _SIMPLE_BULLET_HEAD_RE.search(after_cur)
    if sm and _matches_role_time_reason_tail(after_cur[sm.end():]):
        return True
    cbm = _KV_NEG_CANNOT_BE_BULLET_HEAD_RE.search(rest)
    if cbm and _matches_role_time_reason_tail(rest[cbm.end():]):
        return True
    if _matches_unable_refusal(after_cur):
        return True
    return False


class _PredicateMatcher:
    def __init__(self, fn):
        self._fn = fn

    def search(self, text: str) -> Optional[bool]:
        return True if self._fn(text) else None


_BULLET_KV_NEG_ANSWER_RE = _PredicateMatcher(_is_bullet_kv_neg_answer)

_LABEL_REASSURANCE_NEXT_LINE_RE = re.compile(
    rf"^(?:no\.(?:{_NO_NUM_RANK_EXEMPT_SRC}|\s*{_NO_ABBREV_FOLLOW_SRC})|no-(?:fee|fees|cost|costs|charge|charges|nonsense|obligation|hassle|pressure|strings|ego|blame|bias|jargon|faff|tie|clawback|deposit|commission|micromanagement)\b|no\s+(?:longer\s+than\b|work\s+on\s+weekends\b|weekends\b|weekend\s+work\b|uniform\b|night\s+shifts?\b|nights\b|driving\s+licen[cs]e\b|uk\s+driving\s+licen[cs]e\b|experience\s+(?:needed|required|necessary)\b(?!\s*:\s*\d)|dbs\s+fees?\b|parking\s+fees?\b|nhs\s+experience\b|gcses?\b|(?:visa|sponsorship)\s+(?:fees?|costs?|charges?|clawbacks?|repayments?|needed|required|experience)\b|(?:existing\s+|current\s+)?right\s+to\s+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?\s+(?:is\s+)?(?:required|needed|necessary))|not\s+(?:(?:currently|presently)\s+in\s+the\s+(?:uk|united\s+kingdom)\s*\?|yet\s+(?:in\s+the\s+(?:uk|united\s+kingdom)|(?!(?:[^?\n]{{0,60}})\b(?:overseas|international|non[-\s]?uk|sponsorship|visas?)\b)(?:considered|worked|offered|provided|experienced|applied|qualified|registered|graduated|decided|sure)\b)[^?\n]{{0,60}}\?))",
    re.IGNORECASE,
)


def _is_label_reassurance_next_line(text: str) -> bool:
    return bool(_LABEL_REASSURANCE_NEXT_LINE_RE.search(text)) and not _has_restrictive_uk_rtw(text)


_NO_LEADIN_ANSWER_BRANCH_RE = re.compile(
    rf"^no(?:\s*$|\s*(?:[!,;:–—]|{_NO_DOT_REFUSAL_SRC}|\s+-)(?!{_KV_NO_STD_EXEMPT_AFTER_PUNCT_SRC})|\s*(?:[|/•·)\]]|\([^)]{{1,40}}\))|\s+{_NO_SPACE_CONT_SRC}|\s+(?={_KNOWN_NEXT_FIELD_LABEL_SRC}))",
    re.IGNORECASE,
)

_NO_ANSWER_BRANCH_RE = re.compile(
    rf"^no(?:\s*$|\s*(?:[!,;:–—]|{_NO_DOT_REFUSAL_SRC}|\s+-)(?!{_KV_NO_STD_EXEMPT_AFTER_PUNCT_SRC})|\s*(?:[!,;:–—)|/•·\]-]|{_NO_DOT_REFUSAL_SRC})\s*(?:$|{_NO_PUNCT_CONT_SRC})|\s*(?:[|/•·)\]]|\([^)]{{1,40}}\))|\s+{_NO_SPACE_CONT_SRC}|\s+(?={_KNOWN_NEXT_FIELD_LABEL_SRC}))",
    re.IGNORECASE,
)


def _is_label_neg_answer_start(text: str) -> bool:
    s = str(text or "")
    if not _NEG_ANSWER_FIRST_WORD_RE.search(s):
        return False
    lm = _LEADIN_ADVERB_RE.search(s)
    rest = s[lm.end():] if lm else s
    if lm:
        if _NO_LEADIN_ANSWER_BRANCH_RE.search(rest) or _LEADIN_NOT_REFUSAL_RE.search(rest):
            return True
        if _NO_VISA_OR_ABBREV_HEAD_RE.search(rest) and _has_restrictive_uk_rtw(rest):
            return True
    else:
        if _NO_ANSWER_BRANCH_RE.search(rest):
            return True
        if _NO_VISA_OR_ABBREV_HEAD_RE.search(rest) and _has_restrictive_uk_rtw(rest):
            return True
    if _matches_we_cannot_refusal(rest):
        return True
    if re.match(r"^never\b", rest, re.IGNORECASE) and _matches_complete_neg_tail(rest[5:]):
        return True
    if _KV_NEG_CANNOT_BE_INLINE_HEAD_RE.search(rest):
        return True
    if _KV_NEG_NONE_RE.search(rest) or re.match(r"^(?:n/a|false)\b", rest, re.IGNORECASE):
        return True
    cm = _CURRENTLY_PREFIX_RE.search(rest)
    after_cur = rest[cm.end():] if cm else rest
    if re.match(r"^(?:unavailable|ineligible)\b", after_cur, re.IGNORECASE):
        return True
    ny = re.match(r"^not\s+yet\b", after_cur, re.IGNORECASE)
    if ny and _matches_complete_neg_tail(after_cur[ny.end():]):
        return True
    if _KV_NEG_NOT_CORE_RE.search(after_cur):
        return True
    if _matches_unable_refusal(after_cur):
        return True
    return False


_LABEL_NEG_ANSWER_START_RE = _PredicateMatcher(_is_label_neg_answer_start)

_UNRELATED_SIBLING_NEG_BULLET_RE = re.compile(
    r"^(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:no\s+longer\s+than\b|(?:(?:we|the\s+(?:company|trust|employer))\s+(?:cannot|can\s+not|can't|do\s+not|don't)|(?:cannot|can\s+not|can't))\s+(?:currently\s+)?(?:respond|reply|accept\s+agency|(?:offer|provide|support)\s+(?:relocation|parking|accommodation|hybrid|remote|this\s+role\s+(?:on\s+a\s+part[-\s]?time|remotely|to\s+agencies)))|not\s+(?:all\s+(?:applicants?|candidates?|submissions?|applications?)|every\s+(?:applicant|candidate|application))\s+(?:will|can|may|are\s+able\s+to)\s+(?:receive\s+(?:a\s+)?(?:response|reply|feedback)|be\s+(?:contacted|shortlisted|notified)|hear\s+back)\b|(?:not\s+(?:currently\s+|presently\s+)?(?:available|offered|provided|supported|eligible|possible)|unavailable|ineligible|unable\s+to\s+(?:offer|provide|support)(?:\s+(?:this\s+role|this|it))?)\s+(?:(?:on\s+a\s+|for\s+|to\s+(?:work\s+)?)(?:100%\s+|fully\s+)?(?:part[-\s]?time|remote|remotely|home|hybrid|weekend|night|overtime|bonus|parking|relocation|accommodation|agency|agencies)|(?:hybrid|remote|remotely|part[-\s]?time|accommodation|relocation|parking)\b|on\s+a\s+part[-\s]?time\b))",
    re.IGNORECASE,
)

_AMBIGUOUS_NEG_FOLLOWUP_RE = re.compile(
    r"^(?:(?:unfortunately|regrettably|sadly),?\s+)?(?:(?:this(?:\s+(?:role|post|position|vacancy|job))?|it)\s+)?(?:not\s+(?:currently\s+|presently\s+)?(?:able\b|available|offered|provided|supported|eligible|possible|applicable|included|on\s+offer)|no\s+longer\b|none\b(?!\s+of\b)|none\s+of\b[^\n]{0,60}\b(?:sponsor\w*|visas?|eligible|qualif\w*)\b|unavailable|ineligible|unable\b|(?:cannot|can\s+not|can't|will\s+not|won't)\s+(?:be\s+)?(?:offered|offer|provided|provide|supported|support|granted|issued|arranged|sponsored|sponsor)\b|(?:is|are)\s+not\s+(?:currently\s+|presently\s+)?(?:available|offered|provided|supported|eligible|possible|applicable|included|on\s+offer))\b",
    re.IGNORECASE,
)
_SIBLING_COMPOUND_IMMIG_RE = re.compile(
    r"\b(?:visas?|sponsorship|cos|certificates?\s+of\s+sponsorship|overseas|international)\b",
    re.IGNORECASE,
)

_COLON_NEXT_FIELD_SUPPRESS_RE = re.compile(
    r"^No\s+(?!(?:(?:Visa|Sponsorship)\s+(?:Fees?|Costs?|Charges?|Clawbacks?|Repayments?|Needed|Required|Experience)|(?:Existing\s+|Current\s+)?Right\s+to\s+[Ww]ork|UK\s+[Dd]riving)\b)[A-Z][A-Za-z0-9/&()-]*(?:\s+[A-Za-z0-9/&()-]+){0,4}\s*:"
)

_LABEL_POS_ANSWER_START_RE = re.compile(
    r"^(?:yes\b|true\b|available\b|offered\b|provided\b|supported\b|eligible\b)",
    re.IGNORECASE,
)
_BARE_KV_LINE_ANSWER_RE = re.compile(
    r"^(?:yes|no|none|n/a|false|true|available|unavailable|not\s+available|offered|not\s+offered|provided|not\s+provided|ineligible|unable|not\s+possible)[.!]?$",
    re.IGNORECASE,
)
_INCOMPLETE_LINE_END_RE = re.compile(
    r"(?:[,&]\s*$|(?:^|[,.;:!?—–(-]\s*|\b(?:but|however|although|though|yet|and)\s+)only\s*$|\b(?:no|not|never|cannot|can't|won't|don't|doesn't|didn't|unable|without|neither|nor|none|nobody|ineligible|offer|offers|offering|provide|provides|providing|sponsor|sponsors|sponsoring|issue|issues|issuing|grant|grants|granting|arrange|arranges|arranging|require|requires|requiring|accept|accepts|accepting|consider|considers|considering|hire|hires|hiring|recruit|recruits|recruiting|employ|employs|employing|hold|holds|holding|possess|possesses|possessing|sole|skilled|is|are|was|were|be|been|being|will|would|can|could|may|might|must|should|shall|do|does|did|has|have|had|to|for|of|in|on|at|by|with|from|into|as|than|a|an|the|any|valid|our|your|their|its|or|and|but|if|when|where|whether|who|which|whose|unless|until|while|although|though|because|since|so|unfortunately|regrettably|currently|presently)\s*$)",
    re.IGNORECASE,
)
_NEGATED_CONTINUATION_START_RE = re.compile(
    rf"^(?:not\b|no\b(?!\.(?:{_NO_NUM_RANK_EXEMPT_SRC}|\s*{_NO_ABBREV_FOLLOW_SRC}))|unavailable\b|ineligible\b|is\s+not\b|are\s+not\b|will\s+not\b|cannot\b|can't\b|won't\b)",
    re.IGNORECASE,
)
_SIMPLE_SENTENCE_SPLIT_LINE_RE = re.compile(
    r"(?<=[.!?])\s+(?!(?:yes|no)(?:\s*(?:[,./)]|or\s+no\b)|\s*$))",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_LINE_RE = re.compile(
    rf"(?<=[!?])\s+(?!(?:yes|no)(?:\s*(?:[,./)]|or\s+no\b)|\s*$))|(?<=\.)(?<!\bno\.)\s+(?!(?:yes|no)(?:\s*(?:[,./)]|or\s+no\b)|\s*$))|(?<=\bno\.)\s+(?!\d|{_NO_ABBREV_FOLLOW_SRC})(?!(?:yes|no)(?:\s*(?:[,./)]|or\s+no\b)|\s*$))",
    re.IGNORECASE,
)


_SIMPLE_LI_RE = re.compile(
    r"<li\b[^<>]*>[^<]*(?:<(?!/?(?:li|br|p|div|ul|ol|tr)\b)[^<]*)*</li>",
    re.IGNORECASE,
)


def _extract_structured_wording_items(raw_text: Any) -> List[Dict[str, Any]]:
    raw = _unwrap_entity_encoded_html(str(raw_text or ""))
    if not raw:
        return []
    if "<" in raw:
        raw = _SIMPLE_LI_RE.sub(lambda m: re.sub(r"\r?\n+", " ", m.group(0)), raw)
        with_markers = re.sub(r"<\s*h[1-6]\b[^<>]*>", "\n\n\x01H\x01", raw, flags=re.IGNORECASE)
        with_markers = re.sub(r"<\s*/h[1-6]\s*>", "\n\n", with_markers, flags=re.IGNORECASE)
        with_markers = re.sub(r"<\s*li\b[^<>]*>", "\n\x01B\x01", with_markers, flags=re.IGNORECASE)
        with_markers = re.sub(r"<\s*/li\s*>", "\n", with_markers, flags=re.IGNORECASE)
        with_markers = re.sub(r"<\s*/?(?:p|div|section|article|ul|ol|dl|table)\b[^<>]*>", "\n\n", with_markers, flags=re.IGNORECASE)
        with_markers = re.sub(r"<\s*(?:dt|dd|td|th)\b[^<>]*>", "\n\x01C\x01", with_markers, flags=re.IGNORECASE)
        with_markers = re.sub(r"<\s*(?:br|/(?:dt|dd|td|th)|/?tr)\b[^<>]*>", "\n", with_markers, flags=re.IGNORECASE)
        with_markers = _FORM_HTML_TAG_RE.sub(" ", with_markers)
    else:
        with_markers = raw
    normalized = _decode_basic_html_entities(with_markers)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n").replace("’", "'").replace("‘", "'")
    normalized = re.sub(r"[ \t\f\v]+", " ", normalized)
    normalized = re.sub(r"\n[ \t]+", "\n", normalized)

    raw_items: List[Dict[str, Any]] = []
    blank_since_prev = False
    for raw_line in normalized.split("\n"):
        trimmed = raw_line.strip()
        if not trimmed:
            if raw_items:
                blank_since_prev = True
            continue
        text = trimmed
        is_html_heading = False
        is_html_bullet = False
        is_table_or_def_cell = False
        if "\x01H\x01" in text:
            is_html_heading = True
            text = text.replace("\x01H\x01", "").strip()
        if "\x01B\x01" in text:
            is_html_bullet = True
            text = text.replace("\x01B\x01", "").strip()
        if "\x01C\x01" in text:
            is_table_or_def_cell = True
            text = text.replace("\x01C\x01", "").strip()
        if not text:
            continue
        is_bullet = is_html_bullet or bool(_LEADING_BULLET_MARKER_RE.search(text))
        raw_items.append({
            "text": text,
            "is_html_heading": is_html_heading,
            "is_html_bullet": is_html_bullet,
            "is_table_or_def_cell": is_table_or_def_cell,
            "is_bullet": is_bullet,
            "preceded_by_blank_line": blank_since_prev,
            "is_kv_merged": False,
            "suppress_yes": False,
        })
        blank_since_prev = False

    rejoined: List[Dict[str, Any]] = []
    for curr in raw_items:
        curr_open_parens = curr["text"].count("(") - curr["text"].count(")")
        curr_em_dashes = curr["text"].count("—") + curr["text"].count("–")
        if rejoined:
            prev = rejoined[-1]
            prev_short = prev["total_len"] <= 160
            prev_plain = _LEADING_BULLET_MARKER_RE.sub("", " ".join(prev["parts"])).strip() if prev_short else ""
            curr_plain = _LEADING_BULLET_MARKER_RE.sub("", curr["text"]).strip()
            prev_tail = prev["last_text"]
            if (
                not prev["is_kv_merged"]
                and prev_short
                and not prev_plain.endswith(":")
                and not curr["is_bullet"]
                and _SPONSORSHIP_LABEL_ONLY_LINE_RE.search(prev_plain)
                and bool(re.match(r"^(?:available|offered|provided|supported|included|eligible)\s*:?$", curr_plain))
            ):
                prev["parts"].append(curr_plain)
                prev["last_text"] = curr_plain
                prev["total_len"] += 1 + len(curr_plain)
                prev["open_parens"] += curr_open_parens
                prev["em_dash_count"] += curr_em_dashes
                prev["is_html_heading"] = False
                continue
            if (
                not prev["is_kv_merged"]
                and prev_short
                and _SPONSORSHIP_LABEL_ONLY_LINE_RE.search(prev_plain)
                and bool(re.match(r"^(?:yes|no)\s*\?$", curr_plain, re.IGNORECASE))
            ):
                merged_q = f"{' '.join(prev['parts']).rstrip().rstrip(':').rstrip()} {curr_plain}"
                prev["parts"] = [merged_q]
                prev["last_text"] = curr_plain
                prev["total_len"] = len(merged_q)
                prev["open_parens"] += curr_open_parens
                prev["em_dash_count"] += curr_em_dashes
                prev["is_html_heading"] = False
                prev["is_kv_merged"] = True
                continue
            if (
                not prev["is_kv_merged"]
                and prev_short
                and _SPONSORSHIP_LABEL_ONLY_LINE_RE.search(prev_plain)
                and (
                    _BARE_YES_NO_OPTION_ANSWER_RE.search(curr_plain)
                    or (
                        (_BULLET_KV_NEG_ANSWER_RE.search(curr_plain) or _BARE_KV_POS_ANSWER_RE.search(curr_plain))
                        if (prev["is_bullet"] and curr["is_bullet"])
                        else (
                            _LABEL_NEG_ANSWER_START_RE.search(curr_plain)
                            or bool(re.match(r"^No\s+Right\s+to\s+work\b", curr_plain))
                            or _LABEL_POS_ANSWER_START_RE.search(curr_plain)
                        )
                    )
                )
            ):
                merged_label = f"{' '.join(prev['parts']).rstrip().rstrip(':').rstrip()}: {curr_plain}"
                prev["parts"] = [merged_label]
                prev["last_text"] = curr_plain
                prev["total_len"] = len(merged_label)
                prev["open_parens"] += curr_open_parens
                prev["em_dash_count"] += curr_em_dashes
                prev["is_html_heading"] = False
                prev["is_kv_merged"] = True
                continue
            if (
                not prev["is_kv_merged"]
                and prev_short
                and _SPONSORSHIP_LABEL_ONLY_LINE_RE.search(prev_plain)
                and (
                    (bool(re.match(r"^no\.\s*\d", curr_plain, re.IGNORECASE)) and not _NO_NUM_RANK_EXEMPT_RE.search(curr_plain))
                    or (
                        prev["is_bullet"]
                        and curr["is_bullet"]
                        and bool(_AMBIGUOUS_NEG_FOLLOWUP_RE.search(curr_plain))
                        and (not _UNRELATED_SIBLING_NEG_BULLET_RE.search(curr_plain) or bool(_SIBLING_COMPOUND_IMMIG_RE.search(curr_plain)))
                    )
                    or (
                        not prev["is_bullet"]
                        and not curr["is_html_bullet"]
                        and bool(re.match(r"^[–—-]\s+", curr["text"]))
                        and bool(re.match(r"^no\s+", curr_plain, re.IGNORECASE))
                        and not _is_label_reassurance_next_line(curr_plain)
                    )
                    or (
                        not prev["is_bullet"]
                        and prev_plain.endswith(":")
                        and (
                            (bool(_COLON_NEXT_FIELD_SUPPRESS_RE.search(curr_plain)) and not _is_label_reassurance_next_line(curr_plain))
                            or bool(re.match(r"^no\.\s+(?!of\b)", curr_plain, re.IGNORECASE))
                        )
                    )
                )
            ):
                prev["suppress_yes"] = True
                rejoined.append({
                    **curr,
                    "parts": [curr["text"]],
                    "last_text": curr["text"],
                    "total_len": len(curr["text"]),
                    "open_parens": curr_open_parens,
                    "em_dash_count": curr_em_dashes,
                })
                continue
            if (
                not prev["is_kv_merged"]
                and prev_tail.endswith(":")
                and not curr["is_bullet"]
                and not curr["is_html_heading"]
                and _BARE_KV_LINE_ANSWER_RE.search(curr_plain)
            ):
                prev["parts"].append(curr_plain)
                prev["last_text"] = curr_plain
                prev["total_len"] += 1 + len(curr_plain)
                prev["open_parens"] += curr_open_parens
                prev["em_dash_count"] += curr_em_dashes
                prev["is_kv_merged"] = True
                continue
            is_em_dash_cont = bool(
                re.match(r"^[—–]\s+", curr["text"])
                and (_INCOMPLETE_LINE_END_RE.search(prev_tail) or (prev["em_dash_count"] % 2 == 1))
            )
            is_range_cont = bool(
                not prev["is_bullet"]
                and not curr["is_html_bullet"]
                and re.search(r"\brequired\b[^.\n]{0,15}\d\s*$", prev_tail, re.IGNORECASE)
                and re.match(
                    r"^(?:[–—-]\s*(?:\d{1,3}\s*)?|\([a-z0-9-]+\)\s*)(?:years?|yrs?|months?|mos?|weeks?|wks?|days?|hours?|hrs?|experience)\b",
                    curr["text"],
                    re.IGNORECASE,
                )
            )
            is_unclosed_paren_cont = ")" in curr["text"] and prev["open_parens"] > 0
            curr_blocks_join = (
                curr["is_html_heading"]
                or ((not is_em_dash_cont) and (not is_range_cont) and (not is_unclosed_paren_cont) and curr["is_bullet"])
                or curr["preceded_by_blank_line"]
            )
            if (
                not prev["is_kv_merged"]
                and not prev["is_html_heading"]
                and not prev["is_table_or_def_cell"]
                and not curr["is_table_or_def_cell"]
                and not curr_blocks_join
                and not re.search(r"[.!?:;]\s*$", prev_tail)
                and not (prev_short and _DUTY_SECTION_HEADING_RE.search(prev_plain))
                and not _DUTY_SECTION_HEADING_RE.search(curr_plain)
                and (
                    is_em_dash_cont
                    or is_range_cont
                    or is_unclosed_paren_cont
                    or bool(re.match(r"^(?:[a-z&(\[/]|[0-9]+(?![.)]))", curr_plain))
                    or bool(_INCOMPLETE_LINE_END_RE.search(prev_tail))
                    or (
                        not (prev_short and _SPONSORSHIP_LABEL_ONLY_LINE_RE.search(prev_plain) and _is_label_reassurance_next_line(curr_plain))
                        and not _UPPER_NOT_OPEN_START_RE.search(curr_plain)
                        and bool(_NEGATED_CONTINUATION_START_RE.search(curr_plain))
                    )
                )
            ):
                prev["parts"].append(curr["text"])
                prev["last_text"] = curr["text"]
                prev["total_len"] += 1 + len(curr["text"])
                prev["open_parens"] += curr_open_parens
                prev["em_dash_count"] += curr_em_dashes
                continue
        rejoined.append({
            **curr,
            "parts": [curr["text"]],
            "last_text": curr["text"],
            "total_len": len(curr["text"]),
            "open_parens": curr_open_parens,
            "em_dash_count": curr_em_dashes,
        })

    out: List[Dict[str, Any]] = []
    for item in rejoined:
        first = True
        joined_text = item["parts"][0] if len(item["parts"]) == 1 else " ".join(item["parts"])
        split_rx = _SENTENCE_SPLIT_LINE_RE if re.search(r"\bno\.", joined_text, re.IGNORECASE) else _SIMPLE_SENTENCE_SPLIT_LINE_RE
        for part in split_rx.split(joined_text):
            cleaned = _LEADING_BULLET_MARKER_RE.sub("", (part or "").strip()).strip()
            if not cleaned:
                continue
            out.append({
                "text": cleaned,
                "is_html_heading": item["is_html_heading"] if first else False,
                "is_table_or_def_cell": item["is_table_or_def_cell"],
                "is_bullet": item["is_bullet"],
                "preceded_by_blank_line": item["preceded_by_blank_line"] if first else False,
                "is_kv_merged": item["is_kv_merged"],
                "suppress_yes": item["suppress_yes"],
            })
            first = False
    return out


def split_wording_sentences(raw_text: Any) -> List[str]:
    return [item["text"] for item in _extract_structured_wording_items(raw_text)]


_OBFUSCATED_KEYWORD_ENTITY_RE = re.compile(
    r"&(?:amp;)?#(?:0*(?:6[5-9]|[78]\d|90|9[7-9]|1[01]\d|12[0-2]|173)(?![0-9])|x0*(?:4[1-9a-f]|5[0-9a]|6[1-9a-f]|7[0-9a]|ad)(?![0-9a-f]))|&(?:amp;)?(?:shy|zwj|zwnj);|\u00AD",
    re.IGNORECASE,
)
_BARE_LABEL_DASH_NO_REASSURANCE_RE = re.compile(
    rf"^\s*[(\[]?\s*(?:(?:uk|skilled\s+worker|health\s+(?:and|&)\s+care|tier\s*2|work)\s+)?(?:(?:visa\s+)?sponsorship|certificates?\s+of\s+sponsorship)(?:(?:\s*:\s*|\s+)(?:available|offered|provided|supported|included|eligible|status|eligibility|options?))?\s*[:–—-]\s*(?:no\s+(?:visa|sponsorship)\s+(?:needed|required|experience|fees?|costs?|charges?)|no\.\s*{_NO_ABBREV_FOLLOW_SRC})",
    re.IGNORECASE,
)
_NO_ABBREV_LINE_RE = re.compile(rf"^no\.\s*{_NO_ABBREV_FOLLOW_SRC}", re.IGNORECASE)
_NO_VISA_REASSURANCE_LINE_RE = re.compile(
    r"^no\s+(?:visa|sponsorship)\s+(?:needed|required|experience|fees?|costs?|charges?)\b",
    re.IGNORECASE,
)


def read_sponsorship_wording(title_or_text: str, raw_desc: Optional[str] = None) -> Dict[str, str]:
    has_separate_title = raw_desc is not None
    title_str = str(title_or_text or "").strip() if has_separate_title else ""
    combined = f"{title_str}\n{raw_desc or ''}" if has_separate_title else str(title_or_text or "")
    has_entity_or_soft_hyphen = ("&" in combined or "\u00ad" in combined) and bool(_OBFUSCATED_KEYWORD_ENTITY_RE.search(combined))
    if not has_entity_or_soft_hyphen:
        low = combined.lower()
        if "sponsor" not in low and "visa" not in low:
            return {"signal": "none", "sentence": ""}
    else:
        decoded_low = _decode_basic_html_entities(combined).lower()
        if "sponsor" not in decoded_low and "visa" not in decoded_low:
            return {"signal": "none", "sentence": ""}

    is_junior_band_title = has_separate_title and bool(_JUNIOR_NHS_BAND_RE.search(title_str))
    items = _extract_structured_wording_items(combined)
    sentences = [x["text"] for x in items]
    yes_sentence = ""
    yes_idx = -1
    in_uk_followup_excused_in_loop = False
    pre_q_refusal_ambiguous = False
    prev_had_immigration_context = False
    consumed_faq_answer_idx = -1
    in_duty_section = False

    for i, item in enumerate(items):
        if i == consumed_faq_answer_idx:
            continue
        s = item["text"]
        prev_was_bullet = items[i - 1]["is_bullet"] if i > 0 else False
        next_is_bullet = items[i + 1]["is_bullet"] if i + 1 < len(items) else False
        if len(s) <= 95 and not item["is_bullet"]:
            if _DUTY_SECTION_HEADING_RE.search(s):
                in_duty_section = True
            elif in_duty_section:
                word_count = len(s.split())
                immig_heading_allowed = (
                    not _IMMIGRATION_CONTEXT_RE.search(s)
                    or item["is_html_heading"]
                    or s.endswith(":")
                    or s.endswith("?")
                    or not _POSITIVE_OFFER_RE.search(s)
                )
                duty_like_prose = bool(
                    _BARE_AVAIL_DUTY_VERB_START_RE.search(s)
                    or _ACTIVE_YOU_DUTY_PREFIX_RE.search(s)
                    or _DUTY_HEADING_OR_FRAME_RE.search(s)
                )
                looks_like_heading = immig_heading_allowed and (
                    item["is_html_heading"]
                    or ((s.endswith(":") or s.endswith("?")) and len(s) <= 80 and not duty_like_prose)
                    or (prev_was_bullet and len(s) <= 85 and not re.search(r"[.!;]", s) and word_count <= 12 and not duty_like_prose)
                    or (next_is_bullet and len(s) <= 85 and not re.search(r"[.!;]", s) and word_count <= 12 and not duty_like_prose)
                    or (item["preceded_by_blank_line"] and len(s) <= 85 and not re.search(r"[.!;]", s) and word_count <= 12 and not duty_like_prose)
                )
                if looks_like_heading:
                    in_duty_section = False
        if not _IMMIGRATION_CONTEXT_RE.search(s):
            if prev_had_immigration_context and (
                _REFUSAL_CROSS_SENTENCE_ROLE_RE.search(_strip_parenthetical_inserts(s))
                or _REFUSAL_COORDINATED_OBJ_RE.search(s)
            ):
                return {"signal": "no", "sentence": s}
            prev_had_immigration_context = False
            continue
        if _is_non_immigration_sentence(s):
            prev_had_immigration_context = False
            continue
        if _NHS_WELCOME_BOILERPLATE_RE.search(s):
            prev_had_immigration_context = False
            continue
        if (
            _NHS_BAND_2_TO_4_SENTENCE_RE.search(s)
            and not is_junior_band_title
            and not _THIS_BAND_2_TO_4_ROLE_RE.search(s)
        ):
            prev_had_immigration_context = False
            continue

        if "?" in s and not (item["is_kv_merged"] and _matches_no_key_value(s[: s.index("?")])):
            q_idx = s.rfind("?")
            q_part = s[: q_idx + 1].strip()
            a_part = s[q_idx + 1:].strip()
            if (
                (_QUESTION_PROMPT_RE.search(s) and (not a_part or _BARE_FORM_OPTION_ANSWER_RE.search(a_part)))
                or (a_part and _BARE_YES_NO_OPTION_ANSWER_RE.search(a_part))
            ):
                prev_had_immigration_context = False
                continue
            if not a_part and i + 1 < len(sentences) and _BARE_YES_NO_OPTION_ANSWER_RE.search(sentences[i + 1]):
                consumed_faq_answer_idx = i + 1
                prev_had_immigration_context = False
                continue
            pre_cands = [
                (txt, unsplit) for txt, unsplit in _extract_question_split_candidates(s, False)
                if txt != a_part
            ]
            if pre_cands:
                first_in_uk_cache: List[Optional[bool]] = [None]

                def _get_first_in_uk_scoped() -> bool:
                    if first_in_uk_cache[0] is None:
                        first_in_uk_cache[0] = bool(
                            pre_cands[0] and (not pre_cands[0][1]) and _check_is_in_uk_scoped_offer(pre_cands[0][0])
                        )
                    return bool(first_in_uk_cache[0])

                for decl, unsplit_pre_q in pre_cands:
                    if unsplit_pre_q:
                        if _is_explicit_sponsorship_refusal(decl):
                            if (
                                ((yes_sentence and yes_idx >= 0 and _check_is_in_uk_scoped_offer(sentences[yes_idx])) or _get_first_in_uk_scoped())
                                and _is_in_uk_overseas_only_sponsor_refusal(decl)
                            ):
                                in_uk_followup_excused_in_loop = True
                            else:
                                pre_q_refusal_ambiguous = True
                        continue
                    if _is_explicit_sponsorship_refusal(decl):
                        if (
                            ((yes_sentence and yes_idx >= 0 and _check_is_in_uk_scoped_offer(sentences[yes_idx])) or _get_first_in_uk_scoped())
                            and _is_in_uk_overseas_only_sponsor_refusal(decl)
                        ):
                            in_uk_followup_excused_in_loop = True
                            continue
                        return {"signal": "no", "sentence": s}
                    if _WHOLE_ADVERT_EXCLUSION_PREFILTER_RE.search(decl):
                        if _eval_cross_sentence_nationality_exclusion(decl) == "no":
                            if (
                                ((yes_sentence and yes_idx >= 0 and _check_is_in_uk_scoped_offer(sentences[yes_idx])) or _get_first_in_uk_scoped())
                                and (_is_in_uk_consistent_followup(decl) or _is_in_uk_overseas_only_sponsor_refusal(decl))
                            ):
                                in_uk_followup_excused_in_loop = True
                                continue
                            return {"signal": "no", "sentence": s}
                        if _POSITIVE_OFFER_RE.search(decl):
                            decl_in_uk = _check_is_in_uk_scoped_offer(decl)
                            for tc in _extract_post_offer_tail_clauses(decl):
                                if decl_in_uk and (_is_in_uk_consistent_followup(tc["clean"]) or _is_in_uk_overseas_only_sponsor_refusal(tc["clean"])):
                                    in_uk_followup_excused_in_loop = True
                                    continue
                                if _eval_cross_sentence_nationality_exclusion(tc["clean"]) == "no":
                                    return {"signal": "no", "sentence": s}
            is_polar_avail_q = bool(_POLAR_AVAILABILITY_Q_RE.search(q_part) and not _NON_AVAILABILITY_Q_RE.search(q_part))
            next_is_non_immig = (
                not a_part
                and i + 1 < len(sentences)
                and not _IMMIGRATION_CONTEXT_RE.search(sentences[i + 1])
            )
            if next_is_non_immig:
                consumed_faq_answer_idx = i + 1
            prev_had_immigration_context = is_polar_avail_q

            answer_text = a_part or (sentences[i + 1] if i + 1 < len(sentences) else "")
            if answer_text:
                if _is_explicit_sponsorship_refusal(answer_text, is_polar_avail_q):
                    return {"signal": "no", "sentence": s if a_part else f"{s} {answer_text}"}
                has_contrast_offer = bool(
                    re.search(r"\b(?:but|however|though|although)\b", answer_text, re.IGNORECASE)
                    and _has_unnegated_positive_offer(answer_text)
                )
                if is_polar_avail_q and _FAQ_NO_ANSWER_RE.search(answer_text) and not has_contrast_offer:
                    return {"signal": "no", "sentence": s if a_part else f"{s} {answer_text}"}
                if _SOFT_OR_CONDITIONAL_SENTENCE_RE.search(answer_text) or (
                    not has_contrast_offer and _is_partial_universal_negation(answer_text)
                ):
                    continue
                if (is_polar_avail_q and _FAQ_YES_ANSWER_RE.search(answer_text)) or _has_unnegated_positive_offer(answer_text, in_duty_section):
                    if not yes_sentence:
                        yes_sentence = s if a_part else f"{s} {answer_text}"
                        yes_idx = i
                    prev_had_immigration_context = True
            continue

        if _QUESTION_PROMPT_RE.search(s):
            prev_had_immigration_context = False
            continue

        prev_had_immigration_context = True

        has_unanswered_option = bool(_UNANSWERED_YES_NO_OPTION_RE.search(s))
        eval_s = (
            re.sub(r"\s+", " ", _UNANSWERED_YES_NO_OPTION_RE.sub(" ", s)).strip()
            if has_unanswered_option
            else s
        )
        if has_unanswered_option and (not eval_s or not _IMMIGRATION_CONTEXT_RE.search(eval_s)):
            continue

        if _is_explicit_sponsorship_refusal(eval_s):
            if (
                yes_sentence
                and yes_idx >= 0
                and _check_is_in_uk_scoped_offer(sentences[yes_idx])
                and _is_in_uk_overseas_only_sponsor_refusal(eval_s)
            ):
                in_uk_followup_excused_in_loop = True
                continue
            if not item["suppress_yes"] and not yes_sentence:
                split_clauses = [c.strip() for c in _REFUSAL_CLAUSE_SPLIT_RE.split(_strip_parenthetical_inserts(eval_s)) if c.strip()]
                if (
                    len(split_clauses) >= 2
                    and not _is_explicit_sponsorship_refusal(split_clauses[0])
                    and (_matches_yes_key_value(split_clauses[0]) or _has_unnegated_positive_offer(split_clauses[0], in_duty_section))
                    and _check_is_in_uk_scoped_offer(split_clauses[0])
                    and all(_is_in_uk_overseas_only_sponsor_refusal(c) or _is_in_uk_consistent_followup(c) for c in split_clauses[1:])
                ):
                    yes_sentence = s
                    yes_idx = i
                    in_uk_followup_excused_in_loop = True
                    continue
            return {"signal": "no", "sentence": s}
        if _SOFT_OR_CONDITIONAL_SENTENCE_RE.search(eval_s):
            continue
        if not item["suppress_yes"] and (_matches_yes_key_value(eval_s) or _has_unnegated_positive_offer(eval_s, in_duty_section)):
            if not yes_sentence:
                yes_sentence = s
                yes_idx = i
        elif _NO_NEED_REASSURANCE_RE.search(eval_s):
            continue

        if (
            in_duty_section
            and not item["is_bullet"]
            and prev_was_bullet
            and item["preceded_by_blank_line"]
            and len(s) <= 60
            and len(s.split()) <= 6
            and not re.search(r"[.!;]", s)
            and not re.search(r"\b(?:issued|provided|offered|available)\b", s, re.IGNORECASE)
        ):
            in_duty_section = False

    in_uk_scoped_offer = False
    if yes_sentence and yes_idx >= 0:
        yes_s = sentences[yes_idx]
        is_bare_dash_or_colon_no = bool(_BARE_LABEL_DASH_NO_REASSURANCE_RE.search(yes_s))
        is_bare_label_line = bool(_SPONSORSHIP_LABEL_ONLY_LINE_RE.search(re.sub(r"\s*[–—-]\s*$", "", yes_s)))
        is_in_uk_scoped_offer = _check_is_in_uk_scoped_offer(yes_s)
        in_uk_followup_excused = in_uk_followup_excused_in_loop

        same_sentence_ambiguous = False
        for tc in _extract_post_offer_tail_clauses(yes_s):
            if is_in_uk_scoped_offer and (_is_in_uk_consistent_followup(tc["clean"]) or _is_in_uk_overseas_only_sponsor_refusal(tc["clean"])):
                in_uk_followup_excused = True
                continue
            verdict = (
                _eval_ambiguous_bare_label_restriction(tc["clean"])
                if (is_bare_dash_or_colon_no or is_bare_label_line)
                else _eval_cross_sentence_nationality_exclusion(tc["clean"])
            )
            if verdict == "no":
                return {"signal": "no", "sentence": yes_s, "in_uk_scoped": False}
            if verdict == "none":
                same_sentence_ambiguous = True

        def _is_intervening_bridge(idx: int) -> bool:
            return idx < len(sentences) and bool(
                _NO_ABBREV_LINE_RE.search(sentences[idx])
                or re.match(r"^\d{1,4}[.:]?$", sentences[idx])
                or _NO_VISA_REASSURANCE_LINE_RE.search(sentences[idx])
                or (
                    _CROSS_SENTENCE_ROLE_OPENER_RE.search(sentences[idx])
                    and not _CROSS_SENTENCE_ROLE_OPENER_RE.sub("", sentences[idx]).strip()
                )
            )

        def _is_short_unpunct_or_meta_abbrev(item: Dict[str, Any]) -> bool:
            text = item["text"]
            if item["is_html_heading"] and len(text) <= 60:
                return True
            return len(text) <= 45 and (not re.search(r"[.!?]\s*$", text) or bool(_META_PERIOD_ABBREV_END_RE.search(text)))

        def _pair_short_label_candidate(label_item: Dict[str, Any], next_item: Dict[str, Any], is_bridge: bool) -> Dict[str, Any]:
            next_line = next_item["text"]
            if is_bridge or label_item["is_bullet"] or next_item["is_bullet"]:
                return {"text": next_line, "force_none_if_harmless": False}
            has_overseas = bool(
                _OVERSEAS_ANAPHORIC_NOT_OPEN_START_RE.search(next_line[:120])
                or _DIRECT_OVERSEAS_EXCLUSION_RE.search(next_line)
                or _ANY_NOT_OPEN_OVERSEAS_RE.search(next_line)
            )
            clean_label = re.sub(r"[:?]\s*$", "", str(label_item["text"] or "")).strip()
            if not clean_label or _NON_SUBJECT_METADATA_SEG_RE.search(clean_label):
                return {"text": next_line, "force_none_if_harmless": False}
            is_structural = bool(
                label_item["is_html_heading"]
                or (label_item["is_table_or_def_cell"] and next_item["is_table_or_def_cell"])
                or label_item["text"].endswith(":")
            )
            if has_overseas:
                return {"text": f"{clean_label}; {next_line}", "force_none_if_harmless": not is_structural}
            if is_structural and _WHOLE_ADVERT_EXCLUSION_PREFILTER_RE.search(next_line):
                return {"text": f"{clean_label}: {next_line}", "force_none_if_harmless": False}
            return {"text": next_line, "force_none_if_harmless": False}

        type_a_candidates: List[Dict[str, Any]] = []
        seen_type_a_idx = {yes_idx}
        if yes_idx + 1 < len(sentences):
            type_a_candidates.append({"text": sentences[yes_idx + 1], "force_none_if_harmless": False})
            seen_type_a_idx.add(yes_idx + 1)
        if yes_idx + 2 < len(sentences):
            if re.search(r";\s*$", sentences[yes_idx + 1]):
                type_a_candidates.append({"text": f"{sentences[yes_idx + 1]} {sentences[yes_idx + 2]}", "force_none_if_harmless": False})
                type_a_candidates.append({"text": sentences[yes_idx + 2], "force_none_if_harmless": False})
                seen_type_a_idx.add(yes_idx + 2)
            elif _is_short_unpunct_or_meta_abbrev(items[yes_idx + 1]):
                type_a_candidates.append(_pair_short_label_candidate(items[yes_idx + 1], items[yes_idx + 2], _is_intervening_bridge(yes_idx + 1)))
                seen_type_a_idx.add(yes_idx + 2)
        if _is_intervening_bridge(yes_idx + 1):
            if yes_idx + 2 < len(sentences) and (yes_idx + 2) not in seen_type_a_idx:
                type_a_candidates.append({"text": sentences[yes_idx + 2], "force_none_if_harmless": False})
                seen_type_a_idx.add(yes_idx + 2)
            if _is_intervening_bridge(yes_idx + 2) and yes_idx + 3 < len(sentences) and (yes_idx + 3) not in seen_type_a_idx:
                type_a_candidates.append({"text": sentences[yes_idx + 3], "force_none_if_harmless": False})
                seen_type_a_idx.add(yes_idx + 3)
        for idx, raw_cand in enumerate(sentences):
            if idx in seen_type_a_idx:
                continue
            if not raw_cand:
                continue
            has_q = "?" in raw_cand
            for part, unsplit_pre_q in _extract_question_split_candidates(raw_cand):
                if not _WHOLE_ADVERT_EXCLUSION_PREFILTER_RE.search(part):
                    continue
                if idx > (1 if has_separate_title else 0) and (idx - 1) != yes_idx and not has_q and _is_short_unpunct_or_meta_abbrev(items[idx - 1]):
                    type_a_candidates.append(_pair_short_label_candidate(items[idx - 1], items[idx], _is_intervening_bridge(idx - 1)))
                else:
                    type_a_candidates.append({"text": part, "force_none_if_harmless": False, "unsplit_pre_q": unsplit_pre_q})
            seen_type_a_idx.add(idx)
        type_a_ambiguous_none = same_sentence_ambiguous or pre_q_refusal_ambiguous
        for cand_obj in type_a_candidates:
            split_cands = (
                [(cand_obj["text"], bool(cand_obj["unsplit_pre_q"]))]
                if "unsplit_pre_q" in cand_obj
                else _extract_question_split_candidates(cand_obj["text"])
            )
            for cand, unsplit_pre_q in split_cands:
                if is_in_uk_scoped_offer and (
                    _is_in_uk_consistent_followup(cand) or _is_in_uk_overseas_only_sponsor_refusal(cand)
                ):
                    in_uk_followup_excused = True
                    continue
                verdict = _eval_cross_sentence_nationality_exclusion(cand)
                if verdict == "no":
                    if unsplit_pre_q:
                        type_a_ambiguous_none = True
                        continue
                    return {"signal": "no", "sentence": f"{sentences[yes_idx]} {cand}", "in_uk_scoped": False}
                if verdict == "none" or (verdict == "" and cand_obj["force_none_if_harmless"]):
                    type_a_ambiguous_none = True

        bare_candidates: List[Dict[str, Any]] = []
        if is_bare_dash_or_colon_no:
            if yes_idx + 1 < len(sentences):
                bare_candidates.append({"text": sentences[yes_idx + 1], "force_none_if_harmless": False})
            if (
                yes_idx + 2 < len(sentences)
                and (
                    bool(re.match(r"^\d{1,4}[.:]?$", sentences[yes_idx + 1]))
                    or _is_short_unpunct_or_meta_abbrev(items[yes_idx + 1])
                )
            ):
                bare_candidates.append(_pair_short_label_candidate(items[yes_idx + 1], items[yes_idx + 2], _is_intervening_bridge(yes_idx + 1)))
            if is_in_uk_scoped_offer:
                look = yes_idx + 1
                while look < min(len(sentences), yes_idx + 4) and (
                    _is_in_uk_consistent_followup(sentences[look])
                    or _is_in_uk_overseas_only_sponsor_refusal(sentences[look])
                ):
                    look += 1
                if look > yes_idx + 1 and look < len(sentences) and not any(c["text"] == sentences[look] for c in bare_candidates):
                    bare_candidates.append({"text": sentences[look], "force_none_if_harmless": False})
        if is_bare_label_line and _is_intervening_bridge(yes_idx + 1):
            bare_candidates.append({"text": sentences[yes_idx + 1], "force_none_if_harmless": False})
            if yes_idx + 2 < len(sentences):
                bare_candidates.append({"text": sentences[yes_idx + 2], "force_none_if_harmless": False})
            if _is_intervening_bridge(yes_idx + 2) and yes_idx + 3 < len(sentences):
                bare_candidates.append({"text": sentences[yes_idx + 3], "force_none_if_harmless": False})
        bare_ambiguous_none = False
        for cand_obj in bare_candidates:
            cand = cand_obj["text"]
            if is_in_uk_scoped_offer and (
                _is_in_uk_consistent_followup(cand) or _is_in_uk_overseas_only_sponsor_refusal(cand)
            ):
                in_uk_followup_excused = True
                continue
            verdict = _eval_ambiguous_bare_label_restriction(cand)
            if verdict == "no":
                return {"signal": "no", "sentence": f"{sentences[yes_idx]} {cand}", "in_uk_scoped": False}
            if verdict == "none" or (verdict == "" and cand_obj["force_none_if_harmless"]):
                bare_ambiguous_none = True
        if type_a_ambiguous_none or bare_ambiguous_none:
            return {"signal": "none", "sentence": "", "in_uk_scoped": False}
        for cand_obj in bare_candidates:
            cand = cand_obj["text"]
            if is_in_uk_scoped_offer and (
                _is_in_uk_consistent_followup(cand) or _is_in_uk_overseas_only_sponsor_refusal(cand)
            ):
                in_uk_followup_excused = True
                continue
            if _is_ambiguous_bare_label_uk_or_rtw_fallback(cand):
                return {"signal": "none", "sentence": "", "in_uk_scoped": False}
        in_uk_scoped_offer = is_in_uk_scoped_offer and (in_uk_followup_excused or bool(_EXPLICIT_IN_UK_ONLY_OFFER_RE.search(yes_s)))
    if yes_sentence and yes_idx >= 0 and not items[yes_idx]["is_kv_merged"]:
        if yes_idx > 0 and not (items[yes_idx - 1]["is_bullet"] and items[yes_idx]["is_bullet"]):
            prev_s = sentences[yes_idx - 1]
            if not re.search(r"[.!?;]\s*$", prev_s) and _PRE_OFFER_NEGATOR_RE.search(prev_s):
                joined_prev = f"{prev_s} {sentences[yes_idx]}"
                if _is_explicit_sponsorship_refusal(joined_prev):
                    return {"signal": "no", "sentence": joined_prev}
        if (
            yes_idx + 1 < len(sentences)
            and not (items[yes_idx]["is_bullet"] and items[yes_idx + 1]["is_bullet"])
            and not re.search(r"[.!?;]\s*$", sentences[yes_idx])
        ):
            next_s = sentences[yes_idx + 1]
            bullet_dash_refusal = (
                items[yes_idx + 1]["is_bullet"]
                and not items[yes_idx]["is_bullet"]
                and bool(_BULLET_KV_NEG_ANSWER_RE.search(next_s))
            )
            if (
                (not items[yes_idx + 1]["is_bullet"] or bullet_dash_refusal)
                and not _is_label_reassurance_next_line(next_s)
                and _PRE_OFFER_NEGATOR_RE.search(next_s)
            ):
                joined_next = f"{sentences[yes_idx]} - {next_s}" if bullet_dash_refusal else f"{sentences[yes_idx]} {next_s}"
                if _is_explicit_sponsorship_refusal(joined_next):
                    return {"signal": "no", "sentence": joined_next}

    if yes_sentence:
        return {"signal": "yes", "sentence": yes_sentence, "in_uk_scoped": bool(in_uk_scoped_offer)}
    return {"signal": "none", "sentence": "", "in_uk_scoped": False}


def excludes_visa_sponsorship(description: str, title: str = "") -> bool:
    return read_sponsorship_wording(title or "", description or "")["signal"] == "no"


def confirms_visa_sponsorship(description: str, title: str = "") -> bool:
    res = read_sponsorship_wording(title or "", description or "")
    if res["signal"] != "yes":
        return False
    full = f"{title or ''}\n{html_to_line_preserved_text(description or '')}"
    if _CONDITIONAL_SPONSORSHIP_DISCLAIMER_RE.search(full):
        return False
    return True


# ==============================================================================
# 3. ATS Form Field Screening Helpers (Workable / Greenhouse application forms)
# ==============================================================================

_INTERN_KEYWORD_RE = re.compile(
    r"\b(?:internships?|summer\s+interns?|placement\s+students?|student\s+visas?)\b",
    re.IGNORECASE,
)
_FORM_INTERN_ONLY_CAVEAT_RE = re.compile(
    r"[^.?!\n]{0,250}\b(?:internships?|summer\s+interns?|placement\s+students?|student\s+visas?)\b[^.?!\n]{0,250}",
    re.IGNORECASE,
)

_FORM_MANDATORY_RTW_RE = re.compile(
    r"\b(?:(?:applicants?|candidates?|you)\s+(?:must|need\s+to|should)\s+"
    r"(?:(?:already\s+)?(?:have|hold|possess)\s+(?:the\s+)?(?:unrestricted\s+)?right[\s-]+to[\s-]+work|"
    r"(?:have\s+a\s+(?:uk|british)\s+passport\s+or\s+)?be\s+(?:able|eligible|entitled|authorised|authorized)\s+to\s+(?:live\s+and\s+)?work)\s+"
    r"(?:in\s+the\s+(?:uk|united\s+kingdom)\s+)?without\s+"
    r"(?:requiring\s+|needing\s+|the\s+need\s+for\s+|any\s+|employer\s+|company\s+|current\s+or\s+future\s+){0,4}"
    r"(?:visa\s+)?sponsorship|(?:only\s+(?:apply|consider)|must\s+not\s+(?:require|need))\b.{0,80}\b(?:visa\s+)?sponsorship)\b",
    re.IGNORECASE,
)


def _extract_form_field_text(field: Any) -> str:
    if isinstance(field, str):
        return field
    if not isinstance(field, dict):
        return ""
    parts = []
    for key in ("label", "helper", "description", "title", "text"):
        val = field.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(html_to_line_preserved_text(val))
    return "\n".join(parts).strip()


def excludes_visa_sponsorship_in_form(fields: Any, title: str = "") -> bool:
    if not fields:
        return False
    title_is_intern = bool(re.search(r"\b(?:intern|internship|placement)\b", title or "", re.IGNORECASE))
    for field in fields:
        raw = _extract_form_field_text(field)
        if not raw:
            continue
        lower = raw.lower()
        if "sponsor" not in lower and "visa" not in lower:
            continue
        normalized = " ".join(raw.split())
        if isinstance(field, dict) and field.get("onlyTrueAllowed") is True:
            if re.search(r"\bwithout\s+(?:requiring\s+|needing\s+|any\s+|employer\s+|company\s+)?(?:visa\s+)?sponsorship\b", normalized, re.IGNORECASE):
                return True
        check_text = raw if (title_is_intern or not _INTERN_KEYWORD_RE.search(lower)) else _FORM_INTERN_ONLY_CAVEAT_RE.sub(" ", raw)
        if not check_text.strip():
            continue
        if "?" not in check_text and _FORM_MANDATORY_RTW_RE.search(" ".join(check_text.split())):
            return True
        if read_sponsorship_wording(check_text)["signal"] == "no":
            return True
    return False


# ==============================================================================
# 4. Closing Date Extractors
# ==============================================================================

_MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_CLOSING_LABEL_RE = re.compile(
    r"(?:closing\s+date|closes\s+on|closes|application\s+deadline|apply\s+by|"
    r"deadline\s+for\s+applications|applications?\s+close(?:\s+on)?)\s*[:\-–]?\s*"
    r"(?:(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+)?"
    r"(\d{1,2}(?:st|nd|rd|th)?[\s-]+[a-z]{3,9}[\s-]+\d{4}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|"
    r"[a-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})",
    re.IGNORECASE,
)


def _to_valid_iso_date(year: int, month: int, day: int) -> str:
    if not (2024 <= year <= 2035):
        return ""
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def parse_date_to_iso(raw_date: str) -> str:
    s = str(raw_date or "").strip()
    if not s:
        return ""
    s = re.sub(r"^(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+", "", s, flags=re.IGNORECASE).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return _to_valid_iso_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if m:
        return _to_valid_iso_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.match(r"^(\d{1,2})(?:st|nd|rd|th)?[\s-]+([a-z]{3,9})[\s-]+(\d{4})$", s, re.IGNORECASE)
    if m and m.group(2).lower() in _MONTH_MAP:
        return _to_valid_iso_date(int(m.group(3)), _MONTH_MAP[m.group(2).lower()], int(m.group(1)))
    m = re.match(r"^([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$", s, re.IGNORECASE)
    if m and m.group(1).lower() in _MONTH_MAP:
        return _to_valid_iso_date(int(m.group(3)), _MONTH_MAP[m.group(1).lower()], int(m.group(2)))
    return ""


def extract_closing_date(text: str) -> str:
    if not text:
        return ""
    plain = " ".join(_FORM_HTML_TAG_RE.sub(" ", str(text)).split())
    if len(plain) < 12:
        return ""
    m = _CLOSING_LABEL_RE.search(plain)
    if not m:
        return ""
    return parse_date_to_iso(m.group(1))


# ==============================================================================
# 5. Elementary / Below-RQF-6 Title Filter & 4-Tier Sponsorship Verdict Engine
# ==============================================================================

_INELIGIBLE_ELEMENTARY_TITLE_RE = re.compile(
    r"\b(?:"
    r"cleaners?|cleaning\s+(?:operative|assistant|attendant|staff|crew|team\s+member)|"
    r"domestic\s+(?:assistant|cleaner|helper|worker|operative|services\s+assistant)|"
    r"janitors?|caretakers?|laundry\s+(?:assistant|attendant|operative|worker)|linen\s+porter|"
    r"housekeepers?|housekeeping\s+(?:assistant|attendant|staff|team\s+member)|room\s+attendants?|chambermaids?|"
    r"kitchen\s+(?:porters?|assistants?|hands?|team\s+members?|staff)|"
    r"catering\s+(?:assistants?|attendants?|staff|team\s+members?)|"
    r"food\s+(?:service|beverage)\s+(?:assistants?|attendants?|servers?|team\s+members?)|"
    r"food\s*(?:&|and)\s*beverage\s+(?:assistants?|attendants?|servers?|team\s+members?)|"
    r"dining\s+room\s+(?:assistants?|attendants?)|pot\s*wash(?:er)?|dishwashers?|"
    r"waiters?|waitress(?:es)?|waiting\s+staff|baristas?|bartenders?|bar\s*(?:&|and)\s*waiting(?:\s+staff)?|"
    r"bar\s+(?:staff|person|tender|team\s+member|assistant|server|back)|"
    r"front\s+of\s+house\s+(?:assistant|team\s+member|staff)|"
    r"hospitality\s+(?:assistant|team\s+member|staff)|hotel\s+(?:staff|team\s+members?|assistants?)|"
    r"pub\s+(?:staff|team\s+members?)|crew\s+member|"
    r"receptionists?|front\s+desk\s+(?:agent|clerk|assistant|attendant|receptionist)|"
    r"night\s+(?:porter|auditor|receptionist)|concierges?|bellboys?|bellhops?|"
    r"(?:hospital|ward|hotel|general|site|day|night)\s+porters?|"
    r"delivery\s+drivers?|van\s+drivers?|multi[-\s]*drop\s+drivers?|courier\s+drivers?|"
    r"forklift\s+(?:drivers?|operators?)|warehouse\s+(?:operatives?|assistants?|workers?|associates?|pickers?|packers?)|"
    r"picker\s*(?:&|and|/)\s*packer|goods[-\s]*in\s+operatives?|shelf\s+stackers?|stock\s+replenishment|"
    r"retail\s+(?:assistants?|associates?|colleagues?|advisors?|team\s+members?)|"
    r"sales\s+assistants?|shop\s+assistants?|store\s+(?:assistants?|colleagues?|team\s+members?)|"
    r"checkout\s+(?:assistants?|operators?)|cashiers?|till\s+operators?|"
    r"hairdressers?|barbers?|hair\s+stylists?|beauticians?|nail\s+technicians?"
    r")\b",
    re.IGNORECASE,
)

_ELEMENTARY_EXEMPT_QUALIFIER_RE = re.compile(
    r"\b(?:manager|managers|director|directors|head\s+of|executive|engineer|engineers|architect|architects|developer|developers|scientist|scientists|analyst|analysts|consultant|consultants|doctor|nurse|pharmacist|solicitor|lawyer|accountant|controller|supervisor|supervisors|team\s+leader|coordinator|data\s+cleaner)\b",
    re.IGNORECASE,
)

_ELEMENTARY_SUPERVISOR_TITLE_RE = re.compile(
    r"\b(?:(?:cleaning|housekeeping|domestic(?:\s+services)?|laundry|kitchen|catering|bar|waiting|food\s*(?:&|and)\s*beverage|front\s+of\s+house)\s+(?:supervisors?|team\s+leaders?)|head\s+cleaner)\b",
    re.IGNORECASE,
)

_INELIGIBLE_PHYSICAL_SECURITY_RE = re.compile(
    r"\b(?:security\s+(?:guards?|officers?|wardens?|patrols?|stewards?|doorm[ae]n|door\s+supervisors?|concierges?)|sia\s+security|door\s+supervisors?|night\s+watchm[ae]n|loss\s+prevention\s+officers?|store\s+detectives?)\b",
    re.IGNORECASE,
)

_SECURITY_EXEMPT_QUALIFIER_RE = re.compile(
    r"\b(?:cyber|it|ict|info(?:rmation)?|cloud|network|application|appsec|devsecops|product|data|enterprise|software|systems?|technical|chief|ciso|head\s+of|director|manager|engineer|architect|analyst|consultant|specialist|lead|principal|advisor|governance|risk|compliance|audit|national|defence|defense|aviation|nuclear|maritime)\b",
    re.IGNORECASE,
)

_INTERNAL_ONLY_TITLE_RE = re.compile(
    r"\b(?:internal(?:\s+[a-z0-9&-]+){0,3}\s+(?:applicants?|candidates?|staff|employees?|vacanc(?:y|ies)|secondments?|applications?)\s+only|internal\s+only|for\s+internal(?:\s+[a-z0-9&-]+){0,2}\s+(?:applicants?|candidates?|staff|employees?)\s+only|(?:current|existing)\s+(?:[a-z0-9&-]+\s+){0,2}(?:staff|employees?)\s+only|secondment\s+only\s*[-–—:(]?\s*internal)\b",
    re.IGNORECASE,
)

_UNPAID_VOLUNTEER_TITLE_RE = re.compile(r"\b(?:volunteer(?:s)?|voluntary\s+(?:worker|assistant|role|position|helper))\b", re.IGNORECASE)
_VOLUNTEER_PAID_STAFF_RE = re.compile(
    r"\b(?:volunteer(?:ing)?\s+(?:coordinator|manager|lead|officer|director|head|supervisor|administrator|recruitment|engagement|services|development|support\s+(?:worker|officer|coordinator))|head\s+of\s+volunteer(?:ing|s)?|(?:manager|coordinator|lead|officer|director)\s*[-–—:,/]?\s*volunteer(?:ing|s)?)\b",
    re.IGNORECASE,
)

_NON_VACANCY_EXPLICIT_RE = re.compile(
    r"\b(?:(?:join|sign\s+up\s+(?:for|to)|register\s+(?:for|with|in|to))\s+(?:our|the|a)?\s*(?:[a-z0-9&-]+\s+){0,3}talent\s+(?:[a-z0-9&-]+\s+){0,2}(?:community|network|pool|bank|pipeline|database)|(?:general|speculative|open|unsolicited|spontaneous|wildcard)\s+(?:applications?|interest|consideration|submissions?|cv\s+drop|resume\s+drop|candidacy)|expressions?\s+of\s+interest|interested\s+in\s+joining\b|register\s+your\s+interest|(?:future|upcoming)\s+(?:[a-z0-9&-]+\s+){0,3}(?:opportunities|openings|roles|vacancies|positions|hiring)|(?:don['’]?t|do\s+not|didn['’]?t|can['’]?t|cannot)\s+(?:see|find)\s+(?:your|the|a)\s+(?:role|job|position|fit|opening)|(?:submit|drop|send(?:\s+us)?|upload)\s+your\s+(?:cv|resume)|always\s+hiring|pitch\s+your\s+(?:own\s+)?role|create\s+your\s+own\s+role)\b",
    re.IGNORECASE,
)

_JOIN_PRACTICE_PREFIX_RE = re.compile(r"^\s*join\s+(?:our|the)\s+(?:[a-z0-9&-]+\s+){0,5}(?:team|practice|community|network|family)\b", re.IGNORECASE)
_TALENT_POOL_TITLE_RE = re.compile(r"\btalent\s+(?:community|network|pool|pipeline)\b", re.IGNORECASE)
_TALENT_POOL_REAL_ROLE_RE = re.compile(
    r"\b(?:manager|lead|leader|coordinator|specialist|recruiter|partner|director|head\s+of|analyst|engineer|developer|scientist|administrator|officer|architect|executive|advisor|consultant|designer|nurse|doctor|therapist|pharmacist|solicitor|lawyer|accountant|teacher|lecturer|technician)\b",
    re.IGNORECASE,
)


def is_ineligible_skilled_worker_title(title: str, sponsorship_confirmed: bool = False) -> bool:
    """
    Returns True if the job title unambiguously belongs to an ineligible below-RQF-6 elementary
    occupation (including SOC 6221 Hairdressers/Barbers), unpaid volunteer role, internal-only
    vacancy, or non-vacancy talent pool — never bypassed by sponsorship_confirmed.
    """
    _ = sponsorship_confirmed  # Preserved for caller signature compatibility; elementary roles cannot be sponsored
    clean = re.sub(r"\s+", " ", str(title or "").replace("_", " ")).strip()
    if not clean:
        return False
    if _NON_VACANCY_EXPLICIT_RE.search(clean):
        return True
    if (_TALENT_POOL_TITLE_RE.search(clean) or _JOIN_PRACTICE_PREFIX_RE.search(clean)) and not _TALENT_POOL_REAL_ROLE_RE.search(clean):
        return True
    if _INTERNAL_ONLY_TITLE_RE.search(clean):
        return True
    if _UNPAID_VOLUNTEER_TITLE_RE.search(clean) and not _VOLUNTEER_PAID_STAFF_RE.search(clean):
        return True
    if _ELEMENTARY_SUPERVISOR_TITLE_RE.search(clean):
        return True
    if _INELIGIBLE_ELEMENTARY_TITLE_RE.search(clean) and not _ELEMENTARY_EXEMPT_QUALIFIER_RE.search(clean):
        return True
    if _INELIGIBLE_PHYSICAL_SECURITY_RE.search(clean) and not _SECURITY_EXEMPT_QUALIFIER_RE.search(clean):
        return True
    return False


_HARD_RTW_ONLY_RE = re.compile(
    r"\b(?:"
    r"(?:must|need\s+to|should|required\s+to)\s+(?:already\s+)?(?:have|hold|possess)\s+(?:the\s+|an?\s+)?(?:existing\s+|current\s+|valid\s+)?(?:unrestricted|permanent|indefinite)\s+right[\s-]+to[\s-]+work|"
    r"(?:must|applicants?\s+must|candidates?\s+must|need\s+to|required\s+to)\s+already\s+(?:have|hold|possess)\s+(?:the\s+|an?\s+)?(?:full\s+|unrestricted\s+|permanent\s+|valid\s+)?right[\s-]+to[\s-]+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?|"
    r"only\s+(?:accept|consider)(?:ing)?\s+(?:applications?\s+from\s+)?(?:candidates?|applicants?)\s+(?:who\s+already\s+have|with\s+(?:an?\s+)?(?:existing|unrestricted|permanent))\s+right[\s-]+to[\s-]+work|"
    r"no\s+relocation\s+or\s+(?:visa\s+)?sponsorship"
    r")\b",
    re.IGNORECASE,
)

_AMBIGUOUS_RTW_RE = re.compile(
    r"\b(?:"
    r"(?:existing|current|full)\s+right[\s-]+to[\s-]+work\s+in\s+the\s+(?:uk|united\s+kingdom)|"
    r"(?:must|need\s+to|should|required\s+to)\s+(?:already\s+)?(?:have|hold|possess)\s+(?:the\s+|an?\s+)?(?:existing|current|full)\s+right[\s-]+to[\s-]+work(?:\s+in\s+the\s+(?:uk|united\s+kingdom))?|"
    r"(?:candidates?|applicants?)\s+must\s+(?:currently\s+)?(?:be\s+based\s+in\s+the\s+uk\s+and\s+)?(?:have|hold)\s+(?:the\s+|an?\s+)?(?:existing|current|full)\s+right[\s-]+to[\s-]+work|"
    r"(?:must|need\s+to|should|required\s+to)\s+currently\s+be\s+(?:working|living|based|residing)\s+in\s+the\s+(?:uk|united\s+kingdom)"
    r")\b",
    re.IGNORECASE,
)

_RTW_SPONSOR_ALTERNATIVE_RE = re.compile(
    r"\b(?:or\s+(?:we|the\s+(?:company|trust|organisation|organization|employer|firm))\s+(?:can|will|may|are\s+able\s+to)\s+(?:offer|provide|support|sponsor)|unless\s+(?:you\s+)?(?:require|requiring|need|needing|eligible\s+for)\s+(?:uk\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+|visa\s+)?sponsorship|or\s+(?:be\s+)?eligible\s+for\s+(?:uk\s+|skilled\s+worker\s+|health\s+(?:and|&)\s+care\s+)?(?:visa\s+)?sponsorship)\b",
    re.IGNORECASE,
)

_IN_COUNTRY_ONLY_SPONSOR_RE = re.compile(
    r"\b(?:(?:visa\s+)?sponsorship\s+(?:is\s+|can\s+be\s+|will\s+be\s+)?(?:available|offered|provided|considered)\s+only\s+(?:to|for)\s+(?:people|candidates?|applicants?|individuals?|those|workers?)\s+(?:who\s+are\s+)?(?:already|currently)\s+(?:in|living\s+in|based\s+in|working\s+in)\s+the\s+(?:uk|united\s+kingdom)|only\s+sponsor\s+(?:people|candidates?|applicants?|individuals?|those|workers?)\s+(?:who\s+are\s+)?(?:already|currently)\s+(?:in|based\s+in)\s+the\s+(?:uk|united\s+kingdom)|in[-\s]country\s+(?:visa\s+|skilled\s+worker\s+)?(?:sponsorship|transfers?|switches?)\s+only)\b",
    re.IGNORECASE,
)

_CLEARANCE_NEGATED_RE = re.compile(
    r"\b(?:not\s+(?:required|needed|necessary|essential|mandatory|applicable)|no\s+(?:sc|dv|edv|ctc|bpss|security)\s+(?:clearance|vetting|check)|do(?:es)?\s+not\s+(?:require|need)|don't\s+(?:require|need)|no\s+need\s+(?:for|to))\b",
    re.IGNORECASE,
)

_HARD_CLEARANCE_PATTERNS = [
    (
        "dv_clearance",
        "Requires UK Developed Vetting (DV) security clearance",
        re.compile(
            r"\b(?:developed\s+vetting|e?dv\s+clear(?:ed|ance)|hold\s+(?:or\s+be\s+eligible\s+for\s+)?(?:uk\s+)?e?dv\b|eligib(?:le|ility)\s+(?:for|to\s+(?:obtain|undergo|achieve|hold))\s+(?:uk\s+)?(?:mod\s+)?e?dv\b)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sc_clearance",
        "Requires UK Security Check (SC) clearance (typically 5 years' UK residency)",
        re.compile(
            r"\b(?:security\s+check\s*\(?sc\)?\s*(?:clear(?:ed|ance)|vetting)?|sc\s+clear(?:ed|ance)|(?:hold|obtain|undergo|achieve|eligible\s+for)\s+(?:uk\s+|mod\s+|national\s+|government\s+)?(?:sc|security\s+check)\s*(?:clear(?:ed|ance)|vetting)?|counter\s+terrorist\s+check|ctc\s+clear(?:ed|ance)|nppv\s*(?:level\s*)?[23])\b",
            re.IGNORECASE,
        ),
    ),
    (
        "uk_national_only",
        "Restricted to UK / British nationals (UK Eyes Only)",
        re.compile(
            r"\b(?:uk\s+eyes\s+only|sole\s+(?:uk|british)\s+national(?:s|ity)?|british\s+citizenship\s+(?:is\s+)?required|(?:must\s+)?be\s+a\s+sole\s+(?:uk|british)\s+(?:citizen|national)|must\s+be\s+a\s+(?:sole\s+)?(?:uk|british)\s+(?:citizen|national))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "uk_residency_5yr",
        "Requires 5+ years' continuous UK residency",
        re.compile(
            r"\b(?:(?:minimum\s+of\s+|at\s+least\s+|last\s+|past\s+|continuous\s+)?(?:5|five|7|seven|10|ten)\s+years?['’]?\s+(?:continuous\s+)?(?:uk|united\s+kingdom)\s+residen(?:ce|cy)|(?:lived|resided|resident)\s+in\s+the\s+(?:uk|united\s+kingdom)\s+for\s+(?:a\s+minimum\s+of\s+|at\s+least\s+|the\s+(?:last|past)\s+)?(?:5|five|7|seven|10|ten)\s+years?)\b",
            re.IGNORECASE,
        ),
    ),
]

_SOFT_VETTING_PATTERNS = [
    (
        "uk_residency_3yr",
        "Asks for 3 years' UK residency — verify visa eligibility",
        re.compile(
            r"\b(?:(?:minimum\s+of\s+|at\s+least\s+|last\s+|past\s+|continuous\s+)?(?:3|three)\s+years?['’]?\s+(?:continuous\s+)?(?:uk|united\s+kingdom)\s+residen(?:ce|cy)|(?:lived|resided|resident)\s+in\s+the\s+(?:uk|united\s+kingdom)\s+for\s+(?:a\s+minimum\s+of\s+|at\s+least\s+|the\s+(?:last|past)\s+)?(?:3|three)\s+years?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "security_vetting",
        "Mentions UK security clearance / vetting (e.g. BPSS, NSV, Airside) — confirm residency rules",
        re.compile(
            r"\b(?:bpss\s*(?:clear(?:ed|ance)|vetting|check)?|baseline\s+personnel\s+security\s+standard|national\s+security\s+vetting|\bnsv\b\s+vetting|(?:uk|mod|government)\s+security\s+clearance|security\s+vetting\s+(?:is\s+)?(?:required|essential|necessary|checks?)|subject\s+to\s+(?:uk\s+)?security\s+vetting|airside\s+(?:pass|security|clearance))\b",
            re.IGNORECASE,
        ),
    ),
]

_NON_CARE_PROFESSIONAL_TITLE_RE = re.compile(
    r"\b(?:midwi(?:fe|ves|fery)|continuity\s+of\s+carer|registered\s+nurse|staff\s+nurse|nurse|nursing|doctor|physician|consultant|surgeon|registrar|gp\b|pharmacist|physiotherapist|occupational\s+therapist|speech\s+(?:and|&)\s+language\s+therapist|radiographer|paramedic|social\s+worker|psychologist|psychiatrist|dentist|clinical\s+lead|care\s+home\s+manager|registered\s+manager|service\s+manager|operations\s+manager)\b",
    re.IGNORECASE,
)

_CARE_WORKER_TITLE_RE = re.compile(
    r"\b(?:(?:senior\s+|night\s+|day\s+|bank\s+|domiciliary\s+|live[\s-]?in\s+|waking\s+night\s+){0,2}(?:care\s*(?:&|and)\s*support\s+worker|care\s+support\s+worker|care\s+worker|care\s+assistant|care\s+practitioner|personal\s+care\s+(?:assistant|worker)|carer|home\s+carer|healthcare\s+assistant)|(?:senior\s+)?(?:residential|domiciliary|social\s+care|supported\s+living|waking\s+night|adult\s+care|dementia|autism|learning\s+disabilit(?:y|ies)|mental\s+health|healthcare|health\s+care)\s+support\s+worker|supported\s+living\s+worker)\b",
    re.IGNORECASE,
)

_GENERIC_SUPPORT_WORKER_TITLE_RE = re.compile(r"\bsupport\s+worker\b", re.IGNORECASE)
_NON_CARE_SUPPORT_WORKER_RE = re.compile(
    r"\b(?:it|ict|tech(?:nical)?|customer|client|desktop|application|software|systems?|network|business|admin(?:istration|istrative)?|office|sales|hr|human\s+resources|finance|operations?|student|teaching|learning|classroom|school|library|events?|marketing|facilities|warehouse|logistics|retail)\s+support\s+worker\b",
    re.IGNORECASE,
)
_CARE_CONTEXT_SIGNAL_RE = re.compile(
    r"\b(?:care\s+home|nursing\s+home|residential\s+(?:care|home|service)|supported\s+living|domiciliary\s+care|home\s+care|personal\s+care|cqc\b|care\s+quality\s+commission|dementia|learning\s+disabilit(?:y|ies)|autism|vulnerable\s+adults?|elderly\s+residents?|medication\s+administration|care\s+plan|adult\s+social\s+care|barchester|hc-one|care\s+uk|sanctuary\s+care|voyage\s+care|mencap|cygnet|priory\s+group|dimensions\s+uk|anchor\s+hanover|bupa\s+care|four\s+seasons\s+health\s+care)\b",
    re.IGNORECASE,
)

# Strict occupation-only Table 3 clinical/teaching lower pay-scale exemption (NO URL or company bypass!).
_CLINICAL_LEAD_EXCEPTION_RE = re.compile(
    r"\b(?:send?co|special\s+(?:educational\s+)?needs\s+co-?ordinators?|(?:clinical\s+)?nurse\s+managers?|ward\s+managers?|matrons?)\b",
    re.IGNORECASE,
)
_REGULATED_SOCIAL_WORKER_RE = re.compile(
    r"^(?!.*\b(?:assistants?|managers?|officers?|co-?ordinators?|directors?|admin\w*|clerks?|recruiters?|recruitment\s+\w+|rota|roster|secretar\w*|receptionists?|pa\s+to|ea\s+to)\b).*\bsocial\s+workers?\b",
    re.IGNORECASE,
)
_ANY_SCHOOL_TEACHER_TITLE_RE = re.compile(r"\b(?:teachers?|headteachers?)\b", re.IGNORECASE)
_NON_TEACHER_SCHOOL_GUARD_RE = re.compile(
    r"\b(?:teaching\s+assistants?|personal\s+assistants?|\bpa\s+to\b|\bea\s+to\b|executive\s+assistants?|recruiters?|recruitment\s+(?:co-?ordinator|manager|officer|admin\w*|clerk|consultant|advis(?:er|or)|specialist|partner|lead|assistant|executive|resourcer)|secretar(?:y|ial)|receptionists?|managers?|officers?|co-?ordinators?|administrators?|clerks?|tefl|efl|esol|celta|yoga|pilates|swimming|swim|driving|fitness|gymnastics)\b",
    re.IGNORECASE,
)
_NON_CLINICAL_TITLE_GUARD_RE = re.compile(
    r"\b(?:recruiters?|recruitment\s+(?:co-?ordinator|manager|officer|admin\w*|clerk|consultant|advis(?:er|or)|specialist|partner|lead|assistant|executive|resourcer)|talent\s+acquisition|rota|roster|medical\s+staffing|(?:doctors?|gp|sho|(?:senior|pre[\s-]?registration|junior)\s+house\s+officers?|(?:resident|senior|specialty|staff\s+grade)\s+medical\s+officers?)(?:\s+(?:mess|relationship|practice|surgery|support|admin(?:istration)?|rota|staffing)){0,2}\s+(?:liaison|co-?ordinators?|administrators?|admin\w*|assistants?|managers?|officers?|clerks?|support\s+workers?|receptionists?)|secretar(?:y|ial)|receptionists?|front\s+desk\s+(?:staff|clerk|assistant|admin\w*|co-?ordinator|manager|officer)|personal\s+assistants?|\bpa\s+to\b|\bea\s+to\b|executive\s+assistants?|academic\s+registrars?|registrars?\s+of\s+births|births\s+(?:and|&)\s+deaths|clerks?|billing|payroll|finance|account(?:ant|ing|s)|hr\b|human\s+resources|procurement|estates?|facilities|operations?|practice\s+managers?|service(?:s)?\s+managers?|business\s+managers?|commissioning|clinical\s+(?:systems?|coding|coders?|governance|audit|information|applications?|documentation|procurement|trials?)|medical\s+(?:billing|coding|coders?|records?|secretar\w*|writers?)|healthcare\s+(?:operations?|it\b|systems?|data|analytics?|finance|admin\w*|assistants?)|(?:project|programme|program)\s+managers?|it\s+support|systems?\s+(?:analysts?|leads?|managers?|admin\w*)|marketing|communications?|(?:tefl|efl|esol|eal|celta|esl|yoga|pilates|swimming|swim|driving|piano|guitar|violin|dance|fitness|gymnastics)\s+teachers?|teachers?\s+(?:of\s+|[-–—:(,|]\s*)(?:tefl|efl|esol|eal|celta|esl|yoga|pilates|swimming|swim|driving|piano|guitar|violin|dance|fitness|gymnastics)|teaching\s+assistants?|social\s+work\s+assistants?|nursing\s+(?:assistants?|auxiliar(?:y|ies)|aides?)|nursery\s+(?:nurses?|practitioners?|assistants?)|early\s+years\s+(?:practitioners?|educators?|assistants?)|dental\s+(?:hygienists?|therapists?|technicians?|nurses?)|phlebotom\w*)\b",
    re.IGNORECASE,
)
_LOWER_PAY_EXEMPT_TITLE_RE = re.compile(
    r"\b(?:registered\s+nurses?|staff\s+nurses?|charge\s+nurses?|nurses?|nursing|matrons?|ward\s+managers?|midwi(?:fe|ves|fery)|doctors?|gp\b|(?:senior|pre[\s-]?registration|junior)\s+house\s+officers?|(?:resident|senior|specialty|staff\s+grade)\s+medical\s+officers?|\bsho\b|dentists?|(?:specialist|specialty|medical|clinical|surgical|locum|gp|trust\s+grade|senior|junior|st[1-8]|ct[1-3])\s+registrars?|clinical\s+fellows?|advanced\s+clinical\s+practitioners?|\bacp\b|pharmacists?|physiotherapists?|occupational\s+therapists?|speech\s+(?:and|&)\s+language\s+therapists?|radiographers?|sonographers?|paramedics?|audiologists?|operating\s+department\s+practitioners?|\bodp\b|(?:cardiac|respiratory|neuro|clinical)\s+physiologists?|orthoptists?|orthotists?|prosthetists?|podiatrists?|dietitians?|dieticians?|psychologists?|social\s+workers?|(?:deputy\s+|assistant\s+)?headteachers?|(?:primary|secondary|nursery|early\s+years|eyfs|ks[1-5]|key\s+stage\s+[1-5]|reception(?:\s+class)?|year\s+(?:[1-9]|1[0-3])(?:\s*[/\-&]\s*(?:[1-9]|1[0-3]))?|gcse|a[\s-]?level|sixth\s+form|sen|send|special\s+(?:educational\s+)?needs|subject|supply|qualified|school|head|deputy\s+head|assistant\s+head|maths?|mathematics|science|physics|chemistry|biology|english|history|geography|humanities|computing|computer\s+science|ict|economics|psychology|sociology|politics|law|philosophy|classics|latin|media\s+studies|film\s+studies|food\s+technology|food\s+(?:and|&)\s+nutrition|textiles|product\s+design|engineering|art(?:\s+(?:and|&)\s+design)?|drama|music|pe|physical\s+education|re|religious\s+(?:education|studies)|design\s+(?:and|&)\s+technology|dt|business(?:\s+studies)?|accounting|french|spanish|german|mandarin|mfl|(?:modern\s+(?:foreign\s+)?)?languages|citizenship|pshe|health\s+(?:and|&)\s+social\s+care)\s+teachers?|\bsend?co\b|special\s+(?:educational\s+)?needs\s+co-?ordinators?|teachers?\s+of\s+the\s+(?:deaf|blind|visually\s+impaired)|teachers?\s+of\s+(?:maths?|mathematics|science|physics|chemistry|biology|english|history|geography|humanities|computing|computer\s+science|ict|economics|psychology|sociology|politics|law|philosophy|classics|latin|media\s+studies|film\s+studies|food\s+technology|food\s+(?:and|&)\s+nutrition|textiles|product\s+design|engineering|art(?:\s+(?:and|&)\s+design)?|drama|music|pe|physical\s+education|re|religious\s+(?:education|studies)|design\s+(?:and|&)\s+technology|dt|business(?:\s+studies)?|accounting|french|spanish|german|mandarin|mfl|(?:modern\s+(?:foreign\s+)?)?languages|citizenship|pshe|health\s+(?:and|&)\s+social\s+care))\b",
    re.IGNORECASE,
)
_SCHOOL_TEACHER_CONTEXT_RE = re.compile(
    r"(?:teaching-vacancies\.service\.gov\.uk|\b(?:primary|secondary|high|grammar|comprehensive|nursery|infant|junior|prep(?:aratory)?|independent|free|special|boarding|church\s+of\s+england|cofe|catholic|st\.?\s+[a-z']+|village|community)\s+(?:school|academy|college)\b|(?<!\blanguage\s)(?<!\bdriving\s)(?<!\bswim\s)(?<!\bswimming\s)(?<!\bdance\s)(?<!\bmusic\s)(?<!\byoga\s)(?<!\btennis\s)(?<!\bfootball\s)(?<!\bsport\s)(?<!\bsports\s)(?<!\bacting\s)(?<!\bstage\s)(?<!\bflying\s)(?<!\bflight\s)(?<!\bski\s)(?<!\benglish\s)(?<!\bcoding\s)\bschools?\b(?!\s+of\s+(?:yoga|pilates|english|languages?|dance|music|driving|swimming|acting|drama|art|arts|design|film|management|business|economics|law|medicine|nursing|pharmacy|dentistry|engineering|computing|coding|programming|software|tech|technology|data|digital|ai|cyber|tutoring|tuition|coaching|martial|boxing|karate|judo|ballet|singing|guitar|piano|violin|sport|fitness|cookery|culinary|beauty|hairdressing|nail|nails|motoring|flying)\b)|(?<!\bacme\s)(?<!\bdance\s)(?<!\byoga\s)(?<!\bpilates\s)(?<!\bswim\s)(?<!\bswimming\s)(?<!\bdriving\s)(?<!\bmusic\s)(?<!\bacting\s)(?<!\bstage\s)(?<!\bsport\s)(?<!\bsports\s)(?<!\bfootball\s)(?<!\btennis\s)(?<!\bcoding\s)(?<!\btech\s)(?<!\blanguage\s)(?<!\benglish\s)(?<!\bbeauty\s)(?<!\bhair\s)(?<!\bbarber\s)(?<!\bnail\s)(?<!\bnails\s)(?<!\bcookery\s)(?<!\bculinary\s)(?<!\bflight\s)(?<!\bflying\s)(?<!\bski\s)(?<!\bfitness\s)(?<!\bboxing\s)(?<!\bballet\s)(?<!\bpiano\s)(?<!\bguitar\s)(?<!\bviolin\s)\bacadem(?:y|ies)\b(?!\s+of\s+(?:yoga|pilates|english|languages?|dance|music|driving|swimming|acting|drama|art|arts|design|film|management|business|economics|law|medicine|nursing|pharmacy|dentistry|engineering|computing|coding|programming|software|tech|technology|data|digital|ai|cyber|tutoring|tuition|coaching|martial|boxing|karate|judo|ballet|singing|guitar|piano|violin|sport|fitness|cookery|culinary|beauty|hairdressing|nail|nails|motoring|flying)\b)|\b(?:multi[\s-]?academy\s+trust|academ(?:y|ies)\s+trust|education\s+trust|schools?\s+trust|sixth\s+form\s+college|pupil\s+referral\s+unit|local\s+authority|county\s+council|borough\s+council|city\s+council|diocese)\b)",
    re.IGNORECASE,
)

_ROLE_SPECIFIC_CONDITIONAL_RE = re.compile(
    r"\b(?:(?:this\s+)?(?:role|post|position|job|vacancy)\s+(?:may|might)\s+not\s+(?:be\s+eligible|qualify|meet\s+the\s+(?:criteria|requirements?))\s+for\s+(?:a\s+|uk\s+|skilled\s+worker\s+|health\s+and\s+care\s+)?(?:visa\s+|certificate\s+of\s+)?sponsorship|(?:salary\s+(?:for\s+(?:this|the)\s+(?:role|post|position|job)\s+)?)(?:may|might)\s+not\s+meet\s+(?:the\s+)?(?:minimum\s+)?(?:salary\s+)?(?:threshold|criteria|requirements?)\s+(?:required\s+)?for\s+(?:visa\s+)?sponsorship|(?:visa\s+)?(?:sponsorship|certificate\s+of\s+sponsorship)\s+(?:is\s+)?not\s+guaranteed)\b",
    re.IGNORECASE,
)

_BANK_ZERO_HOURS_RE = re.compile(
    r"\b(?:bank\s+(?:carer|care\s*(?:&|and)\s*support\s+worker|care\s+(?:support\s+)?(?:worker|assistant)|nurse|staff|support\s+worker|healthcare\s+assistant|worker|chef)|zero[\s-]?hours?\s+contract)\b|(?:[-–—(/,]\s*bank(?:\s+(?:staff|role|only|shifts?))?(?:\s*[-–—)/]|\s*$))",
    re.IGNORECASE,
)

_OTE_LABEL_BEFORE_NUM_RE = re.compile(
    r"(?:[+,/]\s*)?\b(?:ote|on[-\s]target\s+earnings?|uncapped\s+commission|commission|(?:(?:sign[-\s]?on|signing|welcome|joining|retention|relocation|referral|annual|performance|discretionary|target)\s+)?bonus(?:es)?)\s*(?:of\s+|up\s+to\s+|[:\-–]?\s*)?(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?(?:\s*(?:[-–—]|to)\s*(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?)?\b",
    re.IGNORECASE,
)
_OTE_NUM_BEFORE_LABEL_RE = re.compile(
    r"(?:[+,/]\s*)?(?:up\s+to\s+)?(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?(?:\s*(?:[-–—]|to)\s*(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?)?\s*(?:ote|on[-\s]target\s+earnings?|uncapped\s+commission|commission|(?:(?:sign[-\s]?on|signing|welcome|joining|retention|relocation|referral|annual|performance|discretionary|target)\s+)?bonus(?:es)?)\b",
    re.IGNORECASE,
)
_ALLOWANCE_NUM_BEFORE_LABEL_RE = re.compile(
    r"(?:[+,/]\s*)?(?:up\s+to\s+)?(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?(?:\s*(?:[-–—]|to)\s*(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?)?\s*(?:car|travel|vehicle|mobility|shift|on[-\s]?call|relocation|housing|living|sign[-\s]?on|welcome|golden\s+hello)\s+allowances?\b",
    re.IGNORECASE,
)
_ALLOWANCE_LABEL_BEFORE_NUM_RE = re.compile(
    r"(?:[+,/]\s*)?\b(?:car|travel|vehicle|mobility|shift|on[-\s]?call|relocation|housing|living|sign[-\s]?on|welcome|golden\s+hello)\s+allowances?\s*(?:of\s+|up\s+to\s+|[:\-–]?\s*)(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?(?:\s*(?:[-–—]|to)\s*(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?)?\b",
    re.IGNORECASE,
)
_UNLISTED_BASE_KEYWORD_RE = re.compile(
    r"\b(?:competitive|negotiable|doe|depending\s+on\s+experience|market\s+rate|tbc|tba|attractive\s+(?:salary|package)|commensurate)\b",
    re.IGNORECASE,
)
_ONE_OFF_PERK_BONUS_RE = re.compile(
    r"\b(?:sign[-\s]?on|signing|welcome|joining|retention|relocation|referral)\s+bonus(?:es)?\b",
    re.IGNORECASE,
)
_ADDITIVE_BONUS_OR_COMM_RE = re.compile(
    r"(?:[+]|(?<!\d),|\b(?:plus|with|up\s+to)\b)\s*(?:up\s+to\s+)?(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?(?:\s*(?:[-–—]|to)\s*(?:£|gbp\s*)?\d{1,6}(?:,\d{3})*(?:\.\d+)?\s*[kK]?)?\s*(?:(?:annual|performance|discretionary|target|sign[-\s]?on|signing|welcome|joining|retention|relocation|referral)\s+)?(?:bonus(?:es)?|commission)\b",
    re.IGNORECASE,
)
_OTE_TOTAL_EARNINGS_RE = re.compile(r"\b(?:ote|on[-\s]target\s+earnings?)\b", re.IGNORECASE)

_WEEKLY_HOURS_PATTERNS = [
    re.compile(r"\b(\d{1,2}(?:\.\d)?)\s*(?:[-–—]|to)\s*(\d{1,2}(?:\.\d)?)\s*(?:hours?|hrs?)\s*(?:per\s+week|a\s+week|/\s*w(?:ee)?k|p/?w\b|weekly)", re.IGNORECASE),
    re.compile(r"\b(\d{1,2}(?:\.\d)?)\s*(?:hours?|hrs?)\s*(?:per\s+week|a\s+week|/\s*w(?:ee)?k|p/?w\b|weekly)", re.IGNORECASE),
    re.compile(r"\b(?:contracted|working|weekly)\s+hours?\s*[:\-–]?\s*(\d{1,2}(?:\.\d)?)(?:\s*(?:[-–—]|to)\s*(\d{1,2}(?:\.\d)?))?", re.IGNORECASE),
    re.compile(r"\b(\d{1,2}(?:\.\d)?)\s*hrs?\b(?:\s*(?:part[\s-]?time|full[\s-]?time|pw|per\s+week))", re.IGNORECASE),
]

VERDICT_LABELS = {
    "confirmed": "Sponsorship Confirmed",
    "likely": "Can Sponsor",
    "unlikely": "May Not Sponsor",
    "ruled_out": "No Sponsorship",
}

CARE_WORKER_IN_UK_WARNING = (
    "UK visa holders only: Under UK immigration rules (July 2025), SOC 6135/6136 care and support worker roles "
    "cannot be sponsored directly from abroad. Only eligible in-UK transitional extensions or switches apply."
)


def _analyze_non_guaranteed_pay_tokens(raw_salary: Any) -> Dict[str, Any]:
    s = str(raw_salary or "")
    if not s:
        return {
            "cleaned": "",
            "stripped_non_guaranteed": False,
            "stripped_allowance": False,
            "stripped_ote_or_bonus": False,
            "is_additive_perk_only": False,
        }
    orig_norm = re.sub(r"\s+", " ", s).strip()
    after_ote = _OTE_LABEL_BEFORE_NUM_RE.sub(" ", s)
    after_ote = _OTE_NUM_BEFORE_LABEL_RE.sub(" ", after_ote)
    stripped_ote_or_bonus = re.sub(r"\s+", " ", after_ote).strip() != orig_norm

    after_allow = _ALLOWANCE_NUM_BEFORE_LABEL_RE.sub(" ", after_ote)
    after_allow = _ALLOWANCE_LABEL_BEFORE_NUM_RE.sub(" ", after_allow)
    cleaned = re.sub(r"\s+", " ", after_allow).strip()
    stripped_allowance = cleaned != re.sub(r"\s+", " ", after_ote).strip()
    stripped_non_guaranteed = stripped_ote_or_bonus or stripped_allowance

    is_ote_total = bool(_OTE_TOTAL_EARNINGS_RE.search(s))
    is_additive_perk_only = bool(
        stripped_non_guaranteed
        and not is_ote_total
        and (
            (stripped_allowance and not stripped_ote_or_bonus)
            or _ONE_OFF_PERK_BONUS_RE.search(s)
            or _UNLISTED_BASE_KEYWORD_RE.search(s)
            or _ADDITIVE_BONUS_OR_COMM_RE.search(s)
        )
    )
    return {
        "cleaned": cleaned,
        "stripped_non_guaranteed": stripped_non_guaranteed,
        "stripped_allowance": stripped_allowance,
        "stripped_ote_or_bonus": stripped_ote_or_bonus,
        "is_additive_perk_only": is_additive_perk_only,
    }


def strip_non_guaranteed_pay_tokens(raw_salary: Any) -> Tuple[str, bool]:
    info = _analyze_non_guaranteed_pay_tokens(raw_salary)
    return (info["cleaned"], info["stripped_non_guaranteed"])


def _extract_contracted_weekly_hours(text: str) -> Optional[float]:
    if not text:
        return None
    best = None
    for rx in _WEEKLY_HOURS_PATTERNS:
        m = rx.search(text)
        if not m:
            continue
        nums = []
        for g in m.groups():
            if not g:
                continue
            try:
                v = float(g)
                if 4.0 <= v <= 48.0:
                    nums.append(v)
            except ValueError:
                pass
        if nums:
            upper = max(nums)
            if best is None or upper > best:
                best = upper
    return best


def _extract_hourly_rate(text: str, require_currency: bool = False) -> Optional[Tuple[float, float]]:
    if not text:
        return None
    cur = r"(?:£|GBP\s*)" if require_currency else r"(?:£|GBP\s*)?"
    rm = re.search(
        cur + r"(\d{1,3}(?:\.\d{1,2})?)\s*(?:[-–—]|to)\s*(?:£|GBP\s*)?(\d{1,3}(?:\.\d{1,2})?)\s*(?:per\s+hour|an\s+hour|/?\s*h(?:ou)?r\b|p/h\b|ph\b)",
        text,
        re.IGNORECASE,
    )
    if rm:
        a, b = float(rm.group(1)), float(rm.group(2))
        if a >= 8.0 and b <= 200.0:
            return (min(a, b), max(a, b))
    sm = re.search(
        cur + r"(\d{1,3}(?:\.\d{1,2})?)\s*(?:per\s+hour|an\s+hour|/\s*h(?:ou)?r\b|p/h\b)",
        text,
        re.IGNORECASE,
    )
    if sm:
        v = float(sm.group(1))
        if 8.0 <= v <= 200.0:
            return (v, v)
    return None


def _extract_annual_salary_numbers(text: str) -> List[int]:
    if not text:
        return []
    vals: List[int] = []
    for m in re.finditer(r"(?:£|GBP\s*)?(\d{2,3}(?:\.\d)?)\s*[kK]\b", text):
        n = int(float(m.group(1)) * 1000 + 0.5)
        if 12000 <= n <= 500000:
            vals.append(n)
    for m in re.finditer(r"(?:£|GBP\s*)?(\d{2,3},\d{3}|\b\d{5,6}\b)(?:\.\d{2})?", text):
        n = int(m.group(1).replace(",", ""))
        if 12000 <= n <= 500000:
            vals.append(n)
    return vals


def _js_round(val: float) -> int:
    # Match JS Math.round(x) = floor(x + 0.5) for positive numbers so hourly * hours * 52 never differs by £1
    return int(val + 0.5) if val >= 0 else -int((-val) + 0.5)


def estimate_effective_annual_pay(salary: str = "", salary_max: int = 0, title: str = "", description: str = "") -> Dict[str, Any]:
    sal_str = str(salary or "")
    title_str = str(title or "")
    desc_str = str(description or "")
    strip_info = _analyze_non_guaranteed_pay_tokens(sal_str)
    clean_sal_str = strip_info["cleaned"]
    stripped_non_guaranteed = strip_info["stripped_non_guaranteed"]
    is_additive_perk_only = strip_info["is_additive_perk_only"]
    hourly_sal = _extract_hourly_rate(clean_sal_str, False)
    if hourly_sal:
        hourly = hourly_sal
    elif re.search(r"\b(?:per\s+hour|an\s+hour|/\s*h(?:ou)?r\b|p/h\b|ph\b)", desc_str, re.IGNORECASE):
        clean_desc_str, _ = strip_non_guaranteed_pay_tokens(desc_str)
        hourly = _extract_hourly_rate(clean_desc_str, True)
    else:
        hourly = None
    combined = f"{title_str}\n{sal_str}\n{desc_str}"
    weekly_hours = _extract_contracted_weekly_hours(f"{sal_str} {title_str}") or _extract_contracted_weekly_hours(desc_str)
    is_part_time = bool(
        (weekly_hours is not None and weekly_hours < 35.0)
        or re.search(r"\bpart[\s-]?time\b", f"{title_str} {sal_str}", re.IGNORECASE)
    )

    if hourly:
        hours_used = weekly_hours or 37.5
        annual_est = _js_round(hourly[1] * hours_used * 52)
        annual_min = _js_round(hourly[0] * hours_used * 52)
        return {
            "annual_estimate": annual_est,
            "annual_min": annual_min,
            "source": "hourly",
            "hourly_rate": hourly[1],
            "weekly_hours": weekly_hours,
            "hours_used": hours_used,
            "is_part_time": is_part_time,
            "stripped_non_guaranteed": stripped_non_guaranteed,
            "only_non_guaranteed_pay": False,
            "unstripped_max_annual": 0,
        }

    parsed_vals = _extract_annual_salary_numbers(clean_sal_str)
    raw_sal_vals = (
        _extract_annual_salary_numbers(sal_str)
        if (stripped_non_guaranteed and not is_additive_perk_only and not parsed_vals)
        else []
    )
    unstripped_max_annual = max(raw_sal_vals) if raw_sal_vals else 0
    annual = 0
    annual_min = 0
    if parsed_vals:
        annual = max(parsed_vals)
        annual_min = min(parsed_vals)
    elif not stripped_non_guaranteed and int(salary_max or 0) > 0:
        annual = int(salary_max or 0)
        annual_min = annual

    if annual > 0:
        is_fte = bool(re.search(r"\b(?:fte|full[\s-]?time\s+equivalent|pro[\s-]?rata)\b", f"{sal_str} {combined[:600]}", re.IGNORECASE))
        if is_fte and weekly_hours is not None and 4.0 <= weekly_hours < 35.0:
            actual_pr = _js_round(annual * (weekly_hours / 37.5))
            actual_min_pr = _js_round((annual_min or annual) * (weekly_hours / 37.5))
            return {
                "annual_estimate": actual_pr,
                "annual_min": actual_min_pr,
                "source": "pro_rata",
                "hourly_rate": None,
                "weekly_hours": weekly_hours,
                "hours_used": weekly_hours,
                "is_part_time": True,
                "stripped_non_guaranteed": stripped_non_guaranteed,
                "only_non_guaranteed_pay": False,
                "unstripped_max_annual": 0,
            }
        return {
            "annual_estimate": annual,
            "annual_min": annual_min or annual,
            "source": "annual",
            "hourly_rate": None,
            "weekly_hours": weekly_hours,
            "hours_used": weekly_hours or 37.5,
            "is_part_time": is_part_time,
            "stripped_non_guaranteed": stripped_non_guaranteed,
            "only_non_guaranteed_pay": False,
            "unstripped_max_annual": 0,
        }

    return {
        "annual_estimate": 0,
        "annual_min": 0,
        "source": "unlisted",
        "hourly_rate": None,
        "weekly_hours": weekly_hours,
        "hours_used": weekly_hours or 37.5,
        "is_part_time": is_part_time,
        "stripped_non_guaranteed": stripped_non_guaranteed,
        "only_non_guaranteed_pay": bool(stripped_non_guaranteed and not is_additive_perk_only and unstripped_max_annual > 0),
        "unstripped_max_annual": unstripped_max_annual,
    }


def _is_care_worker_uk_only(title: str, company: str, plain_desc: str, soc_info: Optional[Dict[str, Any]], as_of: str) -> bool:
    if normalize_as_of_date(as_of) > "2028-07-22":
        return False
    if soc_info and soc_info.get("soc") in ("6135", "6136"):
        return True
    if soc_info and soc_info.get("soc"):
        return False
    if _NON_CARE_PROFESSIONAL_TITLE_RE.search(title):
        return False
    if _CARE_WORKER_TITLE_RE.search(title):
        return True
    if _GENERIC_SUPPORT_WORKER_TITLE_RE.search(title) and not _NON_CARE_SUPPORT_WORKER_RE.search(title):
        if _CARE_CONTEXT_SIGNAL_RE.search(f"{company}\n{plain_desc[:1800]}"):
            return True
    return False


def _is_exempt_from_standard_floor(job: Dict[str, Any], clean_title: str, soc_info: Optional[Dict[str, Any]]) -> bool:
    if soc_info:
        return bool(soc_info.get("health") or soc_info.get("nationalPayScale"))
    t = re.sub(r"\s+", " ", str(clean_title or "").replace("_", " ")).strip()
    if not t:
        return False
    if _CLINICAL_LEAD_EXCEPTION_RE.search(t):
        return True
    if _REGULATED_SOCIAL_WORKER_RE.search(t):
        return True
    if _ANY_SCHOOL_TEACHER_TITLE_RE.search(t) and not _NON_TEACHER_SCHOOL_GUARD_RE.search(t):
        ctx = f"{job.get('company') or ''} {job.get('url') or ''}"
        if _SCHOOL_TEACHER_CONTEXT_RE.search(ctx):
            return True
    if _NON_CLINICAL_TITLE_GUARD_RE.search(t):
        return False
    return bool(_LOWER_PAY_EXEMPT_TITLE_RE.search(t))


def check_sponsor_licence_route(visa_routes: Any) -> Dict[str, Any]:
    raw = str(visa_routes if visa_routes is not None else "").strip()
    if not raw or re.match(r"^(?:unknown|n/?a|none|null|undefined|-)$", raw, re.IGNORECASE):
        return {"known": False, "hasSkilledWorker": True, "raw": ""}
    has_sw = bool(re.search(r"\b(?:skilled\s+worker|health\s*(?:&|and)\s*care(?:\s+worker)?|tier\s*2(?:\s+general)?)\b", raw, re.IGNORECASE))
    return {"known": True, "hasSkilledWorker": has_sw, "raw": raw}


def _detect_sentence_rtw_signals(sentences: List[str]) -> Tuple[bool, bool]:
    hard_rtw = False
    ambiguous_rtw = False
    for s in sentences:
        if _RTW_SPONSOR_ALTERNATIVE_RE.search(s):
            continue
        if _HARD_RTW_ONLY_RE.search(s):
            hard_rtw = True
        elif _AMBIGUOUS_RTW_RE.search(s):
            ambiguous_rtw = True
    return (hard_rtw, (not hard_rtw) and ambiguous_rtw)


def _detect_sentence_clearance_signals(sentences: List[str]) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    hard_codes: Dict[str, str] = {}
    soft_codes: Dict[str, str] = {}
    for s in sentences:
        if _CLEARANCE_NEGATED_RE.search(s):
            continue
        for code, label, rx in _HARD_CLEARANCE_PATTERNS:
            if code not in hard_codes and rx.search(s):
                hard_codes[code] = label
        for code, label, rx in _SOFT_VETTING_PATTERNS:
            if code not in soft_codes and rx.search(s):
                soft_codes[code] = label
    return (list(hard_codes.items()), list(soft_codes.items()))


def evaluate_sponsorship_verdict(job: Dict[str, Any]) -> Dict[str, Any]:
    """
    4-tier sponsorship verdict engine in strict 1:1 parity with
    sponsorshipscout-web/functions/_shared/sponsorship-verdict.js.
    """
    as_of = normalize_as_of_date(str(job.get("as_of") or ""))
    raw_title = str(job.get("title") or "").strip()
    clean_title = re.sub(r"\s+", " ", raw_title.replace("_", " ")).strip()
    company = str(job.get("company") or "").strip()
    salary = str(job.get("salary") or "").strip()
    url = str(job.get("url") or "").strip()
    url_low = url.lower()
    raw_desc_source = str(job.get("desc_plain") or job.get("description") or "")
    line_preserved_desc = html_to_line_preserved_text(raw_desc_source)
    plain_desc = re.sub(r"\s+", " ", line_preserved_desc).strip()
    full_text = f"{clean_title}\n{line_preserved_desc}".strip()
    sentences = split_wording_sentences(f"{clean_title}\n{raw_desc_source}")

    pay = estimate_effective_annual_pay(
        salary=salary,
        salary_max=int(job.get("salary_max") or 0),
        title=clean_title,
        description=plain_desc,
    )
    annual_est = int(pay.get("annual_estimate") or 0)
    annual_min = int(pay.get("annual_min") or 0)
    soc_info = evaluate_soc_going_rate(clean_title, annual_est, as_of)

    wording = read_sponsorship_wording(clean_title, raw_desc_source)
    explicit_no = wording["signal"] == "no"
    has_analyzable_desc = len(plain_desc) >= 40
    is_structured_confirmed_source = "teaching-vacancies.service.gov.uk" in url_low
    structured_hedged = (
        is_structured_confirmed_source
        and wording["signal"] == "none"
        and any(
            _IMMIGRATION_CONTEXT_RE.search(s)
            and not _is_non_immigration_sentence(s)
            and (_SOFT_OR_CONDITIONAL_SENTENCE_RE.search(s) or _is_partial_universal_negation(s))
            for s in sentences
        )
    )
    raw_confirmed = (not explicit_no) and (
        wording["signal"] == "yes"
        or (((is_structured_confirmed_source and not structured_hedged) or not has_analyzable_desc) and bool(job.get("sponsorship_confirmed")))
    )

    hard_rtw, ambiguous_rtw = _detect_sentence_rtw_signals(sentences)
    in_country_only = bool(_IN_COUNTRY_ONLY_SPONSOR_RE.search(full_text))
    conditional_disc = bool(_CONDITIONAL_SPONSORSHIP_DISCLAIMER_RE.search(full_text))
    hard_clearance_hits, soft_vetting_hits = _detect_sentence_clearance_signals(sentences)

    is_care_in_uk = _is_care_worker_uk_only(clean_title, company, plain_desc, soc_info, as_of)
    elementary_ineligible = is_ineligible_skilled_worker_title(clean_title)
    exempt_floor = is_care_in_uk or _is_exempt_from_standard_floor(job, clean_title, soc_info)
    route_check = check_sponsor_licence_route(job.get("visa_routes"))

    reasons: List[str] = []
    verdict = "likely"

    # --- 1. Hard Ruled Out conditions (never bypassed by raw_confirmed!) ---
    if explicit_no:
        verdict = "ruled_out"
        reasons.append("Advert explicitly states visa sponsorship is not offered or role is ineligible")
    if hard_rtw:
        verdict = "ruled_out"
        reasons.append("Advert requires existing/unrestricted UK right to work")
    if elementary_ineligible:
        verdict = "ruled_out"
        reasons.append("Occupation is generally ineligible for UK Skilled Worker sponsorship (below RQF Level 6)")
    if hard_clearance_hits:
        verdict = "ruled_out"
        for _, label in hard_clearance_hits[:2]:
            reasons.append(label)

    has_3yr = any(c == "uk_residency_3yr" for c, _ in soft_vetting_hits)
    has_soft_vet = any(c == "security_vetting" for c, _ in soft_vetting_hits)
    if has_3yr and (ambiguous_rtw or has_soft_vet):
        verdict = "ruled_out"
        reasons.append("Requires 3 years' UK residency alongside existing right-to-work / security vetting")

    # --- 2. Pay math checks (OTE-stripped base, ranges, and hourly × contracted hours) ---
    if pay["source"] == "hourly" and pay["hourly_rate"] is not None:
        hrs_part = f" × {pay['weekly_hours']:g}h/wk" if pay["weekly_hours"] else ""
        pay_label = f"£{pay['hourly_rate']:.2f}/hr{hrs_part} (~£{annual_est:,}/yr)"
    elif pay["source"] == "pro_rata" and pay["weekly_hours"]:
        pay_label = f"~£{annual_est:,}/yr pro-rata ({pay['weekly_hours']:g}h/wk)"
    elif annual_est > 0:
        pay_label = f"£{annual_est:,}/yr"
    else:
        pay_label = ""

    if annual_est > 0:
        is_national_scale = bool(soc_info and soc_info.get("nationalPayScale"))
        is_verified_below_floor = (
            pay["source"] in ("annual", "pro_rata")
            or (
                pay["source"] == "hourly"
                and (pay["weekly_hours"] is not None or (pay["hourly_rate"] is not None and pay["hourly_rate"] < 12.82))
            )
        )
        general_floor = 33400 if (soc_info and soc_info.get("islDiscountActive")) else 41700
        if soc_info and not is_national_scale and int(soc_info.get("bindingRate") or 0) > 0:
            target_full_rate = int(soc_info["bindingRate"])
        elif exempt_floor:
            target_full_rate = 25000
        else:
            target_full_rate = general_floor

        if annual_est < 25000:
            if is_national_scale:
                if pay["source"] in ("hourly", "pro_rata"):
                    if verdict != "ruled_out":
                        verdict = "unlikely"
                    reasons.append(
                        f"Estimated pay {pay_label} appears below the £25,000 UKVI statutory minimum (national pay scales allow pro-rating only above £25,000)"
                    )
            elif is_verified_below_floor:
                verdict = "ruled_out"
                reasons.append(
                    f"Estimated pay {pay_label} is below the £25,000 UKVI statutory minimum (standard Skilled Worker threshold is £41,700; £33,400 New Entrant)"
                )
            else:
                if verdict != "ruled_out":
                    verdict = "unlikely"
                reasons.append(
                    f"Estimated pay {pay_label} may fall below the £25,000 UKVI statutory minimum — confirm contracted weekly hours with employer"
                )
        elif annual_est < 33400 and not exempt_floor:
            if verdict != "ruled_out":
                verdict = "unlikely"
            reasons.append(f"Guaranteed basic pay {pay_label} is below the £41,700 Skilled Worker and £33,400 New Entrant floors")
        elif soc_info and soc_info.get("meetsGoingRate") is False and not is_national_scale:
            binding_rate = int(soc_info.get("bindingRate") or general_floor)
            new_entrant_min = max(33400, _js_round(binding_rate * 0.7))
            if annual_est < new_entrant_min and not exempt_floor:
                if verdict != "ruled_out":
                    verdict = "unlikely"
                reasons.append(f"Pay ({pay_label}) falls below SOC {soc_info['soc']} going rate (£{binding_rate:,}) and New Entrant floor")
            else:
                if verdict != "ruled_out":
                    verdict = "unlikely"
                reasons.append(
                    f"Pay ({pay_label}) is below the standard SOC {soc_info['soc']} going rate (£{binding_rate:,}) — check New Entrant / PhD discounts"
                )
        elif not soc_info and not exempt_floor and annual_est < general_floor:
            if verdict != "ruled_out":
                verdict = "unlikely"
            if annual_est < 37500:
                reasons.append(
                    f"Pay ({pay_label}) is below the £41,700 standard Skilled Worker threshold. Qualifies only with a New Entrant (e.g. under 26 or switching from a UK Student/Graduate visa, max 4 years total) or relevant STEM PhD discount (£33,400 floor) meeting the role's discounted going rate."
                )
            else:
                reasons.append(
                    f"Pay ({pay_label}) is below the £41,700 standard Skilled Worker threshold. Qualifies only with a New Entrant (e.g. under 26 or switching from a UK Student/Graduate visa, max 4 years total) or relevant PhD discount (£33,400 STEM / £37,500 non-STEM) meeting the role's discounted going rate."
                )
        elif (
            not is_national_scale
            and annual_min > 0
            and annual_min < annual_est
            and annual_est >= target_full_rate
            and annual_min < target_full_rate
        ):
            if verdict != "ruled_out":
                verdict = "unlikely"
            reasons.append(
                f"Salary range starts at £{annual_min:,}/yr, below the £{target_full_rate:,} sponsorship threshold — eligibility depends on your final offer"
            )
    elif pay.get("only_non_guaranteed_pay") and int(pay.get("unstripped_max_annual") or 0) > 0:
        unstripped_max = int(pay["unstripped_max_annual"])
        is_national_scale = bool(soc_info and soc_info.get("nationalPayScale"))
        general_floor = 33400 if (soc_info and soc_info.get("islDiscountActive")) else 41700
        if soc_info and not is_national_scale and int(soc_info.get("bindingRate") or 0) > 0:
            target_full_rate = int(soc_info["bindingRate"])
        elif exempt_floor:
            target_full_rate = 25000
        else:
            target_full_rate = general_floor

        if not is_national_scale and unstripped_max < 25000:
            verdict = "ruled_out"
            reasons.append(f"Listed pay (£{unstripped_max:,}/yr) is below the £25,000 UKVI statutory minimum")
        elif not is_national_scale:
            if verdict != "ruled_out":
                verdict = "unlikely"
            if unstripped_max < target_full_rate:
                reasons.append(
                    f"Listed pay (£{unstripped_max:,}/yr) is below the £{target_full_rate:,} sponsorship threshold and guaranteed basic pay is unclear"
                )
            else:
                reasons.append(
                    "Advert quotes OTE / bonus / commission without confirming guaranteed basic salary — verify basic pay meets the visa threshold"
                )

    # --- 3. May Not Sponsor (caution) signals ---
    if verdict != "ruled_out":
        if route_check["known"] and not route_check["hasSkilledWorker"]:
            verdict = "unlikely"
            reasons.append(f"Employer's Home Office licence covers {route_check['raw']}, not the Skilled Worker route")
        if soc_info and soc_info.get("occupationStatus") in ("closed_transitional_only", "restricted_tsl_title"):
            verdict = "unlikely"
            if soc_info.get("statusReason"):
                reasons.append(soc_info["statusReason"])
        if in_country_only:
            verdict = "unlikely"
            reasons.append("Sponsorship restricted to applicants already in the UK (in-country switch/extension only)")
        if _BANK_ZERO_HOURS_RE.search(clean_title) or _BANK_ZERO_HOURS_RE.search(salary):
            verdict = "unlikely"
            reasons.append("Bank / zero-hours role: Skilled Worker visas require guaranteed contracted hours")
        is_generic_nat_bp = bool(
            (soc_info and soc_info.get("nationalPayScale")) or (exempt_floor and not is_care_in_uk)
        ) and not bool(_ROLE_SPECIFIC_CONDITIONAL_RE.search(full_text))
        if conditional_disc and not is_generic_nat_bp:
            verdict = "unlikely"
            reasons.append("Advert warns sponsorship is not guaranteed or not all roles qualify")
        if ambiguous_rtw:
            verdict = "unlikely"
            reasons.append("Advert asks for existing/full UK right to work or current UK presence; confirm sponsorship before applying")
        if soft_vetting_hits:
            verdict = "unlikely"
            for _, label in soft_vetting_hits:
                if label not in reasons:
                    reasons.append(label)
        if is_care_in_uk:
            reasons.append("UK visa holders only: SOC 6135/6136 care roles cannot be sponsored from abroad (in-UK extensions/switches only)")

    # --- 4. Confirmed vs Likely ---
    if verdict == "likely":
        if raw_confirmed and not explicit_no and not conditional_disc:
            verdict = "confirmed"
            if "teaching-vacancies.service.gov.uk" in url_low:
                reasons.append("Skilled Worker sponsorship confirmed on official GOV.UK Teaching Vacancies")
            else:
                reasons.append("Visa sponsorship is explicitly stated in this job description")
            if wording.get("in_uk_scoped") and not is_care_in_uk:
                reasons.append(
                    "In-UK applicants only: this advert states sponsorship is for candidates already in the UK (e.g. Student/Graduate visa switchers) and is not open to overseas applicants"
                )
            reasons.append("Employer verified on the official UK Home Office Register of Licensed Sponsors")
        else:
            reasons.append("Employer holds an active UK Home Office sponsor licence")
            if soc_info and soc_info.get("meetsGoingRate") is True:
                reasons.append(f"Listed salary meets estimated SOC {soc_info['soc']} ({soc_info['name']}) going rate")
            elif soc_info and soc_info.get("nationalPayScale"):
                reasons.append(f"Matches NHS / Education national pay scale occupation (SOC {soc_info['soc']})")
            elif soc_info:
                reasons.append(f"Matches eligible SOC {soc_info['soc']} ({soc_info['name']}) — confirm salary & sponsorship with employer")
            else:
                reasons.append("No right-to-work, residency, or clearance blockers detected — confirm role eligibility")

    return {
        "verdict": verdict,
        "verdict_label": VERDICT_LABELS.get(verdict, "Can Sponsor"),
        "verdict_reasons": reasons[:3],
        "verdict_version": get_verdict_rules_version(as_of),
        "in_uk_only": is_care_in_uk,
        "in_uk_switch_only": verdict == "confirmed" and bool(wording.get("in_uk_scoped")) and not is_care_in_uk,
        "in_uk_only_warning": CARE_WORKER_IN_UK_WARNING if is_care_in_uk else "",
        "effective_salary_annual": annual_est,
        "effective_salary_min_annual": annual_min,
        "estimated_weekly_hours": pay.get("weekly_hours"),
        "hourly_rate": pay.get("hourly_rate"),
        "is_part_time": bool(pay.get("is_part_time")),
        "sponsorship_confirmed": verdict == "confirmed",
    }
