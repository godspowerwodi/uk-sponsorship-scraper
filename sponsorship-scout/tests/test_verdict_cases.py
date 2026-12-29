from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent.parent
SRC_DIR = TESTS_DIR.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sponsorship_scout.core.sponsorship_filter import (  # noqa: E402
    SOC_RULES,
    TSL_2027_CODES,
    TSL_LEAVING_2026_CODES,
    VERDICT_LABELS,
    _BULLET_KV_NEG_ANSWER_RE,
    _LABEL_NEG_ANSWER_START_RE,
    _decode_basic_html_entities,
    effective_occupation_status,
    estimate_effective_annual_pay,
    evaluate_sponsorship_verdict,
    get_verdict_rules_version,
    match_soc_for_title,
    read_sponsorship_wording,
)


class VerdictAndShortageParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        fixtures = TESTS_DIR / "fixtures"
        cls.label_cases = json.loads((fixtures / "label-cases.json").read_text(encoding="utf-8"))["cases"]
        cls.wording_cases = json.loads((fixtures / "wording-cases.json").read_text(encoding="utf-8"))["cases"]
        cls.shortage_2027 = json.loads((fixtures / "shortage-list-2027.json").read_text(encoding="utf-8"))

    def test_owner_4_tier_classification_labels(self) -> None:
        self.assertEqual(VERDICT_LABELS["confirmed"], "Sponsorship Confirmed")
        self.assertEqual(VERDICT_LABELS["likely"], "Can Sponsor")
        self.assertEqual(VERDICT_LABELS["unlikely"], "May Not Sponsor")
        self.assertEqual(VERDICT_LABELS["ruled_out"], "No Sponsorship")

    def test_all_75_label_cases(self) -> None:
        self.assertEqual(len(self.label_cases), 75)
        for c in self.label_cases:
            res = evaluate_sponsorship_verdict({**c["job"], "as_of": c.get("as_of") or "2026-12-28"})
            self.assertIn(
                res["verdict"],
                c["expect"],
                f"Case {c['id']} expected {c['expect']}, got {res['verdict']} ({res['verdict_reasons']})",
            )
            self.assertEqual(res["verdict_label"], VERDICT_LABELS[res["verdict"]])

    def test_all_2000_wording_cases(self) -> None:
        self.assertEqual(len(self.wording_cases), 2000)
        self.assertEqual(len({c["text"] for c in self.wording_cases}), 2000)
        for c in self.wording_cases:
            res = read_sponsorship_wording(c["text"])
            self.assertEqual(res["signal"], c["want"], f"Wording '{c['text']}' expected {c['want']}, got {res}")

    def test_rev17_version_merge_invariant_surrogate_and_linear_perf(self) -> None:
        self.assertEqual(get_verdict_rules_version("2026-12-28"), "v7:pre2027")
        self.assertEqual(get_verdict_rules_version("2027-01-02"), "v7:2027tsl")

        # SURR-1: Surrogate & null codepoints decode to U+FFFD and UTF-8 encode without UnicodeEncodeError
        for raw_ent in ("&#55357;", "&#0;"):
            decoded = _decode_basic_html_entities(raw_ent)
            self.assertEqual(decoded, "\uFFFD")
            self.assertEqual(decoded.encode("utf-8"), b"\xef\xbf\xbd")

        # INV-A: Every mergeable negative answer yields "no" when merged under a sponsorship label
        merge_answers = [
            "No", "No.", "No!", "No: UK applicants only", "No: UK only", "No: must have right to work",
            "No, sorry", "No, apologies", "No, unfortunately", "No, regrettably", "No, sadly",
            "No - UK only", "No - UK applicants only", "No - UK residents only", "No - UK citizens only",
            "No, right to work required", "No, existing right to work required", "No, current right to work required",
            "No - right to work in the UK required", "No - existing right to work in the UK is required",
            "No, applicants must have right to work", "No, candidates must hold right to work",
            "No, we cannot sponsor", "No, we do not offer sponsorship", "No, this role is not eligible",
            "No. You will need a British passport.", "Unfortunately, no. You will need a British passport.",
            "No. 2 years experience required", "No. 12 month contract", "No. 3 years UK driving licence needed",
            "No. 1 year UK residency required", "No. 1 year experience required", "No.2 years experience required",
            "No.12 month contract", "No. 1 month notice required", "No. 1. You must have right to work in the UK.",
            "No. 1-year fixed term contract", "No.1-year contract", "No.12-month contract",
            "No. 1 FTE", "No. 1 x full-time post", "No.100% remote", "No. 1, UK applicants only.",
            "None", "None.", "None whatsoever", "None at this time", "None at present", "None at the moment",
            "None currently", "None presently", "None right now", "None available", "None offered",
            "None provided", "None for this role", "None for the role",
            "N/A", "False", "Unavailable", "Ineligible",
            "Not yet", "Not on this occasion", "Never",
            "Cannot be offered", "Can not be offered", "Will not be offered", "Is not available",
            "Not at this time", "Not at present", "Not at the moment",
            "Not currently", "Not presently", "Not currently available", "Not presently available",
            "Not currently offered", "Not currently provided", "Not currently supported",
            "Not currently eligible", "Not currently possible", "Not currently sponsoring",
            "Not available", "Not offered", "Not provided", "Not supported",
            "Not eligible", "Not applicable", "Not included", "Not possible", "Not on offer",
            "Not for this role", "Not for the role", "Not for this post", "Not for this position",
            "Currently unavailable", "Presently unavailable", "Currently ineligible", "Currently not available",
            "Currently unable", "Currently unable to offer", "Currently unable to sponsor",
            "Presently unable to provide", "Unable", "Unable.", "Unable to sponsor",
            "Unable to offer", "Unable to provide.", "Unable to offer at this time",
            "Unfortunately, no", "Regrettably, not at present", "Sadly, currently unable to offer",
            "We cannot offer this", "Not for overseas applicants",
            "No visa required, UK citizens only", "No visa needed. British citizens only",
        ]
        for ans in merge_answers:
            self.assertIsNotNone(_LABEL_NEG_ANSWER_START_RE.search(ans), f"Must accept: {ans}")
            self.assertIsNotNone(_BULLET_KV_NEG_ANSWER_RE.search(ans), f"Bullet regex must accept: {ans}")
            for label in ("Visa sponsorship available", "Visa sponsorship"):
                merged = read_sponsorship_wording("Software Engineer", f"{label}\n{ans}")
                self.assertEqual(merged["signal"], "no", f"Non-bullet merged '{label}\\n{ans}' got {merged}")
                bullet = read_sponsorship_wording("Software Engineer", f"- {label}\n- {ans}")
                self.assertEqual(bullet["signal"], "no", f"Bullet merged '- {label}\\n- {ans}' got {bullet}")
                table_cell = read_sponsorship_wording("Software Engineer", f"<table><tr><td>{label}</td><td>{ans}</td></tr></table>")
                self.assertEqual(table_cell["signal"], "no", f"Table cell merged '{label} | {ans}' got {table_cell}")
                heading_para = read_sponsorship_wording("Software Engineer", f"<h3>{label}</h3><p>{ans}</p>")
                self.assertEqual(heading_para["signal"], "no", f"Heading+p merged '{label} / {ans}' got {heading_para}")
                for sep in (": ", " - ", " – ", " — "):
                    for tail in (
                        "",
                        " | London",
                        " / UK only",
                        " • Hybrid",
                        ")",
                        "\nLocation: London",
                        " Location: London",
                        " (UK applicants only)",
                        " for this role",
                    ):
                        text = f"({label}{sep}{ans})" if tail == ")" else f"{label}{sep}{ans}{tail}"
                        res = read_sponsorship_wording("Software Engineer", text)
                        self.assertNotEqual(res["signal"], "yes", f"KV refusal '{text}' MUST NEVER return 'yes'")

        for unrec in (
            "Visa sponsorship available - No arbitrary unknown wording here",
            "Visa sponsorship available – No Salary £30,000",
            "Visa sponsorship available — No UK work permits",
            "Visa sponsorship available - No-longer available",
            "Visa sponsorship available - No-UK only",
            "Visa sponsorship available - No-Right to work required",
            "Visa sponsorship available - No-one will be sponsored",
            "Visa sponsorship available - no-go",
            "Visa sponsorship available - no-way",
        ):
            self.assertNotEqual(read_sponsorship_wording("Software Engineer", unrec)["signal"], "yes")

        # Lead-in newline INV-A: Unfortunately/Regrettably/Sadly + no + free-text tails on next line MUST return "no"
        for label in ("Visa sponsorship available", "Visa sponsorship"):
            for lead in ("Unfortunately, no", "Unfortunately no", "Regrettably, no", "Sadly no"):
                for tail in (". You will need a British passport.", ", British citizens only", ". Location: London"):
                    text = f"{label}\n{lead}{tail}"
                    res = read_sponsorship_wording("Software Engineer", text)
                    self.assertEqual(res["signal"], "no", f"Lead-in newline refusal '{text}' got {res}")

        # Combinatoric multi-tail INV-A: role x time x reason combinations MUST return "no" across newline, bullet, <td>, <h3><p>, colon & dash
        multi_tail_heads = [
            "Not available",
            "Not currently available",
            "Cannot be offered",
            "Will not be provided",
            "Is not available",
            "No longer available",
            "Unavailable",
            "Unable to offer",
            "Unfortunately we cannot offer",
        ]
        multi_tails = [
            "for this role at this time",
            "at this time for this role",
            "for this fixed-term post",
            "right now",
            "under any circumstances",
            "for this role due to salary threshold",
            "for this role because of funding",
            "for this role to overseas applicants",
            "to non-UK residents at this time",
            "to applicants outside the UK",
            "by the Trust for this role",
        ]
        for head in multi_tail_heads:
            for tail in multi_tails:
                ans = f"{head} {tail}"
                for layout, text in (
                    ("newline", f"Visa sponsorship available\n{ans}"),
                    ("bullet", f"- Visa sponsorship available\n- {ans}"),
                    ("td", f"<table><tr><td>Visa sponsorship available</td><td>{ans}</td></tr></table>"),
                    ("h3p", f"<h3>Visa sponsorship available</h3><p>{ans}</p>"),
                    ("colon", f"Visa sponsorship available: {ans}"),
                    ("dash", f"Visa sponsorship available - {ans}"),
                ):
                    res = read_sponsorship_wording("Software Engineer", text)
                    self.assertEqual(res["signal"], "no", f"INV-A multi-tail [{layout}] '{text}' got {res}")

        for ans in (
            "Cannot be provided for this role as it is below the salary threshold",
            "Cannot be offered as this role is fixed-term",
            "Cannot be offered for this fixed-term post",
            "Will not be provided under any circumstances",
            "Is not available as the salary is below the threshold",
        ):
            for layout, text in (
                ("newline", f"Visa sponsorship available\n{ans}"),
                ("td", f"<table><tr><td>Visa sponsorship available</td><td>{ans}</td></tr></table>"),
                ("p", f"<p>Visa sponsorship available</p><p>{ans}</p>"),
                ("br", f"Visa sponsorship available<br>{ans}"),
                ("colon", f"Visa sponsorship available: {ans}"),
                ("dash", f"Visa sponsorship available - {ans}"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"INV-A open-reason [{layout}] '{text}' got {res}")
            bul_res = read_sponsorship_wording("Software Engineer", f"- Visa sponsorship available\n- {ans}")
            self.assertNotEqual(bul_res["signal"], "yes", f"INV-A bullet fail-safe '{ans}' must NEVER return 'yes'")

        for no_num in (
            "No. 1 care assistant post",
            "No. 3 care staff needed",
            "No. 1 UK driving licence required",
            "No. 1 place available",
            "No.1 unfamiliar brand",
        ):
            for layout, text in (
                ("dash", f"Visa sponsorship available - {no_num}"),
                ("newline", f"Visa sponsorship available\n{no_num}"),
                ("bullet", f"- Visa sponsorship available\n- {no_num}"),
                ("td", f"<table><tr><td>Visa sponsorship available</td><td>{no_num}</td></tr></table>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "none", f"Tri-state No.<N> [{layout}] '{text}' got {res}")

        # INV-B: Combinatoric positive reassurance, benefit, and unrelated policy lines MUST stay "yes" across layouts
        positive_next_lines = [
            "No. of vacancies: 4",
            "No. of posts: 2",
            "No. of positions: 3",
            "No. of hours: 37.5",
            "No. Vacancies: 4",
            "No. Positions: 2",
            "No. required: 3",
            "No. employees: 200",
            "No visa needed to apply, right to work checks after offer",
            "No visa needed, UK applicants and international applicants welcome",
            "No visa needed. Right to work is not required.",
            "No visa experience required. British passport holders welcome.",
            "No.1 rated care provider",
            "No. 1 employer in the UK",
            "No.1 day nursery group",
            "No. 2 employer in the UK",
            "No. 100 in the Sunday Times",
            "No.1 housebuilder",
            "No.1 recruitment agency",
            "No.1 private healthcare provider",
            "No.1 in Europe",
            "No work on weekends",
            "No longer than 30 minutes commute",
            "No weekends: Monday to Friday only",
            "No Weekends: Monday to Friday only",
            "No uniform required: smart casual",
            "No Uniform required: smart casual",
            "No night shifts: days only",
            "No Night Shifts: days only",
            "No driving licence needed: public transport nearby",
            "No Driving Licence needed: public transport nearby",
            "No experience required: full training",
            "No Experience Needed: Full Training Given",
            "No UK driving licence needed: public transport nearby",
            "No DBS fee: paid by employer",
            "No NHS experience required: full training",
            "No GCSEs required: full training",
            "No visa fees",
            "No sponsorship fees",
            "No-fee sponsorship",
            "Never worked in care: full training",
            "Not yet in the UK? We can help you relocate.",
            "Not currently in the UK? We can help you relocate.",
            "Not yet considered nursing? Full training.",
            "Not yet worked in care? Full training.",
            "Not yet offered a role? Apply now.",
            "Unfortunately not all applicants will receive a response",
            "Unable to offer this role remotely.",
            "Unable to offer this role on a part-time basis.",
            "Unable to provide it remotely.",
            "Never a dull day",
            "Pension and 28 days holiday",
        ]
        for part in ("worked in", "considered", "provided", "offered", "experienced"):
            positive_next_lines.append(f"Never {part} care before? Full training given.")
        for lead in ("Unfortunately", "Sadly", "Regrettably"):
            for aux in ("we cannot", "we do not", "we cannot currently", "we do not currently"):
                for pred in (
                    "respond to all applicants",
                    "accept agency CVs",
                    "offer relocation",
                    "offer this role on a part-time basis",
                    "offer this role remotely",
                    "offer this role to agencies",
                    "offer parking on site",
                ):
                    positive_next_lines.append(f"{lead} {aux} {pred}.")
        for label in ("Visa sponsorship available", "Visa sponsorship provided"):
            for line in positive_next_lines:
                for layout, text in (
                    ("newline", f"{label}\n{line}"),
                    ("bullet", f"- {label}\n- {line}"),
                    ("li", f"<ul><li>{label}</li><li>{line}</li></ul>"),
                    ("td", f"<table><tr><td>{label}</td><td>{line}</td></tr></table>"),
                    ("h3p", f"<h3>{label}</h3><p>{line}</p>"),
                ):
                    res = read_sponsorship_wording("Software Engineer", text)
                    self.assertEqual(res["signal"], "yes", f"INV-B [{layout}] '{text}' must remain 'yes', got {res}")
            for sib_bullet in (
                "Not available on a part-time basis",
                "Not available for weekend work",
                "Not eligible for overtime",
                "Not possible to work remotely",
                "Unavailable for remote work",
                "No longer than 30 minutes commute",
            ):
                for layout, text in (
                    ("bullet", f"- {label}\n- {sib_bullet}"),
                    ("li", f"<ul><li>{label}</li><li>{sib_bullet}</li></ul>"),
                ):
                    res = read_sponsorship_wording("Software Engineer", text)
                    self.assertEqual(res["signal"], "yes", f"INV-B [{layout}] '{text}' must remain 'yes', got {res}")
            for no1 in (
                "No.1 rated care provider",
                "No. 1 employer in the UK",
                "No. of vacancies: 4",
                "No. of posts: 2",
                "No. of positions: 3",
                "No. of hours: 37.5",
                "No. Vacancies: 4",
                "No. Positions: 2",
            ):
                text = f"{label} - {no1}"
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"INV-B [dash] '{text}' must remain 'yes', got {res}")
            for unable_perk in (
                "unable to offer hybrid working",
                "unable to offer remote working",
                "Unable to provide accommodation",
            ):
                for layout, text in (
                    ("dash", f"{label} - {unable_perk}"),
                    ("colon", f"{label}: {unable_perk}"),
                    ("offer-dash", f"We offer visa sponsorship - {unable_perk}"),
                    ("bullet", f"- {label}\n- {unable_perk}"),
                ):
                    res = read_sponsorship_wording("Software Engineer", text)
                    self.assertEqual(res["signal"], "yes", f"INV-B [{layout}] '{text}' must remain 'yes', got {res}")

        # Rev 18 INV-B: Passive/full offers + no visa fees/needed + routine RTW wording MUST stay "yes" across same-line, <p> and <li>
        for s1, s2 in (
            ("Visa sponsorship is available with no visa fees.", "Right to work is required before your start date."),
            ("Visa sponsorship available, no visa fees.", "Current right to work not needed."),
            ("Full visa sponsorship provided, no visa fees.", "Existing right to work holders are also welcome."),
            ("Visa sponsorship is available, no visa needed to apply.", "Proof of right to work required on day one."),
            ("Visa sponsorship: Yes, no visa fees.", "Right to work required before start."),
        ):
            for layout, text in (
                ("same-line", f"{s1} {s2}"),
                ("p", f"<p>{s1}</p><p>{s2}</p>"),
                ("li", f"<ul><li>{s1}</li><li>{s2}</li></ul>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"Rev18 INV-B [{layout}] '{text}' got {res}")

        # Rev 18 INV-A: Compound sibling bullets & No. of vacancies + UK-only restriction MUST return "no"
        for text in (
            "Visa sponsorship available - No. of vacancies: 4 - UK applicants only",
            "Visa sponsorship available - No. of vacancies: 4. UK applicants only.",
            "Visa sponsorship available\nNo. of vacancies: 4\nUK applicants only",
            "<ul><li>Visa sponsorship available</li><li>No. of vacancies: 4</li><li>UK applicants only</li></ul>",
            "- Visa sponsorship available\n- Unable to offer hybrid working or visa sponsorship",
            "- Visa sponsorship available\n- Not available for hybrid working or visa sponsorship",
            "- Visa sponsorship available\n- Cannot offer remote working or sponsorship",
            "- Visa sponsorship available\n- We cannot offer this as we do not hold a licence",
            "- Visa sponsorship available\n- Cannot offer as we do not have budget",
            "- Visa sponsorship available\n- None of our roles are sponsored",
            "- Visa sponsorship available\n- No visa fees, UK applicants only",
        ):
            res = read_sponsorship_wording("Software Engineer", text)
            self.assertEqual(res["signal"], "no", f"Rev18 INV-A '{text}' got {res}")

        # Rev 19 INV-A: Explicit "No." followed by prose/fields MUST return "no" across colon, dash, newline, bullet & <td>
        for ans in (
            "No. Hours: 37.5",
            "No. Post does not meet the salary threshold.",
            "No. Role is fixed term",
            "No. Roles are not eligible",
            "No. Posts are fixed-term",
        ):
            for layout, text in (
                ("colon", f"Visa sponsorship available: {ans}"),
                ("dash", f"Visa sponsorship available - {ans}"),
                ("newline", f"Visa sponsorship available\n{ans}"),
                ("bullet", f"- Visa sponsorship available\n- {ans}"),
                ("td", f"<table><tr><td>Visa sponsorship available</td><td>{ans}</td></tr></table>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"Rev19 INV-A [{layout}] '{text}' got {res}")

        # Rev 19 INV-B: Applicant instructions & non-employer subjects + subjectless unrelated bullets MUST stay "yes"
        for text in (
            "We offer visa sponsorship. Please do not include salary expectations or sponsorship requirements in your CV.",
            "We offer visa sponsorship. Do not provide your passport or sponsorship documents at this stage.",
            "We offer visa sponsorship. Candidates are not eligible for bonus or sponsorship until probation",
            "Visa sponsorship available - No visa fees. This is a UK-based role only.",
            "We offer visa sponsorship. UK-based office only.",
            "- Visa sponsorship available\n- Cannot offer remote working",
            "- Visa sponsorship available\n- Cannot provide accommodation",
        ):
            res = read_sponsorship_wording("Software Engineer", text)
            self.assertEqual(res["signal"], "yes", f"Rev19 INV-B '{text}' got {res}")

        # Rev 20 INV-A: "No." followed by unit-bearing counts ("5 years", "2 days") MUST return "no" across dash, newline, bullet & <td>
        for ans in (
            "No. Required: 5 years experience",
            "No. Required 3 years experience",
            "No. Positions 2 days per week on site",
        ):
            for layout, text in (
                ("dash", f"Visa sponsorship available - {ans}"),
                ("newline", f"Visa sponsorship available\n{ans}"),
                ("bullet", f"- Visa sponsorship available\n- {ans}"),
                ("td", f"<table><tr><td>Visa sponsorship available</td><td>{ans}</td></tr></table>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"Rev20 INV-A [{layout}] '{text}' got {res}")

        # Rev 20 INV-B: Location/remote/travel/perks/negated/scoped-role "UK only" & unrelated sponsorship refusals MUST stay "yes"
        for text in (
            "Visa sponsorship: Yes\nLocation: Remote (UK only)",
            "<ul><li>Visa sponsorship provided</li><li>Remote - UK only</li></ul>",
            "We offer visa sponsorship. This is not a UK only role.",
            "We offer visa sponsorship. Applications are not limited to UK applicants only.",
            "We offer visa sponsorship. Travel is UK only.",
            "<ul><li>We offer visa sponsorship</li><li>Company car (UK only)</li></ul>",
            "We offer visa sponsorship. UK work permits required for overseas staff are paid for by us.",
            "We offer visa sponsorship. For SC-cleared roles you must be a British citizen.",
            "We offer visa sponsorship. We do not offer study leave or sponsorship for further study.",
            "We offer visa sponsorship. We do not provide loans or sponsorship for driving lessons.",
            "We offer visa sponsorship. This role does not include events or sponsorship work.",
            "Visa sponsorship available - No visa fees. Must have right to work before starting.",
        ):
            res = read_sponsorship_wording("Software Engineer", text)
            self.assertEqual(res["signal"], "yes", f"Rev20 INV-B '{text}' got {res}")

        # Rev 21 combinatoric cross-product matrix (restriction x trailing text x subject x layout)
        rev21_excl_core = (
            "UK applicants only",
            "British citizens only",
            "UK residents only",
            "You must be a UK citizen",
            "For this post UK applicants only",
            "For this role, you must be a UK citizen",
            "For all roles you must be a British citizen",
            "This is a UK only role",
            "UK only, sorry",
        )
        rev21_excl_tails = (
            ".",
            ", please do not apply from overseas.",
            " (not open to overseas candidates).",
            " (not negotiable).",
            " - we never sponsor.",
        )
        for lead in ("Visa sponsorship available - No visa fees.", "We offer visa sponsorship."):
            for core in rev21_excl_core:
                for tail in rev21_excl_tails:
                    s2 = f"{core}{tail}"
                    for layout, text in (
                        ("same-line", f"{lead} {s2}"),
                        ("p", f"<p>{lead}</p><p>{s2}</p>"),
                        ("li", f"<ul><li>{lead}</li><li>{s2}</li></ul>"),
                    ):
                        res = read_sponsorship_wording("Software Engineer", text)
                        self.assertEqual(res["signal"], "no", f"Rev21 matrix-NO [{layout}] '{text}' got {res}")

        rev21_non_applicant_subjects = (
            "Your referee must be a UK resident.",
            "Your guarantor must be a UK citizen.",
            "Relocation support is for UK residents only.",
            "The cycle to work scheme is for UK residents only.",
            "Company car (UK only).",
            "Travel is UK only.",
            "Location: Remote (UK only).",
            "No requirement that you must be a British citizen.",
            "Applications are not limited to UK applicants only.",
            "This is not a UK only role.",
            "For SC-cleared roles you must be a British citizen.",
            "We do not offer study leave or sponsorship for a degree.",
            "We do not offer study leave or sponsorship towards further study.",
            "We do not provide donations or sponsorship to local clubs.",
            "We do not offer tuition or sponsorship for PhD programmes.",
        )
        for s2 in rev21_non_applicant_subjects:
            for layout, text in (
                ("same-line", f"We offer visa sponsorship. {s2}"),
                ("p", f"<p>We offer visa sponsorship.</p><p>{s2}</p>"),
                ("li", f"<ul><li>We offer visa sponsorship.</li><li>{s2}</li></ul>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"Rev21 matrix-YES [{layout}] '{text}' got {res}")

        for rng in ("2-3", "2 - 3", "2–3"):
            ans = f"No. Required: {rng} years experience"
            for layout, text in (
                ("dash", f"Visa sponsorship available - {ans}"),
                ("newline", f"Visa sponsorship available\n{ans}"),
                ("bullet", f"- Visa sponsorship available\n- {ans}"),
                ("td", f"<table><tr><td>Visa sponsorship available</td><td>{ans}</td></tr></table>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"Rev21 range [{layout}] '{text}' got {res}")

        for ok_count in ("No. Employees: 15000", "No. Employees: 15,000", "No. Positions: 2 (London)"):
            for layout, text in (
                ("dash", f"Visa sponsorship available - {ok_count}"),
                ("newline", f"Visa sponsorship available\n{ok_count}"),
                ("bullet", f"- Visa sponsorship available\n- {ok_count}"),
                ("td", f"<table><tr><td>Visa sponsorship available</td><td>{ok_count}</td></tr></table>"),
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"Rev21 count [{layout}] '{text}' got {res}")

        # Rev 22: Ambiguous bare-label forms with deliberately unlisted openers MUST NEVER return "yes"
        for unlisted in (
            "FYI — UK applicants only.",
            "Note from HR: British citizens only.",
            "Under Home Office rules, UK residents only.",
            "Due to contract terms, UK passport holders only.",
            "Sorry, UK applicants only.",
            "Open to UK applicants only.",
            "Strictly UK applicants only.",
            "NB: UK applicants only.",
            "Successful candidates must be British citizens.",
            "For this vacancy, applicants must be UK citizens.",
            "Please note that you must be a UK citizen.",
            "For security reasons you must be a British citizen.",
            "UK only role.",
            "Role is UK only.",
            "UK candidates only.",
            "We can only accept UK applicants.",
            "A UK work permit is required.",
        ):
            for text in (
                f"Visa sponsorship available - No visa fees. {unlisted}",
                f"Visa sponsorship available\nNo. of vacancies: 4\n{unlisted}",
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertNotEqual(res["signal"], "yes", f"Rev22 unlisted-opener '{text}' MUST NEVER return 'yes'")

        for harmless in (
            "You must be a UK citizen or hold a valid visa.",
            "You must be a UK citizen or be eligible for sponsorship.",
            "You must be a UK citizen, have settled status or require sponsorship.",
            "Must be a UK resident or willing to relocate to the UK.",
            "UK applicants only need to provide proof of address.",
            "UK only, no overseas travel.",
            "This role is UK only, with no international travel.",
            "British passports required for travel are paid for by us.",
        ):
            for text in (
                f"We offer visa sponsorship. {harmless}",
                f"Visa sponsorship available - No visa fees. {harmless}",
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"Rev22 harmless '{text}' got {res}")

        for ans in (
            "No. Required: 2/3 years experience",
            "No. Required: 5 (five) years experience",
            "No. Required: 3 - years experience",
        ):
            for text in (
                f"Visa sponsorship available - {ans}",
                f"Visa sponsorship available\n{ans}",
                f"- Visa sponsorship available\n- {ans}",
                f"<table><tr><td>Visa sponsorship available</td><td>{ans}</td></tr></table>",
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"Rev22 clause-exp '{text}' got {res}")

        self.assertEqual(
            read_sponsorship_wording("Software Engineer", "Visa sponsorship available - No. Positions: 2\n- 28 days holiday")["signal"],
            "yes",
        )

        # Rev 23 (Claude R19 #1 + #5): UK-only refusals crossed with every harmless trigger word MUST return "no"
        rev23_trigger_tails = (
            "some travel required.",
            "no visas or sponsorship.",
            "we pay weekly.",
            "company car provided.",
            "no travel expenses paid.",
            "we do not cover travel expenses.",
            "no relocation support.",
            "cycle to work scheme available.",
            "your referee must be based in the UK.",
            "you only need to apply online.",
        )
        for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
            for tail in rev23_trigger_tails:
                text = f"{lead} UK applicants only — {tail}"
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"Rev23 trigger-crossed '{text}' got {res}")
            for extra_no in (
                "UK applicants only need apply.",
                "UK applicants only need to apply online.",
                "UK applicants only have to apply.",
                "Applicants must be British citizens or hold settled status.",
                "UK citizens only or hold indefinite leave to remain.",
                "For security reasons you must be a British citizen or hold SC clearance.",
                "Only UK applicants will be considered.",
                "Only British citizens may apply.",
                "Applicants must hold a British passport.",
                "Applicants must possess a valid UK passport.",
                "Restricted to UK nationals.",
                "Applicants must be British.",
                "Applicants need to be British citizens.",
                "This role is only open to UK applicants.",
                "UK citizens or settled status only.",
                "You must be a UK citizen on day one.",
                "You must be a British national before starting.",
            ):
                text = f"{lead} {extra_no}"
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "no", f"Rev24 refusal '{text}' got {res}")
            for extra_yes in (
                "Applicants must be UK citizens or eligible for sponsorship.",
                "Applicants must be UK residents or we can sponsor you.",
                "Applicants must be UK residents or require a visa.",
                "Applicants must hold a UK passport or be eligible for sponsorship.",
                "You must hold a UK work permit or we can sponsor you.",
                "You must be a UK resident by your start date.",
                "Applicants must be based in the UK by your start date.",
                "This role is not restricted to UK applicants.",
                "We are not limited to UK candidates.",
                "Your referees must be based in the UK.",
            ):
                text = f"{lead} {extra_yes}"
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"Rev24 alt/start-date/harmless '{text}' got {res}")
        for text in (
            "We offer visa sponsorship. Applicants must be based in the UK.",
            "We offer visa sponsorship. You must be based in the UK during your employment.",
            "We offer visa sponsorship. You must be based in the UK to start this role, but we will sponsor your visa.",
            "We offer visa sponsorship. Candidates must be based in the UK or eligible for a Skilled Worker visa.",
            "We can sponsor Skilled Worker visas for care workers already in the UK. Applicants must be based in the UK.",
        ):
            self.assertEqual(read_sponsorship_wording("Care Worker", text)["signal"], "yes", f"Rev24 explicit UK location '{text}'")
        for tail in (
            "Applicants must be based in the UK.",
            "Only applicants based in the UK will be considered.",
            "Only candidates with the right to work in the UK will be considered.",
            "This role is only open to UK applicants.",
            "Applicants must be British.",
            "Applicants need to be British citizens.",
            "UK citizens or settled status only.",
            "Remote - UK only, UK applicants only.",
            "We prefer UK-based candidates.",
            "Proof of British nationality is required.",
            "Right to work in the UK is expected.",
            "Candidates should be living in the UK.",
        ):
            for text in (
                f"Visa sponsorship available - No visa fees. {tail}",
                f"Visa sponsorship available\nNo. of vacancies: 4\n{tail}",
            ):
                self.assertNotEqual(
                    read_sponsorship_wording("Software Engineer", text)["signal"],
                    "yes",
                    f"Rev24 bare-label UK/RTW '{text}' MUST NEVER return 'yes'",
                )
        # Rev 25 (Claude R21 Blocking 1 & 2): general sponsorship-alt offers, negated escape guard & negated requirements
        for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
            for alt_yes in (
                "You must be a UK resident or we will sponsor your visa.",
                "You must be a UK resident or we can offer sponsorship.",
                "You must hold a UK passport, or we can sponsor your visa.",
                "You must be a UK citizen unless you need sponsorship.",
                "You must be a UK citizen or we will arrange a Skilled Worker visa.",
                "UK residents only for the relocation bonus.",
            ):
                self.assertEqual(read_sponsorship_wording("Software Engineer", f"{lead} {alt_yes}")["signal"], "yes")
            for neg_esc in (
                "UK citizens only, not open to those who have a visa or require sponsorship.",
                "UK applicants only — those who require sponsorship need not apply.",
                "Applicants must be UK citizens or eligible for sponsorship; UK applicants only.",
                "You must be a UK resident by your start date; UK citizens only.",
                "Applicants from the UK only.",
                "Only UK applicants welcome.",
                "British citizenship required.",
            ):
                self.assertEqual(read_sponsorship_wording("Software Engineer", f"{lead} {neg_esc}")["signal"], "no")
        for neg_req in (
            "You do not need to be a UK citizen.",
            "You do not need to be British.",
            "There is no need to be British.",
            "You do not need to have a UK passport.",
            "This role is not only open to UK applicants.",
            "You do not need to already have the right to work in the UK.",
            "You don't have to be British.",
            "Applicants need not hold a British passport.",
        ):
            for text in (
                f"Visa sponsorship available - No visa fees. {neg_req}",
                f"Visa sponsorship available\nNo visa fees\n{neg_req}",
                f"<ul><li>Visa sponsorship available</li><li>No visa fees</li><li>{neg_req}</li></ul>",
            ):
                self.assertEqual(read_sponsorship_wording("Software Engineer", text)["signal"], "yes", f"Rev25 neg_req '{text}'")
        for harmless_uk in (
            "Visa sponsorship available - No visa fees. We are a leading UK care provider.",
            "Visa sponsorship available - No visa fees. UK driving licence required.",
        ):
            self.assertEqual(read_sponsorship_wording("Care Worker", harmless_uk)["signal"], "yes")
        # Rev 26 (Claude R22 Blocking 1 & 2 + Idea Board VETO)
        for tail in (
            "You do not need to have care experience, but you must have the right to work in the UK.",
            "You do not need to have experience but must be a UK citizen.",
            "You do not need to have a degree, but you must be a British citizen.",
            "You do not need to be a nurse but you must already have the right to work in the UK.",
            "You do not need to have a degree, however you must be a British citizen.",
            "You do not need to be British — UK applicants only.",
        ):
            for text in (
                f"Visa sponsorship available - No visa fees. {tail}",
                f"Visa sponsorship available\nNo. of vacancies: 4\n{tail}",
                f"<ul><li>Visa sponsorship available</li><li>No. of vacancies: 4</li><li>{tail}</li></ul>",
            ):
                self.assertEqual(read_sponsorship_wording("Care Worker", text)["signal"], "no", f"Rev26 '{text}'")
        for alt_none in (
            "You must be a UK citizen or hold a Skilled Worker visa.",
            "You must be a UK citizen or have a work visa.",
            "You must be a UK citizen or need us to sponsor you.",
            "You must be a UK citizen or be sponsored by us.",
        ):
            self.assertNotEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship. {alt_none}")["signal"], "no")
        for alt_yes in (
            "You must be a UK resident, otherwise we will sponsor your visa.",
            "You must be a UK citizen or eligible for sponsorship (no visa fees).",
            "You must be a UK citizen, or we can sponsor your visa with no visa fees.",
            "UK citizens only for the SC-cleared team.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship. {alt_yes}")["signal"], "yes")
        for neg_no in (
            "UK citizens only (no visa fees).",
            "UK citizens only and nobody on a visa or eligible for sponsorship.",
            "UK applicants only, excluding anyone needing a visa or eligible for sponsorship.",
            "Only UK applicants are welcome.",
            "UK residents only for the relocation bonus, not open to overseas applicants.",
            "Company car (UK only) — applicants must be British.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship. {neg_no}")["signal"], "no")
        self.assertEqual(
            read_sponsorship_wording("Care Worker", "Visa sponsorship available - No visa fees. UK driving licence required and candidates must be based in the UK.")["signal"],
            "none",
        )
        # Rev 27 (Claude R23 Blocking 1 & 2 + Idea Board Rev 26)
        for rtw in (
            "Before you start, you must have the right to work in the UK.",
            "By your start date, you must have the right to work in the UK.",
            "On day one, you must have the right to work in the UK.",
            "As with all UK employers, you must have the right to work in the UK.",
            "You do not need a degree but you must have the right to work in the UK.",
            "Once your visa is granted, you must have the right to work in the UK.",
            "You must have the right to work in the UK.",
        ):
            for text in (
                f"We offer visa sponsorship. {rtw}",
                f"<p>We offer visa sponsorship.</p><p>{rtw}</p>",
                f"<ul><li>We offer visa sponsorship.</li><li>{rtw}</li></ul>",
            ):
                self.assertEqual(read_sponsorship_wording("Software Engineer", text)["signal"], "yes", f"Rev27 RTW '{text}'")
        for unrel in (
            "You must be a UK resident or we will sponsor your visa, but we cannot offer relocation.",
            "You must be a UK resident or we will sponsor your visa (we do not offer relocation).",
            "You must be a UK resident or eligible for sponsorship, agencies need not apply.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship. {unrel}")["signal"], "yes")
        self.assertEqual(
            read_sponsorship_wording("Care Worker", "Visa sponsorship available - No visa fees. You do not need to have a UK driving licence; existing right to work is required.")["signal"],
            "no",
        )
        for no_yes in (
            "Visa sponsorship available - No visa fees. You do not need to have a UK driving licence, but you must already have settled status.",
            "Visa sponsorship available - No visa fees. You do not need to have a UK degree, but you must have settled status.",
            "Visa sponsorship available - No visa fees. You do not need to have a UK degree and candidates must be based in the UK.",
        ):
            self.assertNotEqual(read_sponsorship_wording("Care Worker", no_yes)["signal"], "yes")
        # Rev 28 (Claude R24 Blocking 1 & 2 + Non-blocking + Idea Board Rev 27 VETO)
        for ok_text in (
            "We offer visa sponsorship. London office, not open to overseas remote working.",
            "We offer visa sponsorship. This is a hybrid role, not open to overseas working.",
            "We offer visa sponsorship. Remote working is within the UK, not open to international remote work.",
            "We offer visa sponsorship. UK-based role, not open to international travel or assignments.",
            "We offer visa sponsorship. UK applicants only need to provide proof of address, but all applicants must have the right to work in the UK.",
            "We offer visa sponsorship. This role is UK only, with no international travel, but you must have the right to work in the UK.",
            "Visa sponsorship available - No visa fees. By the start date, you must have the right to work in the UK.",
            "Visa sponsorship available - No visa fees. Before joining, you must have the right to work in the UK.",
            "We offer visa sponsorship. Must be a UK resident for tax purposes.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", ok_text)["signal"], "yes", f"Rev28 OK '{ok_text}'")
        for no_text in (
            "We offer visa sponsorship. London office, not open to overseas applicants.",
            "We offer visa sponsorship. London office, not open to overseas.",
            "We offer visa sponsorship. This role is UK only, with no international travel, but you must be a UK citizen.",
            "Visa sponsorship available - No visa fees. This role is UK only, with no international travel, but you must have the right to work in the UK.",
            "We offer visa sponsorship. You must be a UK resident or we will sponsor you, but overseas candidates cannot apply.",
            "We offer visa sponsorship. UK citizens only, candidates requiring a visa cannot apply.",
            "We offer visa sponsorship. British citizens only, we cannot accept visa holders.",
            "We offer visa sponsorship. You must be a UK resident or we will sponsor you, but applicants from outside the UK are not eligible.",
            "We offer visa sponsorship. You must be a UK resident or we will sponsor you; overseas, need not apply.",
            "We offer visa sponsorship. You must be a UK resident or we will sponsor you, but international candidates will not be considered.",
            "We offer visa sponsorship. Great team (UK citizens only).",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", no_text)["signal"], "no", f"Rev28 NO '{no_text}'")
        # Rev 29 (Claude R25 Blocking 1 & 2 + Non-blocking 1 & 2)
        rev29_named_perks = (
            "Relocation support",
            "Cycle to work scheme",
            "Private healthcare",
            "Season ticket loan",
            "Dental cover",
            "Gym membership",
            "Electric vehicle scheme",
            "Company car",
        )
        rev29_unlisted_perks = ("Perkbox", "Blue Light Card", "Wellhub", "Octopus EV")
        rev29_puncts = (
            lambda p: f"{p} (UK residents only)",
            lambda p: f"{p} - UK residents only",
            lambda p: f"{p}: UK residents only",
            lambda p: f"{p}, UK residents only",
        )
        rev29_layouts = (
            lambda line: f"We offer visa sponsorship. {line}.",
            lambda line: f"<p>We offer visa sponsorship.</p><p>{line}.</p>",
            lambda line: f"<ul><li>Visa sponsorship provided</li><li>{line}</li><li>Pension</li></ul>",
        )
        for perk in rev29_named_perks:
            for fmt in rev29_puncts:
                line = fmt(perk)
                for lay in rev29_layouts:
                    text = lay(line)
                    self.assertEqual(read_sponsorship_wording("Software Engineer", text)["signal"], "yes", f"Rev29 named-perk '{text}'")
        for perk in rev29_unlisted_perks:
            for fmt in rev29_puncts:
                line = fmt(perk)
                for lay in rev29_layouts:
                    text = lay(line)
                    self.assertEqual(read_sponsorship_wording("Software Engineer", text)["signal"], "none", f"Rev29 unlisted-perk '{text}'")
            self.assertEqual(
                read_sponsorship_wording("Software Engineer", f"Visa sponsorship available - No visa fees. {perk} (UK residents only).")["signal"],
                "none",
                f"Rev29 bare-label unlisted-perk '{perk}'",
            )
        for ok_r29 in (
            "We offer visa sponsorship. London office, not open to overseas remote workers.",
            "We offer visa sponsorship. Hybrid working, not open to overseas contractors.",
            "We offer visa sponsorship. London office, not open to overseas agencies.",
            "We offer visa sponsorship. London office, not open to overseas home working.",
            "We offer visa sponsorship. London office, not open to international secondments.",
            "We offer visa sponsorship. If you do not need sponsorship, you must hold a UK passport or settled status.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", ok_r29)["signal"], "yes", f"Rev29 OK '{ok_r29}'")
        for no_r29 in (
            "We offer visa sponsorship. Company car (UK only) — UK applicants only.",
            "We offer visa sponsorship. Relocation support (UK residents only) — UK applicants only.",
            "We offer visa sponsorship. London office, UK residents only.",
            "We offer visa sponsorship. This role - UK residents only.",
            "We offer visa sponsorship. London office, not open to overseas work permit holders.",
            "We offer visa sponsorship. London office, not open to overseas working visa holders.",
            "We offer visa sponsorship. Not open to overseas students.",
            "We offer visa sponsorship. Not open to overseas graduates.",
            "We offer visa sponsorship. This role is not open to overseas applicants.",
            "We offer visa sponsorship. We only accept applications from UK citizens.",
            "We offer visa sponsorship. Applicants must be UK or Irish citizens.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", no_r29)["signal"], "no", f"Rev29 NO '{no_r29}'")
        # Rev 30 (Claude R26 Blocking 1-4 + Board Idea/Marketing/Cost)
        for noun in (
            "workers", "nurses", "doctors", "teachers", "carers", "engineers",
            "professionals", "staff", "employees", "jobseekers", "recruits",
            "postgraduates", "remote candidates", "sponsorship",
        ):
            for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
                for frame in (
                    f"London office, not open to overseas {noun}.",
                    f"This role is not open to overseas {noun}.",
                    f"Not open to international {noun}.",
                ):
                    self.assertEqual(
                        read_sponsorship_wording("Software Engineer", f"{lead} {frame}")["signal"],
                        "no",
                        f"Rev30 B1 '{lead} {frame}'",
                    )
        for unlisted_noun in ("podiatrists", "bakers", "florists", "glaziers", "locksmiths", "cartographers"):
            for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
                self.assertEqual(
                    read_sponsorship_wording("Software Engineer", f"{lead} London office, not open to overseas {unlisted_noun}.")["signal"],
                    "none",
                    f"Rev30 B1 unlisted '{unlisted_noun}'",
                )
        for perk in (
            "Employee assistance programme", "Team lunches", "Staff shop", "Office snacks",
            "Post-probation bonus", "Visa cashback card", "Staff wellbeing hub", "Team away days",
        ):
            for fmt in rev29_puncts:
                for lay in rev29_layouts:
                    text = lay(fmt(perk))
                    self.assertNotEqual(
                        read_sponsorship_wording("Software Engineer", text)["signal"],
                        "no",
                        f"Rev30 B2 tricky unlisted perk '{text}'",
                    )
        rev30_group_quals = (
            lambda p: f"{p} (UK residents only)",
            lambda p: f"{p} (UK applicants only)",
            lambda p: f"{p} (UK or Irish residents only)",
            lambda p: f"{p} (only UK residents)",
            lambda p: f"{p} - UK or Irish applicants only",
        )
        for perk in rev29_named_perks:
            for fmt in rev30_group_quals:
                for lay in rev29_layouts:
                    text = lay(fmt(perk))
                    self.assertEqual(
                        read_sponsorship_wording("Software Engineer", text)["signal"],
                        "yes",
                        f"Rev30 B2 named perk '{text}'",
                    )
        for prog_no in (
            "Graduate scheme (UK residents only).",
            "Our graduate scheme — UK residents only.",
            "Apprenticeship scheme (UK residents only).",
            "Training scheme (UK residents only).",
            "Management trainee scheme: UK residents only.",
            "Internship scheme, UK residents only.",
            "Rotation scheme (UK residents only).",
            "Maternity cover (UK residents only).",
            "Permanent cover (UK residents only).",
            "Cover letter (UK residents only).",
            "Relocation support (UK residents only), we only hire UK citizens.",
            "Cycle to work scheme (UK residents only) and we only accept UK citizens.",
            "If you do not require sponsorship please apply, UK applicants only.",
            "If you do not need sponsorship, UK citizens only.",
            "If you do not need sponsorship, you must hold a UK passport, UK applicants only.",
            "Must be a UK or Irish passport holder.",
            "London - UK residents only.",
            "Remote, UK residents only.",
        ):
            for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
                self.assertEqual(
                    read_sponsorship_wording("Software Engineer", f"{lead} {prog_no}")["signal"],
                    "no",
                    f"Rev30 prog/cond/tail '{lead} {prog_no}'",
                )
        for title in ("Insurance broker", "Pension administrator", "Loan officer", "Equipment technician", "Health cover advisor", "Bonus analyst"):
            for fmt in rev29_puncts:
                for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
                    self.assertEqual(
                        read_sponsorship_wording("Software Engineer", f"{lead} {fmt(title)}.")["signal"],
                        "no",
                        f"Rev30 B4 title '{lead} {fmt(title)}.'",
                    )
        for unlisted_title in ("Pension trustee", "Dental hygienist", "Insurance adjuster", "Company car valet", "Relocation mover"):
            for lead in ("We offer visa sponsorship.", "Visa sponsorship available - No visa fees."):
                self.assertNotEqual(
                    read_sponsorship_wording("Software Engineer", f"{lead} {unlisted_title} - UK residents only.")["signal"],
                    "yes",
                    f"Rev30 B4 unlisted title '{unlisted_title}'",
                )
        # Rev 31 (Claude R27 Blocking 1 & 2 + Idea/Marketing conditions) end-to-end verdict checks
        care_in_uk = evaluate_sponsorship_verdict({
            "title": "Senior Care Worker",
            "company": "Care UK",
            "salary_min": 28000,
            "salary_max": 30000,
            "sponsor_routes": "Skilled Worker",
            "description": "We can sponsor Skilled Worker visas for care workers already in the UK. This role is not open to overseas applicants.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(care_in_uk["verdict"], "confirmed")
        self.assertTrue(care_in_uk["in_uk_only"])

        care_in_uk_citizens = evaluate_sponsorship_verdict({
            "title": "Senior Care Worker",
            "company": "Care UK",
            "salary_min": 28000,
            "salary_max": 30000,
            "sponsor_routes": "Skilled Worker",
            "description": "We can sponsor Skilled Worker visas for care workers already in the UK. UK citizens only.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(care_in_uk_citizens["verdict"], "ruled_out")

        swe_switch = evaluate_sponsorship_verdict({
            "title": "Software Engineer",
            "company": "Acme Tech",
            "salary_min": 55000,
            "salary_max": 65000,
            "sponsor_routes": "Skilled Worker",
            "description": "We offer visa sponsorship to applicants switching from a Student visa. Not open to overseas applicants.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(swe_switch["verdict"], "confirmed")
        self.assertFalse(swe_switch["in_uk_only"])
        self.assertTrue(swe_switch["in_uk_switch_only"])
        self.assertTrue(
            any("In-UK applicants only: this advert states sponsorship is for candidates already in the UK" in r for r in swe_switch["verdict_reasons"])
        )

        # Rev 32 end-to-end regressions (Idea AC2/AC3 + Marketing #2 + Auditor BLK-1/3/4/5)
        for label, title, desc in (
            ("team-already-in-uk", "Software Engineer", "We offer visa sponsorship as our team is already in the UK. UK residents only."),
            ("care-grad-visa-excl", "Senior Care Worker", "We can sponsor Skilled Worker visas for care workers already in the UK. Not open to overseas applicants or Graduate visa holders."),
            ("switch-s2-british-passport", "Software Engineer", "We offer visa sponsorship to applicants switching from a Student visa. UK-based applicants only. British passport holders only."),
            ("uk-slash-irish-passport", "Software Engineer", "We offer visa sponsorship. UK/Irish passport holder required."),
            ("same-sentence-overseas", "Software Engineer", "We offer visa sponsorship, however overseas applicants need not apply."),
            ("html5-quest-entity", "Software Engineer", "Do you offer visa sponsorship&quest; No."),
            ("rev33-unlinked-employees", "Software Engineer", "Join 500 employees based in the UK — we offer Skilled Worker visa sponsorship. UK residents only."),
            ("rev33-paren-restricted", "Software Engineer", "We offer visa sponsorship\n(Restricted to UK citizens)"),
            ("rev33-3sent-in-uk-passport", "Software Engineer", "We offer visa sponsorship to applicants switching from a Student visa. Not open to overseas applicants. UK residents only. British passport holders only."),
            ("rev33-uk-amp-irish", "Software Engineer", "We offer visa sponsorship. UK & Irish citizens only."),
            ("rev34-br-not-open-overseas", "Software Engineer", "<p>We offer visa sponsorship<br>Not open to overseas applicants.</p>"),
            ("rev34-for-uk-citizens", "Software Engineer", "We offer visa sponsorship for UK citizens only."),
            ("rev34-multi-offer-first-tail", "Software Engineer", "We offer visa sponsorship, UK citizens only; we also sponsor Tier 2 transfers."),
            ("rev34-care-for-people-in-uk", "Software Engineer", "We provide care for people living in the UK and offer visa sponsorship. Not open to overseas applicants."),
            ("rev34-reversed-in-uk-and-overseas", "Software Engineer", "We offer visa sponsorship for candidates already in the UK and overseas applicants. Not open to overseas applicants."),
            ("rev34-standalone-paren-strictly", "Software Engineer", "We offer visa sponsorship.\n(Strictly UK citizens only)"),
            ("rev34-irish-or-uk", "Software Engineer", "We offer visa sponsorship. Irish or UK citizens only."),
            ("rev34-must-be-irish", "Software Engineer", "We offer visa sponsorship. Applicants must be Irish."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": title,
                "company": "Acme UK",
                "salary_min": 55000,
                "salary_max": 65000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev32/33/34 [{label}] got {v}")

        for label, desc in (
            ("overseas-and-in-uk", "We offer visa sponsorship for overseas applicants and candidates already in the UK."),
            ("bare-switcher-no-excl", "We offer visa sponsorship to applicants switching from a Student visa."),
            ("concessive-lead", "Although most roles are not open to overseas applicants, we offer full visa sponsorship for this role."),
            ("rev34-relocation-perk-paren", "We offer visa sponsorship and relocation support (UK residents only)."),
            ("rev34-location-remote-paren", "We offer visa sponsorship — Location: Remote (UK only)."),
            ("rev34-including-overseas-relocators", "We offer visa sponsorship to candidates already in the UK, including overseas relocators."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev33/34 [{label}] got {v}")
            self.assertFalse(v["in_uk_switch_only"], f"Rev33/34 [{label}] must not overclaim in_uk_switch_only")

        rev34_coord_switch = evaluate_sponsorship_verdict({
            "title": "Software Engineer",
            "company": "Acme UK",
            "salary_min": 60000,
            "salary_max": 70000,
            "sponsor_routes": "Skilled Worker",
            "description": "We offer visa sponsorship to applicants switching from a Student or Graduate visa. Not open to overseas applicants.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(rev34_coord_switch["verdict"], "confirmed")
        self.assertTrue(rev34_coord_switch["in_uk_switch_only"])

        # Rev 35 held-out combinatoric invariants (Claude Opus Blocker #1, #2, #3):
        # (A) Exclusion x condition (NMC/GMC/CBT/IELTS/PIN/HCPC) or perk/agency tail MUST NEVER return "no" / ruled_out
        cond_frames = [
            lambda cond: f"We offer Skilled Worker visa sponsorship. Overseas nurses {cond} will not be considered.",
            lambda cond: f"We offer Skilled Worker visa sponsorship. International nurses will not be considered {cond}.",
            lambda cond: f"We offer Skilled Worker visa sponsorship. We cannot consider overseas applicants {cond}.",
            lambda cond: f"We offer Skilled Worker visa sponsorship. Not open to overseas nurses {cond}.",
            lambda cond: f"We offer Skilled Worker visa sponsorship. Overseas doctors {cond} will not be shortlisted.",
        ]
        conditions = [
            "without NMC registration",
            "without an active NMC PIN",
            "without GMC registration",
            "without HCPC registration",
            "lacking IELTS/OET",
            "who do not hold NMC registration",
            "who have not passed the CBT",
        ]
        for make_desc in cond_frames:
            for cond in conditions:
                desc = make_desc(cond)
                if "will not be considered who" in desc:
                    continue
                w = read_sponsorship_wording("Band 5 Staff Nurse", desc)
                self.assertEqual(w["signal"], "yes", f"Rev35/36 conditional exclusion must stay 'yes': {desc!r} -> {w}")

        for perk_or_agency in (
            "International nurses will not be considered unless they have passed the CBT.",
            "Overseas doctors will not be shortlisted until they hold full GMC registration.",
            "Overseas candidates are not eligible for relocation support.",
            "Overseas applicants are not eligible for the welcome bonus.",
            "Overseas staff are not eligible for the cycle to work scheme.",
            "We do not employ overseas staff through agencies.",
            "We cannot hire overseas nurses via recruitment agencies.",
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Band 5 Staff Nurse",
                "company": "NHS Foundation Trust",
                "salary_min": 31000,
                "salary_max": 37000,
                "sponsor_routes": "Skilled Worker",
                "description": f"We offer Skilled Worker visa sponsorship for this role. {perk_or_agency}",
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev35 perk/agency/cond '{perk_or_agency}' got {v}")

        # (B) In-UK offer x varied job nouns & adjectives x overseas follow-up MUST NEVER return "no" / ruled_out
        in_uk_roles = (
            "senior care workers already in the UK",
            "experienced care workers already in the UK",
            "care assistants already in the UK",
            "night care assistants already in the UK",
            "support workers already in the UK",
            "healthcare assistants currently based in the UK",
            "staff already in the UK",
            "team leaders currently working in the UK",
            "care workers currently working in the UK",
            "registered nurses living in the UK",
            "Graduate visa holders already in the UK",
            "existing Skilled Worker visa holders in the UK",
            "Student and Graduate visa holders",
        )
        overseas_followups = (
            "Not open to overseas applicants.",
            "Overseas applicants need not apply.",
            "We cannot consider applicants from outside of the UK.",
            "We cannot sponsor overseas applicants.",
        )
        for role_phrase in in_uk_roles:
            for followup in overseas_followups:
                desc = f"We can sponsor Skilled Worker visas for {role_phrase}. {followup}"
                w = read_sponsorship_wording("Senior Care Worker", desc)
                self.assertEqual(w["signal"], "yes", f"Rev35 in-UK matrix must stay 'yes': {desc!r} -> {w}")
                self.assertTrue(w.get("in_uk_scoped"), f"Rev35 in-UK matrix must set in_uk_scoped=True: {desc!r}")

        for missed_refusal in (
            "We offer visa sponsorship, but only for UK citizens.",
            "We offer visa sponsorship. No overseas applicants.",
            "We offer visa sponsorship. No applications from overseas.",
            "We offer visa sponsorship. Not open to applicants outside of the UK.",
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": missed_refusal,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev35 refusal '{missed_refusal}' got {v}")

        # Rev 36 paired minimal-diff tests (Claude Opus R5 + Idea Board):
        for label, desc in (
            ("without-nmc", "We offer Skilled Worker visa sponsorship. Overseas applicants without NMC registration will not be considered."),
            ("with-no-nmc", "We offer Skilled Worker visa sponsorship. Overseas applicants with no NMC registration will not be considered."),
            ("pre-match-without", "We offer Skilled Worker visa sponsorship. Without NMC registration, overseas nurses will not be considered."),
            ("must-hold-or", "We offer Skilled Worker visa sponsorship. Overseas nurses must hold an NMC PIN or they will not be considered."),
            ("to-receive-bonus", "We offer Skilled Worker visa sponsorship. Overseas applicants are not eligible to receive the welcome bonus."),
            ("consider-for-reloc", "We offer Skilled Worker visa sponsorship. We cannot consider overseas candidates for relocation support."),
            ("who-red-list", "We offer Skilled Worker visa sponsorship. We do not recruit international nurses from countries on the WHO red list."),
            ("after-closing", "We offer Skilled Worker visa sponsorship. International applicants will not be considered after the closing date."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Band 5 Staff Nurse",
                "company": "NHS Foundation Trust",
                "salary_min": 31000,
                "salary_max": 37000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev36 paired-harmless [{label}] got {v}")

        for label, desc in (
            ("this-role", "We offer Skilled Worker visa sponsorship for this role. Overseas applicants are not eligible for this role."),
            ("this-band5-post", "We offer Skilled Worker visa sponsorship for this role. Overseas applicants are not eligible for this Band 5 post."),
            ("this-nursing-role", "We offer Skilled Worker visa sponsorship for this role. Overseas applicants will not be considered for this nursing role."),
            ("these-roles", "We offer Skilled Worker visa sponsorship for this role. Overseas applicants cannot be considered for these roles."),
            ("for-employment", "We offer Skilled Worker visa sponsorship for this role. Overseas applicants are not eligible for employment."),
            ("without-rtw", "We offer Skilled Worker visa sponsorship for this role. We cannot consider overseas applicants without the right to work in the UK."),
            ("except-british-passport", "We offer Skilled Worker visa sponsorship for this role. Not open to overseas applicants, except those with British passports."),
            ("grad-visa-subject-verb", "We offer Skilled Worker visa sponsorship. Graduate visa holders are not eligible for this role."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Band 5 Staff Nurse",
                "company": "NHS Foundation Trust",
                "salary_min": 31000,
                "salary_max": 37000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev36 paired-refusal [{label}] got {v}")

        for label, desc in (
            ("our-team", "We offer visa sponsorship for our team based in the UK. UK residents only."),
            ("our-growing-team", "We offer visa sponsorship for our growing team based in the UK. UK residents only."),
            ("our-london-office", "We offer visa sponsorship for our London office based in the UK. Not open to overseas applicants."),
            ("roles-based-in-uk", "We offer visa sponsorship for roles based in the UK. Not open to overseas applicants."),
            ("jobs-based-in-uk", "We offer visa sponsorship for jobs based in the UK. Overseas applicants need not apply."),
            ("join-our-team", "We offer visa sponsorship for engineers to join our team based in the UK. UK residents only."),
            ("joining-company", "We offer visa sponsorship for engineers joining a company based in the UK. Not open to overseas applicants."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev36 paired-location [{label}] got {v}")
            self.assertFalse(v["in_uk_switch_only"], f"Rev36 paired-location [{label}] must not set in_uk_switch_only")

        for label, desc in (
            ("unseen-chartered", "We offer Skilled Worker visa sponsorship. Overseas engineers without chartered status will not be considered."),
            ("unseen-transport-pass", "We offer Skilled Worker visa sponsorship. Overseas candidates are not eligible for the local transport pass."),
            ("unseen-pre-approved", "We offer Skilled Worker visa sponsorship. Unless pre-approved by the regional board, overseas applicants will not be considered."),
        ):
            w = read_sponsorship_wording("Software Engineer", desc)
            self.assertEqual(w["signal"], "none", f"Rev36 tri-state fail-safe [{label}] got {w}")
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "likely", f"Rev36 tri-state fail-safe [{label}] got {v}")

        only_to_in_uk = evaluate_sponsorship_verdict({
            "title": "Software Engineer",
            "company": "Acme UK",
            "salary_min": 60000,
            "salary_max": 70000,
            "sponsor_routes": "Skilled Worker",
            "description": "Sponsorship is available only to candidates already in the UK. Overseas applicants cannot be considered.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(only_to_in_uk["verdict"], "unlikely")
        self.assertIn("already in the UK", only_to_in_uk["verdict_reasons"][0])

        for label, desc in (
            ("who-are-in-uk", "We offer visa sponsorship to care workers who are in the UK. Not open to overseas applicants."),
            ("same-sent-but-cannot-sponsor", "We can sponsor Skilled Worker visas for care workers already in the UK, but we cannot sponsor overseas applicants."),
            ("time-qualified-at-this-time", "We can sponsor Skilled Worker visas for care workers already in the UK. We cannot sponsor overseas applicants at this time."),
            ("passive-not-available", "We can sponsor Skilled Worker visas for care workers already in the UK. Sponsorship is not available to overseas applicants."),
            ("passive-cannot-be-sponsored", "We can sponsor Skilled Worker visas for care workers already in the UK. Overseas applicants cannot be sponsored."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev36 in-UK [{label}] got {v}")
            self.assertTrue(v["in_uk_switch_only"], f"Rev36 in-UK [{label}] must set in_uk_switch_only=True")

        # Rev 37 paired subject-classification tests (Claude Opus B1 + Idea catches)
        for label, desc in (
            ("perk-next-sent", "We offer visa sponsorship to overseas applicants. Relocation support is not available to overseas applicants."),
            ("perk-same-sent", "We offer visa sponsorship, but relocation support is not available to overseas applicants."),
            ("perk-p-layout", "<p>We offer visa sponsorship for this role.</p><p>Relocation support is not available to overseas applicants.</p>"),
            ("perk-li-layout", "<li>Visa sponsorship provided</li><li>Relocation support is not available to overseas applicants</li>"),
            ("perk-welcome-bonus", "We offer visa sponsorship for this role. The welcome bonus is not available to overseas applicants."),
            ("perk-cycle-to-work", "We offer visa sponsorship for this role. The cycle to work scheme is not open to overseas applicants."),
            ("perk-part-time-student", "We offer visa sponsorship for this role. Part-time hours are not available to Student visa holders."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Band 5 Staff Nurse",
                "company": "NHS Foundation Trust",
                "salary_min": 31000,
                "salary_max": 37000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev37 perk-as-subject [{label}] got {v}")

        for label, desc in (
            ("unlisted-eap", "We offer visa sponsorship for this role. Our employee assistance programme is not available to overseas applicants."),
            ("other-roles", "We offer visa sponsorship for this role. Some of our other roles are not open to overseas applicants."),
            ("internships", "We offer visa sponsorship for this role. Summer internships are not open to overseas applicants."),
            ("interviews", "We offer visa sponsorship for this role. On-site interviews are not available to overseas applicants."),
        ):
            w = read_sponsorship_wording("Software Engineer", desc)
            self.assertEqual(w["signal"], "none", f"Rev37 other/unlisted subject [{label}] got {w}")
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "likely", f"Rev37 other/unlisted subject [{label}] got {v}")

        for label, desc in (
            ("role-next-sent", "We offer visa sponsorship. This role is not available to overseas applicants."),
            ("role-same-sent", "We offer visa sponsorship, but this role is not open to overseas applicants."),
            ("role-p-layout", "<p>We offer visa sponsorship.</p><p>This nursing post is not available to overseas applicants.</p>"),
            ("role-li-layout", "<li>Visa sponsorship provided</li><li>This vacancy is not open to overseas applicants</li>"),
            ("idea-compound-nmc-hired", "We offer Skilled Worker visa sponsorship. Without NMC registration, overseas nurses will not be considered; overseas applicants will not be hired."),
            ("idea-our-staff-uk", "We offer visa sponsorship for our staff based in the UK. UK residents only."),
            ("opus-from-overseas-for-role", "We offer visa sponsorship. We cannot consider applications from overseas for this role."),
            ("opus-no-overseas-please", "We offer visa sponsorship. No overseas applicants please."),
            ("opus-sorry-no-overseas", "We offer visa sponsorship. Sorry, no overseas applicants."),
            ("opus-only-considering-uk", "We offer visa sponsorship. We are only considering UK applicants."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev37 role/refusal [{label}] got {v}")

        for label, desc in (
            ("idea-do-not-currently-sponsor", "We can sponsor Skilled Worker visas for candidates already in the UK. We do not currently sponsor overseas applicants."),
            ("opus-home-office-rules", "We can sponsor Skilled Worker visas for care workers already in the UK. Due to Home Office rules we cannot sponsor overseas applicants."),
            ("opus-sorry-tail", "We can sponsor Skilled Worker visas for care workers already in the UK. We cannot sponsor overseas applicants, sorry."),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev37 in-UK [{label}] got {v}")
            self.assertTrue(v["in_uk_switch_only"], f"Rev37 in-UK [{label}] must set in_uk_switch_only=True")

        # Rev 38 + Rev 39 + Rev 40 connector x layout x word-order matrix (Claude Opus B1 & B2 + Idea Defects #1-#2)
        for perk in ("Relocation support", "A relocation package", "The welcome bonus", "The cycle to work scheme", "Hybrid working", "Remote working", "Working from home"):
            for conn in (
                f"{perk} is not available to overseas applicants",
                f"{perk} not available to overseas applicants",
                f"{perk} (not available to overseas applicants)",
                f"{perk} [not available to overseas applicants]",
                f"{perk}, not available to overseas applicants",
                f"{perk} - not available to overseas applicants",
                f"{perk} \u2013 not available to overseas applicants",
                f"{perk} &ndash; not available to overseas applicants",
                f"{perk} \u2014 not available to overseas applicants",
                f"{perk}; not available to overseas applicants",
                f"{perk}: not available to overseas applicants",
                f"{perk} | not available to overseas applicants",
                f"{perk} / not available to overseas applicants",
                f"{perk} \u2026 not available to overseas applicants",
                f"{perk} * not available to overseas applicants",
                f"{perk} \u2022 not available to overseas applicants",
                f"{perk} \u2013 unfortunately not available to overseas applicants",
                f"{perk} \u2013 sadly not available to overseas applicants",
                f"{perk} \u2013 currently not available to overseas applicants",
                f"{perk}, unfortunately not available to overseas applicants",
                f"{perk} is available, though not available to overseas applicants",
                f"{perk} is available, although not available to overseas applicants",
                f"{perk} is offered but is not available to overseas applicants",
                f"{perk} is offered but this is not available to overseas applicants",
                f"{perk} is offered; however, it is not available to overseas applicants",
                f"{perk} is only available to UK residents and not available to overseas applicants",
            ):
                for layout, desc in (
                    ("next-sent", f"We offer visa sponsorship for this role. {conn}."),
                    ("same-sent", f"We offer visa sponsorship and {conn[0].lower()}{conn[1:]}."),
                    ("li", f"<ul><li>Visa sponsorship provided</li><li>{conn}</li><li>Pension</li></ul>"),
                ):
                    w = read_sponsorship_wording("Software Engineer", desc)
                    self.assertEqual(w["signal"], "yes", f"Rev41 perk matrix [{layout}] {desc!r} -> {w}")

            for layout, desc in (
                ("br-plain", f"We offer visa sponsorship for this role. {perk}<br>Not available to overseas applicants."),
                ("nl-plain", f"We offer visa sponsorship for this role. {perk}\nNot available to overseas applicants."),
            ):
                w = read_sponsorship_wording("Software Engineer", desc)
                self.assertEqual(w["signal"], "none", f"Rev41 ambiguous plain line [{layout}] {desc!r} -> {w}")

            is_working_arr = "working" in perk.lower()
            for layout, desc, want in (
                ("h3", f"<p>We offer visa sponsorship.</p><h3>{perk}</h3><p>Not available to overseas applicants.</p>", "yes"),
                ("h3-adv", f"<p>We offer visa sponsorship.</p><h3>{perk}</h3><p>Unfortunately, not available to overseas applicants.</p>", "yes"),
                ("h3-anaph", f"<p>We offer visa sponsorship.</p><h3>{perk}</h3><p>This is not available to overseas applicants.</p>", "yes"),
                ("h3-inelig", f"<p>We offer visa sponsorship.</p><h3>{perk}</h3><p>Overseas applicants are not eligible.</p>", "none" if is_working_arr else "yes"),
                ("table", f"<table><tr><td>Visa sponsorship</td><td>Yes</td></tr><tr><td>{perk}</td><td>Not available to overseas applicants</td></tr></table>", "yes"),
                ("table-inelig", f"<table><tr><td>Visa sponsorship</td><td>Yes</td></tr><tr><td>{perk}</td><td>Overseas applicants are not eligible</td></tr></table>", "none" if is_working_arr else "yes"),
                ("p-colon", f"<p>We offer visa sponsorship.</p><p>{perk}:</p><p>Not available to overseas applicants.</p>", "yes"),
                ("dl", f"<dl><dt>Visa sponsorship</dt><dd>Yes</dd><dt>{perk}</dt><dd>Not available to overseas applicants</dd></dl>", "yes"),
            ):
                w = read_sponsorship_wording("Software Engineer", desc)
                self.assertEqual(w["signal"], want, f"Rev41 B2 perk layout [{layout}] {desc!r} -> {w}")

        for perk_verb in (
            "We offer visa sponsorship for this role. Relocation support: overseas applicants are not eligible.",
            "We offer visa sponsorship for this role. We offer a welcome bonus, but overseas applicants are not eligible.",
            "We offer visa sponsorship for this role. Relocation support: no overseas applicants.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", perk_verb)["signal"], "yes", f"Rev41 multi-verb perk {perk_verb!r}")

        for ambig_plain in (
            "Visa sponsorship provided\nPension\nNot open to overseas applicants",
            "<p>We offer visa sponsorship.</p><p>Pension</p><p>Not open to overseas applicants.</p>",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", ambig_plain)["signal"], "none", f"Rev41 ambiguous plain line {ambig_plain!r}")

        for wa_open in (
            "We offer visa sponsorship. Hybrid working \u2013 not open to overseas applicants.",
            "We offer visa sponsorship. Remote working, not open to overseas applicants.",
            "<p>We offer visa sponsorship.</p><h3>Hybrid working</h3><p>Not open to overseas applicants.</p>",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", wa_open)["signal"], "none", f"Rev40 working arrangement open {wa_open!r}")

        for perk_extra in (
            "We offer visa sponsorship for this role. Overseas applicants are not eligible for relocation support or the welcome bonus.",
            "We offer visa sponsorship. \u00a35,000 relocation support (not available to overseas applicants).",
            "We offer visa sponsorship, \u00a35,000 relocation support, not available to overseas applicants.",
            "We offer visa sponsorship. We offer relocation support but this is not available to overseas applicants.",
            "We offer visa sponsorship. Relocation support is offered, but it isn't available to overseas applicants.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", perk_extra)["signal"], "yes", f"Rev40 extra perk {perk_extra!r}")

        for other_subj in ("Our employee assistance programme", "Other roles", "Our other roles", "Our Glasgow roles", "The internship role"):
            copula = "are" if other_subj.lower().endswith("roles") else "is"
            anaph = "they are" if other_subj.lower().endswith("roles") else "it is"
            for conn in (
                f"{other_subj} {copula} not open to overseas applicants",
                f"{other_subj} not open to overseas applicants",
                f"{other_subj} (not open to overseas applicants)",
                f"{other_subj}, not open to overseas applicants",
                f"{other_subj} - not open to overseas applicants",
                f"{other_subj} \u2013 not open to overseas applicants",
                f"{other_subj} &ndash; not open to overseas applicants",
                f"{other_subj} \u2014 not open to overseas applicants",
                f"{other_subj}; not open to overseas applicants",
                f"{other_subj} | not open to overseas applicants",
                f"{other_subj} / not open to overseas applicants",
                f"{other_subj} \u2026 not open to overseas applicants",
                f"{other_subj} * not open to overseas applicants",
                f"{other_subj} \u2022 not open to overseas applicants",
                f"{other_subj} \u2013 unfortunately not open to overseas applicants",
                f"{other_subj}, unfortunately not open to overseas applicants",
                f"{other_subj} {copula} available locally, though not open to overseas applicants",
                f"{other_subj} {copula} available locally but {copula} not open to overseas applicants",
                f"{other_subj} {copula} available locally; however, {anaph} not open to overseas applicants",
                f"{other_subj} {copula} only available locally and not open to overseas applicants",
                f"{other_subj} cannot accept overseas applicants",
                f"For {other_subj[0].lower()}{other_subj[1:]}, overseas applicants will not be considered",
                f"{other_subj}: no overseas applicants",
                f"{other_subj}: overseas applicants are not eligible",
            ):
                for layout, desc in (
                    ("next-sent", f"We offer visa sponsorship for this role. {conn}."),
                    ("same-sent", f"We offer visa sponsorship and {conn[0].lower()}{conn[1:]}."),
                    ("li", f"<ul><li>Visa sponsorship provided</li><li>{conn}</li></ul>"),
                ):
                    w = read_sponsorship_wording("Software Engineer", desc)
                    self.assertEqual(w["signal"], "none", f"Rev41 other/unlisted matrix [{layout}] {desc!r} -> {w}")

            for layout, desc in (
                ("br-plain", f"We offer visa sponsorship for this role. {other_subj}<br>Not open to overseas applicants."),
                ("nl-plain", f"We offer visa sponsorship for this role. {other_subj}\nNot open to overseas applicants."),
                ("h3", f"<p>We offer visa sponsorship.</p><h3>{other_subj}</h3><p>Not open to overseas applicants.</p>"),
                ("table", f"<table><tr><td>Visa sponsorship</td><td>Yes</td></tr><tr><td>{other_subj}</td><td>Not open to overseas applicants</td></tr></table>"),
                ("p-colon", f"<p>We offer visa sponsorship.</p><p>{other_subj}:</p><p>Not open to overseas applicants.</p>"),
            ):
                w = read_sponsorship_wording("Software Engineer", desc)
                self.assertEqual(w["signal"], "none", f"Rev41 B2 other/unlisted layout [{layout}] {desc!r} -> {w}")

        for rev_other in (
            "We offer visa sponsorship for this role. Overseas applicants cannot be considered for our other roles.",
            "We offer visa sponsorship for this role. Overseas applicants cannot be considered for our Glasgow roles.",
            "We offer visa sponsorship for this role. International candidates will not be considered for the internship role.",
            "We offer visa sponsorship for this role. Our apprenticeship scheme cannot accept overseas applicants.",
            "We offer visa sponsorship for this role. Our US office is not accepting international applicants.",
            "We offer visa sponsorship for this role. Glasgow roles: no overseas applicants.",
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": rev_other,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "likely", f"Rev38 other-role reverse {rev_other!r} -> {v}")

        for label, desc in (
            ("london-office-comma", "We offer visa sponsorship. London office, not open to overseas applicants."),
            ("offer-paren-not-open", "We offer visa sponsorship (not open to overseas applicants)."),
            ("not-currently-open", "We offer visa sponsorship for this role. This role is not currently open to overseas applicants."),
            ("isnt-available", "We offer visa sponsorship for this role. This role isn't available to overseas applicants."),
            ("wont-be-open", "We offer visa sponsorship for this role. This role won't be open to overseas applicants."),
            ("no-overseas-and-agencies", "We offer visa sponsorship. No overseas applicants and no agencies."),
            ("comma-and-nmc-hired", "We offer Skilled Worker visa sponsorship. Without NMC registration, overseas nurses will not be considered, and overseas applicants will not be hired."),
            ("comma-and-perk-plus-role", "We offer visa sponsorship. Relocation support is not available to overseas applicants, and this role is not open to overseas applicants."),
            ("software-eng-role", "We offer visa sponsorship for this role. This Software Engineer role is not open to overseas applicants."),
            ("senior-swe-role", "We offer visa sponsorship for this role. This senior software engineer role is not available to overseas applicants."),
            ("role-in-london", "We offer visa sponsorship for this role. This role in London is not open to overseas applicants."),
            ("apps-for-this-role", "We offer visa sponsorship for this role. Applications for this role are not open to overseas applicants."),
            ("the-role-itself", "We offer visa sponsorship for this role. The role itself is not open to overseas applicants."),
            # Rev 39 controls (Claude Opus R8 B1 + non-blocking + Idea R38 VETO #1-#3)
            ("r39-this-role-emdash", "We offer visa sponsorship. This role \u2014 not open to overseas applicants."),
            ("r39-london-endash", "We offer visa sponsorship. London office \u2013 not open to overseas applicants."),
            ("r39-remote-but-not-open", "We offer visa sponsorship. This role is remote but not open to overseas applicants."),
            ("r39-perk-but-this-role", "We offer visa sponsorship. Relocation support is available, but this role is not open to overseas applicants."),
            ("r39-offer-emdash", "We offer visa sponsorship \u2014 not open to overseas applicants."),
            ("r39-offer-but-it", "We offer visa sponsorship but it is not available to overseas applicants."),
            ("r39-offer-semi-however-it", "We offer visa sponsorship; however, it is not available to overseas applicants."),
            ("r39-this-manchester-role", "We offer visa sponsorship for this role. This Manchester role is not open to overseas applicants."),
            ("r39-this-glasgow-role-rev", "We offer visa sponsorship for this role. We cannot accept overseas applicants for this Glasgow role."),
            ("r39-this-role-in-glasgow", "We offer visa sponsorship for this role. This role in Glasgow is not open to overseas applicants."),
            ("r39-this-edinburgh-role", "We offer visa sponsorship for this role. This Edinburgh role is not open to overseas applicants."),
            ("r39-our-vacancy", "We offer visa sponsorship. Our vacancy is not open to overseas applicants."),
            ("r39-meta-uk-based", "We offer visa sponsorship, UK based, not open to overseas applicants."),
            ("r39-meta-full-time", "We offer visa sponsorship, full-time, not open to overseas applicants."),
            ("r39-meta-salary", "We offer visa sponsorship, \u00a350,000, not open to overseas applicants."),
            ("r39-meta-ft-perm-role", "We offer visa sponsorship, full-time permanent role, not open to overseas applicants."),
            ("r39-agency-or", "We offer visa sponsorship. No overseas applicants or agencies."),
            ("r39-agency-third-parties", "We offer visa sponsorship. No overseas applicants and no third parties."),
            ("r39-agency-slash", "We offer visa sponsorship. No overseas applicants / agencies."),
            ("r39-agency-and", "We offer visa sponsorship. No overseas applicants and agencies."),
            ("r39-agency-comma-no", "We offer visa sponsorship. No overseas applicants, no agencies."),
            # Rev 40 controls (Claude Opus R9 B1/B2 controls + Idea R39 Defects #1 & #2)
            ("r40-this-role-noverb", "We offer visa sponsorship for this role. This role not open to overseas applicants."),
            ("r40-unfortunately-bare", "We offer visa sponsorship for this role. Unfortunately, not open to overseas applicants."),
            ("r40-h3-visa-sponsorship", "<p>We offer visa sponsorship.</p><h3>Visa sponsorship</h3><p>Not available to overseas applicants.</p>"),
            ("r40-p-colon-this-role", "<p>We offer visa sponsorship.</p><p>This role:</p><p>Not open to overseas applicants.</p>"),
            ("r40-p-direct-not-open", "<p>We offer visa sponsorship.</p><p>Not open to overseas applicants.</p>"),
            ("r40-agency-recruitment", "We offer visa sponsorship. No overseas applicants or recruitment agencies."),
            ("r40-agency-headhunters", "We offer visa sponsorship. No overseas applicants or headhunters."),
            ("r40-agency-recruitment-3p", "We offer visa sponsorship. No overseas applicants, recruitment agencies or third parties."),
            ("r40-meta-pa", "We offer visa sponsorship, \u00a350,000 p.a., not open to overseas applicants."),
            ("r40-meta-per-annum", "We offer visa sponsorship, \u00a350,000 per annum, not open to overseas applicants."),
            ("r40-meta-per-year", "We offer visa sponsorship, \u00a350,000 per year, not open to overseas applicants."),
            ("r40-meta-37-5-hours", "We offer visa sponsorship, 37.5 hours per week, not open to overseas applicants."),
            ("r40-meta-sheffield", "We offer visa sponsorship, Sheffield, not open to overseas applicants."),
            ("r40-for-this-role-in-glasgow", "We offer visa sponsorship for this role. We cannot accept overseas applicants for this role in Glasgow."),
            # Rev 41 controls (Claude Opus R10 B1 sibling bullets & eligibility headings, B2 controls, non-blocking, Design & Idea R40)
            ("r41-bullet-pension", "<ul><li>Visa sponsorship provided</li><li>Pension</li><li>Not open to overseas applicants</li></ul>"),
            ("r41-bullet-parking", "<ul><li>Visa sponsorship provided</li><li>Free parking</li><li>Not open to overseas applicants</li></ul>"),
            ("r41-bullet-car", "<ul><li>Visa sponsorship provided</li><li>Company car</li><li>Not open to overseas applicants</li></ul>"),
            ("r41-dash-bullet-pension", "- Visa sponsorship provided\n- Pension\n- Not open to overseas applicants"),
            ("r41-h3-who-can-apply", "<p>We offer visa sponsorship.</p><h3>Who can apply</h3><p>Not open to overseas applicants.</p>"),
            ("r41-h3-eligibility", "<p>We offer visa sponsorship.</p><h3>Eligibility</h3><p>Not open to overseas applicants.</p>"),
            ("r41-h3-requirements", "<p>We offer visa sponsorship.</p><h3>Requirements</h3><p>Not open to overseas applicants.</p>"),
            ("r41-h3-who-can-apply-inelig", "<p>We offer visa sponsorship.</p><h3>Who can apply</h3><p>Overseas applicants are not eligible.</p>"),
            ("r41-we-cannot-accept", "We offer visa sponsorship for this role. We cannot accept overseas applicants."),
            ("r41-this-role-cannot-accept", "We offer visa sponsorship for this role. This role cannot accept overseas applicants."),
            ("r41-for-this-role-not-considered", "We offer visa sponsorship for this role. For this role, overseas applicants will not be considered."),
            ("r41-bare-role", "We offer visa sponsorship. Role not open to overseas applicants."),
            ("r41-bare-vacancy", "We offer visa sponsorship. Vacancy not open to overseas applicants."),
            ("r41-bare-position", "We offer visa sponsorship. Position not open to overseas applicants."),
            ("r41-therefore", "We offer visa sponsorship. This vacancy is therefore not open to overseas applicants."),
            ("r41-also", "We offer visa sponsorship. Also not open to overseas applicants."),
            ("r41-regretfully", "We offer visa sponsorship. Regretfully not open to overseas applicants."),
            ("r41-no-overseas-london", "We offer visa sponsorship. No overseas applicants for this role in London."),
            ("r41-h3-50k-pa", "<p>We offer visa sponsorship.</p><h3>\u00a350,000 p.a.</h3><p>Not open to overseas applicants.</p>"),
            ("r41-p-50k-pa", "<p>We offer visa sponsorship.</p><p>\u00a350,000 p.a.</p><p>Not open to overseas applicants.</p>"),
            ("r41-td-50k-pa", "<table><tr><td>Visa sponsorship</td><td>Yes</td></tr><tr><td>\u00a350,000 p.a.</td><td>Not open to overseas applicants</td></tr></table>"),
            ("r41-recruitment-consultants", "We offer visa sponsorship. No overseas applicants or recruitment consultants."),
            ("r41-staffing-firms", "We offer visa sponsorship. No overseas applicants or staffing firms."),
            ("r41-executive-search-firms", "We offer visa sponsorship. No overseas applicants or executive search firms."),
            # Rev 42 controls (Claude Opus R11 B1 controls + Idea R41 interrogative headings & p.w./p.m./bonus metadata)
            ("r42-must-be-british", "We offer visa sponsorship for this role. Applicants must be British."),
            ("r42-must-be-british-or-irish", "We offer visa sponsorship for this role. Applicants must be British or Irish."),
            ("r42-uk-resident-to-apply", "We offer visa sponsorship for this role. You must be a UK resident to apply."),
            ("r42-only-will-be-considered", "We offer visa sponsorship for this role. UK applicants only will be considered."),
            ("r42-h3-who-can-apply-q", "<p>We offer visa sponsorship.</p><h3>Who can apply?</h3><p>Not open to overseas applicants.</p>"),
            ("r42-h3-eligibility-q", "<p>We offer visa sponsorship.</p><h3>Eligibility?</h3><p>Not open to overseas applicants.</p>"),
            ("r42-h3-can-we-sponsor-q", "<p>We offer visa sponsorship.</p><h3>Can we sponsor?</h3><p>Not open to overseas applicants.</p>"),
            ("r42-h3-how-to-apply", "<p>We offer visa sponsorship.</p><h3>How to apply</h3><p>Not open to overseas applicants.</p>"),
            ("r42-meta-pw", "<p>We offer visa sponsorship.</p><p>\u00a3900 p.w.</p><p>Not open to overseas applicants.</p>"),
            ("r42-meta-pm", "<p>We offer visa sponsorship.</p><p>\u00a33,500 p.m.</p><p>Not open to overseas applicants.</p>"),
            ("r42-meta-pa-bonus", "<p>We offer visa sponsorship.</p><p>\u00a330,000 p.a. + bonus</p><p>Not open to overseas applicants.</p>"),
            ("r42-multi-bullet-sep", "<ul><li>Visa sponsorship provided</li><li>Pension scheme</li><li>28 days holiday</li><li>Not open to overseas applicants</li></ul>"),
            # Rev 43 controls (Claude Opus R12 B1a/B1b + B2b role purpose + non-blocking Q&A/only-able-to + Idea R42 Conditions 2 & 3)
            ("r43-must-be-british-to-apply", "We offer visa sponsorship for this role. Applicants must be British to apply."),
            ("r43-must-be-british-for-role", "We offer visa sponsorship for this role. You must be British for this role."),
            ("r43-must-be-british-due-to", "We offer visa sponsorship for this role. Applicants must be British due to security rules."),
            ("r43-must-be-british-because", "We offer visa sponsorship for this role. Candidates must be British because of clearance."),
            ("r43-must-be-british-slash-irish", "We offer visa sponsorship for this role. Must be British/Irish."),
            ("r43-must-be-british-paren-irish", "We offer visa sponsorship for this role. Must be British (or Irish)."),
            ("r43-invited-to-interview", "We offer visa sponsorship for this role. UK applicants only will be invited to interview."),
            ("r43-invited-to-apply", "We offer visa sponsorship for this role. UK citizens only will be invited to apply."),
            ("r43-purpose-role-resident", "We offer visa sponsorship for this role. To apply for this role, you must be a UK resident."),
            ("r43-purpose-post-passport", "We offer visa sponsorship for this role. To be eligible for this post, you must hold a UK passport."),
            ("r43-qa-no-uk-only", "We offer visa sponsorship. Can overseas candidates apply? No, UK applicants only."),
            ("r43-qa-distant-no-uk-only", "We offer visa sponsorship. The role is based in London. Full training is given. Can overseas candidates apply? No, UK applicants only."),
            ("r43-only-able-to-consider", "We offer visa sponsorship for this role. We are only able to consider UK applicants."),
            ("r43-cannot-hire-as-risk", "We offer visa sponsorship for this role. We cannot hire overseas applicants as a risk to project delivery."),
            ("r43-who-can-apply-exciting", "<p>We offer visa sponsorship.</p><h3>Who can apply for this exciting role?</h3><p>Not open to overseas applicants.</p>"),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev38-43 control [{label}] got {v}")

        # Rev 42-43 B1/B2 genuine sponsors MUST stay confirmed
        for label, desc in (
            ("equal-opps-less-fav", "We offer visa sponsorship for this role. Overseas candidates will not be considered less favourably than UK candidates."),
            ("equal-opps-diff", "We offer visa sponsorship for this role. Overseas candidates will not be considered any differently."),
            ("equal-opps-risk", "We offer visa sponsorship for this role. Overseas candidates will not be considered a risk."),
            ("equal-opps-unfairly", "We offer visa sponsorship for this role. Overseas applicants will not be considered unfairly."),
            ("bsl", "We offer visa sponsorship for this role. Applicants must be British Sign Language users."),
            ("british-council", "We offer visa sponsorship for this role. Candidates must be British Council accredited."),
            ("british-gas", "We offer visa sponsorship for this role. You must be British Gas certified."),
            ("once-employed", "We offer visa sponsorship for this role. You must be a UK resident once employed."),
            ("after-you-start", "We offer visa sponsorship for this role. You must be a UK resident after you start."),
            ("when-you-start-work", "We offer visa sponsorship for this role. You must be a UK resident when you start work."),
            ("while-employed", "We offer visa sponsorship for this role. You must be a UK resident while employed."),
            ("perk-purpose-bonus", "We offer visa sponsorship for this role. To qualify for the bonus, you must be a UK resident."),
            ("perk-purpose-car-scheme", "We offer visa sponsorship for this role. To be eligible for the car scheme, you must hold a UK passport."),
            ("perk-colon-refer-a-friend", "We offer visa sponsorship for this role. Refer a friend: you must be a UK resident to claim the reward."),
            ("distant-perk-purpose-bonus", "We offer visa sponsorship. The role is based in London. Full training is given. To qualify for the bonus, you must be a UK resident."),
            ("distant-perk-car-scheme", "We offer visa sponsorship. The role is based in London. Full training is given. To be eligible for the car scheme, you must hold a UK passport."),
            ("distant-refer-a-friend", "We offer visa sponsorship. The role is based in London. Full training is given. Refer a friend: you must be a UK resident to claim the reward."),
            ("qa-negated-british", "We offer visa sponsorship. Must I be British? No, you do not need to be British."),
            ("interviewed-in-person", "We offer visa sponsorship for this role. UK applicants only will be interviewed in person; others by Teams."),
            ("staff-discount", "We offer visa sponsorship for this role. Overseas applicants are not eligible for the staff discount."),
            ("free-accommodation", "We offer visa sponsorship for this role. Free accommodation is not available to overseas applicants."),
            ("distant-perk-heading", "<p>We offer visa sponsorship.</p><p>The role is based in London.</p><h3>Relocation support</h3><p>Not available to overseas applicants.</p>"),
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme UK",
                "salary_min": 60000,
                "salary_max": 70000,
                "sponsor_routes": "Skilled Worker",
                "description": desc,
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "confirmed", f"Rev42-43 sponsor [{label}] got {v}")
        for amb_desc in (
            "We offer visa sponsorship for this role. Applicants must be British Foo certified.",
            "We offer visa sponsorship. The role is based in London. Full training is given. Applicants must be British Foo certified.",
            "We offer visa sponsorship for this role. To join the employee savings club, you must be a UK resident.",
            "We offer visa sponsorship. The role is based in London. Full training is given. To join the employee savings club, you must be a UK resident.",
            "We offer visa sponsorship for this role. You must be a UK resident to join the employee savings club.",
            "We offer visa sponsorship for this role. UK applicants only for the employee savings club.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", amb_desc)["signal"], "none", f"Rev43-44 ambiguous {amb_desc!r}")

        # Rev 44 combinatoric grid (Claude Opus R13 B1 & B2): verb x perk x word-order x near/far
        r44_mid = " The role is based in London. Full training is given."
        for verb in ("to claim", "to receive", "to access", "to get", "to join", "to qualify for", "to be eligible for", "for"):
            cap_verb = verb[0].upper() + verb[1:]
            for perk in ("the bonus", "the welcome bonus", "the sign-on bonus", "the pension scheme", "the staff discount", "the car scheme", "a company car", "the cycle to work scheme", "relocation support"):
                for gap in ("", r44_mid):
                    perk_first = f"We offer visa sponsorship.{gap} {cap_verb} {perk}, you must be a UK resident."
                    restr_first = f"We offer visa sponsorship.{gap} You must be a UK resident {verb} {perk}."
                    self.assertEqual(read_sponsorship_wording("Software Engineer", perk_first)["signal"], "yes", f"Rev44 perk-first: {perk_first!r}")
                    self.assertEqual(read_sponsorship_wording("Software Engineer", restr_first)["signal"], "yes", f"Rev44 restr-first: {restr_first!r}")
        for target in ("the pension scheme administrator role", "pension administration work", "bonus analyst roles", "grant funding reasons", "benefit fraud investigation work", "the relocation coordinator position", "the past 3 years"):
            for gap in ("", r44_mid):
                self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship.{gap} You must be a UK resident for {target}.")["signal"], "no")
                self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship.{gap} UK applicants only for {target}.")["signal"], "no")
        for ctrl in (
            "We offer visa sponsorship for this role. Residency: you must be a UK resident.",
            "We offer visa sponsorship for this role. Passport: you must hold a UK passport.",
            "We offer visa sponsorship for this role. Security: applicants must be British citizens.",
            "We offer visa sponsorship for this role. You must be a British subject.",
            "We offer visa sponsorship for this role. Applicants must be of British nationality.",
            "We offer visa sponsorship for this role. UK applicants only will be interviewed at our office.",
            "We offer visa sponsorship for this role. UK applicants only \u2014 questions? Contact hr@acme.co.uk.",
            "We offer visa sponsorship for this role. Not open to overseas applicants; got questions? Email us.",
            "We offer visa sponsorship for this role. Must be British (any questions? Email hr@example.com).",
            f"We offer visa sponsorship.{r44_mid} UK applicants only \u2014 questions? Contact hr@acme.co.uk.",
            "We offer visa sponsorship for this role. For this role, you must be a UK resident to claim the reward.",
            "We offer visa sponsorship for this role. To apply for this role, you must be a UK resident to claim the reward.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", ctrl)["signal"], "no", f"Rev44 control: {ctrl!r}")
        self.assertEqual(read_sponsorship_wording("Software Engineer", "We offer visa sponsorship for this role. Relocation support (UK residents only); questions? Email hr@acme.co.uk.")["signal"], "yes")
        self.assertEqual(read_sponsorship_wording("Software Engineer", "We offer visa sponsorship for this role. To qualify for the bonus, you must already hold a UK passport.")["signal"], "yes")

        # Rev 45 tests (Claude Opus R14 B1/B2 + Idea R44 Conditions 1-3, both adjacent & distant)
        for gap in ("", r44_mid):
            for q_refusal in (
                "UK applicants only, any questions? Email us.",
                "UK applicants only: questions? Email us.",
                "Not open to overseas applicants, any questions? Email us.",
                "You must be a UK resident, any questions? Email us.",
                "Must be a British citizen, any questions? Contact recruitment@acme.co.uk.",
                "Residency: UK only.",
                "Nationality: British only.",
                "For our UK roles, you must be a UK resident to claim the reward.",
                "In this role, you must be a UK resident to claim the reward.",
                "Applicants must be British citizens or hold settled status.",
                "You must have a UK passport or existing right to work in the UK.",
            ):
                txt = f"We offer visa sponsorship.{gap} {q_refusal}"
                self.assertEqual(read_sponsorship_wording("Software Engineer", txt)["signal"], "no", f"Rev45 control: {txt!r}")
            self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship.{gap} UK applicants only?")["signal"], "none")
            self.assertEqual(read_sponsorship_wording("Software Engineer", f"We offer visa sponsorship.{gap} If you are a UK resident, you must hold a UK passport for fast-track checks.")["signal"], "none")
            for ok_sponsor in (
                "Can overseas candidates apply?",
                "Must I be British? No, sponsorship is provided.",
                "Relocation support (UK residents only), any questions? Email us.",
                "You must be a UK resident or relocate to the UK.",
                "You must be a UK resident or be willing to relocate.",
                "You must be a UK resident at the time of starting.",
                "You must have a UK passport or proof of right to work.",
                "You must have a valid UK passport, BRP or eVisa for identity checks.",
                "Applicants must be UK residents or overseas nurses with NMC registration.",
            ):
                txt = f"We offer visa sponsorship.{gap} {ok_sponsor}"
                self.assertEqual(read_sponsorship_wording("Software Engineer", txt)["signal"], "yes", f"Rev45 sponsor: {txt!r}")
            # Rev 46 tests (Claude Opus R15 B1/B2/non-blocking + Idea R45 Conditions 1 & 3, both adjacent & distant)
            for r46_no in (
                "Must be a UK resident, interested? Apply now.",
                "Must be a UK resident, got any questions? Email us.",
                "Must be British, interested? Apply today.",
                "Must hold a UK passport, interested? Apply today.",
                "London office - UK applicants only, interested? Apply now.",
                "Full-time role; not open to overseas applicants, interested? Apply now.",
                "Must be a British citizen, interested? Apply now.",
                "You must have a UK passport or have right to work in the UK already.",
                "You must have a UK passport or share code to work immediately.",
                "You must have a UK passport or work without sponsorship.",
                "You must be a UK resident before applying.",
                "If you are a UK resident please apply, overseas applicants need not apply.",
                "If you are a UK citizen please apply, UK applicants only.",
                "Residency: UK only (no exceptions).",
                "Residency: UK only (no exceptions), any questions? Email us.",
                "(For UK roles) UK applicants only.",
                "(For UK roles) UK applicants only, any questions? Email us.",
                "In this role: UK only.",
                "Right to work: UK only.",
                "If you are a UK resident please apply, this role is for UK applicants only.",
                "If you are a UK resident please apply, this role is UK applicants only.",
                "If you are a UK resident please apply, for UK applicants only.",
                "If you are a UK resident please apply, UK only.",
                "You must have a UK passport or other proof of right to work before applying.",
                "You must have a UK passport or share code before applying.",
                "Work authorisation: UK only.",
                "Work authorization: UK only.",
                "Clearance: UK only.",
                # Rev 48 B1/B2 controls
                "London office - UK applicants only, thoughts? Email us.",
                "Unfortunately we cannot sponsor this role, interested? Apply now.",
                "If you are a UK resident please apply, UK applicants only, sounds good? Apply now.",
                "If you are a UK resident please apply, overseas applicants need not apply, keen? Apply now.",
                "Will not consider overseas applicants, sounds good? Apply now.",
                "Are not accepting overseas applicants, keen? Apply now.",
                "Can not accept overseas applicants, thoughts? Email us.",
                "You must have a UK passport or share code when applying.",
                "You must have a UK passport or other proof of right to work to apply.",
                "You must have a UK passport or share code at time of application.",
                "You must have a UK passport or share code at the point of application.",
                "If you are a UK resident please apply, only UK applicants will be considered.",
                "If you are a UK resident please apply, we can only accept UK applicants.",
                "If you are a UK resident please apply, UK passport holders only.",
                "If you are a UK resident please apply, UK-based applicants only.",
            ):
                txt = f"We offer visa sponsorship.{gap} {r46_no}"
                self.assertEqual(read_sponsorship_wording("Software Engineer", txt)["signal"], "no", f"Rev46-48 control: {txt!r}")
            for r46_none in (
                "London office - UK applicants only, curious? Email us.",
                "Will not consider overseas applicants, curious? Apply now.",
                "You must have a UK passport or right to work in the UK.",
                "You must have a UK passport or the right to work in the UK.",
                "You must have a UK passport or another government ID.",
                "You must be a UK resident by month two.",
                "You must be a UK passport holder or right to work in the UK.",
                "UK passport required or right to work in the UK.",
                "You must hold a UK work permit or right to work in the UK.",
                "You must be British or hold right to work in the UK.",
                "If you are a UK resident, this is not a UK only role.",
                "Visa sponsorship: UK only.",
                "Sponsorship: UK only.",
            ):
                txt = f"We offer visa sponsorship.{gap} {r46_none}"
                self.assertEqual(read_sponsorship_wording("Software Engineer", txt)["signal"], "none", f"Rev46-48 fail-safe: {txt!r}")
            for r46_yes in (
                "Must applicants be British? No.",
                "You must have a UK passport or other proof of right to work.",
                "You must be a UK resident or be relocating to the UK.",
                "You must be a UK resident on your start date.",
                "You must be a UK resident by the time you start.",
                "You must be a UK resident from your first day.",
                "You must have a UK passport or national ID card.",
                "Candidates must be UK residents on their start date.",
                "Applicants must be UK residents by the time they start.",
            ):
                txt = f"We offer visa sponsorship.{gap} {r46_yes}"
                self.assertEqual(read_sponsorship_wording("Software Engineer", txt)["signal"], "yes", f"Rev46-48 sponsor: {txt!r}")
        for r48_no in (
            "We do not offer visa sponsorship, interested? Apply now.",
            "We cannot offer visa sponsorship, any questions? Email us.",
            "No visa sponsorship available, got any questions? Email us.",
            "We offer visa sponsorship for this role; not open to overseas applicants, interested? Apply now.",
            "We offer visa sponsorship for this role - UK applicants only, interested? Apply now.",
            "We offer visa sponsorship. We do not offer visa sponsorship for this role- interested? Apply now.",
            "We offer visa sponsorship for this role, UK applicants only, interested? Apply now.",
            "We offer visa sponsorship for this role, but UK applicants only \u2014 any questions? Email us.",
            "<p>We offer visa sponsorship for this role.</p><table><tr><td>Residency</td><td>UK only</td></tr></table>",
            "<p>We offer visa sponsorship for this role.</p><table><tr><td>Work authorisation</td><td>UK only</td></tr></table>",
            "<p>We offer visa sponsorship for this role.</p><dl><dt>Right to work</dt><dd>UK only</dd></dl>",
            "<p>We offer visa sponsorship for this role.</p><h3>Eligibility</h3><p>UK only</p>",
            "We offer visa sponsorship for this role.\nClearance:\nUK only.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", r48_no)["signal"], "no", f"Rev48-49 B1/B3 no: {r48_no!r}")
        for r49_none in (
            "We offer visa sponsorship. Unfortunately we cannot sponsor this role, right? Apply now.",
            "We offer visa sponsorship. Sorry, no visa sponsorship for this post, ok? Email us.",
            "We offer visa sponsorship. We cannot offer visa sponsorship for this role, make sense? Email us.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", r49_none)["signal"], "none", f"Rev49 B1 none: {r49_none!r}")
        for r48_yes in (
            "We offer visa sponsorship for this role.\nLocation:\nUK only.",
            "<p>We offer visa sponsorship for this role.</p><table><tr><td>Location</td><td>UK only</td></tr></table>",
            "<p>We offer visa sponsorship for this role.</p><dl><dt>Location</dt><dd>UK only</dd></dl>",
            "<p>We offer visa sponsorship for this role.</p><h3>Location</h3><p>UK only</p>",
            "We offer visa sponsorship for this role.\nRelocation support:\nUK residents only.",
            "<p>We offer visa sponsorship for this role.</p><table><tr><td>Relocation support</td><td>UK residents only</td></tr></table>",
            "<p>We offer visa sponsorship for this role.</p><table><tr><td>Travel</td><td>UK only</td></tr></table>",
            "We offer visa sponsorship for this role. If you are a UK resident, relocation support is for UK residents only.",
            "We offer visa sponsorship for this role. If you are a UK resident, cycle to work scheme is for UK residents only.",
            "We offer visa sponsorship for this role. If you are a UK resident, company car is UK only.",
            "We offer visa sponsorship for this role. If you are a UK resident, travel is UK only.",
        ):
            self.assertEqual(read_sponsorship_wording("Software Engineer", r48_yes)["signal"], "yes", f"Rev48-49 B2/B3 yes: {r48_yes!r}")

        # Rev 42 B2 whole-advert bidirectional scan across 1-5 neutral filler sentences in BOTH orders
        fillers = [
            "The role is based in London.",
            "Full training is given.",
            "Salary is \u00a350,000 per year.",
            "We are a friendly team of 40.",
            "Location: London.",
        ]
        for restr in (
            "UK applicants only.",
            "UK residents only.",
            "Not open to overseas applicants.",
            "Overseas applicants will not be considered.",
            "You must be a British citizen.",
        ):
            for count in range(1, 6):
                mid = " ".join(fillers[:count])
                fwd = f"We offer visa sponsorship. {mid} {restr}"
                rev = f"{restr} {mid} We offer visa sponsorship."
                self.assertEqual(read_sponsorship_wording("Software Engineer", fwd)["signal"], "no", f"Rev42 B2 fwd ({count}): {fwd!r}")
                self.assertEqual(read_sponsorship_wording("Software Engineer", rev)["signal"], "no", f"Rev42 B2 rev ({count}): {rev!r}")

        self.assertEqual(
            read_sponsorship_wording("Software Engineer", "We offer visa sponsorship. The role is based in London. Our other roles are not open to overseas applicants.")["signal"],
            "none",
        )
        rev42_distant_in_uk = evaluate_sponsorship_verdict({
            "title": "Senior Care Worker",
            "company": "Care UK",
            "salary_min": 28000,
            "salary_max": 30000,
            "sponsor_routes": "Skilled Worker",
            "description": "We can sponsor Skilled Worker visas for care workers already in the UK. Full training is given. Not open to overseas applicants.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(rev42_distant_in_uk["verdict"], "confirmed")
        self.assertTrue(rev42_distant_in_uk["in_uk_only"])

        rev38_in_uk_for_role = evaluate_sponsorship_verdict({
            "title": "Software Engineer",
            "company": "Acme UK",
            "salary_min": 60000,
            "salary_max": 70000,
            "sponsor_routes": "Skilled Worker",
            "description": "We can sponsor Skilled Worker visas for candidates already in the UK. We cannot sponsor overseas applicants for this role.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(rev38_in_uk_for_role["verdict"], "confirmed")
        self.assertTrue(rev38_in_uk_for_role["in_uk_switch_only"])

        care_paren_in_uk = evaluate_sponsorship_verdict({
            "title": "Senior Care Worker",
            "company": "Care UK",
            "salary_min": 28000,
            "salary_max": 30000,
            "sponsor_routes": "Skilled Worker",
            "description": "We can sponsor Skilled Worker visas for care workers already in the UK\n(Not open to overseas applicants)",
            "as_of": "2027-01-02",
        })
        self.assertEqual(care_paren_in_uk["verdict"], "confirmed")
        self.assertTrue(care_paren_in_uk["in_uk_only"])

        for overseas_excl in (
            "Overseas applicants need not apply.",
            "We cannot consider overseas applicants.",
            "Overseas candidates will not be considered.",
            "We do not accept applications from overseas.",
            "This role is not available to overseas applicants.",
            "Not open to applicants from overseas.",
            "This is not open to foreign nationals.",
        ):
            v = evaluate_sponsorship_verdict({
                "title": "Software Engineer",
                "company": "Acme Tech",
                "salary_min": 70000,
                "salary_max": 75000,
                "sponsor_routes": "Skilled Worker",
                "description": f"Visa sponsorship available - No visa fees. {overseas_excl}",
                "as_of": "2027-01-02",
            })
            self.assertEqual(v["verdict"], "ruled_out", f"Rev31 B2 '{overseas_excl}' got {v}")
        for headcount_ok in (
            "No. Vacancies: 4 | 40 hours per week",
            "No. Vacancies: 4, full training, no experience needed",
            "No. Employees: 200, 10 years in business",
            "No. Positions: 2 (full-time, 40 hours)",
        ):
            for text in (
                f"<ul><li>Visa sponsorship available</li><li>{headcount_ok}</li></ul>",
                f"Visa sponsorship available - {headcount_ok}",
            ):
                res = read_sponsorship_wording("Software Engineer", text)
                self.assertEqual(res["signal"], "yes", f"Rev23 headcount '{text}' got {res}")

        # Non-tautological PERF-1 10x scaling checks in Python (N=500 vs N=5000)
        perf_probes = [
            ("entities", lambda n: "&amp;" * n + " We do not offer visa sponsorship."),
            ("pounds_digit", lambda n: "£1 " * n + " visa"),
            ("spaces", lambda n: "unable to offer" + " " * n + " visa"),
            ("unable", lambda n: "Visa sponsorship: " + "unable to " * n + " visa"),
            ("applicant_uk", lambda n: "Applicant requires " + "a uk " * n + " visa sponsorship: Yes"),
            ("unclosed_li_text", lambda n: "<li>" + "a" * n + " visa"),
            ("closed_li_br_text", lambda n: "<li>" + "a" * n + "<br>b</li> visa"),
            ("repeated_unclosed_li_text", lambda n: ("<li>" + "a" * 40) * max(1, n // 40) + " visa"),
            ("unclosed_li_attr", lambda n: "<li " * n + " visa"),
            ("dash_no_fee_token", lambda n: "Visa sponsorship - no-fee " + "a" * n),
            ("offer_dash_no_fee_token", lambda n: "We offer visa sponsorship - no-fee " + "a" * n),
            ("unclosed_paren_lines", lambda n: "visa (\n" * n),
            ("or_flood", lambda n: "Visa sponsorship available. " + ("UK citizens only" + " or x" * max(1, n // 5))[:n] + " visa"),
            ("leading_concessive_redos", lambda n: "Important " * max(1, n // 10) + "we offer visa sponsorship."),
            ("repetitive_overseas_linear", lambda n: "We offer visa sponsorship. " + "not open to overseas applicants for " * max(1, n // 36)),
            ("adverb_flood_redos", lambda n: "We offer visa sponsorship, " + "unfortunately " * max(1, n // 14) + "x"),
            ("unclosed_paren_question_redos", lambda n: "We sponsor visas. " + "(" * n + "?"),
            ("uk_unclosed_paren_question_redos", lambda n: "We sponsor visas. UK applicants only " + "(" * n + "?"),
            ("unclosed_bracket_question_redos", lambda n: "We sponsor visas. " + "[" * n + "?"),
            ("uk_semicolon_question_flood", lambda n: "We sponsor visas. " + "UK; " * max(1, n // 4) + "?"),
        ]
        for name, make in perf_probes:
            read_sponsorship_wording("Software Engineer", make(100))
            s1, s2 = make(500), make(5000)
            def _min_ms(sample: str) -> float:
                best = float("inf")
                for _ in range(3):
                    t_start = time.perf_counter()
                    read_sponsorship_wording("Software Engineer", sample)
                    best = min(best, (time.perf_counter() - t_start) * 1000.0)
                return best
            d1 = _min_ms(s1)
            d2 = _min_ms(s2)
            ratio = d2 / max(d1, 0.1)
            self.assertLess(d2, 500.0, f"Python PERF-1 [{name}] N=5000 took {d2:.1f}ms")
            self.assertLess(ratio, 35.0, f"Python PERF-1 [{name}] non-linear ratio={ratio:.1f}x")

    def test_combinatoric_negated_offer_fuzz_invariant(self) -> None:
        negators = [
            "We cannot", "We can not", "We can't", "We will not", "We won't",
            "We would not", "We wouldn't", "We do not", "We don't",
            "We are unable to", "We are not able to", "We will not be able to",
            "We won't be able to", "We would not be able to",
            "We have no capacity to", "We have no ability to",
            "It is not our policy to", "We rarely", "We refuse to", "We fail to",
        ]
        adverbs = ["", "currently ", "usually ", "normally ", "typically ", "generally "]
        offers = [
            "sponsor visas.",
            "sponsor you.",
            "offer visa sponsorship.",
            "offer you visa sponsorship.",
            "provide a Certificate of Sponsorship.",
        ]
        checked = 0
        for neg in negators:
            for adv in adverbs:
                for offer in offers:
                    sentence = " ".join(f"{neg} {adv}{offer}".split())
                    res = read_sponsorship_wording(sentence)
                    self.assertNotEqual(res["signal"], "yes", f"Negated offer '{sentence}' MUST NEVER return 'yes'")
                    checked += 1

        # Shape 2: Parenthetical comma inserts (7 × 5 × 5 = 175 combos)
        for neg in ("We do not", "We cannot", "We will not", "We are not", "We are unable", "We don't", "We won't"):
            for paren in (", unfortunately, ", ", at this time, ", ", at present, ", ", we regret, ", ", for the moment, "):
                for offer in ("offer visa sponsorship.", "provide visa sponsorship.", "sponsor visas.", "able to offer visa sponsorship.", "able to sponsor candidates."):
                    sentence = " ".join(f"{neg}{paren}{offer}".split())
                    res = read_sponsorship_wording(sentence)
                    self.assertNotEqual(res["signal"], "yes", f"Parenthetical negated offer '{sentence}' MUST NEVER return 'yes'")
                    checked += 1

        # Shape 3: Coordinated verbs across `and`, `or`, `, or` (6 × 4 × 3 × 3 = 216 combos)
        for neg in ("We cannot", "We do not", "We are unable to", "We will not", "Unfortunately, we are unable to", "We are not able to"):
            for first in ("offer relocation", "cover relocation", "pay travel expenses", "fund accommodation"):
                for conn in (" and ", " or ", ", or "):
                    for offer in ("provide visa sponsorship.", "offer visa sponsorship.", "sponsor visas."):
                        sentence = " ".join(f"{neg} {first}{conn}{offer}".split())
                        res = read_sponsorship_wording(sentence)
                        self.assertNotEqual(res["signal"], "yes", f"Coordinated negated offer '{sentence}' MUST NEVER return 'yes'")
                        checked += 1

        # Shape 4: Inverted `nor`, post-offer negators, adverbial `yet` & negated matrix verbs
        for extra in (
            "We do not offer relocation, nor do we offer visa sponsorship.",
            "We cannot cover relocation, nor can we sponsor visas.",
            "We do not, and will not, offer visa sponsorship.",
            "We offer visa sponsorship to nobody.",
            "We sponsor no one.",
            "We do not yet offer visa sponsorship.",
            "We cannot yet sponsor visas.",
            "We cannot, though, offer visa sponsorship.",
            "We do not, nevertheless, offer visa sponsorship.",
            "We have not, however, been able to offer visa sponsorship.",
            "It is not possible, however, to offer visa sponsorship.",
            "We cannot, although we are a licensed sponsor, offer visa sponsorship for this role.",
            "We cannot, while this role is fixed-term, offer visa sponsorship.",
            "Please do not assume that relocation is covered and we will sponsor your visa.",
            "When you apply, please note we do not believe we offer visa sponsorship.",
            "Where roles are fixed-term, we cannot say we offer visa sponsorship.",
            "Without a sponsor licence, we can sponsor no candidates.",
            "We will sponsor no visas.",
        ):
            res = read_sponsorship_wording(extra)
            self.assertNotEqual(res["signal"], "yes", f"Extra negated offer '{extra}' MUST NEVER return 'yes'")
            checked += 1
        # Shape 5: Same-sentence and next-sentence role-anchored elliptical refusals
        for join in (", but ", "; however, ", ". However, ", ". Unfortunately, "):
            for tail in (
                "we cannot do so for this role.",
                "we are unable to do so for this position.",
                "we are not able to offer this for this role.",
                "we cannot provide it for this fixed-term contract.",
                "this does not apply to this position.",
                "it does not extend to this role.",
            ):
                sentence = f"We offer visa sponsorship for senior roles{join}{tail}"
                res = read_sponsorship_wording(sentence)
                self.assertEqual(res["signal"], "no", f"Elliptical role refusal '{sentence}' MUST return 'no'")
                checked += 1
        # Shape 6: Combinatoric HR/compliance job-duty fuzz (9 × 4 × 3 × 2 = 216 combos -> NEVER "yes")
        for lead in (
            "",
            "Duties include ",
            "Key responsibilities include ",
            "Your role will include ",
            "Experience of ",
            "Knowledge of ",
            "You will advise managers and ",
            "You will be responsible for ",
            "The HR team ",
        ):
            for verb in ("issuing ", "providing ", "arranging ", "sponsoring "):
                for obj in ("certificates of sponsorship", "visa sponsorship", "candidates"):
                    for tail in (" to new starters.", " and right to work advice."):
                        sentence = f"{lead}{verb}{obj}{tail}".strip()
                        res = read_sponsorship_wording(sentence)
                        self.assertNotEqual(res["signal"], "yes", f"Job-duty sentence '{sentence}' MUST NEVER return 'yes'")
                        checked += 1
        # Shape 7: Positive employer subject fuzz (named companies, client, HR team, pronouns -> MUST return "yes")
        for subj in (
            "Google",
            "Barchester Healthcare",
            "Acme Ltd",
            "NHS Trust",
            "Deloitte",
            "Our client",
            "Our HR team",
            "They",
            "We",
            "The Trust",
            "You will join a team that",
        ):
            for verb in ("offers", "can offer", "will provide", "provides"):
                if subj in ("We", "They") and verb in ("offers", "provides"):
                    continue
                for obj in ("visa sponsorship for this role.", "Skilled Worker visa sponsorship."):
                    sentence = f"{subj} {verb} {obj}"
                    res = read_sponsorship_wording(sentence)
                    self.assertEqual(res["signal"], "yes", f"Employer offer '{sentence}' MUST return 'yes'")
                    checked += 1

        # Shape 8: Passive & embedded compliance duty fuzz (8 × 4 = 32 combos -> NEVER "yes")
        for lead in (
            "You will ensure ",
            "Ensure that ",
            "Assess whether ",
            "Check if ",
            "The HR team will ensure ",
            "Managing cases where ",
            "Reviewing applications where ",
            "Auditing records where ",
        ):
            for clause in (
                "certificates of sponsorship are issued on time.",
                "visa sponsorship is provided to eligible staff.",
                "visa sponsorship is offered accurately.",
                "applicants are eligible for sponsorship.",
            ):
                sentence = f"{lead}{clause}"
                res = read_sponsorship_wording(sentence)
                self.assertNotEqual(res["signal"], "yes", f"Passive compliance duty '{sentence}' MUST NEVER return 'yes'")
                checked += 1
        # Shape 9: Unrelated requirement/duty clause + finite offer clause (4 × 3 × 3 = 36 combos -> MUST return "yes")
        for lead in (
            "You will manage a team",
            "You must have a degree",
            "Experience in Python is required",
            "Knowledge of SQL is essential",
        ):
            for join in (", ", " and ", ", and "):
                for offer in (
                    "visa sponsorship is available.",
                    "full visa sponsorship is provided.",
                    "we offer visa sponsorship for this role.",
                ):
                    sentence = f"{lead}{join}{offer}"
                    res = read_sponsorship_wording(sentence)
                    self.assertEqual(res["signal"], "yes", f"Unrelated-lead offer '{sentence}' MUST return 'yes'")
                    checked += 1

        # Shape 10: Role-noun subjects, Duties: headings, infinitives, work-with/liaise & advisory duties (51 combos -> NEVER "yes")
        for lead in (
            "The HR Advisor will ",
            "The HR Manager will ",
            "Duties: ",
            "Responsibilities: ",
            "To ",
            "Work with HR to ",
            "Liaise with UKVI to ",
            "The role involves ",
        ):
            for verb in ("issue ", "provide ", "arrange "):
                verb_form = (verb.strip()[:-1] + "ing ") if lead == "The role involves " else verb
                for obj in ("certificates of sponsorship.", "visa sponsorship for new starters."):
                    sentence = f"{lead}{verb_form}{obj}"
                    res = read_sponsorship_wording(sentence)
                    self.assertNotEqual(res["signal"], "yes", f"Admin duty '{sentence}' MUST NEVER return 'yes'")
                    checked += 1
        for adv in (
            "Advise managers when visa sponsorship is available.",
            "Guide line managers when visa sponsorship is offered.",
            "Brief recruiters when certificates of sponsorship are issued.",
            "Make sure certificates of sponsorship are issued on time.",
            "Confirm that certificates of sponsorship are issued before start dates.",
            "Confirm whether candidates are eligible for visa sponsorship.",
            "Identify whether applicants are eligible for sponsorship.",
            "Liaising with UKVI so certificates of sponsorship are issued.",
            "Help clients get visa sponsorship for UK relocation.",
            "Candidates must be eligible for sponsorship.",
        ):
            res = read_sponsorship_wording(adv)
            self.assertNotEqual(res["signal"], "yes", f"Held-out compliance/advisory duty '{adv}' MUST NEVER return 'yes'")
            checked += 1

        # Shape 11: Title & benefit-delimiter offers crossing real titles containing noun/adj traps (4 × 4 = 16 combos -> MUST return "yes")
        for t in ("Process Engineer", "Audit Manager", "Train Driver", "Full training provided"):
            for sentence in (
                f"{t} - visa sponsorship available",
                f"{t} (Visa Sponsorship Available)",
                f"{t} | Visa sponsorship available | Pension",
                f"{t} / visa sponsorship available",
            ):
                res = read_sponsorship_wording(sentence)
                self.assertEqual(res["signal"], "yes", f"Title-delimited offer '{sentence}' MUST return 'yes'")
                checked += 1
        # Shape 12: Held-out duty verbs/prepositions × bare sponsorship noun phrases (10 × 4 = 40 combos -> NEVER "yes")
        for lead in (
            "Track ",
            "Document ",
            "Supervise ",
            "Reconcile ",
            "Inspect ",
            "Evaluate ",
            "Report on ",
            "Maintain records of ",
            "Advising clients on ",
            "Oversee ",
        ):
            for obj in (
                "visa sponsorship provided to employees.",
                "visa sponsorship offered to staff.",
                "certificates of sponsorship issued by the Trust.",
                "relocation and visa sponsorship for new hires.",
            ):
                sentence = f"{lead}{obj}"
                res = read_sponsorship_wording(sentence)
                self.assertNotEqual(res["signal"], "yes", f"Bare-object duty '{sentence}' MUST NEVER return 'yes'")
                checked += 1

        # Shape 13: Employer-governed subordinate offers & fronted conditionals (8 × 2 = 16 combos -> MUST return "yes")
        for lead in (
            "We confirm ",
            "We can confirm ",
            "We are proud that ",
            "We are pleased to say that ",
            "We are a Home Office licensed sponsor so ",
            "Where required ",
            "If required ",
            "This is a role where ",
        ):
            for tail in (
                "visa sponsorship is available for this role.",
                "visa sponsorship can be provided.",
            ):
                sentence = f"{lead}{tail}"
                res = read_sponsorship_wording(sentence)
                self.assertEqual(res["signal"], "yes", f"Employer-governed offer '{sentence}' MUST return 'yes'")
                checked += 1
        # Shape 14: Held-out duty verbs × EVERY allow-listed benefit/pay/location noun × bare sponsorship phrases (10 × 14 × 3 = 420 combos -> NEVER "yes")
        for verb in (
            "Manage",
            "Lead on",
            "Oversee",
            "Coordinate",
            "Review",
            "Audit",
            "Track",
            "Administer",
            "Knowledge of",
            "You will manage",
        ):
            for head in (
                "pay, ",
                "benefits, ",
                "pension, ",
                "salary, ",
                "holiday, ",
                "relocation, ",
                "remote working, ",
                "parking, ",
                "healthcare, ",
                "bonus, ",
                "perks, ",
                "London, ",
                "onboarding, ",
                "the employee lifecycle: onboarding, ",
            ):
                for phrase in (
                    "relocation and visa sponsorship for staff.",
                    "visa sponsorship provided to staff.",
                    "visa sponsorship issued to hires.",
                ):
                    sentence = f"{verb} {head}{phrase}"
                    res = read_sponsorship_wording(sentence)
                    self.assertNotEqual(res["signal"], "yes", f"Comma/colon list duty '{sentence}' MUST NEVER return 'yes'")
                    checked += 1

        # Shape 15: "We " + non-announcement verbs × subordinators × finite sponsorship clauses (5 × 3 × 2 = 30 combos -> NEVER "yes")
        for verb in ("advise clients", "audit", "help clients understand", "teach teams", "explain to clients"):
            for sub in ("when", "whether", "if"):
                for tail in ("visa sponsorship is available.", "visa sponsorship is provided."):
                    sentence = f"We {verb} {sub} {tail}"
                    res = read_sponsorship_wording(sentence)
                    self.assertNotEqual(res["signal"], "yes", f"We-subordinate advisory '{sentence}' MUST NEVER return 'yes'")
                    checked += 1

        # Shape 16: Existential, adjunct & visa-route-name offers (8 × 2 - 2 = 14 combos -> MUST return "yes")
        for lead in (
            "There is",
            "We have",
            "For the right candidate",
            "In addition",
            "Health and Care Worker",
            "Skilled Worker (Tier 2)",
            "Employer",
            "Company",
        ):
            for tail in ("visa sponsorship is available.", "visa sponsorship available."):
                if lead in ("There is", "We have") and " is " in tail:
                    continue
                sentence = f"{lead} {tail}"
                res = read_sponsorship_wording(sentence)
                self.assertEqual(res["signal"], "yes", f"Existential/route offer '{sentence}' MUST return 'yes'")
                checked += 1
        # Shape 17 (B1): Soft-wrap refusal fuzz — insert \n, "\n  ", and <br> at EVERY word gap of EVERY single-line refusal fixture -> NEVER "yes"
        refusal_fixtures = [
            c["text"]
            for c in self.wording_cases
            if c["want"] == "no" and "?" not in c["text"] and "\n" not in c["text"] and "<" not in c["text"]
        ]
        for ref_text in refusal_fixtures:
            words = ref_text.split()
            for gap in range(1, len(words)):
                left = " ".join(words[:gap])
                right = " ".join(words[gap:])
                for brk in ("\n", "\n  ", "<br>"):
                    wrapped = f"{left}{brk}{right}"
                    res = read_sponsorship_wording(wrapped)
                    self.assertNotEqual(res["signal"], "yes", f"Soft-wrapped refusal '{wrapped}' MUST NEVER return 'yes'")
                    checked += 1

        # Shape 18 (B1+B2): Structural section-heading state across bare noun-phrase/participle bullets
        for h in (
            "Duties:\n- ",
            "Duties include\n- ",
            "Duties and responsibilities:\n- ",
            "Duties & responsibilities:\n- ",
            "Key duties and responsibilities:\n- ",
            "Roles and responsibilities:\n- ",
            "Responsibilities of the role:\n- ",
            "Detailed job description and main responsibilities\n- ",
            "In this role, you will:\n- ",
            "Main responsibilities include:\n- ",
            "Your responsibilities will include:\n- ",
            "Responsibilities:\n• ",
            "<h3>Responsibilities</h3><ul><li>",
            "Key duties:\n- ",
        ):
            for b in (
                "Certificates of sponsorship issued",
                "Relocation and visa sponsorship",
                "Visa sponsorship provided to new hires",
                "Visa sponsorship available",
            ):
                txt = f"{h}{b}</li><li>Payroll</li></ul>" if h.startswith("<") else f"{h}{b}\n- Payroll"
                res = read_sponsorship_wording(txt)
                self.assertNotEqual(res["signal"], "yes", f"Duty-section bullet '{txt}' MUST NEVER return 'yes'")
                checked += 1
        for h in (
            "Benefits & Perks",
            "Perks and benefits",
            "What's in it for you?",
            "What you'll get",
            "The package",
            "Benefits package",
            "In return",
            "Why work for us",
            "Additional information",
            "Total rewards",
            "Rewards & culture",
            "Salary, perks and benefits",
        ):
            plain_adv = f"Responsibilities\n- Build APIs\n{h}\n- Visa sponsorship provided"
            html_adv = f"<h3>Responsibilities</h3><ul><li>Build APIs</li></ul><h3>{h.replace('&', '&amp;')}</h3><ul><li>Visa sponsorship provided</li></ul>"
            self.assertEqual(read_sponsorship_wording(plain_adv)["signal"], "yes", f"Plain heading '{h}' must end duty section")
            self.assertEqual(read_sponsorship_wording(html_adv)["signal"], "yes", f"HTML heading '{h}' must end duty section")
            checked += 2

        # Shape 19 (B3+B4): 28 diverse unseen lead-ins & role titles + ", visa sponsorship available." -> ALL MUST return "yes"
        for lead in (
            "Bournemouth",
            "37.5 hours per week",
            "Private medical insurance",
            "Cycle to work scheme",
            "Immediate start",
            "Permanent contract",
            "Sick pay",
            "Enhanced maternity pay",
            "Electric vehicle scheme",
            "Free gym membership",
            "28 days annual leave",
            "Relocation allowance",
            "Stock options",
            "Flexible hours",
            "Leeds",
            "Cardiff",
            "Newcastle",
            "Edinburgh",
            "Hybrid 2 days in office",
            "Competitive package",
            "Career progression",
            "Friendly team",
            "Client Manager",
            "Marketing Manager",
            "HR Officer, London",
            "Solicitor",
            "Project Director",
            "Senior Analyst",
            "Managing Director",
            "Process Engineer",
            "Audit Manager",
            "Document Controller",
            "Track Engineer",
            "Enhanced DBS check",
        ):
            sentence = f"{lead}, visa sponsorship available."
            res = read_sponsorship_wording(sentence)
            self.assertEqual(res["signal"], "yes", f"Lead-in offer '{sentence}' MUST return 'yes'")
            checked += 1
        for role_duty in (
            "The HR Manager will oversee payroll, visa sponsorship available.",
            "The HR Advisor manages onboarding, visa sponsorship available.",
            "The HR Manager will oversee payroll and benefits, visa sponsorship available.",
            "The HR Advisor manages employee benefits, visa sponsorship available.",
            "The HR Manager will support our team, visa sponsorship available.",
            "The HR Advisor also manages onboarding, visa sponsorship available.",
            "The People Partner leads on onboarding, visa sponsorship available.",
        ):
            self.assertNotEqual(read_sponsorship_wording(role_duty)["signal"], "yes")
            checked += 1

        # Shape 20 (B3): Split sponsorship label × separator × refusal/positive answer matrix + HTML entity safety
        for lbl in (
            "Visa sponsorship",
            "Visa sponsorship:",
            "Visa sponsorship available",
            "Visa sponsorship is available",
            "Certificate of Sponsorship",
            "Certificate of Sponsorship available",
            "Visa sponsorship status",
            "Sponsorship",
            "Skilled Worker sponsorship:",
        ):
            for ans in ("No", "No.", "Not available", "Not available for this role.", "Unavailable", "Ineligible", "Not possible", "Unfortunately, no."):
                for doc in (
                    f"{lbl}\n{ans}",
                    f"{lbl}\n- {ans}",
                    f"<h3>{lbl}</h3><p>{ans}</p>",
                    f"<tr><td>{lbl}</td><td>{ans}</td></tr>",
                ):
                    res = read_sponsorship_wording(doc)
                    self.assertEqual(res["signal"], "no", f"Split label refusal '{doc}' MUST return 'no', got {res}")
                    checked += 1
        for pos_ans in ("Yes", "True", "Available", "Offered", "Provided", "Supported", "Eligible"):
            self.assertEqual(read_sponsorship_wording(f"<tr><td>Visa sponsorship</td><td>{pos_ans}</td></tr>")["signal"], "yes")
            self.assertEqual(read_sponsorship_wording(f"Visa sponsorship\n{pos_ans}")["signal"], "yes")
            checked += 2
        for ent_ref in (
            "<p>We don&#39;t offer visa sponsorship.</p>",
            "<p>We can&#39;t offer visa sponsorship.</p>",
            "<p>We won&#39;t offer visa sponsorship.</p>",
            "<p>We don&rsquo;t offer visa sponsorship.</p>",
            "<tr><td>Visa&nbsp;sponsorship</td><td>No</td></tr>",
        ):
            self.assertEqual(read_sponsorship_wording(ent_ref)["signal"], "no")
            checked += 1
        self.assertEqual(read_sponsorship_wording("Visa sponsorship available\nNo weekend work")["signal"], "yes")
        self.assertEqual(read_sponsorship_wording("Visa sponsorship available\nNo agency calls")["signal"], "yes")
        self.assertGreaterEqual(checked, 5100)

    def test_2027_shortage_sets_and_soc_edge_cases(self) -> None:
        on_2027 = {x["soc"] for x in self.shortage_2027["on_list_from_2027_01_01"]}
        off_2027 = {x["soc"] for x in self.shortage_2027["leaves_list_after_2026_12_31"]}
        self.assertEqual(len(on_2027), 28)
        self.assertEqual(len(off_2027), 32)
        self.assertEqual(TSL_2027_CODES, on_2027)
        self.assertEqual(TSL_LEAVING_2026_CODES, off_2027)

        # SOC 3213 national_pay_scale=True + tier=medium_transitional MUST remain closed!
        soc_3213 = {"soc": "3213", "name": "Medical and dental technicians", "tier": "medium_transitional", "national_pay_scale": True, "health": True}
        self.assertEqual(effective_occupation_status(soc_3213, "", "2027-01-02")["status"], "closed_transitional_only")

        # SOC 3133 DBA stays open vs SOC 3131 Systems Admin leaves on 2027-01-02
        self.assertEqual(match_soc_for_title("Database Administrator", "2027-01-02")["soc"], "3133")
        self.assertTrue(match_soc_for_title("Database Administrator", "2027-01-02")["openForNewCoS"])
        self.assertEqual(match_soc_for_title("Systems Administrator", "2027-01-02")["soc"], "3131")
        self.assertFalse(match_soc_for_title("Systems Administrator", "2027-01-02")["openForNewCoS"])

        # SOC 5249 & 5319 title limits
        occ_5249 = {"soc": "5249", "name": "Electrical and electronic trades not elsewhere classified.", "tier": "tsl", "on_tsl": True}
        self.assertEqual(effective_occupation_status(occ_5249, "Overhead Line Worker", "2027-01-02")["status"], "open_tsl")
        self.assertEqual(effective_occupation_status(occ_5249, "Electronics Repairer", "2027-01-02")["status"], "restricted_tsl_title")

        occ_5319 = {"soc": "5319", "name": "Construction and building trades not elsewhere classified.", "tier": "tsl", "on_tsl": True}
        self.assertEqual(effective_occupation_status(occ_5319, "Curtain Wall Installer", "2027-01-02")["status"], "open_tsl")
        self.assertEqual(effective_occupation_status(occ_5319, "General Builder", "2027-01-02")["status"], "restricted_tsl_title")

        # SOC 4159 negative guards
        self.assertEqual(match_soc_for_title("Administrator")["soc"], "4159")
        self.assertIsNone(match_soc_for_title("Salesforce Administrator"))
        self.assertIsNone(match_soc_for_title("Linux Administrator"))
        self.assertIsNone(match_soc_for_title("Fund Administrator"))

    def test_ote_unknown_routes_and_rtw_alternatives(self) -> None:
        rev_ote = evaluate_sponsorship_verdict({
            "title": "Data Engineer",
            "company": "Example Ltd",
            "salary": "OTE £70,000 (£30,000 basic)",
            "salary_max": 70000,
            "desc_plain": "Build data pipelines.",
        })
        self.assertEqual(rev_ote["effective_salary_annual"], 30000)
        self.assertEqual(rev_ote["verdict"], "unlikely")

        bonus_hr = estimate_effective_annual_pay(
            salary="Competitive + bonus scheme",
            title="Senior Care Worker",
            description="Annual bonus scheme. £14.00 per hour, 37.5 hours per week.",
        )
        self.assertEqual(bonus_hr["source"], "hourly")
        self.assertEqual(bonus_hr["annual_estimate"], round(14 * 37.5 * 52))

        for vr in ("Unknown", "", None, "N/A"):
            v = evaluate_sponsorship_verdict({
                "title": "Senior Software Engineer",
                "company": "Acme",
                "salary": "£75,000",
                "salary_max": 75000,
                "visa_routes": vr,
                "desc_plain": "Build backend systems.",
            })
            self.assertEqual(v["verdict"], "likely")

        rtw_ok = evaluate_sponsorship_verdict({
            "title": "Senior Software Engineer",
            "company": "Acme",
            "salary": "£75,000",
            "salary_max": 75000,
            "desc_plain": "Applicants must already have the right to work in the UK, or we can sponsor a Skilled Worker visa.",
        })
        self.assertEqual(rtw_ok["verdict"], "confirmed")

        rtw_bad = evaluate_sponsorship_verdict({
            "title": "Senior Software Engineer",
            "company": "Acme",
            "salary": "£75,000",
            "salary_max": 75000,
            "desc_plain": "Applicants must already have the right to work in the UK or hold a valid visa.",
        })
        self.assertEqual(rtw_bad["verdict"], "ruled_out")

    def test_cross_process_node_python_1_to_1_parity(self) -> None:
        web_verdict_js = REPO_ROOT.parent / "sponsorshipscout-web" / "functions" / "_shared" / "sponsorship-verdict.js"
        node_bin = shutil.which("node")
        if not node_bin or not web_verdict_js.exists():
            self.skipTest("Sibling sponsorshipscout-web repo or node binary not present in CI")

        extra_jobs = [
            {"job": {"title": "Database Administrator", "company": "Acme", "salary": "£60,000", "salary_max": 60000, "visa_routes": "Unknown", "desc_plain": "Manage Postgres clusters."}, "as_of": "2027-01-02"},
            {"job": {"title": "OTE £70,000 (£30,000 basic) Data Engineer", "company": "Acme", "salary": "OTE £70,000 (£30,000 basic)", "salary_max": 70000, "desc_plain": "Data pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£30000 basic + OTE £70000", "salary_max": 70000, "desc_plain": "Data pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£30,000 basic (OTE £70,000 - £90,000)", "salary_max": 90000, "desc_plain": "Data pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£30,000 basic + £70,000 - £90,000 OTE", "salary_max": 90000, "desc_plain": "Data pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£60,000 + £12,000 car allowance", "salary_max": 60000, "desc_plain": "If you do not have the right to work in the UK, we can sponsor your visa."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£60,000", "salary_max": 60000, "desc_plain": "Visa sponsorship is available but we cannot cover relocation."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Talent Pool", "company": "Acme", "salary": "£60,000", "salary_max": 60000, "desc_plain": "Register for future roles."}, "as_of": "2027-01-02"},
            {"job": {"title": "Night Senior Carer", "company": "Barchester Healthcare", "salary": "£14.20 per hour", "desc_plain": "36 hours per week in care home."}, "as_of": "2027-01-02"},
            {"job": {"title": "Overhead Line Worker", "company": "GridCo", "salary": "£50,000", "salary_max": 50000, "desc_plain": "High voltage lines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Railway Signal Worker", "company": "GridCo", "salary": "£50,000", "salary_max": 50000, "desc_plain": "Signal maintenance."}, "as_of": "2027-01-02"},
            {"job": {"title": "Steel Fixer", "company": "BuildCo", "salary": "£50,000", "salary_max": 50000, "desc_plain": "Reinforced concrete."}, "as_of": "2027-01-02"},
            {"job": {"title": "Paralegal", "company": "LawCo", "salary": "£50,000", "salary_max": 50000, "desc_plain": "Litigation support."}, "as_of": "2027-01-02"},
            {"job": {"title": "Vehicle Technician", "company": "AutoCo", "salary": "£50,000", "salary_max": 50000, "desc_plain": "MOT and servicing."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We offer visa sponsorship to candidates who do not have the right to work in the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We can sponsor your visa if you do not have the right to work in the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We offer visa sponsorship and do not discriminate on any grounds."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Visa sponsorship is available and there is no deadline for applications."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We are a licensed sponsor and you will not be charged any fees."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We provide visa sponsorship at no cost to you."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We do not offer visa sponsorship to candidates who do not have the right to work in the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "New Joiners Programme Lead", "company": "Acme", "salary": "£60,000", "salary_max": 60000, "desc_plain": "Onboarding programme."}, "as_of": "2027-01-02"},
            {"job": {"title": "Joiners, Movers and Leavers Analyst", "company": "Acme", "salary": "£60,000", "salary_max": 60000, "desc_plain": "IAM governance."}, "as_of": "2027-01-02"},
            {"job": {"title": "Overhead Lines Worker", "company": "GridCo", "salary": "£55,000", "salary_max": 55000, "desc_plain": "HV lines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Compiler and Interpreter Engineer", "company": "Acme", "salary": "£75,000", "salary_max": 75000, "desc_plain": "LLVM & runtimes."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Visa sponsorship is available for candidates who do not currently live in the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We offer visa sponsorship, no weekend work required."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We provide visa sponsorship without charge."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "As a licensed sponsor, we never charge candidates."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We are a registered sponsor and do not accept CVs from agencies."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£24,000 bonus and pension", "salary_max": 0, "desc_plain": "Build pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£23,500 commission", "salary_max": 0, "desc_plain": "Build pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£28,000 bonus scheme", "salary_max": 0, "desc_plain": "Build pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "£28,000 - £32,000 bonus", "salary_max": 0, "desc_plain": "Build pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Data Engineer", "company": "Acme", "salary": "OTE £70,000", "salary_max": 0, "desc_plain": "Build pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "Competitive + £12,000 bonus", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "Competitive salary plus up to £15,000 commission", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "Competitive, £20,000 bonus", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "Competitive + £15,000 relocation allowance", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "Competitive + £12,000 car allowance", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "£5,000 sign on bonus", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Software Engineer", "company": "Acme", "salary": "£15,000 sign-on bonus", "salary_max": 0, "desc_plain": "We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We will not be able to sponsor you."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We do not usually offer visa sponsorship for this role."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Neither relocation nor visa sponsorship is available."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "This post is ineligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Please do not apply if you require visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Candidates who require sponsorship will not be disadvantaged and visa sponsorship is available."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Visa sponsorship is not a problem."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We do not, unfortunately, offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We are not, at this time, able to offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We cannot, at present, provide visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Unfortunately, we are unable to offer relocation, or provide visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We cannot offer relocation and provide visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We cannot cover relocation but can sponsor visas."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We stopped offering visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "We offer visa sponsorship to no one."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "Visa sponsorship will not be a problem."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "No visa sponsorship fees are passed on to you."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "No sponsorship experience needed; we offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme", "salary": "£80,000", "salary_max": 80000, "desc_plain": "If you do not have the right to work in the UK we can sponsor your visa."}, "as_of": "2027-01-02"},
            {"job": {"title": "Care Worker", "company": "Acme Care", "salary": "Competitive", "description": "<p>Pay rate &pound;11.44 per hour, 37.5 hours per week.</p>"}, "as_of": "2027-01-02"},
            # Rev 3: £33.4k-£41.7k unmatched-SOC gap & strict Table 3 floor exemption parity probes
            {"job": {"title": "Operations Manager", "company": "AMP Group Practice", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/12345", "salary": "£35,000 - £40,000", "salary_max": 40000, "desc_plain": "Lead day-to-day operations across our primary care group practice."}, "as_of": "2027-01-02"},
            {"job": {"title": "Operations Manager", "company": "AMP Group Practice", "salary": "£35,000 - £40,000", "salary_max": 40000, "desc_plain": "Manage operations across Doncaster clinics."}, "as_of": "2027-01-02"},
            {"job": {"title": "Operations Coordinator", "company": "Acme Ltd", "salary": "£35,000", "salary_max": 35000, "desc_plain": "Coordinate logistics operations."}, "as_of": "2027-01-02"},
            {"job": {"title": "Operations Manager", "company": "Acme Ltd", "salary": "£38,000", "salary_max": 38000, "desc_plain": "We are unable to offer visa sponsorship for this role."}, "as_of": "2027-01-02"},
            {"job": {"title": "Dental Hygienist", "company": "Bupa Dental", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Provide routine dental hygiene care."}, "as_of": "2027-01-02"},
            {"job": {"title": "Nursery Practitioner", "company": "Bright Horizons", "salary": "£28,000", "salary_max": 28000, "desc_plain": "Support children in our nursery."}, "as_of": "2027-01-02"},
            {"job": {"title": "Phlebotomist", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/22222", "salary": "£26,000", "salary_max": 26000, "desc_plain": "Collect venous blood samples."}, "as_of": "2027-01-02"},
            {"job": {"title": "TEFL Teacher", "company": "Oxford English Academy", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Teach English as a foreign language."}, "as_of": "2027-01-02"},
            {"job": {"title": "SEN Support Worker", "company": "Oakwood Academy", "salary": "£27,000", "salary_max": 27000, "desc_plain": "Support SEN pupils in class."}, "as_of": "2027-01-02"},
            {"job": {"title": "Nurse Recruitment Coordinator", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/33333", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Coordinate nurse hiring pipelines."}, "as_of": "2027-01-02"},
            {"job": {"title": "Doctor Rota Coordinator", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/44444", "salary": "£34,000", "salary_max": 34000, "desc_plain": "Manage medical staffing rotas."}, "as_of": "2027-01-02"},
            {"job": {"title": "Pharmacy Operations Manager", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/55555", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Oversee pharmacy supply operations."}, "as_of": "2027-01-02"},
            {"job": {"title": "Clinical Systems Specialist", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/66666", "salary": "£39,000", "salary_max": 39000, "desc_plain": "Administer EPR clinical systems."}, "as_of": "2027-01-02"},
            {"job": {"title": "Clinical Governance Lead", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/77777", "salary": "£40,000", "salary_max": 40000, "desc_plain": "Lead clinical audit and governance."}, "as_of": "2027-01-02"},
            {"job": {"title": "University Lecturer", "company": "University of Leeds", "url": "https://www.jobs.ac.uk/job/ABC123", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Deliver undergraduate modules."}, "as_of": "2027-01-02"},
            {"job": {"title": "Band 5 Audiologist", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/88888", "salary": "£31,892", "salary_max": 31892, "desc_plain": "Adult audiology clinics. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Operating Department Practitioner", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/99999", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Theatre anaesthetics support. Not all roles qualify for sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Cardiac Physiologist", "company": "NHS Trust", "salary": "£34,000", "salary_max": 34000, "desc_plain": "Perform diagnostic ECG and echo."}, "as_of": "2027-01-02"},
            {"job": {"title": "Core Surgical Trainee CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Surgical training rotation."}, "as_of": "2027-01-02"},
            {"job": {"title": "Consultant Haematologist", "company": "NHS Trust", "salary": "£99,532", "salary_max": 99532, "desc_plain": "Lead haematology service."}, "as_of": "2027-01-02"},
            {"job": {"title": "ASYE Social Worker", "company": "Birmingham City Council", "salary": "£35,000", "salary_max": 35000, "desc_plain": "Qualified social worker in adult safeguarding. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "SENCO", "company": "Oakwood Primary School", "salary": "£36,000", "salary_max": 36000, "desc_plain": "Lead special educational needs provision."}, "as_of": "2027-01-02"},
            {"job": {"title": "Secondary Art Teacher", "company": "St Mary's Academy", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach KS3 and GCSE Art."}, "as_of": "2027-01-02"},
            {"job": {"title": "Support Worker", "company": "Voyage Care", "salary": "£13.50 per hour", "desc_plain": "37.5 hours per week in a CQC-registered supported living service."}, "as_of": "2027-01-02"},
            {"job": {"title": "Operations Support Worker", "company": "Acme Logistics", "salary": "£28,000", "salary_max": 28000, "desc_plain": "Assist depot operations."}, "as_of": "2027-01-02"},
            {"job": {"title": "Technical Recruiter", "company": "Acme Tech", "salary": "£45,000", "salary_max": 45000, "desc_plain": "Recruit software engineers."}, "as_of": "2027-01-02"},
            {"job": {"title": "Microbiologist", "company": "BioLab Ltd", "salary": "£43,000", "salary_max": 43000, "desc_plain": "Perform laboratory microbiology assays."}, "as_of": "2027-01-02"},
            {"job": {"title": "Doctor Rota Lead", "company": "NHS Trust", "salary": "£34,000", "salary_max": 34000, "desc_plain": "Manage doctor rotas."}, "as_of": "2027-01-02"},
            {"job": {"title": "Yoga Teacher", "company": "Wellness Studio", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Lead yoga classes."}, "as_of": "2027-01-02"},
            {"job": {"title": "Swimming Teacher", "company": "Leisure Trust", "salary": "£30,000", "salary_max": 30000, "desc_plain": "Teach swimming lessons."}, "as_of": "2027-01-02"},
            {"job": {"title": "EAL Teacher", "company": "Language School", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Teach English as an additional language."}, "as_of": "2027-01-02"},
            # Claude Opus Round 1 regressions (Node<->Python 1:1 parity)
            {"job": {"title": "Primary Teacher - Reception", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Reception class."}, "as_of": "2027-01-02"},
            {"job": {"title": "KS1 Teacher (Reception)", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach KS1 Reception."}, "as_of": "2027-01-02"},
            {"job": {"title": "Reception Class Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Reception."}, "as_of": "2027-01-02"},
            {"job": {"title": "Year 3 Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Year 3."}, "as_of": "2027-01-02"},
            {"job": {"title": "Economics Teacher", "company": "Oak School", "salary": "£33,500", "salary_max": 33500, "desc_plain": "Teach GCSE and A-level Economics."}, "as_of": "2027-01-02"},
            {"job": {"title": "Psychology Teacher", "company": "Oak School", "salary": "£33,500", "salary_max": 33500, "desc_plain": "Teach A-level Psychology."}, "as_of": "2027-01-02"},
            {"job": {"title": "Food Technology Teacher", "company": "Oak School", "salary": "£33,500", "salary_max": 33500, "desc_plain": "Teach Food Tech."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher of Business Studies", "company": "Oak School", "salary": "£33,500", "salary_max": 33500, "desc_plain": "Teach Business Studies."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher of Religious Education", "company": "Oak School", "salary": "£33,500", "salary_max": 33500, "desc_plain": "Teach RE."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Class teacher at Oak School."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Acme Wellness Studio", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Lead studio classes."}, "as_of": "2027-01-02"},
            {"job": {"title": "Staff Nurse, Recruitment Open Day", "company": "NHS Trust", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Meet our ward sisters at the recruitment open day."}, "as_of": "2027-01-02"},
            {"job": {"title": "Registered Nurse - Recruitment Event", "company": "NHS Trust", "salary": "£32,000", "salary_max": 32000, "desc_plain": "Band 5 nurse recruitment event."}, "as_of": "2027-01-02"},
            {"job": {"title": "Sales Manager - Stoke ST1", "company": "Retail Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage regional sales in Stoke ST1."}, "as_of": "2027-01-02"},
            {"job": {"title": "Site Engineer CT1", "company": "BuildCo", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Site engineering in Canterbury CT1."}, "as_of": "2027-01-02"},
            {"job": {"title": "Store Manager CT2", "company": "Retail Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage retail store in CT2."}, "as_of": "2027-01-02"},
            {"job": {"title": "Assistant Manager ST2", "company": "Retail Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Assist store manager in ST2."}, "as_of": "2027-01-02"},
            {"job": {"title": "Store Manager ST5", "company": "Retail Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage store in ST5."}, "as_of": "2027-01-02"},
            {"job": {"title": "Operations Manager FY1", "company": "Logistics Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage Blackpool FY1 site."}, "as_of": "2027-01-02"},
            {"job": {"title": "Academic Registrar", "company": "University of York", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Lead academic registry."}, "as_of": "2027-01-02"},
            {"job": {"title": "Registrar of Births and Deaths", "company": "Kent County Council", "salary": "£35,000", "salary_max": 35000, "desc_plain": "Register civil births and deaths."}, "as_of": "2027-01-02"},
            {"job": {"title": "PA to Head Teacher", "company": "Oak School", "salary": "£30,000", "salary_max": 30000, "desc_plain": "Executive support for head teacher."}, "as_of": "2027-01-02"},
            {"job": {"title": "Nursing Assistant", "company": "NHS Trust", "salary": "£26,000", "salary_max": 26000, "desc_plain": "Support ward nurses."}, "as_of": "2027-01-02"},
            # Claude Opus Round 2 regressions (Node<->Python 1:1 parity)
            {"job": {"title": "NHS Finance Manager - Stoke ST4", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "NHS finance management."}, "as_of": "2027-01-02"},
            {"job": {"title": "NHS Project Manager CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "NHS project delivery."}, "as_of": "2027-01-02"},
            {"job": {"title": "NHS Estates Officer ST1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "NHS estates management."}, "as_of": "2027-01-02"},
            {"job": {"title": "Medical Records Manager CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage medical records."}, "as_of": "2027-01-02"},
            {"job": {"title": "Medical Device Engineer ST4", "company": "MedTech Ltd", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Service medical devices."}, "as_of": "2027-01-02"},
            {"job": {"title": "Medical Sales Representative ST4", "company": "Pharma Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Territory medical sales."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Emergency Planning Manager", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Emergency resilience planning."}, "as_of": "2027-01-02"},
            {"job": {"title": "Hospital Finance Officer FY2", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Hospital finance ledger."}, "as_of": "2027-01-02"},
            {"job": {"title": "GP Practice Manager FY1", "company": "Primary Care Group", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage GP surgery operations."}, "as_of": "2027-01-02"},
            {"job": {"title": "NHS Porter ST4", "company": "NHS Trust", "salary": "£25,000", "salary_max": 25000, "desc_plain": "Hospital portering duties."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3 Paediatrics", "company": "NHS Trust", "salary": "£45,000", "salary_max": 45000, "desc_plain": "Paediatric specialty training."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST1-3 General Surgery", "company": "NHS Trust", "salary": "£42,000", "salary_max": 42000, "desc_plain": "General surgery rotation."}, "as_of": "2027-01-02"},
            {"job": {"title": "FY2 Doctor", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Foundation Year 2 doctor."}, "as_of": "2027-01-02"},
            {"job": {"title": "Registrar - Cardiology", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Cardiology registrar."}, "as_of": "2027-01-02"},
            {"job": {"title": "Humanities Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Humanities."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher of Humanities", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Humanities."}, "as_of": "2027-01-02"},
            {"job": {"title": "Languages Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Languages."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher of Modern Languages", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Modern Languages."}, "as_of": "2027-01-02"},
            {"job": {"title": "Year 5/6 Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach Year 5/6."}, "as_of": "2027-01-02"},
            {"job": {"title": "Dance Teacher", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach GCSE Dance."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher of Dance", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach GCSE Dance."}, "as_of": "2027-01-02"},
            {"job": {"title": "English Teacher (EAL)", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach English with EAL lead."}, "as_of": "2027-01-02"},
            {"job": {"title": "Headteacher", "company": "Oak School", "salary": "£40,000", "salary_max": 40000, "desc_plain": "Lead Oak School."}, "as_of": "2027-01-02"},
            {"job": {"title": "Social Worker - Adult Services Operations", "company": "Birmingham City Council", "salary": "£35,000", "salary_max": 35000, "desc_plain": "Qualified social worker."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Dance Academy", "salary": "£28,000", "salary_max": 28000, "desc_plain": "Teach dance classes."}, "as_of": "2027-01-02"},
            {"job": {"title": "Class Teacher", "company": "Yoga Studio", "salary": "£30,000", "salary_max": 30000, "desc_plain": "Lead yoga classes."}, "as_of": "2027-01-02"},
            # Claude Opus Round 3 regressions (Node<->Python 1:1 parity)
            {"job": {"title": "Senior House Officer (SHO) - Surgery", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Surgical rotation. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior House Officer", "company": "NHS Trust", "salary": "£45,000", "salary_max": 45000, "desc_plain": "Acute rotation. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Resident Medical Officer", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Resident ward cover. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Cardiology Coordinator CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Coordinate cardiology clinics."}, "as_of": "2027-01-02"},
            {"job": {"title": "Radiology Coordinator - Canterbury CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Coordinate radiology bookings."}, "as_of": "2027-01-02"},
            {"job": {"title": "Psychiatry Clerk ST4", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Ward clerk in psychiatry."}, "as_of": "2027-01-02"},
            {"job": {"title": "Pathology Driver ST4", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Collect pathology specimens."}, "as_of": "2027-01-02"},
            {"job": {"title": "Cardiology Sister CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Senior ward sister in cardiology."}, "as_of": "2027-01-02"},
            {"job": {"title": "Doctor Liaison Lead", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Liaise with agency doctors."}, "as_of": "2027-01-02"},
            {"job": {"title": "GP Assistant", "company": "Primary Care Group", "salary": "£34,000", "salary_max": 34000, "desc_plain": "Assist GP reception and admin."}, "as_of": "2027-01-02"},
            {"job": {"title": "Classroom Teacher", "company": "Outwood Grange Academies Trust", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach primary pupils."}, "as_of": "2027-01-02"},
            {"job": {"title": "Yoga Teacher", "company": "Oak School of Yoga", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach yoga classes."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "London School of English", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach English to adult visitors."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher Training Coordinator", "company": "Oak School", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Coordinate teacher training placements."}, "as_of": "2027-01-02"},
            # Claude Opus Round 4 regressions (Node<->Python 1:1 parity)
            {"job": {"title": "Consultant Psychiatrist - Clinical Lead", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/1", "salary": "£109,725 - £145,478", "salary_max": 145478, "desc_plain": "Consultant psychiatrist lead. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Consultant Psychiatrist - Liaison Psychiatry", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/2", "salary": "", "salary_max": 0, "desc_plain": "Liaison psychiatry service. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Specialty Doctor - Liaison Psychiatry", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/3", "salary": "£59,175 - £95,400", "salary_max": 95400, "desc_plain": "Liaison psychiatry post. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Consultant Radiologist and Clinical Lead", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/4", "salary": "£109,725 - £145,478", "salary_max": 145478, "desc_plain": "Radiology lead. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Consultant Anaesthetist - Lead for Obstetrics", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/5", "salary": "", "salary_max": 0, "desc_plain": "Obstetric anaesthetics lead. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Consultant Physician and Service Lead", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/6", "salary": "£109,725 - £145,478", "salary_max": 145478, "desc_plain": "General medicine lead. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Cardiology Buyer ST4", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Procurement buyer for cardiology."}, "as_of": "2027-01-02"},
            {"job": {"title": "Pathology Courier CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Specimen courier."}, "as_of": "2027-01-02"},
            {"job": {"title": "Radiology Apprentice CT1", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Radiology department apprentice."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior House Officer Administrator", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Admin support for SHO team."}, "as_of": "2027-01-02"},
            {"job": {"title": "SHO Coordinator", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Coordinate SHO rotas."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Harris Academy", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach pupils at Harris Academy."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "School of Coding", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach coding bootcamps."}, "as_of": "2027-01-02"},
            # Claude Opus Round 5 regressions (Node<->Python 1:1 parity)
            {"job": {"title": "CT1 Radiology Apprentice", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Radiology apprentice."}, "as_of": "2027-01-02"},
            {"job": {"title": "CT1 Pathology Manager", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage pathology lab."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST1 ENT Coordinator", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "ENT booking coordinator."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST1 Radiology Administrator", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Radiology administration."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Cardiology Buyer", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Cardiology procurement buyer."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Pathology Courier", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Pathology specimen courier."}, "as_of": "2027-01-02"},
            {"job": {"title": "Trainee Accountant CT1", "company": "Retail Co", "salary": "£24,000", "salary_max": 24000, "desc_plain": "Trainee accountant."}, "as_of": "2027-01-02"},
            {"job": {"title": "Trainee Estate Agent CT2", "company": "Property Co", "salary": "£28,000", "salary_max": 28000, "desc_plain": "Residential sales trainee."}, "as_of": "2027-01-02"},
            {"job": {"title": "Trainee Manager ST4", "company": "Retail Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Store management trainee."}, "as_of": "2027-01-02"},
            {"job": {"title": "Graduate Trainee Buyer - Stoke ST4", "company": "Retail Co", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Graduate buying scheme."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3+ Emergency Medicine", "company": "NHS Trust", "salary": "", "salary_max": 0, "desc_plain": "Emergency medicine registrar. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4+ Paediatrics", "company": "NHS Trust", "salary": "£49,000", "salary_max": 49000, "desc_plain": "Paediatrics specialty doctor. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Paediatrics ST3", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Paediatrics training post. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Emergency Medicine ST4", "company": "NHS Trust", "salary": "", "salary_max": 0, "desc_plain": "Emergency medicine training post. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Empty House Officer", "company": "City Council", "salary": "£28,000", "salary_max": 28000, "desc_plain": "Bring empty residential properties back into use."}, "as_of": "2027-01-02"},
            {"job": {"title": "Resident Doctor Support Officer", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Admin support for resident doctors."}, "as_of": "2027-01-02"},
            {"job": {"title": "Doctors Mess Manager", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage the doctors mess facilities."}, "as_of": "2027-01-02"},
            {"job": {"title": "Doctors Assistant", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Assist doctors with admin."}, "as_of": "2027-01-02"},
            {"job": {"title": "GP Relationship Manager", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Manage GP liaison relationships."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Nail Academy", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach nail technician courses."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "London Academy of Dance", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach dance classes."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Academy of Music", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach music lessons."}, "as_of": "2027-01-02"},
            # Claude Opus Round 6 regressions (Node<->Python 1:1 parity)
            {"job": {"title": "ST3 Obstetrics and Gynaecology", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/20", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3+ Obstetrics & Gynaecology", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/21", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Obstetrics and Gynaecology ST3", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/22", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3 Obstetrics and Gynaecology Registrar", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/23", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty registrar. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3 Trauma and Orthopaedics", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/24", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3 Trauma & Orthopaedics", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/25", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Medical Oncology", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/26", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Clinical Radiology", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/27", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Geriatric Medicine", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/28", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Acute Internal Medicine", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/29", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 General Adult Psychiatry", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/30", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3 Paediatric Surgery", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/31", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST3 Orthopaedic Surgery", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/32", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Paediatrics (ST3)", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/33", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Emergency Medicine (ST4+)", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/34", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Specialty training. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Doctors Surgery Manager", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/35", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Manage surgery operations. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "GP Surgery Manager", "company": "NHS Trust", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/36", "salary": "£65,048", "salary_max": 65048, "desc_plain": "Manage GP surgery operations. Not all roles are eligible for visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "ST4 Cardiology - Buyer", "company": "NHS Trust", "salary": "£38,000", "salary_max": 38000, "desc_plain": "Cardiology procurement buyer."}, "as_of": "2027-01-02"},
            {"job": {"title": "Teacher", "company": "Nails Academy", "salary": "£33,000", "salary_max": 33000, "desc_plain": "Teach nail courses."}, "as_of": "2027-01-02"},
            # Rev 34 cross-process in_uk_switch_only / in_uk_scoped parity checks
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship to applicants switching from a Student or Graduate visa. Not open to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship and relocation support (UK residents only)."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We provide care for people living in the UK and offer visa sponsorship. Not open to overseas applicants."}, "as_of": "2027-01-02"},
            # Rev 35 cross-process parity checks (NMC condition, perk limit, senior care worker in-UK, Graduate visa holders)
            {"job": {"title": "Band 5 Staff Nurse", "company": "NHS Foundation Trust", "salary": "£31,000 - £37,000", "salary_max": 37000, "desc_plain": "We offer Skilled Worker visa sponsorship. Overseas nurses without NMC registration will not be considered."}, "as_of": "2027-01-02"},
            {"job": {"title": "Band 5 Staff Nurse", "company": "NHS Foundation Trust", "salary": "£31,000 - £37,000", "salary_max": 37000, "desc_plain": "We offer Skilled Worker visa sponsorship. Overseas candidates are not eligible for relocation support."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Care Worker", "company": "Care Home Group", "salary": "£28,000", "salary_max": 28000, "desc_plain": "We can sponsor Skilled Worker visas for senior care workers already in the UK. Not open to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We can sponsor Skilled Worker visas for Graduate visa holders already in the UK. We cannot sponsor overseas applicants."}, "as_of": "2027-01-02"},
            # Rev 36 cross-process parity checks (tri-state fail-safe, paired minimal diffs, passive & same-sentence in-UK)
            {"job": {"title": "Band 5 Staff Nurse", "company": "NHS Foundation Trust", "salary": "£31,000 - £37,000", "salary_max": 37000, "desc_plain": "We offer Skilled Worker visa sponsorship for this role. Overseas applicants are not eligible for this Band 5 post."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for our growing team based in the UK. UK residents only."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer Skilled Worker visa sponsorship. Overseas engineers without chartered status will not be considered."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Care Worker", "company": "Care Home Group", "salary": "£28,000", "salary_max": 28000, "desc_plain": "We can sponsor Skilled Worker visas for care workers already in the UK, but we cannot sponsor overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Senior Care Worker", "company": "Care Home Group", "salary": "£28,000", "salary_max": 28000, "desc_plain": "We can sponsor Skilled Worker visas for care workers already in the UK. Sponsorship is not available to overseas applicants."}, "as_of": "2027-01-02"},
            # Rev 37 cross-process parity checks (perk-as-subject, unlisted perk, role-as-subject, compound NMC + hired)
            {"job": {"title": "Band 5 Staff Nurse", "company": "NHS Foundation Trust", "salary": "£31,000 - £37,000", "salary_max": 37000, "desc_plain": "We offer visa sponsorship to overseas applicants. Relocation support is not available to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Our employee assistance programme is not available to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Some of our other roles are not open to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<li>Visa sponsorship provided</li><li>This vacancy is not open to overseas applicants</li>"}, "as_of": "2027-01-02"},
            # Rev 38 cross-process parity checks (bracket/comma/and perk subjects, other-roles reverse, contractions)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<ul><li>Visa sponsorship provided</li><li>Relocation support (not available to overseas applicants)</li><li>Pension</li></ul>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship and relocation support, not available to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Overseas applicants cannot be considered for our other roles."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. This role is not currently open to overseas applicants."}, "as_of": "2027-01-02"},
            # Rev 39 cross-process parity checks (em/en-dash, anaphoric but/however, hybrid working, metadata comma-stitch, agency variants, singular city)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<ul><li>Visa sponsorship provided</li><li>Relocation support \u2013 not available to overseas applicants</li><li>Pension</li></ul>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. Relocation support is offered; however, it is not available to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. Hybrid working is not available to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship, \u00a350,000, not open to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. No overseas applicants or agencies."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. This role in Glasgow is not open to overseas applicants."}, "as_of": "2027-01-02"},
            # Rev 40 cross-process parity checks (no-verb, adverbs, though, |/<br>/<h3>/<table>, recruitment agencies, £50k p.a. / 37.5 hrs)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<ul><li>Visa sponsorship provided</li><li>Relocation support not available to overseas applicants</li><li>Pension</li></ul>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Relocation support \u2013 unfortunately not available to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<p>We offer visa sponsorship.</p><h3>Relocation support</h3><p>Not available to overseas applicants.</p>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<table><tr><td>Visa sponsorship</td><td>Yes</td></tr><tr><td>Relocation support</td><td>Not available to overseas applicants</td></tr></table>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. Hybrid working \u2013 not open to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. No overseas applicants or recruitment agencies."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship, \u00a350,000 per annum, not open to overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship, 37.5 hours per week, not open to overseas applicants."}, "as_of": "2027-01-02"},
            # Rev 41 cross-process parity checks (sibling bullets, eligibility headings, all-verb subject/scope, p.a. metadata, recruitment consultants)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<ul><li>Visa sponsorship provided</li><li>Pension</li><li>Not open to overseas applicants</li></ul>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<p>We offer visa sponsorship.</p><h3>Who can apply</h3><p>Not open to overseas applicants.</p>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Our other roles cannot accept overseas applicants."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. We offer a welcome bonus, but overseas applicants are not eligible."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<p>We offer visa sponsorship.</p><h3>Relocation support</h3><p>Overseas applicants are not eligible.</p>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<p>We offer visa sponsorship.</p><h3>\u00a350,000 p.a.</h3><p>Not open to overseas applicants.</p>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. No overseas applicants or recruitment consultants."}, "as_of": "2027-01-02"},
            # Rev 42 cross-process parity checks (B1 equal-opps/BSL/once employed/interviewed, B2 whole-advert bidirectional scan, Idea interrogative headings & p.w./p.m.)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Overseas candidates will not be considered less favourably than UK candidates."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Applicants must be British Sign Language users."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. You must be a UK resident once employed."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. UK applicants only will be interviewed in person; others by Teams."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. The role is based in London. UK applicants only."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "Not open to overseas applicants. Full training is given. We offer visa sponsorship."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<p>We offer visa sponsorship.</p><h3>Who can apply?</h3><p>Not open to overseas applicants.</p>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "<p>We offer visa sponsorship.</p><p>\u00a330,000 p.a. + bonus</p><p>Not open to overseas applicants.</p>"}, "as_of": "2027-01-02"},
            # Rev 43 cross-process parity checks (Claude Opus R12 B1/B2 + Idea R42 Conditions 1-3)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Applicants must be British to apply."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Applicants must be British Foo certified."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. UK applicants only will be invited to interview."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. To qualify for the bonus, you must be a UK resident."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. To be eligible for the car scheme, you must hold a UK passport."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Refer a friend: you must be a UK resident to claim the reward."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. To join the employee savings club, you must be a UK resident."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship. Can overseas candidates apply? No, UK applicants only."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. We cannot hire overseas applicants as a risk to project delivery."}, "as_of": "2027-01-02"},
            # Rev 44 cross-process parity checks (Claude Opus R13 B1/B2/non-blocking + Idea R43 pre-'?' & role-prefix precedence)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. You must be a UK resident for the pension scheme administrator role."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. UK applicants only for grant funding reasons."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. You must be a UK resident to claim the welcome bonus."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. For the cycle to work scheme, you must be a UK resident."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. Residency: you must be a UK resident."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. UK applicants only \u2014 questions? Contact hr@acme.co.uk."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "desc_plain": "We offer visa sponsorship for this role. For this role, you must be a UK resident to claim the reward."}, "as_of": "2027-01-02"},
            # Rev 45 cross-process parity checks (Claude Opus R14 B1/B2 + Idea R44 Conditions 1-3)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. UK applicants only, any questions? Email us."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. UK applicants only: questions? Email us."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must be a UK resident or relocate to the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must have a valid UK passport, BRP or eVisa for identity checks."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. Applicants must be UK residents or overseas nurses with NMC registration."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. Residency: UK only."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. For our UK roles, you must be a UK resident to claim the reward."}, "as_of": "2027-01-02"},
            # Rev 46 cross-process parity checks (Claude Opus R15 B1/B2/non-blocking + Idea R45 Conditions 1 & 3)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. Must be a UK resident, interested? Apply now."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. London office - UK applicants only, interested? Apply now."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must be a UK resident on your start date."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must have a UK passport or national ID card."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must have a UK passport or the right to work in the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. If you are a UK resident please apply, overseas applicants need not apply."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. Residency: UK only (no exceptions)."}, "as_of": "2027-01-02"},
            # Rev 48 cross-process parity checks (Option B B1/B2/B3 + plural start dates)
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We do not offer visa sponsorship, interested? Apply now."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must have a UK passport or share code when applying."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. You must be a UK passport holder or right to work in the UK."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "We offer visa sponsorship for this role. If you are a UK resident please apply, only UK applicants will be considered."}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "<p>We offer visa sponsorship for this role.</p><table><tr><td>Location</td><td>UK only</td></tr></table>"}, "as_of": "2027-01-02"},
            {"job": {"title": "Software Engineer", "company": "Acme UK", "salary": "£65,000", "salary_max": 65000, "visa_routes": "Skilled Worker", "desc_plain": "<p>We offer visa sponsorship for this role.</p><table><tr><td>Residency</td><td>UK only</td></tr></table>"}, "as_of": "2027-01-02"},
        ]
        all_inputs = [
            {**c["job"], "as_of": c.get("as_of") or "2026-12-28"}
            for c in [*self.label_cases, *extra_jobs]
        ]

        js_script = (
            f"import {{ evaluateSponsorshipVerdict }} from 'file:///{web_verdict_js.as_posix()}';\n"
            f"import {{ readSponsorshipWording }} from 'file:///{(web_verdict_js.parent / 'job-signals.js').as_posix()}';\n"
            f"import {{ SOC_RULES }} from 'file:///{(web_verdict_js.parent / 'soc-matcher.js').as_posix()}';\n"
            "let raw = '';\n"
            "for await (const chunk of process.stdin) raw += chunk;\n"
            "const { items, wordings } = JSON.parse(raw);\n"
            "const results = items.map((j) => evaluateSponsorshipVerdict(j));\n"
            "const wordingResults = wordings.map((w) => { const r = readSponsorshipWording(w); return { signal: r.signal, inUkScoped: Boolean(r.inUkScoped) }; });\n"
            "process.stdout.write(JSON.stringify({ ruleCount: SOC_RULES.length, results, wordingResults }));\n"
        )
        wording_texts = [c["text"] for c in self.wording_cases]
        proc = subprocess.run(
            [node_bin, "--input-type=module", "-e", js_script],
            input=json.dumps({"items": all_inputs, "wordings": wording_texts}),
            text=True,
            capture_output=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(len(SOC_RULES), payload["ruleCount"], "JS and Python SOC_RULES count must match 1:1")

        for idx, (txt, js_w) in enumerate(zip(wording_texts, payload["wordingResults"])):
            py_w = read_sponsorship_wording(txt)
            self.assertEqual(py_w["signal"], js_w["signal"], f"Wording parity mismatch #{idx} ({txt!r}): py={py_w} vs js={js_w}")
            self.assertEqual(bool(py_w.get("in_uk_scoped", False)), bool(js_w["inUkScoped"]), f"in_uk_scoped parity mismatch #{idx} ({txt!r}): py={py_w} vs js={js_w}")

        for idx, (inp, js_res) in enumerate(zip(all_inputs, payload["results"])):
            py_res = evaluate_sponsorship_verdict(inp)
            self.assertEqual(py_res["verdict"], js_res["verdict"], f"Parity mismatch #{idx} ({inp['title']}): py={py_res} vs js={js_res}")
            self.assertEqual(py_res["verdict_label"], js_res["verdict_label"])
            self.assertEqual(py_res["in_uk_only"], js_res["in_uk_only"])
            self.assertEqual(bool(py_res.get("in_uk_switch_only", False)), bool(js_res.get("in_uk_switch_only", False)))
            self.assertEqual(py_res["effective_salary_annual"], js_res["effective_salary_annual"])
            self.assertEqual(py_res["sponsorship_confirmed"], js_res["sponsorship_confirmed_effective"])
            self.assertEqual(py_res["verdict_reasons"], js_res["verdict_reasons"], f"Reasons mismatch #{idx} ({inp['title']})")

    def test_unmatched_soc_41700_gap_and_strict_table3_exemption(self) -> None:
        # AMP Group Practice Operations Manager (£40k) must be May Not Sponsor (both plain & jobs.nhs.uk)
        for url in ("", "https://www.jobs.nhs.uk/candidate/jobadvert/12345"):
            amp = evaluate_sponsorship_verdict({
                "title": "Operations Manager",
                "company": "AMP Group Practice",
                "url": url,
                "salary": "£35,000 - £40,000",
                "salary_max": 40000,
                "desc_plain": "Manage primary care practice operations across Doncaster.",
                "as_of": "2027-01-02",
            })
            self.assertIsNone(match_soc_for_title("Operations Manager"))
            self.assertEqual(amp["verdict"], "unlikely")
            self.assertEqual(amp["verdict_label"], "May Not Sponsor")
            self.assertIn("£41,700", amp["verdict_reasons"][0])
            self.assertIn("£33,400 STEM / £37,500 non-STEM", amp["verdict_reasons"][0])

        # Non-exempt £35k -> STEM PhD £33,400 floor copy (no non-STEM PhD claim)
        mid = evaluate_sponsorship_verdict({
            "title": "Operations Coordinator",
            "company": "Acme Ltd",
            "salary": "£35,000",
            "salary_max": 35000,
            "desc_plain": "Coordinate operations.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(mid["verdict"], "unlikely")
        self.assertIn("£33,400 floor", mid["verdict_reasons"][0])
        self.assertNotIn("£37,500 non-STEM", mid["verdict_reasons"][0])

        # Explicit refusal on £38k unmatched SOC stays ruled_out with refusal at verdict_reasons[0]
        ref = evaluate_sponsorship_verdict({
            "title": "Operations Manager",
            "company": "Acme Ltd",
            "salary": "£38,000",
            "salary_max": 38000,
            "desc_plain": "We are unable to offer visa sponsorship for this role.",
            "as_of": "2027-01-02",
        })
        self.assertEqual(ref["verdict"], "ruled_out")
        self.assertIn("not offered", ref["verdict_reasons"][0].lower())

        # Practitioner-guarded SOCs & non-clinical NHS/uni roles
        self.assertIsNone(match_soc_for_title("Nurse Recruitment Coordinator"))
        self.assertIsNone(match_soc_for_title("Doctor Rota Coordinator"))
        self.assertEqual(match_soc_for_title("Technical Recruiter")["soc"], "3571")
        self.assertEqual(match_soc_for_title("Microbiologist")["soc"], "2112")
        self.assertEqual(match_soc_for_title("Consultant Microbiologist")["soc"], "2212")
        self.assertEqual(match_soc_for_title("Dental Hygienist")["soc"], "3213")
        self.assertEqual(match_soc_for_title("Nursery Practitioner")["soc"], "3232")
        self.assertEqual(match_soc_for_title("Phlebotomist")["soc"], "6131")
        self.assertEqual(match_soc_for_title("Band 5 Audiologist")["soc"], "2259")
        self.assertEqual(match_soc_for_title("SENCO")["soc"], "2316")
        self.assertEqual(match_soc_for_title("Secondary Art Teacher")["soc"], "2313")
        self.assertIsNone(match_soc_for_title("TEFL Teacher"))


if __name__ == "__main__":
    unittest.main()
