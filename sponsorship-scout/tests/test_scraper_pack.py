import asyncio
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
import warnings
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "src"), os.path.join(REPO_ROOT, "scripts")]
from fakes import FakeClock, FakeResponse, FakeSession, FakeSupabase, install_supabase

install_supabase(FakeSupabase())
import sync_d1
from sponsorship_scout import cli as scout_cli
from sponsorship_scout.ats import (
    adzuna_api,
    ashby,
    dwp_digital,
    greenhouse,
    jobs_ac_uk,
    lever,
    moj_justice,
    nhs_scotland,
    oracle,
    reed_api,
    rippling,
    smartrecruiters,
    teaching_vacancies,
    teamtailor,
    tracjobs,
    workable,
    workday,
)
from sponsorship_scout.core import db_cache, engine, licence_gate, source_store, uk_sponsors
from sponsorship_scout.core.config import Config, Profile, SupabaseDestination
from sponsorship_scout.core.db_cache import get_job_id_from_url as jid
from sponsorship_scout.core.source_store import SourceStore, board_from_job_url, board_from_url, set_store
from sponsorship_scout.destinations import supabase as dest_supabase
from sponsorship_scout.destinations.supabase import send_to_supabase

warnings.simplefilter("ignore", DeprecationWarning)
run = asyncio.run

FROZEN_NOW = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
LONG = "<p>" + "You will design and build useful things with a friendly team in our London office. " * 4 + "</p>"
REFUSES = "<p>We are unable to offer visa sponsorship for this role. " + "Lots more about the role. " * 6 + "</p>"


def ago(**k) -> str:
    return (source_store.NOW() - timedelta(**k)).isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        self._now = FROZEN_NOW
        self._real = []
        self.swap(source_store, "NOW", lambda: self._now)
        self.swap(dest_supabase, "NOW", lambda: self._now)
        self.swap(engine, "NOW", lambda: self._now)
        self.swap(scout_cli, "NOW", lambda: self._now)
        self.swap(db_cache, "_RETRY_BACKOFFS", (0.0, 0.0))
        self.swap(dest_supabase, "_RETRY_BACKOFFS", (0.0, 0.0))
        db_cache.reset_prefetch_failure()
        self.store = SourceStore()
        set_store(self.store)
        licence_gate.set_sponsors(None)
        self._saved_private_mapping = dict(uk_sponsors.PRIVATE_COMPANY_MAPPING)
        self._saved_warned_stale = set(uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS)
        self.swap(uk_sponsors, "_PRIVATE_SOURCES_LOADED", uk_sponsors._PRIVATE_SOURCES_LOADED)
        self.swap(uk_sponsors, "_LAST_PRIVATE_SOURCES_COUNT", uk_sponsors._LAST_PRIVATE_SOURCES_COUNT)
        uk_sponsors.PRIVATE_COMPANY_MAPPING.clear()
        uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS.clear()
        self.clock = FakeClock()
        for mod in (teamtailor, oracle, workable, reed_api, adzuna_api, tracjobs, jobs_ac_uk, nhs_scotland, teaching_vacancies, moj_justice):
            self.swap(
                mod,
                "asyncio",
                types.SimpleNamespace(
                    sleep=self.clock.sleep,
                    TimeoutError=asyncio.TimeoutError,
                    Semaphore=asyncio.Semaphore,
                    gather=asyncio.gather,
                    to_thread=self._inline_thread,
                ),
            )

    @staticmethod
    async def _inline_thread(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    def advance_time(self, **kwargs):
        self._now = self._now + timedelta(**kwargs)

    def swap(self, mod, name, value):
        self._real.append((mod, name, getattr(mod, name)))
        setattr(mod, name, value)

    def tearDown(self):
        uk_sponsors.PRIVATE_COMPANY_MAPPING.clear()
        uk_sponsors.PRIVATE_COMPANY_MAPPING.update(self._saved_private_mapping)
        uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS.clear()
        uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS.update(self._saved_warned_stale)
        for mod, name, value in reversed(self._real):
            setattr(mod, name, value)
        set_store(None)
        licence_gate.set_sponsors(None)
        db_cache.reset_prefetch_failure()


# ------------------------------------------------------------------ Workday
class FakeWorkday:
    """Boards in `blocked` always answer 429, with no waiting time named, as in the 27 December log."""
    def __init__(self, blocked=(), jobs=20):
        self.blocked, self.jobs, self.log, self.clock = set(blocked), jobs, [], None

    def session(self, origin, _referer):
        outer, tenant = self, re.match(r"https://([^.]+)", origin)[1]

        class Reply:
            def __init__(self, code, body=None):
                self.status_code, self.headers, self.body = code, {}, body

            def json(self):
                return self.body

        class Session:
            headers, cookies = {}, {}

            def answer(self, kind, body=None):
                outer.clock.now += 0.4
                code = 429 if tenant in outer.blocked else 200
                outer.log.append((tenant, kind, code))
                return Reply(code, body)

            def get(self, url, **_):
                if "/wday/cxs/" in url:
                    return self.answer("advert", {"jobPostingInfo": {"title": "Engineer", "location": "London", "jobDescription": LONG}})
                return self.answer("page")

            def post(self, url, json=None, **_):
                facets = [{
                    "facetParameter": "locationCountry",
                    "values": [{"id": workday.WORKDAY_UK_COUNTRY_ID, "descriptor": "United Kingdom", "count": outer.jobs}],
                }]
                a = json["offset"]
                rows = [
                    {"title": f"Engineer {i}", "externalPath": f"/job/London/E_{i}", "locationsText": "London"}
                    for i in range(a, min(a + 20, outer.jobs))
                ]
                return self.answer(
                    "filtered" if json["appliedFacets"] else "unfiltered",
                    {"total": outer.jobs, "facets": facets, "jobPostings": rows},
                )

            def close(self):
                pass

        return Session()


class WorkdayTests(Base):
    names = ["rollsroyce", "gsk", "accenture", "a1", "a2", "a3", "barclays", "b1", "b2", "b3", "lloyds", "c1", "c2", "c3", "c4"]

    def go(self, fake, names=None, known=(), all_stored=(), reread_budget=None):
        fake.clock = self.clock

        async def thread(f):
            return f()

        self.swap(workday, "asyncio", types.SimpleNamespace(sleep=self.clock.sleep, to_thread=thread))
        self.swap(workday, "time", self.clock)
        self.swap(workday, "_build_tenant_session", fake.session)
        boards = [dict(tenant=t, wd="wd3", site="Careers", company=t) for t in names or self.names]
        return run(workday.fetch_workday_boards(None, boards, set(known), all_stored_ids=set(all_stored), reread_budget=reread_budget))

    def test_blocked_boards_do_not_stop_the_others(self):
        fake = FakeWorkday({"rollsroyce", "accenture", "barclays", "lloyds"})
        jobs = self.go(fake)
        self.assertEqual(len({j["company"] for j in jobs}), 11)
        self.assertEqual(len(jobs), 11 * 20)
        refusals = Counter(t for t, _, code in fake.log if code == 429)
        self.assertTrue(all(n == 1 for n in refusals.values()), refusals)

    def test_boards_that_missed_out_go_first_next_time(self):
        fake = FakeWorkday({"rollsroyce", "lloyds"})
        self.go(fake)
        fake.log.clear()
        self.advance_time(hours=6)
        self.go(fake)
        order = list(dict.fromkeys(t for t, _, _ in fake.log))
        self.assertEqual(set(order[:2]), {"rollsroyce", "lloyds"})

    def test_uk_filter_is_remembered(self):
        fake = FakeWorkday()
        self.go(fake, ["gsk"])
        self.assertEqual([k for _, k, _ in fake.log].count("unfiltered"), 1)
        fake.log.clear()
        self.advance_time(hours=6)
        self.go(fake, ["gsk"])
        self.assertEqual([k for _, k, _ in fake.log].count("unfiltered"), 0)

    def test_stored_jobs_are_refreshed_without_reading_adverts(self):
        fake = FakeWorkday(jobs=45)
        known = {jid(f"https://gsk.wd3.myworkdayjobs.com/Careers/job/London/E_{i}") for i in range(45)}
        jobs = self.go(fake, ["gsk"], known)
        self.assertEqual(len(jobs), 45)
        self.assertTrue(all(j["_already_in_db"] for j in jobs))
        self.assertNotIn("advert", [k for _, k, _ in fake.log])

    def test_a_refusal_never_counts_as_a_full_read(self):
        self.go(FakeWorkday({"gsk"}), ["gsk"])
        self.assertFalse(self.store.read_since("workday", "gsk|wd3|careers", ago(days=30)))
        self.go(FakeWorkday(), ["gsk"])
        self.assertTrue(self.store.read_since("workday", "gsk|wd3|careers", ago(days=1)))

    def test_stops_when_every_board_refuses(self):
        fake = FakeWorkday(self.names)
        self.assertEqual(self.go(fake), [])
        self.assertLess(len(fake.log), 2 * workday.REFUSED_BOARDS_LIMIT + 1)

    def test_workday_query_mode_narrower_blocks_step_2b(self):
        # Verify 4-mode rank + office_ids[:50] truncation cap + 4-read reset
        many_offices = [{
            "facetParameter": "locations",
            "values": [{"id": f"loc-{i}", "descriptor": f"London Office {i}", "count": 1} for i in range(55)],
        }]
        param, ids, _, is_country, offices_capped = workday._find_uk_facet_filter(many_offices)
        self.assertEqual(param, "locations")
        self.assertEqual(len(ids), 50)
        self.assertFalse(is_country)
        self.assertTrue(offices_capped)

        # Unfiltered -> text downgrade across 3 runs blocks Step 2b; 4th stable read promotes mode & clears prev_ok_at
        key = "acme|wd3|careers"
        mode_to_serve = ["unfiltered"]

        def make_sess(origin, _ref):
            class Reply:
                def __init__(self, code, body=None):
                    self.status_code, self.headers, self.body = code, {}, body
                def json(self):
                    return self.body

            class S:
                headers, cookies = {}, {}
                def get(self, url, **_):
                    return Reply(200, {"jobPostingInfo": {"title": "Eng", "location": "London", "jobDescription": LONG}})
                def post(self, url, json=None, **_):
                    if mode_to_serve[0] == "unfiltered":
                        return Reply(200, {"total": 1, "facets": [], "jobPostings": [{"title": "Eng", "externalPath": "/job/London/1", "locationsText": "London"}]})
                    if not json.get("searchText"):
                        return Reply(200, {"total": 300, "facets": [], "jobPostings": [{"title": "US Role", "externalPath": "/job/NY/9", "locationsText": "New York, USA"}]})
                    return Reply(200, {"total": 1, "facets": [], "jobPostings": [{"title": "Eng", "externalPath": "/job/London/1", "locationsText": "London"}]})
                def close(self):
                    pass
            return S()

        self.swap(workday, "asyncio", types.SimpleNamespace(sleep=self.clock.sleep, to_thread=self._inline_thread))
        self.swap(workday, "time", self.clock)
        self.swap(workday, "_build_tenant_session", make_sess)
        boards = [dict(tenant="acme", wd="wd3", site="Careers", company="Acme")]
        t0 = ago(hours=10)
        run(workday.fetch_workday_boards(None, boards))
        self.assertEqual(self.store.get("workday", key)["extra"]["best_query_mode"], "unfiltered")

        # Downgrade to 'text': 3 consecutive reads must NOT advance last_ok_at (0 deletions in Step 2b!)
        mode_to_serve[0] = "text"
        before_ok = self.store.get("workday", key)["last_ok_at"]
        for i in range(3):
            self.advance_time(hours=6)
            run(workday.fetch_workday_boards(None, boards))
            self.assertEqual(self.store.get("workday", key)["last_ok_at"], before_ok)
            self.assertFalse(self.store.read_twice_since("workday", key, before_ok))
            self.assertEqual(self.store.get("workday", key)["extra"]["mode_streak"], i + 1)

        # 4th consecutive complete read in 'text' promotes best_query_mode & clears prev_ok_at
        self.advance_time(hours=6)
        run(workday.fetch_workday_boards(None, boards))
        self.assertEqual(self.store.get("workday", key)["extra"]["best_query_mode"], "text")
        self.assertIsNone(self.store.get("workday", key)["extra"].get("prev_ok_at"))
        self.assertFalse(self.store.read_twice_since("workday", key, before_ok))

        # 1 more clean read -> now read_twice_since is still False until a 2nd read strictly after promoted read
        promoted_at = self.store.get("workday", key)["last_ok_at"]
        self.advance_time(hours=6)
        run(workday.fetch_workday_boards(None, boards))
        self.assertTrue(self.store.read_twice_since("workday", key, before_ok))
        self.assertFalse(self.store.read_twice_since("workday", key, promoted_at))


# ------------------------------------------------------------------ Workable
def workable_job(code, country="GB", text=LONG):
    return {
        "title": "Engineer", "shortcode": code, "published_on": "2026-12-11", "telecommuting": False,
        "description": text,
        "locations": [{"country": "United Kingdom", "countryCode": country, "city": "Sedgefield"}],
    }


class WorkableTests(Base):
    def test_one_request_reads_the_whole_company(self):
        body = {"name": "Filtronic", "jobs": [workable_job("A1"), workable_job("A2"), workable_job("US", "US")]}
        s = FakeSession(lambda u, p: FakeResponse(200, body))
        known = {jid(f"https://apply.workable.com/filtronic/j/{c}/") for c in ("A1", "A2")}
        _, jobs = run(workable.fetch_workable(s, "filtronic", known))
        self.assertEqual(len(s.calls), 1)
        self.assertEqual([j["url"] for j in jobs], ["https://apply.workable.com/filtronic/j/A1/", "https://apply.workable.com/filtronic/j/A2/"])

    def test_waits_the_full_time_asked(self):
        answers = [FakeResponse(429, headers={"Retry-After": "75"}), FakeResponse(200, {"jobs": []})]
        s, before = FakeSession(lambda u, p: answers.pop(0)), self.clock.now
        run(workable.fetch_workable(s, "x"))
        self.assertGreaterEqual(self.clock.now - before, 75)

    def test_second_refusal_stops_workable(self):
        s, state = FakeSession(lambda u, p: FakeResponse(429)), {}
        for name in ("a", "b", "c"):
            run(workable.fetch_workable(s, name, state=state))
        self.assertEqual(len(s.calls), 2)
        self.assertTrue(state["aborted"])

    def test_form_refusal_is_remembered(self):
        form = [{"fields": [{"id": "q", "label": "We cannot offer visa sponsorship. Do you have the right to work in the UK?",
                             "type": "boolean", "required": True}]}]
        s = FakeSession(lambda u, p: FakeResponse(200, form if u.endswith("/form") else {"jobs": [workable_job("A1")]}))
        self.swap(workable, "excludes_visa_sponsorship_in_form", lambda fields, title="": "cannot offer" in str(fields))
        self.assertEqual(run(workable.fetch_workable(s, "x"))[1], [])
        self.assertEqual(run(workable.fetch_workable(s, "x"))[1], [])
        self.assertEqual(sum(c.endswith("/form") for c in s.calls), 1)

    def test_job_waits_when_its_form_cannot_be_read(self):
        s = FakeSession(lambda u, p: FakeResponse(500) if u.endswith("/form") else FakeResponse(200, {"jobs": [workable_job("A1")]}))
        state = {}
        self.assertEqual(run(workable.fetch_workable(s, "x", state=state))[1], [])
        self.assertEqual(state["waiting"], 1)

    def test_no_form_request_when_the_advert_already_refuses(self):
        s = FakeSession(lambda u, p: FakeResponse(200, {"jobs": [workable_job("A1", text=REFUSES)]}))
        run(workable.fetch_workable(s, "x"))
        self.assertEqual(len(s.calls), 1)


# ------------------------------------------------------------------ Teamtailor
def feed(*items, title="Example Ltd"):
    body = "".join(
        f"<item><title>{t}</title><description>&lt;p&gt;{'Useful work with a kind team. ' * 5}&lt;/p&gt;</description>"
        f"<pubDate>Fri, 18 Dec 2026 10:07:01 +0100</pubDate><link>https://careers.example.com/jobs/{n}-role</link>"
        f"<remoteStatus>{remote}</remoteStatus><tt:locations><tt:location><tt:city>{city}</tt:city>"
        f"<tt:country>{country}</tt:country></tt:location></tt:locations></item>"
        for n, t, city, country, remote in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">'
        f"<channel><title>{title}</title>{body}</channel></rss>"
    )


class TeamtailorTests(Base):
    def test_reads_uk_jobs_only(self):
        s = FakeSession(lambda u, p: FakeResponse(200, feed(
            (1, "Designer", "Stockholm", "Sweden", "hybrid"),
            (2, "Engineer", "Leeds", "United Kingdom", "fully"),
        )))
        company, jobs = run(teamtailor.fetch_teamtailor(s, "example"))
        self.assertEqual(company, "Example Ltd")
        self.assertEqual([(j["title"], j["url"]) for j in jobs], [("Engineer", "https://example.teamtailor.com/jobs/2-role")])
        self.assertIn("Remote", jobs[0]["location"])
        self.assertTrue(jobs[0]["posted_at"].startswith("2026-12-18"))
        self.assertGreater(len(jobs[0]["description"]), 80)

    def test_reads_every_page(self):
        pages = {
            "0": [(i, "Engineer", "Leeds", "United Kingdom", "none") for i in range(200)],
            "200": [(i, "Engineer", "Leeds", "United Kingdom", "none") for i in range(200, 230)],
        }
        s = FakeSession(lambda u, p: FakeResponse(200, feed(*pages[p["offset"]])))
        self.assertEqual(len(run(teamtailor.fetch_teamtailor(s, "example"))[1]), 230)

    def test_unknown_company_is_not_stored(self):
        s = FakeSession(lambda u, p: FakeResponse(404, "nothing here"))
        self.assertEqual(run(teamtailor.fetch_teamtailor(s, "nobody"))[1], [])
        self.assertEqual(self.store.sources, {})

    def test_a_broken_feed_is_a_failure_not_an_empty_board(self):
        s = FakeSession(lambda u, p: FakeResponse(200, "<html>Back soon</html>"))
        run(teamtailor.fetch_teamtailor(s, "example"))
        self.assertFalse(self.store.read_since("teamtailor", "example.teamtailor.com", ago(days=9)))

    def test_teamtailor_rejects_doctype_entity(self):
        xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><channel><title>X</title></channel></rss>'
        with self.assertRaises(ValueError):
            teamtailor.parse_feed(xxe, "evil.teamtailor.com")


# ------------------------------------------------------------------ Oracle
class OracleTests(Base):
    board = "fa-eqid-saasfaprod1.fa.ocs.oraclecloud.com|CX_1"

    def site(self, count=30, foreign=5):
        rows = [
            {
                "Id": str(i), "Title": f"Buyer {i}",
                "PrimaryLocation": "United Kingdom" if i >= foreign else "India",
                "PrimaryLocationCountry": "GB" if i >= foreign else "IN",
            }
            for i in range(count)
        ]

        def route(url, _):
            if "Details" in url:
                return FakeResponse(200, {"items": [{
                    "Title": "Buyer - Goodmove", "ExternalDescriptionStr": LONG, "PrimaryLocation": "United Kingdom",
                    "PrimaryLocationCountry": "GB", "ExternalPostedStartDate": "2026-12-24T09:50:18+00:00",
                    "ExternalPostedEndDate": "2027-01-03T09:50:19+00:00", "WorkplaceTypeCode": "ORA_HYBRID",
                    "workLocation": [{"TownOrCity": "London", "Country": "GB"}],
                }]})
            offset = int(re.search(r"offset=(\d+)", url)[1])
            return FakeResponse(200, {"items": [{"TotalJobsCount": count, "requisitionList": rows[offset:offset + 25]}]})

        return FakeSession(route)

    def test_reads_all_pages_and_the_real_advert_fields(self):
        s = self.site()
        _, jobs = run(oracle.fetch_oracle(s, self.board, "Marks & Spencer"))
        self.assertEqual(len(jobs), 25)
        j = jobs[0]
        self.assertEqual((j["location"], j["closing_date"]), ("London, UK", "2027-01-03"))
        self.assertTrue(j["url"].endswith("/hcmUI/CandidateExperience/en/sites/CX_1/job/5"))
        self.assertTrue(self.store.read_since("oracle", self.board.lower(), ago(hours=1)))

    def test_stored_and_turned_down_jobs_cost_nothing(self):
        host, site = self.board.split("|")
        urls = [oracle.job_page_url(host, site, str(i)) for i in range(5, 30)]
        self.store.reject(jid(urls[0]), urls[0], "advert refuses sponsorship")
        s = self.site()
        _, jobs = run(oracle.fetch_oracle(s, self.board, "M&S", {jid(u) for u in urls[1:]}))
        self.assertEqual(len(jobs), 24)
        self.assertFalse(any("Details" in c for c in s.calls))

    def test_refuses_an_address_that_is_not_oracle(self):
        s = self.site()
        self.assertEqual(run(oracle.fetch_oracle(s, "evil.example.com|CX_1", "X"))[1], [])
        self.assertEqual(s.calls, [])


# ------------------------------------------------------------------ Reed & Adzuna
class ReedTests(Base):
    def test_licence_is_checked_before_the_advert_is_read(self):
        licence_gate.set_sponsors({"good engineering limited": {"Skilled Worker"}})
        rows = [
            {
                "jobId": i,
                "employerName": "Good Engineering Limited" if i % 10 == 0 else f"Zzyx Quorp {i}",
                "jobTitle": "Engineer",
                "jobUrl": f"https://www.reed.co.uk/jobs/engineer/{i}",
                "locationName": "Leeds",
            }
            for i in range(1, 101)
        ]
        s = FakeSession(lambda u, p: FakeResponse(200, {"jobDescription": LONG} if "/jobs/" in u else {"results": rows}))
        self.swap(reed_api, "REED_QUERIES", ["engineer"])
        os.environ["REED_API_KEY"] = "test"
        try:
            _, jobs = run(reed_api.fetch_reed_api(s, []))
        finally:
            del os.environ["REED_API_KEY"]
        self.assertEqual(len(jobs), 10)
        self.assertEqual(len(s.calls), 11)

    def test_adzuna_changing_query_string_reuses_stored_id_and_preserves_created_at(self):
        # Pre-existing stored Adzuna duplicates sharing ad_id=55512345 -> oldest created_at wins!
        older_url = "https://www.adzuna.co.uk/land/ad/55512345?se=old_token_1"
        newer_url = "https://www.adzuna.co.uk/land/ad/55512345?se=new_token_2"
        older_id = jid(older_url)
        newer_id = jid(newer_url)
        stored_idx = {
            newer_id: {"id": newer_id, "url": newer_url, "created_at": "2026-12-25T10:00:00+00:00", "company": "Acme Ltd", "title": "Engineer", "location": "London, UK"},
            older_id: {"id": older_id, "url": older_url, "created_at": "2026-12-20T10:00:00+00:00", "company": "Acme Ltd", "title": "Engineer", "location": "London, UK"},
        }
        adz_map = engine._build_stored_adzuna_map(stored_idx)
        self.assertEqual(adz_map["55512345"], older_url)

        self.swap(adzuna_api, "ADZUNA_QUERIES", ["engineer"])
        os.environ["ADZUNA_APP_ID"] = "id"
        os.environ["ADZUNA_APP_KEY"] = "key"
        db = FakeSupabase(jobs=[{
            "id": older_id, "title": "Engineer", "company": "Acme Ltd", "location": "London, UK",
            "url": older_url, "salary": "£55,000", "visa_routes": "Skilled Worker",
            "description": LONG, "sponsorship_confirmed": False, "closing_date": None,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(days=2),
        }])
        install_supabase(db)
        self.swap(dest_supabase, "create_client", lambda *_: db)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            for run_idx in range(3):
                self.advance_time(days=2)
                rotating_url = f"https://www.adzuna.co.uk/land/ad/55512345?se=rotated_{run_idx}&utm={run_idx}"
                s = FakeSession(lambda u, p, ru=rotating_url: FakeResponse(200, {"results": [{
                    "id": "55512345", "title": "Engineer", "company": {"display_name": "Acme Ltd"},
                    "location": {"display_name": "London"}, "redirect_url": ru, "description": LONG,
                }]}))
                _, fetched = run(adzuna_api.fetch_adzuna_api(s, [], stored_adzuna_by_ad_id=adz_map))
                self.assertEqual(len(fetched), 1)
                self.assertEqual(fetched[0]["url"], older_url)
                self.assertEqual(jid(fetched[0]["url"]), older_id)
                send_to_supabase(fetched, stored_jobs_index=stored_idx)
        finally:
            for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "SUPABASE_URL", "SUPABASE_KEY"):
                os.environ.pop(k, None)

        self.assertEqual(len(db.db["jobs"]), 1)
        self.assertEqual(db.db["jobs"][0]["id"], older_id)
        self.assertEqual(db.db["jobs"][0]["created_at"], "2026-12-20T10:00:00+00:00")
        prepared = sync_d1.prepare_uk_records(db.db["jobs"], "2027-01-05")
        self.assertIn(older_id, prepared)


# ------------------------------------------------------------------ Memory & Pagination
class StoreTests(Base):
    def test_listing_addresses_in_the_scrapers_are_recognised(self):
        ats = os.path.join(HERE, "..", "src", "sponsorship_scout", "ats")
        for name in ("greenhouse", "lever", "ashby", "smartrecruiters", "rippling"):
            with open(os.path.join(ats, f"{name}.py"), encoding="utf-8") as f:
                text = f.read()
            urls = [re.sub(r"\{[^}]*\}", "acme", u) for u in re.findall(r"f?[\"'](https://[^\"']+)[\"']", text)]
            self.assertIn((name, "acme"), [board_from_url(u) for u in urls], name)

    def test_boards_are_found_from_job_addresses(self):
        self.assertEqual(board_from_job_url("https://gsk.wd5.myworkdayjobs.com/GSKCareers/job/London/X_1"), ("workday", "gsk|wd5|gskcareers"))
        self.assertEqual(board_from_job_url("https://apply.workable.com/filtronic/j/A1/"), ("workable", "filtronic"))
        self.assertEqual(board_from_job_url("https://acme.teamtailor.com/jobs/2-role"), ("teamtailor", "acme.teamtailor.com"))
        self.assertEqual(board_from_job_url(oracle.job_page_url("x.fa.ocs.oraclecloud.com", "CX_1", "9")), ("oracle", "x.fa.ocs.oraclecloud.com|cx_1"))
        self.assertEqual(board_from_job_url("https://boards.greenhouse.io/acme/jobs/123"), ("greenhouse", "acme"))
        self.assertEqual(board_from_job_url("https://jobs.lever.co/acme/abc"), ("lever", "acme"))
        self.assertEqual(board_from_job_url("https://www.jobs.ac.uk/job/ABC"), ("portal", "jobs.ac.uk"))
        # Security: reject fragment/userinfo/port SSRF bypass URLs in board_from_job_url() & fetch_teamtailor()
        for evil_url in (
            "https://evil.com#a.teamtailor.com/jobs/123",
            "https://evil.com@a.teamtailor.com/jobs/123",
            "https://evil.com:8443/a.teamtailor.com/jobs/123",
            "https://evil.com#jobs.nhs.uk/job/1",
            "https://boards.greenhouse.io/evil#x/jobs/1",
        ):
            self.assertIsNone(board_from_job_url(evil_url), evil_url)
        s_evil = FakeSession(lambda u, p: FakeResponse(200, ""))
        self.assertEqual(run(teamtailor.fetch_teamtailor(s_evil, "evil.com#a"))[1], [])
        self.assertEqual(run(teamtailor.fetch_teamtailor(s_evil, "evil.com@a.teamtailor.com"))[1], [])
        self.assertEqual(run(teamtailor.fetch_teamtailor(s_evil, "169.254.169.254"))[1], [])
        self.assertEqual(run(teamtailor.fetch_teamtailor(s_evil, "metadata.google.internal"))[1], [])
        self.assertEqual(s_evil.calls, [])

    def test_survives_a_restart(self):
        db = FakeSupabase()
        a = SourceStore(db)
        a.note_board("workable", "filtronic", 200, uk_jobs=9)
        a.reject("id1", "https://www.reed.co.uk/jobs/1", "advert refuses sponsorship")
        a.save()
        b = SourceStore(db)
        b.load()
        self.assertEqual([r["slug"] for r in b.known("workable")], ["filtronic"])
        self.assertEqual(b.rejected_ids("reed.co.uk"), {"id1"})

    def test_old_rejections_and_old_rules_are_checked_again(self):
        row = dict(url="https://www.reed.co.uk/jobs/1", reason="advert refuses sponsorship")
        cur_ver = source_store.current_rejection_rules_version()
        db = FakeSupabase(rejected_jobs=[
            dict(row, job_id="old", rules_version=cur_ver, checked_at=ago(days=8)),
            dict(row, job_id="rules", rules_version="2020-01-01", checked_at=ago(days=1)),
            dict(row, job_id="keep", rules_version=cur_ver, checked_at=ago(days=1)),
        ])
        s = SourceStore(db)
        s.load()
        self.assertEqual(set(s.rejected), {"keep"})

    def test_discovery_covers_every_name_once_before_repeating(self):
        names = [f"n{i:03d}" for i in range(10)]
        seen = [n for _ in range(4) for n in self.store.next_slice("lever", names, 3)]
        self.assertEqual(sorted(seen), names)
        self.assertEqual(self.store.next_slice("lever", names, 3), names[:3])

    def test_one_bad_answer_does_not_drop_a_board(self):
        self.store.note_board("lever", "acme", 200, uk_jobs=3)
        for _ in range(2):
            self.store.note_board("lever", "acme", 404)
        self.assertEqual(len(self.store.known("lever")), 1)
        self.store.note_board("lever", "acme", 404)
        self.assertEqual(self.store.known("lever"), [])
        self.assertTrue(self.store.is_missing("lever", "acme"))

    def test_refusals_are_counted(self):
        for i in range(100):
            self.store.note_board("lever", f"c{i}", 429 if i < 10 else 404)
            self.store.note_board("ashby", f"c{i}", 404)
        self.assertEqual(self.store.unhealthy(), {"lever"})
        self.assertEqual(self.store.sources, {})

    def test_requests_are_watched_for_real(self):
        """Proves a real connector counts a real 429 from a local server post-parse."""
        import aiohttp
        from aiohttp import web

        async def go():
            app = web.Application()
            async def handler(r):
                return web.Response(status=429)
            app.router.add_get("/{x:.*}", handler)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            try:
                async with aiohttp.ClientSession() as real_sess:
                    class LocalProxy:
                        def get(self, url, **kw):
                            return real_sess.get(f"http://127.0.0.1:{port}/postings/acme", timeout=5)
                    await lever.fetch_lever(LocalProxy(), "acme", store=self.store)
            finally:
                await runner.cleanup()

        run(go())
        self.assertEqual(self.store.health["lever"], [0, 1])

    def test_source_store_paginates_over_1000_rows_and_fails_closed_on_page2_error(self):
        cur_ver = source_store.current_rejection_rules_version()
        sources_rows = [
            {"platform": "lever", "slug": f"co{i:04d}", "status": "active", "uk_jobs": 2,
             "last_ok_at": ago(hours=1), "last_checked_at": ago(hours=1), "extra": {}}
            for i in range(1250)
        ]
        rej_rows = [
            {"job_id": f"r{i:04d}", "url": f"https://www.reed.co.uk/jobs/{i}",
             "reason": "advert refuses sponsorship", "rules_version": cur_ver, "checked_at": ago(hours=2)}
            for i in range(1250)
        ]
        db = FakeSupabase(job_sources=sources_rows, rejected_jobs=rej_rows)
        s = SourceStore(db)
        s.load()
        self.assertEqual(len(s.sources), 1250)
        self.assertEqual(len(s.rejected), 1250)

        # Page-2 error fails closed (clears partial state and sets usable=False)
        def fail_page2(q):
            if q.name == "job_sources" and q.span and q.span[0] >= 1000:
                raise RuntimeError("transient page 2 502")
        db_bad = FakeSupabase(hook=fail_page2, job_sources=sources_rows, rejected_jobs=rej_rows)
        s_bad = SourceStore(db_bad)
        with self.assertRaises(RuntimeError):
            s_bad.load()
        self.assertFalse(s_bad.usable)
        self.assertEqual(len(s_bad.sources), 0)

        # Verify get_existing_job_ids_with_desc uses .order("id") pagination
        jobs_rows = [
            {"id": f"j{i:04d}", "url": f"https://www.jobs.nhs.uk/job/{i}", "description": LONG}
            for i in range(1100)
        ]
        db_jobs = FakeSupabase(jobs=jobs_rows)
        install_supabase(db_jobs)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            got = db_cache.get_existing_job_ids_with_desc("jobs.nhs.uk")
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        self.assertEqual(len(got), 1100)
        self.assertTrue(all("id" in op["sorts"] for op in db_jobs.ops if op["table"] == "jobs"))

    def test_rejected_jobs_closed_reason_set_and_no_timestamp_refresh(self):
        self.store.reject("bad1", "https://www.reed.co.uk/jobs/1", "employer not on the register")
        self.store.reject("bad2", "https://www.reed.co.uk/jobs/2", "timeout")
        self.assertEqual(self.store.rejected, {})
        self.store.reject("ok1", "https://www.reed.co.uk/jobs/3", "advert refuses sponsorship")
        self.assertIn("ok1", self.store.rejected)
        ts1 = self.store.rejected["ok1"]["checked_at"]
        self.advance_time(hours=5)
        self.assertEqual(self.store.rejected_ids("reed.co.uk"), {"ok1"})
        self.assertEqual(self.store.rejected["ok1"]["checked_at"], ts1)

    def test_source_store_minimal_egress_and_single_7d_prune(self):
        cur_ver = source_store.current_rejection_rules_version()
        db = FakeSupabase(rejected_jobs=[
            {"job_id": "expired_8d", "url": "https://www.reed.co.uk/jobs/8", "reason": "advert refuses sponsorship", "rules_version": cur_ver, "checked_at": ago(days=8)},
            {"job_id": "fresh_2d", "url": "https://www.reed.co.uk/jobs/2", "reason": "advert refuses sponsorship", "rules_version": cur_ver, "checked_at": ago(days=2)},
        ])
        s = SourceStore(db)
        s.load()
        s.note_board("lever", "acme", 200, uk_jobs=3)
        s.reject("new1", "https://www.reed.co.uk/jobs/9", "advert refuses sponsorship")
        s.save()
        write_ops = [op for op in db.ops if op["kind"] in ("upsert", "delete", "update")]
        self.assertTrue(all(op["returning"] == "minimal" for op in write_ops), write_ops)
        # Single 7-day prune removed expired_8d while keeping fresh_2d & new1
        remaining_ids = {r["job_id"] for r in db.db["rejected_jobs"]}
        self.assertEqual(remaining_ids, {"fresh_2d", "new1"})
        # Select never used '*'
        select_ops = [op for op in db.ops if op["kind"] == "select"]
        self.assertTrue(all(op["select_cols"] != "*" for op in select_ops), select_ops)

    def test_missing_board_reprobed_after_30_days_recovers_to_active(self):
        db = FakeSupabase(job_sources=[{
            "platform": "lever", "slug": "revived", "status": "missing", "uk_jobs": 0,
            "last_ok_at": ago(days=60), "last_checked_at": ago(days=35), "extra": {"misses": 3},
        }])
        s = SourceStore(db)
        s.load()
        cands = s.missing_reprobe_candidates(["lever"])
        self.assertEqual([c["slug"] for c in cands], ["revived"])
        s.note_board("lever", "revived", 200, uk_jobs=4, complete=True, reprobe=True)
        s.save(discovery_mode=True)
        self.assertEqual(db.db["job_sources"][0]["status"], "active")
        self.assertEqual(db.db["job_sources"][0]["uk_jobs"], 4)

    def test_missing_board_failed_reprobe_advances_last_checked_at(self):
        old_ts = ago(days=40)
        db = FakeSupabase(job_sources=[{
            "platform": "lever", "slug": "stilldead", "status": "missing", "uk_jobs": 0,
            "last_ok_at": ago(days=60), "last_checked_at": old_ts, "extra": {"misses": 3},
        }])
        s = SourceStore(db)
        s.load()
        s.note_board("lever", "stilldead", 404, complete=False, reprobe=True)
        s.save(discovery_mode=True)
        self.assertEqual(db.db["job_sources"][0]["status"], "missing")
        self.assertGreater(db.db["job_sources"][0]["last_checked_at"], old_ts)

    def test_discovery_ignore_duplicates_preserves_concurrent_scrape_row(self):
        db = FakeSupabase(job_sources=[{
            "platform": "lever", "slug": "acme", "status": "active", "uk_jobs": 12,
            "last_ok_at": ago(hours=1), "last_checked_at": ago(hours=1), "extra": {"concurrent": True},
        }])
        # Discovery store didn't see 'acme' when it started, then discovers 'acme' and saves with discovery_mode=True
        disc = SourceStore(db)
        disc.note_board("lever", "acme", 200, uk_jobs=1, complete=True, discovery=True)
        disc.save(discovery_mode=True)
        # Concurrent scrape row must remain completely intact!
        self.assertEqual(db.db["job_sources"][0]["uk_jobs"], 12)
        self.assertEqual(db.db["job_sources"][0]["extra"].get("concurrent"), True)
        self.assertTrue(any(op["ignore_duplicates"] for op in db.ops if op["kind"] == "upsert"))

    def test_empty_job_sources_triggers_full_scan(self):
        # _meta and 'new' discovery-only rows MUST NOT suppress full_scan!
        self.store.set_meta("register_count", {"count": 126910})
        self.store.sources[("lever", "newco")] = {"platform": "lever", "slug": "newco", "status": "new", "uk_jobs": 0, "last_ok_at": None, "last_checked_at": ago(hours=1), "extra": {}}
        self.assertFalse(self.store.has_active_boards(dest_supabase.COMPANY_PLATFORMS))
        self.store.note_board("lever", "realco", 200, uk_jobs=3, complete=True)
        self.assertTrue(self.store.has_active_boards(dest_supabase.COMPANY_PLATFORMS))

    def test_missing_tables_falls_back_gracefully(self):
        def raise_missing(_q):
            raise RuntimeError("relation job_sources does not exist (PGRST205)")
        db = FakeSupabase(hook=raise_missing)
        install_supabase(db)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            opened = SourceStore.open()
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        self.assertFalse(opened.usable)


# ------------------------------------------------------------------ Removing closed jobs
class RemovalTests(Base):
    def send(self, stored, sent, **kw):
        client = FakeSupabase(jobs=stored)
        install_supabase(client)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        self.swap(dest_supabase, "create_client", lambda *_: client)
        try:
            send_to_supabase(sent, **kw)
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        return {r["id"] for r in client.db["jobs"]}

    row = staticmethod(lambda i, url, seen, made=None, comp="Acme Ltd", closing=None: dict(
        id=i, url=url, company=comp, last_seen_at=ago(**seen),
        created_at=ago(**(made or {"days": 3})), closing_date=closing,
    ))
    live = [{"url": "https://jobs.lever.co/a/1", "_already_in_db": True}]

    def test_blocked_workday_board_keeps_its_jobs(self):
        stored = [
            self.row("blocked", "https://gsk.wd5.myworkdayjobs.com/C/job/1", {"hours": 60}),
            self.row("closed", "https://aon.wd1.myworkdayjobs.com/C/job/1", {"hours": 5}),
            self.row("ancient", "https://gsk.wd5.myworkdayjobs.com/C/job/2", {"days": 8}),
        ]
        # Two consecutive complete reads strictly after last_seen_at (5h ago)
        self.advance_time(hours=-2)
        self.store.note_board("workday", "aon|wd1|c", 200, uk_jobs=4, complete=True)
        self.advance_time(hours=2)
        self.store.note_board("workday", "aon|wd1|c", 200, uk_jobs=4, complete=True)
        self.store.note_board("workday", "gsk|wd5|c", 429, complete=False)
        self.assertEqual(self.send(stored, self.live), {"blocked"})

    def test_company_jobs_are_kept_when_a_platform_refuses(self):
        stored = [self.row("lever", "https://jobs.lever.co/b/2", {"hours": 30})]
        self.store.note_board("lever", "b", 200, uk_jobs=3, complete=True)
        for i in range(10):
            self.store.note_board("lever", str(i), 429, complete=False)
        self.assertEqual(self.send([dict(r) for r in stored], self.live), {"lever"})
        self.store.health.clear()
        self.assertEqual(self.send(stored, self.live), set())

    def test_single_failed_or_unattempted_company_board_preserved_at_27h(self):
        stored = [
            self.row("unattempted", "https://boards.greenhouse.io/unattempted/jobs/1", {"hours": 27}),
            self.row("failed", "https://boards.greenhouse.io/failed/jobs/1", {"hours": 27}),
            self.row("read_ok", "https://boards.greenhouse.io/okco/jobs/1", {"hours": 27}),
        ]
        self.store.note_board("greenhouse", "failed", 429, complete=False)
        self.store.note_board("greenhouse", "okco", 200, uk_jobs=2, complete=True)
        self.store.health.clear()  # Platform healthy overall; only 'failed' failed
        self.assertEqual(self.send(stored, self.live), {"unattempted", "failed"})

    def test_a_silent_portal_keeps_its_jobs(self):
        stored = [
            self.row("uni", "https://www.jobs.ac.uk/job/1", {"hours": 30}),
            self.row("nhs", "https://www.jobs.nhs.uk/x/1", {"hours": 90}),
        ]
        self.assertEqual(self.send([dict(r) for r in stored], self.live), {"uni", "nhs"})
        self.store.note_board("portal", "jobs.ac.uk", 200, uk_jobs=10, complete=True)
        for i in (0, 1, 2):
            self.store.note_board("tracjobs", f"slice_{i}", 200, uk_jobs=100, complete=True)
        both = [
            {"url": "https://www.jobs.ac.uk/job/9", "_already_in_db": True},
            {"url": "https://www.jobs.nhs.uk/x/9", "_already_in_db": True},
        ]
        self.assertEqual(self.send(stored, both), set())

    def test_silent_nhs_skips_84h_purge(self):
        for i in (0, 1, 2):
            self.store.note_board("tracjobs", f"slice_{i}", 200, uk_jobs=100, complete=True)
        stored = [self.row("nhs", "https://www.jobs.nhs.uk/x/1", {"hours": 90})]
        self.assertEqual(self.send(stored, self.live), {"nhs"})

    def test_silent_reed_and_adzuna_keep_their_jobs(self):
        self.store.note_board("reed", "api", 200, uk_jobs=10, complete=True)
        self.store.note_board("adzuna", "api", 200, uk_jobs=10, complete=True)
        stored = [
            self.row("r1", "https://www.reed.co.uk/jobs/eng/1", {"days": 4}),
            self.row("a1", "https://www.adzuna.co.uk/land/ad/1", {"days": 4}),
        ]
        self.assertEqual(self.send(stored, self.live), {"r1", "a1"})

    def test_reed_and_adzuna_partial_429_preserve_jobs_past_3d(self):
        self.store.note_board("reed", "api", 429, uk_jobs=5, complete=False)
        self.store.note_board("adzuna", "api", 429, uk_jobs=5, complete=False)
        stored = [
            self.row("r1", "https://www.reed.co.uk/jobs/eng/1", {"days": 4}),
            self.row("a1", "https://www.adzuna.co.uk/land/ad/1", {"days": 4}),
        ]
        sent = [
            {"url": "https://www.reed.co.uk/jobs/eng/9", "_already_in_db": True},
            {"url": "https://www.adzuna.co.uk/land/ad/9", "_already_in_db": True},
        ]
        self.assertEqual(self.send(stored, sent), {"r1", "a1"})

    def test_tracjobs_throttled_deep_slice_past_84h_deletes_zero_jobs(self):
        # Slices 0 & 1 complete, slice 2 throttled -> 0 NHS deletions past 84h!
        self.store.note_board("tracjobs", "slice_0", 200, uk_jobs=500, complete=True)
        self.store.note_board("tracjobs", "slice_1", 200, uk_jobs=500, complete=True)
        self.store.note_board("tracjobs", "slice_2", 429, uk_jobs=100, complete=False)
        stored = [self.row("nhs_old", "https://www.jobs.nhs.uk/candidate/jobadvert/C1", {"hours": 90})]
        sent = [{"url": "https://www.jobs.nhs.uk/candidate/jobadvert/C9", "_already_in_db": True}]
        self.assertEqual(self.send([dict(r) for r in stored], sent), {"nhs_old"})

        # Later unthrottled full 3-slice cycle deletes the closed job cleanly
        self.store.health.clear()
        self.store.note_board("tracjobs", "slice_2", 200, uk_jobs=500, complete=True)
        self.assertEqual(self.send(stored, sent), set())

    def test_throttled_portal_never_deletes_unseen_jobs_past_26h_until_complete_read(self):
        stored = [self.row("sc1", "https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=1", {"hours": 30})]
        sent = [{"url": "https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=9", "_already_in_db": True}]
        self.store.note_board("portal", "jobs.scot.nhs.uk", 429, uk_jobs=50, complete=False)
        self.assertEqual(self.send([dict(r) for r in stored], sent), {"sc1"})
        self.store.health.clear()
        self.store.note_board("portal", "jobs.scot.nhs.uk", 200, uk_jobs=50, complete=True)
        self.assertEqual(self.send(stored, sent), set())

    def test_capped_board_preserved_at_8_days_and_deleted_past_21_days(self):
        licence_gate.set_sponsors({"acme limited": {"Skilled Worker"}})
        self.store.note_board("workday", "acme|wd3|c", 200, uk_jobs=600, extra={"capped": True}, complete=False)
        stored = [
            self.row("day8", "https://acme.wd3.myworkdayjobs.com/C/job/1", {"days": 8}, comp="Acme Limited"),
            self.row("day22", "https://acme.wd3.myworkdayjobs.com/C/job/2", {"days": 22}, comp="Acme Limited"),
        ]
        self.assertEqual(self.send(stored, self.live), {"day8"})

    def test_revoked_employer_on_capped_board_deleted_past_7_days(self):
        licence_gate.set_sponsors({"other company limited": {"Skilled Worker"}})
        self.store.note_board("workday", "revoked|wd3|c", 200, uk_jobs=600, extra={"capped": True}, complete=False)
        stored = [self.row("rev8", "https://revoked.wd3.myworkdayjobs.com/C/job/1", {"days": 8}, comp="Revoked Corp Ltd")]
        self.assertEqual(self.send(stored, self.live), set())

    def test_blank_company_on_capped_board_not_treated_as_revoked(self):
        licence_gate.set_sponsors({"other company limited": {"Skilled Worker"}})
        self.store.note_board("workday", "acme|wd3|c", 200, uk_jobs=600, extra={"capped": True}, complete=False)
        stored = [
            self.row("blank8", "https://acme.wd3.myworkdayjobs.com/C/job/1", {"days": 8}, comp=""),
            self.row("placeholder8", "https://acme.wd3.myworkdayjobs.com/C/job/2", {"days": 8}, comp="UK University"),
        ]
        self.assertEqual(self.send(stored, self.live), {"blank8", "placeholder8"})

    def test_complete_board_read_deletes_closed_job(self):
        self.advance_time(hours=-2)
        self.store.note_board("oracle", "x.fa.ocs.oraclecloud.com|cx_1", 200, uk_jobs=5, complete=True)
        self.advance_time(hours=2)
        self.store.note_board("oracle", "x.fa.ocs.oraclecloud.com|cx_1", 200, uk_jobs=5, complete=True)
        stored = [self.row("closed_ms", oracle.job_page_url("x.fa.ocs.oraclecloud.com", "CX_1", "1"), {"hours": 5})]
        self.assertEqual(self.send(stored, self.live), set())

    def test_expired_closing_date_is_deleted(self):
        stored = [self.row("exp", "https://jobs.lever.co/b/2", {"hours": 1}, closing="2026-12-28")]
        self.assertEqual(self.send(stored, self.live), set())

    def test_open_jobs_are_not_deleted_at_28_days(self):
        stored = [self.row("open", "https://jobs.lever.co/b/2", {"hours": 1}, {"days": 45})]
        self.assertEqual(self.send(stored, self.live), {"open"})

    def test_zero_jobs_read_skips_seven_day_purge(self):
        stored = [self.row("old", "https://jobs.lever.co/b/2", {"days": 10})]
        self.assertEqual(self.send(stored, []), {"old"})

    def test_failed_touch_or_prefetch_skips_all_unseen_deletions_past_26h(self):
        # Set every board/portal/slice complete so Steps 1, 2a, 2b, 2c, 2d WOULD delete if unguarded!
        self.advance_time(hours=-2)
        self.store.note_board("workday", "aon|wd1|c", 200, uk_jobs=2, complete=True)
        self.advance_time(hours=2)
        self.store.note_board("workday", "aon|wd1|c", 200, uk_jobs=2, complete=True)
        self.store.note_board("lever", "b", 200, uk_jobs=2, complete=True)
        for i in (0, 1, 2):
            self.store.note_board("tracjobs", f"slice_{i}", 200, uk_jobs=10, complete=True)
        self.store.note_board("reed", "api", 200, uk_jobs=10, complete=True)

        base_rows = [
            self.row("s1_old", "https://jobs.lever.co/z/1", {"days": 9}),
            self.row("s2a_lev", "https://jobs.lever.co/b/2", {"hours": 30}),
            self.row("s2b_wd", "https://aon.wd1.myworkdayjobs.com/C/job/1", {"hours": 5}),
            self.row("s2c_nhs", "https://www.jobs.nhs.uk/x/1", {"hours": 90}),
            self.row("s2d_reed", "https://www.reed.co.uk/jobs/eng/1", {"days": 4}),
            self.row("s5_exp", "https://jobs.lever.co/b/9", {"hours": 1}, closing="2026-12-28"),
        ]
        sent = [
            {"url": "https://jobs.lever.co/a/1", "_already_in_db": True},
            {"url": "https://www.jobs.nhs.uk/x/9", "_already_in_db": True},
            {"url": "https://www.reed.co.uk/jobs/eng/9", "_already_in_db": True},
        ]

        # Case A: Touch batch fails -> ALL 5 unseen steps skipped, while Step 5 closing_date + immediate_delete_ids still run!
        def fail_touch(q):
            if q.name == "jobs" and q.act[0] == "update":
                raise RuntimeError("502 Bad Gateway on touch")
        client = FakeSupabase(hook=fail_touch, jobs=[dict(r) for r in base_rows])
        install_supabase(client)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        self.swap(dest_supabase, "create_client", lambda *_: client)
        try:
            send_to_supabase(sent, immediate_delete_ids={"imm_refused"})
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        self.assertEqual({r["id"] for r in client.db["jobs"]}, {"s1_old", "s2a_lev", "s2b_wd", "s2c_nhs", "s2d_reed"})

        # Case B: Prefetch failure -> ALL 5 unseen steps skipped too!
        db_cache.mark_prefetch_failure()
        kept = self.send([dict(r) for r in base_rows], sent)
        self.assertEqual(kept, {"s1_old", "s2a_lev", "s2b_wd", "s2c_nhs", "s2d_reed"})

    def test_first_vs_second_consecutive_zero_read_on_all_four_platforms(self):
        for plat, slug in (
            ("workday", "acme|wd3|c"),
            ("workable", "acme"),
            ("teamtailor", "acme.teamtailor.com"),
            ("oracle", "x.fa.ocs.oraclecloud.com|cx_1"),
        ):
            self.store.note_board(plat, slug, 200, uk_jobs=5, complete=True)
            prev_ok = self.store.get(plat, slug)["last_ok_at"]
            # First zero read: must NOT advance last_ok_at!
            self.advance_time(hours=6)
            self.store.note_board(plat, slug, 200, uk_jobs=0, complete=True)
            self.assertEqual(self.store.get(plat, slug)["last_ok_at"], prev_ok, plat)
            self.assertEqual(self.store.get(plat, slug)["extra"]["zero_streak"], 1)
            # Second consecutive zero read: advances last_ok_at and sets uk_jobs=0!
            self.advance_time(hours=6)
            self.store.note_board(plat, slug, 200, uk_jobs=0, complete=True)
            self.assertGreater(self.store.get(plat, slug)["last_ok_at"], prev_ok, plat)
            self.assertEqual(self.store.get(plat, slug)["uk_jobs"], 0)


# ------------------------------------------------------------------ Whole run (Engine)
class EngineTests(Base):
    def go(self, boards, tenants, sponsors=None, db=None):
        asked = []

        def make(platform):
            async def f(session, company, **kw):
                asked.append((platform, company))
                items = [dict(j) for j in boards.get((platform, company), [])]
                if items:
                    self.store.note_board(platform, company, 200, uk_jobs=len(items), complete=True)
                return company, items
            f.__name__ = f"fetch_{platform}"
            return f

        out = []
        offline_session = FakeSession(lambda u, p: FakeResponse(200, {}))
        self.swap(engine.aiohttp, "ClientSession", lambda *a, **kw: offline_session)
        self.swap(engine, "TENANT_SCRAPERS", [make(p) for p in ("greenhouse", "lever")])
        self.swap(engine, "CENTRALIZED_SCRAPERS", [])
        self.swap(engine, "WORKDAY_BOARDS", [])
        self.swap(engine, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(engine, "PRIORITY_TENANTS", {"monzo"})
        self.swap(
            engine,
            "fetch_sponsors_and_generate_tenants",
            lambda k, store=None: (
                sponsors if sponsors is not None else {"acme limited": {"Skilled Worker"}, "monzo bank ltd": {"Skilled Worker"}},
                set(tenants),
            ),
        )
        if db is None:
            self.swap(engine, "process_destinations", lambda jobs, p, **kw: out.extend(jobs))
            dests = []
        else:
            install_supabase(db)
            self.swap(dest_supabase, "create_client", lambda *_: db)
            dests = [SupabaseDestination(type="supabase")]

        profile = Profile(name="t", industry_keywords=[], target_terms=[], target_locations=[], destinations=dests)
        old, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        try:
            if db is not None:
                os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
            run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            if db is not None:
                os.environ.pop("SUPABASE_URL", None)
                os.environ.pop("SUPABASE_KEY", None)
        return asked, out

    job = staticmethod(lambda url, text=LONG, title="Engineer", loc="London, UK", comp=None: {
        "title": title, "location": loc, "url": url, "salary": "", "description": text,
        **({"company": comp} if comp is not None else {}),
    })

    def test_second_run_only_reads_boards_that_exist(self):
        boards = {("greenhouse", "acme"): [self.job("https://boards.greenhouse.io/acme/jobs/1")]}
        names = {"acme", "monzo"} | {f"guess{i}" for i in range(500)}
        first, out = self.go(boards, names)
        self.assertEqual(len(first), 2 * 502)
        self.assertEqual(len(out), 1)
        second, _ = self.go(boards, names)
        self.assertEqual(sorted(second), [("greenhouse", "acme"), ("greenhouse", "monzo"), ("lever", "monzo")])

    def test_turned_down_jobs_are_remembered_with_a_reason(self):
        url = "https://www.reed.co.uk/jobs/x/1"
        self.go({("lever", "acme"): [self.job(url, REFUSES)]}, {"acme"})
        self.assertEqual(self.store.rejected[jid(url)]["reason"], "advert refuses sponsorship")

    def test_unread_adverts_are_held_back(self):
        _, out = self.go({("lever", "acme"): [self.job("https://jobs.lever.co/acme/1", "")]}, {"acme"})
        self.assertEqual(out, [])

    def test_no_register_means_a_failed_run(self):
        with self.assertRaises(SystemExit):
            self.go({}, set(), sponsors={})

    def test_local_run_without_supabase_skips_all_stored_ids_prefetch(self):
        os.environ.pop("SUPABASE_URL", None)
        os.environ.pop("SUPABASE_KEY", None)
        idx, avail = db_cache.get_stored_jobs_index()
        self.assertEqual(idx, {})
        self.assertFalse(avail)

    def test_e2e_three_runs_same_title_different_cities_never_churn(self):
        db = FakeSupabase(jobs=[])
        u1 = "https://boards.greenhouse.io/acme/jobs/1"
        u2 = "https://boards.greenhouse.io/acme/jobs/2"
        boards = {("greenhouse", "acme"): [
            self.job(u1, loc="London, UK", title="Store Manager", comp="Acme Limited"),
            self.job(u2, loc="Manchester, UK", title="Store Manager", comp="Acme Limited"),
        ]}
        self.go(boards, {"acme"}, db=db)
        for r in db.db["jobs"]:
            r["created_at"] = "2026-12-20T10:00:00+00:00"
        for _ in range(2):
            self.advance_time(hours=6)
            self.go(boards, {"acme"}, db=db)
        self.assertEqual(len(db.db["jobs"]), 2)
        self.assertTrue(all(r["created_at"] == "2026-12-20T10:00:00+00:00" for r in db.db["jobs"]))
        self.assertEqual(len(sync_d1.prepare_uk_records(db.db["jobs"], "2026-12-30")), 2)

    def test_e2e_three_runs_multiple_nhs_scotland_stubs_all_touched(self):
        u1 = "https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=101"
        u2 = "https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=102"
        db = FakeSupabase(jobs=[
            {"id": jid(u1), "title": "Staff Nurse", "company": "NHS Lothian", "location": "Edinburgh, Scotland, UK",
             "url": u1, "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=4)},
            {"id": jid(u2), "title": "Staff Nurse", "company": "NHS Greater Glasgow and Clyde", "location": "Glasgow, Scotland, UK",
             "url": u2, "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=4)},
        ])
        sponsors = {"nhs lothian": {"Skilled Worker"}, "nhs greater glasgow and clyde": {"Skilled Worker"}}
        stubs = [
            {"title": "NHS Scotland Role", "company": "NHS Scotland", "location": "Scotland, UK", "url": u1, "_already_in_db": True},
            {"title": "NHS Scotland Role", "company": "NHS Scotland", "location": "Scotland, UK", "url": u2, "_already_in_db": True},
        ]
        for _ in range(3):
            self.advance_time(hours=6)
            self.store.note_board("portal", "jobs.scot.nhs.uk", 200, uk_jobs=2, complete=True)
            self.go({("greenhouse", "acme"): stubs}, {"acme"}, sponsors=sponsors, db=db)
        self.assertEqual({r["id"] for r in db.db["jobs"]}, {jid(u1), jid(u2)})
        self.assertTrue(all(r["created_at"] == "2026-12-20T10:00:00+00:00" for r in db.db["jobs"]))

    def test_e2e_three_runs_workday_multi_location_stub_preserved(self):
        u = "https://rollsroyce.wd3.myworkdayjobs.com/professional/job/Multi/ME_1"
        db = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Manufacturing Engineer", "company": "Rolls-Royce plc", "location": "Derby, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3),
        }])
        sponsors = {"rolls-royce plc": {"Skilled Worker"}}
        stub = {"title": "Manufacturing Engineer", "company": "Rolls-Royce", "location": "3 Locations", "url": u, "_already_in_db": True}
        for _ in range(3):
            self.advance_time(hours=6)
            self.store.note_board("workday", "rollsroyce|wd3|professional", 200, uk_jobs=1, complete=True)
            self.go({("greenhouse", "acme"): [stub]}, {"acme"}, sponsors=sponsors, db=db)
        self.assertEqual(len(db.db["jobs"]), 1)
        self.assertEqual(db.db["jobs"][0]["created_at"], "2026-12-20T10:00:00+00:00")
        self.assertIn(jid(u), sync_d1.prepare_uk_records(db.db["jobs"], "2026-12-30"))

    def test_e2e_three_runs_greenhouse_raw_slug_preserved(self):
        u = "https://boards.greenhouse.io/acmerobotics/jobs/42"
        db = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Robotics Engineer", "company": "Acme Robotics UK Limited", "location": "London, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3),
        }])
        sponsors = {"acme robotics uk limited": {"Skilled Worker"}}
        for _ in range(3):
            self.advance_time(hours=6)
            self.go({("greenhouse", "acmerobotics"): [self.job(u, comp="acmerobotics")]}, {"acmerobotics"}, sponsors=sponsors, db=db)
        self.assertEqual(len(db.db["jobs"]), 1)
        self.assertEqual(db.db["jobs"][0]["created_at"], "2026-12-20T10:00:00+00:00")
        self.assertEqual(db.db["jobs"][0]["company"], "Acme Robotics UK Limited")

    def test_full_scan_preserves_seeded_boards_not_in_tenant_ids(self):
        # B3: Empty job_sources triggers full_scan, yet seeded stored board NOT in tenant_ids MUST still be scanned!
        u = "https://boards.greenhouse.io/customseededco/jobs/7"
        db = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Engineer", "company": "Acme Limited", "location": "London, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3),
        }])
        asked, _ = self.go(
            {("greenhouse", "customseededco"): [self.job(u, comp="Acme Limited")]},
            tenants={"otherco"},
            db=db,
        )
        self.assertIn(("greenhouse", "customseededco"), asked)
        self.assertEqual(asked.count(("greenhouse", "customseededco")), 1)
        self.assertEqual(len(db.db["jobs"]), 1)

    def test_pre_cutover_seeded_404_board_transitions_to_missing_after_three_misses(self):
        # Seeded pre-cutover board (not yet in job_sources) records 404s -> missing after 3!
        self.store.register_seeded("greenhouse", "retiredco")
        for _ in range(2):
            self.store.note_board("greenhouse", "retiredco", 404, complete=False)
        self.assertFalse(self.store.is_missing("greenhouse", "retiredco"))
        self.store.note_board("greenhouse", "retiredco", 404, complete=False)
        self.assertTrue(self.store.is_missing("greenhouse", "retiredco"))
        # Unseeded unknown 404 board is still NEVER stored
        self.store.note_board("greenhouse", "randomunknown404", 404, complete=False)
        self.assertNotIn(("greenhouse", "randomunknown404"), self.store.sources)

    def test_ambiguous_incoming_with_absent_stored_company_fails_safe(self):
        # Same-pass: raw_comp resolves 'ambiguous' and stored_comp resolves 'absent' -> fail safe (preserved, NOT revoked!)
        u = "https://boards.greenhouse.io/alpha/jobs/99"
        old_seen = ago(hours=4)
        db = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Engineer", "company": "Old Legacy Name Ltd", "location": "London, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": old_seen,
        }])
        sponsors = {
            "alpha group ltd": {"Skilled Worker"},
            "alpha holdings uk ltd": {"Skilled Worker"},
        }
        self.go({("greenhouse", "alpha"): [self.job(u, comp="Alpha")]}, {"alpha"}, sponsors=sponsors, db=db)
        self.assertEqual(len(db.db["jobs"]), 1)
        self.assertGreater(db.db["jobs"][0]["last_seen_at"], old_seen)

    def test_expired_stored_job_deleted_same_run_full_and_reread_blank_and_future(self):
        # B1: Expired stored job MUST be deleted on the SAME run via immediate_delete_ids
        # (for both full records and re-reads, whether stored closing_date was blank or future),
        # WITHOUT counting toward the refusal breaker or writing to rejected_jobs!
        for label, is_reread, stored_closing in [
            ("full_blank_stored", False, ""),
            ("full_future_stored", False, "2027-01-20"),
            ("reread_blank_stored", True, ""),
            ("reread_future_stored", True, "2027-01-20"),
        ]:
            u = f"https://boards.greenhouse.io/acme/jobs/exp-{label}"
            db = FakeSupabase(jobs=[{
                "id": jid(u), "title": "Software Engineer", "company": "Acme Limited", "location": "London, UK",
                "url": u, "visa_routes": "Skilled Worker", "description": LONG,
                "closing_date": stored_closing or None,
                "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3),
            }])
            incoming = self.job(u, comp="Acme Limited")
            incoming["closing_date"] = "2026-12-20"
            if is_reread:
                incoming["_is_reread"] = True
                incoming["_reread_attempted"] = True
            self.go({("greenhouse", "acme"): [incoming]}, {"acme"}, db=db)
            self.assertEqual(db.db["jobs"], [], f"Expired stored job not deleted on same run: {label}")
            self.assertEqual(db.db.get("rejected_jobs", []), [], f"Expired job must not enter rejected_jobs: {label}")
            self.assertEqual(self.store.rejected, {}, f"Expired job must not enter store.rejected: {label}")

        # 25 expired stored jobs in one run must NOT trip the 15% refusal breaker!
        urls = [f"https://boards.greenhouse.io/acme/jobs/bulk-exp-{i}" for i in range(25)]
        db_bulk = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Software Engineer", "company": "Acme Limited", "location": "London, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "closing_date": "2027-01-20",
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3),
        } for u in urls])
        incoming_bulk = [dict(self.job(u, comp="Acme Limited"), closing_date="2026-12-20") for u in urls]
        self.go({("greenhouse", "acme"): incoming_bulk}, {"acme"}, db=db_bulk)
        self.assertEqual(db_bulk.db["jobs"], [])
        self.assertEqual(db_bulk.db.get("rejected_jobs", []), [])
        self.assertEqual(self.store.rejected, {})

    def test_oracle_foreign_relocation_deleted_and_foreign_primary_with_gb_secondary_kept(self):
        # B2: Oracle job_from_detail MUST NOT append ', UK' to foreign locations;
        # relocated stored Oracle job is deleted on first run, while foreign primary + GB secondary uses the GB location!
        url_reloc = "https://fa-eqid-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/9001"
        foreign_detail = {
            "Title": "Senior Software Engineer",
            "PrimaryLocation": "Bengaluru, India",
            "PrimaryLocationCountry": "IN",
            "ExternalDescriptionStr": f"<p>{LONG}</p>",
        }
        parsed_foreign = oracle.job_from_detail(foreign_detail, url_reloc, "Acme Limited")
        self.assertIsNotNone(parsed_foreign)
        self.assertEqual(parsed_foreign["location"], "Bengaluru, India")
        self.assertNotIn("UK", parsed_foreign["location"])

        # End-to-end through run_engine: stored Oracle job re-read as Bengaluru, India MUST be deleted on first run!
        db = FakeSupabase(jobs=[{
            "id": jid(url_reloc), "title": "Senior Software Engineer", "company": "Acme Limited",
            "location": "London, UK", "url": url_reloc, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3),
        }])
        parsed_foreign["_is_reread"] = True
        parsed_foreign["_reread_attempted"] = True
        self.go({("greenhouse", "acme"): [parsed_foreign]}, {"acme"}, db=db)
        self.assertEqual(db.db["jobs"], [], "Relocated Oracle job must be deleted on the first run")

        # Foreign primary + GB secondary location -> uses GB secondary location (NOT 'Bengaluru, India, UK')!
        url_sec = "https://fa-eqid-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/9002"
        sec_detail = {
            "Title": "Data Engineer",
            "PrimaryLocation": "Bengaluru, India",
            "PrimaryLocationCountry": "IN",
            "secondaryLocations": [{"CountryCode": "GB", "Name": "London"}],
            "ExternalDescriptionStr": f"<p>{LONG}</p>",
        }
        parsed_sec = oracle.job_from_detail(sec_detail, url_sec, "Acme Limited")
        self.assertIsNotNone(parsed_sec)
        self.assertEqual(parsed_sec["location"], "London, UK")

        # Foreign primary + GB workLocation fallback (and listing_row secondaryLocations fallback)
        work_detail = {
            "Title": "Data Engineer",
            "PrimaryLocation": "Bengaluru, India",
            "PrimaryLocationCountry": "IN",
            "workLocation": [{"Country": "GB", "TownOrCity": "Manchester"}],
            "ExternalDescriptionStr": f"<p>{LONG}</p>",
        }
        parsed_work = oracle.job_from_detail(work_detail, url_sec, "Acme Limited")
        self.assertEqual(parsed_work["location"], "Manchester, UK")

        # UK primary with PrimaryLocationCountry='GB' still appends ', UK' cleanly
        uk_detail = {
            "Title": "Data Engineer",
            "PrimaryLocation": "Leeds",
            "PrimaryLocationCountry": "GB",
            "ExternalDescriptionStr": f"<p>{LONG}</p>",
        }
        parsed_uk = oracle.job_from_detail(uk_detail, url_sec, "Acme Limited")
        self.assertEqual(parsed_uk["location"], "Leeds, UK")

    def test_stored_blank_description_jobs_emitted_as_touches_on_workday_and_workable_caps(self):
        # B2: Stored job with blank description (in all_stored_ids, NOT in existing_ids) survives 2 complete reads even on cap/500!
        wd_url = "https://gsk.wd3.myworkdayjobs.com/Careers/job/London/E_0"
        wd_id = jid(wd_url)
        wk_url = "https://apply.workable.com/acme/j/WBLANK/"
        wk_id = jid(wk_url)

        # Workday: detail cap = 0 (hit immediately) + 429 on detail -> stored blank-desc job STILL emits touch stub!
        fake_wd = FakeWorkday(jobs=2)
        fake_wd.clock = self.clock
        self.swap(workday, "asyncio", types.SimpleNamespace(sleep=self.clock.sleep, to_thread=self._inline_thread))
        self.swap(workday, "time", self.clock)
        self.swap(workday, "_build_tenant_session", fake_wd.session)
        self.swap(workday, "MAX_UNCACHED_DETAILS_PER_RUN", 0)
        boards = [dict(tenant="gsk", wd="wd3", site="Careers", company="GSK")]
        wd_out = run(workday.fetch_workday_boards(None, boards, existing_ids=set(), all_stored_ids={wd_id}))
        self.assertEqual([j["url"] for j in wd_out], [wd_url])
        self.assertTrue(wd_out[0].get("_already_in_db"))

        # Workable: form cap exhausted AND form HTTP 500 -> stored blank-desc job STILL emits touch stub!
        s_wk_cap = FakeSession(lambda u, p: FakeResponse(200, {"jobs": [workable_job("WBLANK")]}))
        _, wk_out_cap = run(workable.fetch_workable(
            s_wk_cap, "acme", existing_ids=set(), all_stored_ids={wk_id}, state={"forms": workable.MAX_FORMS_PER_RUN}
        ))
        self.assertEqual([j["url"] for j in wk_out_cap], [wk_url])
        self.assertTrue(wk_out_cap[0].get("_already_in_db"))

        s_wk_500 = FakeSession(lambda u, p: FakeResponse(500) if u.endswith("/form") else FakeResponse(200, {"jobs": [workable_job("WBLANK")]}))
        _, wk_out_500 = run(workable.fetch_workable(
            s_wk_500, "acme", existing_ids=set(), all_stored_ids={wk_id}, state={}
        ))
        self.assertEqual([j["url"] for j in wk_out_500], [wk_url])
        self.assertTrue(wk_out_500[0].get("_already_in_db"))

        # Verify 2 consecutive complete board reads preserve BOTH stored blank-description jobs in Supabase!
        db = FakeSupabase(jobs=[
            {"id": wd_id, "title": "Engineer 0", "company": "GSK", "location": "London, UK", "url": wd_url,
             "visa_routes": "Skilled Worker", "description": "", "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=5)},
            {"id": wk_id, "title": "Engineer", "company": "Acme", "location": "London, UK", "url": wk_url,
             "visa_routes": "Skilled Worker", "description": "", "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=5)},
        ])
        install_supabase(db)
        self.swap(dest_supabase, "create_client", lambda *_: db)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            for _ in range(2):
                self.advance_time(hours=6)
                self.store.note_board("workday", "gsk|wd3|careers", 200, uk_jobs=2, complete=True)
                self.store.note_board("workable", "acme", 200, uk_jobs=1, complete=True)
                send_to_supabase(wd_out + wk_out_500)
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        self.assertEqual({r["id"] for r in db.db["jobs"]}, {wd_id, wk_id})

    def test_new_reed_copy_cannot_displace_stored_workday_job_in_d1(self):
        wd_url = "https://rollsroyce.wd3.myworkdayjobs.com/professional/job/Derby/ME_1"
        reed_url = "https://www.reed.co.uk/jobs/manufacturing-engineer/999001"
        wd_id = jid(wd_url)
        sponsors = {"rolls-royce plc": {"Skilled Worker"}}
        # Run 1 stores the Workday job (no salary)
        db = FakeSupabase(jobs=[{
            "id": wd_id, "title": "Manufacturing Engineer", "company": "Rolls-Royce plc", "location": "Derby, UK",
            "url": wd_url, "salary": "", "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=4),
        }])
        # Run 2: Workday board is OFF-SLICE / 429 (not listed this run!), while a brand-new Reed copy WITH salary arrives!
        reed_job = {
            "title": "Manufacturing Engineer", "company": "Rolls-Royce", "location": "Derby, Derbyshire, UK",
            "url": reed_url, "salary": "£60,000", "description": LONG, "_source_platform": "reed",
        }
        self.advance_time(hours=6)
        self.go({("greenhouse", "acme"): [reed_job]}, {"acme"}, sponsors=sponsors, db=db)
        # Reed copy MUST NOT be inserted! Only Workday row remains and survives prepare_uk_records()!
        self.assertEqual({r["id"] for r in db.db["jobs"]}, {wd_id})
        self.assertEqual(set(sync_d1.prepare_uk_records(db.db["jobs"], "2026-12-30").keys()), {wd_id})

        # Run 3: Workday board listed again alongside Reed -> still ONLY Workday survives!
        self.advance_time(hours=6)
        wd_stub = {"title": "Manufacturing Engineer", "company": "Rolls-Royce", "location": "Derby, UK", "url": wd_url, "_already_in_db": True}
        self.go({("greenhouse", "acme"): [wd_stub, dict(reed_job)]}, {"acme"}, sponsors=sponsors, db=db)
        self.assertEqual({r["id"] for r in db.db["jobs"]}, {wd_id})
        self.assertEqual(set(sync_d1.prepare_uk_records(db.db["jobs"], "2026-12-30").keys()), {wd_id})

        # Defense-in-depth: stored_competitors_ok=False holds back lower-priority (<3) brand-new copies
        held = engine.deduplicate_cross_source_jobs([dict(reed_job)], stored_competitors=[], stored_competitors_ok=False)
        self.assertEqual(held, [])

        # Priority checks: Teamtailor & Oracle score 3
        self.assertEqual(engine._source_priority("https://acme.teamtailor.com/jobs/1"), 3)
        self.assertEqual(engine._source_priority("https://fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1"), 3)

        # Negative whole-place location matching pairs
        for a, b in (
            ("Leeds, West Yorkshire", "Bradford, West Yorkshire"),
            ("St Albans, UK", "St Helens, UK"),
            ("Newcastle upon Tyne, UK", "Kingston upon Hull, UK"),
            ("Stoke-on-Trent, UK", "Burton-on-Trent, UK"),
            ("West Bromwich, UK", "West Drayton, UK"),
            ("North Yorkshire, UK", "South Yorkshire, UK"),
        ):
            self.assertFalse(engine.locations_compatible(a, b), f"Must NOT match: {a} vs {b}")
        self.assertTrue(engine.locations_compatible("Derby, UK", "Derby, Derbyshire, UK"))

    def test_same_source_two_nhs_staff_nurse_same_trust_and_town_both_survive(self):
        u1 = "https://www.jobs.nhs.uk/candidate/jobadvert/C100-1"
        u2 = "https://www.jobs.nhs.uk/candidate/jobadvert/C100-2"
        j1 = {"title": "Staff Nurse", "company": "Barts Health NHS Trust", "location": "London, UK", "salary": "£36,000", "closing_date": "2027-01-20", "url": u1, "description": LONG, "_source_platform": "tracjobs"}
        j2 = {"title": "Staff Nurse", "company": "Barts Health NHS Trust", "location": "London, UK", "salary": "£36,000", "closing_date": "2027-01-20", "url": u2, "description": LONG, "_source_platform": "tracjobs"}
        deduped = engine.deduplicate_cross_source_jobs([j1, j2])
        self.assertEqual({j["url"] for j in deduped}, {u1, u2})
        rows = [
            {**j1, "id": jid(u1), "created_at": "2026-12-20T09:00:00Z", "last_seen_at": "2026-12-29T09:00:00Z", "visa_routes": "Skilled Worker"},
            {**j2, "id": jid(u2), "created_at": "2026-12-28T09:00:00Z", "last_seen_at": "2026-12-29T09:00:00Z", "visa_routes": "Skilled Worker"},
        ]
        self.assertEqual(set(sync_d1.prepare_uk_records(rows, "2026-12-29").keys()), {jid(u1), jid(u2)})

    def test_retired_404_board_does_not_block_new_ats_listings(self):
        gh_url = "https://boards.greenhouse.io/acme/jobs/1"
        lev_url = "https://jobs.lever.co/acme/999"
        db = FakeSupabase(jobs=[{
            "id": jid(gh_url), "title": "Engineer", "company": "Acme Limited", "location": "London, UK",
            "url": gh_url, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-10T10:00:00+00:00", "last_seen_at": ago(hours=30),
        }])
        # Mark old Greenhouse board 'missing' (3 consecutive 404s)
        self.store.note_board("greenhouse", "acme", 200, uk_jobs=1, complete=True)
        for _ in range(3):
            self.store.note_board("greenhouse", "acme", 404, complete=False)
        self.assertTrue(self.store.is_missing("greenhouse", "acme"))
        # New Lever listing arrives -> accepted immediately AND old dead Greenhouse job purged in Step 2a past 26h!
        self.go({("lever", "acme"): [self.job(lev_url, comp="Acme Limited")]}, {"acme"}, db=db)
        self.assertEqual({r["id"] for r in db.db["jobs"]}, {jid(lev_url)})

    def test_revoked_employer_stored_job_not_refreshed(self):
        u = "https://jobs.lever.co/revoked/1"
        old_seen = ago(hours=4)
        db = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Engineer", "company": "Revoked Corp Limited", "location": "London, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": old_seen,
        }])
        stub = {"title": "Engineer", "company": "Revoked Corp Limited", "location": "London, UK", "url": u, "_already_in_db": True}
        self.go({("lever", "revoked"): [stub]}, {"revoked"}, sponsors={"acme limited": {"Skilled Worker"}}, db=db)
        self.assertEqual(db.db["jobs"][0]["last_seen_at"], old_seen)

    def test_already_in_db_blank_slug_or_placeholder_company_resolves_from_db(self):
        u = "https://jobs.lever.co/acmerobotics/1"
        old_seen = ago(hours=4)
        db = FakeSupabase(jobs=[{
            "id": jid(u), "title": "Engineer", "company": "Acme Robotics UK Limited", "location": "London, UK",
            "url": u, "visa_routes": "Skilled Worker", "description": LONG,
            "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": old_seen,
        }])
        stub = {"title": "Engineer", "company": "", "location": "London, UK", "url": u, "_already_in_db": True}
        self.go({("lever", "acmerobotics"): [stub]}, {"acmerobotics"}, sponsors={"acme robotics uk limited": {"Skilled Worker"}}, db=db)
        self.assertGreater(db.db["jobs"][0]["last_seen_at"], old_seen)

    def test_greenhouse_mass_mismatch_and_per_portal_breaker_abort_before_writes(self):
        # 1. Global >15% revocation across 50 stored Greenhouse jobs -> aborts BEFORE store.save() or send_to_supabase()
        #    and prints stored-revocation-only top20 absent employers (never polluted by brand-new absent jobs!).
        stored_50 = [
            {"id": jid(f"https://boards.greenhouse.io/bad{i}/jobs/1"), "title": "Eng", "company": f"Revoked Co {i} Ltd",
             "location": "London, UK", "url": f"https://boards.greenhouse.io/bad{i}/jobs/1", "visa_routes": "Skilled Worker",
             "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=2)}
            for i in range(50)
        ]
        db = FakeSupabase(jobs=list(stored_50))
        brand_new_absent = [
            self.job(f"https://boards.greenhouse.io/newbad/{i}", comp="Brand New Unlicensed Ltd")
            for i in range(100)
        ]
        items = [self.job(r["url"], comp=r["company"]) for r in stored_50] + brand_new_absent
        with self.assertRaises(SystemExit) as cm:
            self.go({("greenhouse", "acme"): items}, {"acme"}, sponsors={"acme limited": {"Skilled Worker"}}, db=db)
        msg = str(cm.exception)
        self.assertIn("Global revocation share tripped: 50/50", msg)
        self.assertIn("Top absent:", msg)
        self.assertIn("Revoked Co", msg)
        self.assertNotIn("Brand New Unlicensed Ltd", msg)
        self.assertIsNone(self.store.get_meta("register_count").get("count"))

        # 2. Single-portal jobs.ac.uk >25% across >=20 checked and >=3 employers while global <=15% ->
        #    quarantines ONLY jobs.ac.uk, logs absent/checked counts + top20, preserves stored rows as touches
        #    (even if present in history & duplicated in incoming rows!), writes zero rejected_jobs,
        #    keeps newly scraped absent jobs excluded, and lets healthy portals succeed!
        old_seen = ago(hours=6)
        uni_absent_rows = [
            {"id": jid(f"https://www.jobs.ac.uk/job/{i}"), "title": "Lecturer", "company": f"Unlisted Uni {i % 4}",
             "location": "London, UK", "url": f"https://www.jobs.ac.uk/job/{i}", "visa_routes": "Skilled Worker",
             "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": old_seen}
            for i in range(20)
        ]
        uni_ok_rows = [
            {"id": jid(f"https://www.jobs.ac.uk/job/ok-{i}"), "title": "Researcher", "company": f"Licensed Uni {i % 2}",
             "location": "London, UK", "url": f"https://www.jobs.ac.uk/job/ok-{i}", "visa_routes": "Skilled Worker",
             "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": old_seen}
            for i in range(10)
        ]
        gh_ok_rows = [
            {"id": jid(f"https://boards.greenhouse.io/acme/jobs/{i}"), "title": "Eng", "company": "Acme Limited",
             "location": "London, UK", "url": f"https://boards.greenhouse.io/acme/jobs/{i}", "visa_routes": "Skilled Worker",
             "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": old_seen}
            for i in range(200)
        ]
        db2 = FakeSupabase(jobs=uni_absent_rows + uni_ok_rows + gh_ok_rows)
        brand_new_uni_absent = self.job("https://www.jobs.ac.uk/job/new-absent-1", comp="Brand New Unlisted Uni")
        brand_new_gh_ok = self.job("https://boards.greenhouse.io/acme/jobs/new-ok-1", comp="Acme Limited")
        dup_absent_item = self.job(uni_absent_rows[0]["url"], comp=uni_absent_rows[0]["company"])
        all_items = (
            [self.job(r["url"], comp=r["company"]) for r in uni_absent_rows + uni_ok_rows + gh_ok_rows]
            + [dup_absent_item, brand_new_uni_absent, brand_new_gh_ok]
        )
        sponsors_2 = {
            "acme limited": {"Skilled Worker"},
            "licensed uni 0": {"Skilled Worker"},
            "licensed uni 1": {"Skilled Worker"},
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.go({("greenhouse", "acme"): all_items}, {"acme"}, sponsors=sponsors_2, db=db2)
        out = buf.getvalue()
        self.assertIn(
            "[Breaker] QUARANTINED revocation portal=jobs_ac_uk: 21/31 across 4/6 absent/checked employers (67.7% > 25%). "
            "Preserving stored rows as touches; healthy portals continue. Top absent:",
            out,
        )
        self.assertIn("Unlisted Uni 0", out)
        self.assertIn("Refreshed last_seen_at for 20/20 existing cached jobs", out)
        by_id = {r["id"]: r for r in db2.db["jobs"]}
        # Quarantined stored rows + healthy stored rows all preserved and touched!
        self.assertEqual(len(by_id), 231)
        self.assertIn(jid(brand_new_gh_ok["url"]), by_id)
        self.assertNotIn(jid(brand_new_uni_absent["url"]), by_id)
        for r in uni_absent_rows + uni_ok_rows + gh_ok_rows:
            self.assertGreater(by_id[r["id"]]["last_seen_at"], old_seen, r["id"])
            self.assertEqual(by_id[r["id"]]["created_at"], "2026-12-20T10:00:00+00:00", r["id"])
        self.assertEqual(self.store.rejected_ids("jobs.ac.uk"), set())
        self.assertEqual(self.store.get_meta("register_count").get("count"), len(sponsors_2))

    def test_revocation_breaker_recovers_after_deleting_unlicensed_rows(self):
        # Removing the confirmed-unlicensed rows lets the next run pass cleanly without any env bypass flag!
        ok_rows = [
            {"id": jid(f"https://boards.greenhouse.io/acme/jobs/{i}"), "title": "Eng", "company": "Acme Limited",
             "location": "London, UK", "url": f"https://boards.greenhouse.io/acme/jobs/{i}", "visa_routes": "Skilled Worker",
             "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=2)}
            for i in range(25)
        ]
        db = FakeSupabase(jobs=ok_rows)
        items = [self.job(r["url"], comp="Acme Limited") for r in ok_rows]
        self.go({("greenhouse", "acme"): items}, {"acme"}, sponsors={"acme limited": {"Skilled Worker"}}, db=db)
        self.assertEqual(len(db.db["jobs"]), 25)

    def test_all_stored_ids_page2_failure_aborts_before_writes(self):
        rows = [
            {"id": f"j{i:04d}", "title": "Eng", "company": "Acme Limited", "location": "London, UK",
             "url": f"https://boards.greenhouse.io/acme/jobs/{i}", "visa_routes": "Skilled Worker",
             "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=2)}
            for i in range(1100)
        ]
        def fail_p2(q):
            if q.name == "jobs" and q.act[0] == "select" and q.span and q.span[0] >= 1000:
                raise RuntimeError("page 2 timeout")
        db = FakeSupabase(hook=fail_p2, jobs=rows)
        with self.assertRaises(SystemExit):
            self.go({("greenhouse", "acme"): []}, {"acme"}, db=db)
        self.assertFalse(any(op["kind"] in ("upsert", "delete", "update") for op in db.ops))

    def test_private_sources_load_failure_or_zero_rows_aborts_before_writes(self):
        # 1. Page 2 error on scraper_sources raises RuntimeError (fail-closed!)
        rows = [{"slug": f"s{i:04d}", "source_kind": "priority", "legal_name": f"co {i} ltd", "notes": "", "is_active": True} for i in range(1100)]
        def fail_p2(q):
            if q.name == "scraper_sources" and q.span and q.span[0] >= 1000:
                raise RuntimeError("scraper_sources page 2 error")
        db = FakeSupabase(hook=fail_p2, scraper_sources=rows)
        install_supabase(db)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            with self.assertRaises(RuntimeError):
                db_cache.load_private_sponsor_sources()
            self.assertTrue(all(op["sorts"] == ["source_kind", "slug"] for op in db.ops if op["table"] == "scraper_sources"))
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]

        # 2. Zero active rows when _meta/private_sources_count > 0 aborts!
        self.store.set_meta("private_sources_count", {"count": 200})
        db_empty = FakeSupabase(scraper_sources=[])
        install_supabase(db_empty)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        self.swap(uk_sponsors, "_PRIVATE_SOURCES_LOADED", False)
        try:
            with self.assertRaises(RuntimeError):
                uk_sponsors.hydrate_private_sponsor_sources(force=True, store=self.store)
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]

    def test_newly_licensed_employer_accepted_on_next_run(self):
        u = "https://www.reed.co.uk/jobs/eng/77"
        # Run 1: employer not on register -> NOT cached in rejected_jobs!
        _, out1 = self.go({("lever", "acme"): [self.job(u, comp="NewCo Biotech Ltd")]}, {"acme"}, sponsors={"other ltd": {"Skilled Worker"}})
        self.assertEqual(out1, [])
        self.assertNotIn(jid(u), self.store.rejected)
        # Run 2: employer joins register -> accepted immediately!
        _, out2 = self.go({("lever", "acme"): [self.job(u, comp="NewCo Biotech Ltd")]}, {"acme"}, sponsors={"newco biotech ltd": {"Skilled Worker"}})
        self.assertEqual(len(out2), 1)


# ------------------------------------------------------------------ Register & Brakes
class RegisterTests(Base):
    def test_takes_the_file_gov_uk_links_to_now(self):
        asked = []

        def get(url, **kw):
            asked.append((url, kw.get("verify", True), kw.get("allow_redirects", True), kw.get("headers") or {}))
            page = url == uk_sponsors.REGISTER_PAGE
            body = b"Org,Town,County,Type,Route\n"
            return types.SimpleNamespace(
                status_code=200, headers={"Content-Length": str(len(body))},
                raise_for_status=lambda: None, content=body,
                text='<a href="https://assets.publishing.service.gov.uk/media/9/SP_-_Worker_and_Temporary_Worker_Web_Register_-_2026-12-24.csv">x</a>' if page else "",
            )

        self.swap(uk_sponsors, "requests", types.SimpleNamespace(get=get))
        uk_sponsors._download_register()
        self.assertTrue(asked[1][0].endswith("2026-12-24.csv"))
        self.assertTrue(all(verified for _, verified, _, _ in asked))
        self.assertTrue(all(not allow_redir for _, _, allow_redir, _ in asked))
        self.assertEqual(asked[1][3].get("Accept-Encoding"), "identity")

    def test_register_rejects_untrusted_redirect_hop(self):
        contacted = []

        def get(url, **kw):
            contacted.append(url)
            return types.SimpleNamespace(status_code=302, headers={"Location": "https://evil.example.com/steal.csv"})

        self.swap(uk_sponsors, "requests", types.SimpleNamespace(get=get))
        with self.assertRaises(ValueError):
            uk_sponsors._safe_gov_get(uk_sponsors.REGISTER_PAGE)
        self.assertEqual(contacted, [uk_sponsors.REGISTER_PAGE])

    def test_register_content_length_mismatch_aborts_and_gzip_succeeds(self):
        # 1. Uncompressed Content-Length mismatch aborts
        def get_trunc(url, **kw):
            if url == uk_sponsors.REGISTER_PAGE:
                return types.SimpleNamespace(status_code=200, headers={}, raise_for_status=lambda: None, content=b"", text='<a href="https://assets.publishing.service.gov.uk/Worker_and_Temporary_Worker_1.csv">x</a>')
            return types.SimpleNamespace(status_code=200, headers={"Content-Length": "9999"}, raise_for_status=lambda: None, content=b"short")
        self.swap(uk_sponsors, "requests", types.SimpleNamespace(get=get_trunc))
        with self.assertRaises(RuntimeError):
            uk_sponsors._download_register()

        # 2. Valid Content-Encoding: gzip response with smaller wire Content-Length succeeds!
        def get_gzip(url, **kw):
            if url == uk_sponsors.REGISTER_PAGE:
                return types.SimpleNamespace(status_code=200, headers={}, raise_for_status=lambda: None, content=b"", text='<a href="https://assets.publishing.service.gov.uk/Worker_and_Temporary_Worker_1.csv">x</a>')
            return types.SimpleNamespace(status_code=200, headers={"Content-Encoding": "gzip", "Content-Length": "12"}, raise_for_status=lambda: None, content=b"decompressed-much-longer-csv-payload")
        self.swap(uk_sponsors, "requests", types.SimpleNamespace(get=get_gzip))
        resp = uk_sponsors._download_register()
        self.assertEqual(resp.content, b"decompressed-much-longer-csv-payload")

    def test_truncated_register_105k_and_relative_drop_abort(self):
        with self.assertRaises(RuntimeError):
            uk_sponsors._check_register_truncation(105_000, last_good_count=0)
        with self.assertRaises(RuntimeError):
            uk_sponsors._check_register_truncation(105_000, last_good_count=126_910)
        with self.assertRaises(RuntimeError):
            uk_sponsors._check_register_truncation(85_000, last_good_count=90_000)

    def test_register_contraction_recovery_via_meta_reset(self):
        # Normal 126,910 passes and stores _meta/register_count
        uk_sponsors._check_register_truncation(126_910, last_good_count=0)
        self.store.set_meta("register_count", {"count": 126_910})
        # Sudden drop to 105,000 trips >10% brake
        with self.assertRaises(RuntimeError):
            uk_sponsors._check_register_truncation(105_000, last_good_count=self.store.get_meta("register_count")["count"])
        # Owner verifies contraction & resets _meta/register_count via UPSERT -> next run succeeds!
        self.store.set_meta("register_count", {"count": 105_000})
        uk_sponsors._check_register_truncation(105_000, last_good_count=self.store.get_meta("register_count")["count"])

    def test_name_variants(self):
        self.assertEqual(uk_sponsors.name_variants("Thought Machine Group Limited"), {"thoughtmachinegroup", "thought-machine-group"})


# ------------------------------------------------------------------ Strict Tri-State Matcher
class StrictMatcherTests(Base):
    def test_generated_tenant_slugs_round_trip_through_is_sponsored(self):
        sponsors = {
            "aib group (uk) plc": {"Skilled Worker"},
            "alimak group uk ltd": {"Skilled Worker"},
            "apollo tyres (uk) holdings ltd": {"Skilled Worker"},
            "kadco fashion & textile ltd": {"Skilled Worker"},
            "acme robotics uk limited": {"Skilled Worker"},
            "brightwave analytics (uk) ltd": {"Skilled Worker"},
            "thought machine limited": {"Skilled Worker"},
            "alpha inc": {"Skilled Worker"},
            "beta uk solutions ltd": {"Skilled Worker"},
            "zephyr group ltd": {"Skilled Worker"},
            "zephyr holdings uk ltd": {"Skilled Worker"},
        }
        for raw, expected_slug in (
            ("aib group (uk) plc", "aibgroup"),
            ("alimak group uk ltd", "alimakgroup"),
            ("apollo tyres (uk) holdings ltd", "apollotyresholdings"),
            ("kadco fashion & textile ltd", "kadcofashiontextile"),
            ("acme robotics uk limited", "acmerobotics"),
            ("brightwave analytics (uk) ltd", "brightwaveanalytics"),
            ("thought machine limited", "thoughtmachine"),
            ("alpha inc", "alphainc"),
            ("beta uk solutions ltd", "betasolutions"),
        ):
            self.assertEqual(uk_sponsors._clean_slug_from_name(raw), expected_slug)
            self.assertEqual(uk_sponsors.match_sponsor(expected_slug, sponsors)[0], "licensed", raw)
        # & -> and variant works too
        self.assertEqual(uk_sponsors.match_sponsor("kadcofashionandtextile", sponsors)[0], "licensed")
        # Ambiguous collision between two distinct entities returns 'ambiguous'
        self.assertEqual(uk_sponsors.match_sponsor("zephyr", sponsors)[0], "ambiguous")

    def test_tri_state_legal_suffix_duplicates_and_ambiguous_stored_jobs(self):
        sponsors = {
            "bmll technologies limited": {"Skilled Worker"},
            "bmll technologies ltd": {"Global Business Mobility"},
            "aquis exchange limited": {"Skilled Worker"},
            "aquis exchange plc": {"Global Business Mobility"},
            "burgrill limited": {"Skilled Worker"},
            "f&n services limited t/a burgrill": {"Skilled Worker"},
            "alpha group ltd": {"Skilled Worker"},
            "alpha holdings uk ltd": {"Skilled Worker"},
        }
        st1, rts1 = uk_sponsors.match_sponsor("BMLL Technologies", sponsors)
        self.assertEqual(st1, "licensed")
        self.assertEqual(rts1, ["Global Business Mobility", "Skilled Worker"])
        st2, rts2 = uk_sponsors.match_sponsor("Aquis Exchange", sponsors)
        self.assertEqual(st2, "licensed")
        self.assertEqual(rts2, ["Global Business Mobility", "Skilled Worker"])
        # Own legal name beats single t/a holder
        self.assertEqual(uk_sponsors.match_sponsor("Burgrill", sponsors)[0], "licensed")
        # Ambiguous refused for new jobs
        self.assertEqual(uk_sponsors.match_sponsor("Alpha", sponsors)[0], "ambiguous")
        self.assertFalse(uk_sponsors.is_sponsored("Alpha", sponsors)[0])

    def test_trading_as_legal_half_round_trip_and_three_run_survival(self):
        sponsors = {
            "f&n services limited t/a burgrill": {"Skilled Worker"},
            "berkeley healthcare ltd t/as newlands nursing home": {"Skilled Worker"},
            "ashley care homes limited t/as fairland house": {"Skilled Worker"},
            "3key homes uk limited t/as aaran central guesthouse": {"Skilled Worker"},
            "aymaan limited t/a parr care home": {"Skilled Worker"},
            "aymaan ltd t/a parr care home": {"Skilled Worker"},
            "i.t.a tax accounting": {"Skilled Worker"},
            "r.t.a. recovery and storage ltd": {"Skilled Worker"},
            "fh law solicitors is a trading name of fh law ltd": {"Skilled Worker"},
            "businessfourzero (a trading name of business 3.0 limited)": {"Skilled Worker"},
            "kanai care ltd t/asthe wingfield arms": {"Skilled Worker"},
            "see-ability ltd t/athe royal school": {"Skilled Worker"},
            "ash hall limited (ta ash hall nursing home)": {"Skilled Worker"},
            "cedar care ltd/ta cedar lodge": {"Skilled Worker"},
            "oakwood ltd,ta oakwood house": {"Skilled Worker"},
            "pine care ltd. t/ as pine lodge": {"Skilled Worker"},
            "elm care ltd t /a elm house": {"Skilled Worker"},
            "maple care ltd t\\a maple house": {"Skilled Worker"},
            "birch care ltd trade as birch house": {"Skilled Worker"},
        }
        for legal_name in (
            "F&N Services Limited", "Berkeley Healthcare Ltd", "Ashley Care Homes Limited",
            "3Key Homes UK Limited", "Aymaan Limited", "i.t.a tax accounting",
            "r.t.a. recovery and storage ltd", "FH Law Ltd", "Business 3.0 Limited",
            "Kanai Care Ltd", "See-Ability Ltd", "Ash Hall Limited", "Cedar Care Ltd",
            "Oakwood Ltd", "Pine Care Ltd", "Elm Care Ltd", "Maple Care Ltd", "Birch Care Ltd",
        ):
            self.assertEqual(uk_sponsors.match_sponsor(legal_name, sponsors)[0], "licensed", legal_name)
        # Reversed brands & glued trading halves NEVER resolve 'licensed'
        self.assertEqual(uk_sponsors.match_sponsor("FH Law Solicitors", sponsors)[0], "ambiguous")
        self.assertEqual(uk_sponsors.match_sponsor("businessfourzero", sponsors)[0], "ambiguous")
        self.assertNotEqual(uk_sponsors.match_sponsor("the wingfield arms", sponsors)[0], "licensed")
        self.assertNotEqual(uk_sponsors.match_sponsor("the royal school", sponsors)[0], "licensed")
        # i.t.a and r.t.a. NOT split
        self.assertEqual(uk_sponsors._split_trading_name("i.t.a tax accounting"), ("i.t.a tax accounting", "", False))
        self.assertEqual(uk_sponsors._split_trading_name("r.t.a. recovery and storage ltd"), ("r.t.a. recovery and storage ltd", "", False))

        # B4: Real 3-run engine survival test for trading-as legal half!
        u_ta = "https://boards.greenhouse.io/fnservices/jobs/1"
        db = FakeSupabase(jobs=[])
        install_supabase(db)
        self.swap(dest_supabase, "create_client", lambda *_: db)
        async def fake_gh(session, company, **kw):
            return company, [{"title": "Operations Manager", "company": "F&N Services Limited", "location": "London, UK", "url": u_ta, "description": LONG, "_source_platform": "greenhouse"}]
        fake_gh.__name__ = "fetch_greenhouse"
        offline_session = FakeSession(lambda u, p: FakeResponse(200, {}))
        self.swap(engine.aiohttp, "ClientSession", lambda *a, **kw: offline_session)
        self.swap(engine, "TENANT_SCRAPERS", [fake_gh])
        self.swap(engine, "CENTRALIZED_SCRAPERS", [])
        self.swap(engine, "WORKDAY_BOARDS", [])
        self.swap(engine, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(engine, "PRIORITY_TENANTS", {"fnservices"})
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: (sponsors, {"fnservices"}))
        profile = Profile(name="t", industry_keywords=[], target_terms=[], target_locations=[], destinations=[SupabaseDestination(type="supabase")])
        old, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            run(engine.run_engine(Config(profiles=[profile]), []))
            self.assertEqual(len(db.db["jobs"]), 1)
            db.db["jobs"][0]["created_at"] = "2026-12-20T10:00:00+00:00"
            for _ in range(2):
                self.advance_time(hours=6)
                run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertEqual(len(db.db["jobs"]), 1)
        self.assertEqual(db.db["jobs"][0]["created_at"], "2026-12-20T10:00:00+00:00")

    def test_franchise_trading_names_and_bare_subway_refused_for_new_preserved_for_stored(self):
        sponsors = {
            "eaa retail services ltd t/as greggs": {"Skilled Worker"},
            "nna limited t/a kfc": {"Skilled Worker"},
            "ni trade ltd t/a burger king": {"Skilled Worker"},
            "campana ltd t/a taco bell": {"Skilled Worker"},
            "pool cottages (kenilworth) limited t/a holiday inn": {"Skilled Worker"},
            "subway": {"Skilled Worker"},
            "sub1 ltd t/a subway": {"Skilled Worker"},
            "sub2 ltd t/a subway": {"Skilled Worker"},
            "domino's pizza group plc": {"Skilled Worker"},
            "bajs limited t/a domino's pizza": {"Skilled Worker"},
            "fone world uk limited": {"Skilled Worker"},
            "unicorn resolutions ltd t/a fone world": {"Skilled Worker"},
            "home instead uk ltd": {"Skilled Worker"},
            "carescot ltd t/a home instead": {"Skilled Worker"},
            "south bucks senior care ltd t/a home instead": {"Skilled Worker"},
            "caremark limited": {"Skilled Worker"},
            "cm1 ltd t/a caremark": {"Skilled Worker"},
            "cm2 ltd t/a caremark": {"Skilled Worker"},
            "burgrill limited": {"Skilled Worker"},
            "f&n services limited t/a burgrill": {"Skilled Worker"},
            "essensys uk t/a essensys": {"Skilled Worker"},
            "dba management services uk ltd": {"Skilled Worker"},
            "t/a lifestyle newsagents": {"Skilled Worker"},
            "acme robotics uk limited": {"Skilled Worker"},
            "aib group (uk) plc": {"Skilled Worker"},
        }
        for amb in (
            "Greggs", "KFC", "Burger King", "Taco Bell", "Holiday Inn", "Subway",
            "Domino\u2019s Pizza", "Domino's Pizza UK", "foneworld", "homeinstead",
        ):
            self.assertEqual(uk_sponsors.match_sponsor(amb, sponsors)[0], "ambiguous", amb)
            self.assertFalse(uk_sponsors.is_sponsored(amb, sponsors)[0], amb)
        for lic in ("Caremark Limited", "Burgrill", "essensys", "acmerobotics", "aibgroup", "dba management services uk ltd", "t/a lifestyle newsagents"):
            self.assertEqual(uk_sponsors.match_sponsor(lic, sponsors)[0], "licensed", lic)

    def test_strict_matcher_rejects_revoked_and_shared_prefix_names(self):
        sponsors = {
            "balm care services limited": {"Skilled Worker"},
            "anuvu uk operations limited": {"Skilled Worker"},
            "apex systems global limited": {"Skilled Worker"},
            "bolton nhs foundation trust": {"Skilled Worker"},
            "canva uk operations limited": {"Skilled Worker"},
            "canvas (birmingham)": {"Charity Worker", "Religious Worker"},
            "marks and spencer group plc": {"Skilled Worker"},
            "department for work and pensions": {"Skilled Worker"},
        }
        self.assertEqual(uk_sponsors.match_sponsor("Anson Care Services Limited", sponsors)[0], "absent")
        self.assertEqual(uk_sponsors.match_sponsor("Canva UK Operations Limited", {"anuvu uk operations limited": {"Skilled Worker"}})[0], "absent")
        self.assertEqual(uk_sponsors.match_sponsor("Apex Healthcare Services Ltd", sponsors)[0], "absent")
        self.assertEqual(uk_sponsors.match_sponsor("Bolton Care Services", sponsors)[0], "absent")
        self.assertEqual(uk_sponsors.match_sponsor("Canva", sponsors), ("licensed", ["Skilled Worker"]))
        self.assertEqual(uk_sponsors.match_sponsor("Marks & Spencer", sponsors), ("licensed", ["Skilled Worker"]))
        self.assertEqual(uk_sponsors.match_sponsor("DWP Digital", sponsors), ("licensed", ["Skilled Worker"]))

    def test_all_generic_name_with_legal_suffix_matches_and_survives_three_runs(self):
        sponsors = {
            "home group ltd": {"Skilled Worker"},
            "homecare solutions limited": {"Skilled Worker"},
        }
        self.assertEqual(uk_sponsors.match_sponsor("Home Group", sponsors)[0], "licensed")
        self.assertEqual(uk_sponsors.match_sponsor("HOMECARE SOLUTIONS", sponsors)[0], "licensed")

        # B4: Real 3-run engine survival test for all-generic legal-suffix names!
        u1 = "https://boards.greenhouse.io/homegroup/jobs/1"
        u2 = "https://boards.greenhouse.io/homegroup/jobs/2"
        db = FakeSupabase(jobs=[])
        install_supabase(db)
        self.swap(dest_supabase, "create_client", lambda *_: db)
        async def fake_gh(session, company, **kw):
            return company, [
                {"title": "Housing Officer", "company": "Home Group", "location": "London, UK", "url": u1, "description": LONG, "_source_platform": "greenhouse"},
                {"title": "Care Coordinator", "company": "HOMECARE SOLUTIONS", "location": "Leeds, UK", "url": u2, "description": LONG, "_source_platform": "greenhouse"},
            ]
        fake_gh.__name__ = "fetch_greenhouse"
        offline_session = FakeSession(lambda u, p: FakeResponse(200, {}))
        self.swap(engine.aiohttp, "ClientSession", lambda *a, **kw: offline_session)
        self.swap(engine, "TENANT_SCRAPERS", [fake_gh])
        self.swap(engine, "CENTRALIZED_SCRAPERS", [])
        self.swap(engine, "WORKDAY_BOARDS", [])
        self.swap(engine, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(engine, "PRIORITY_TENANTS", {"homegroup"})
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: (sponsors, {"homegroup"}))
        profile = Profile(name="t", industry_keywords=[], target_terms=[], target_locations=[], destinations=[SupabaseDestination(type="supabase")])
        old, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            run(engine.run_engine(Config(profiles=[profile]), []))
            self.assertEqual(len(db.db["jobs"]), 2)
            for r in db.db["jobs"]:
                r["created_at"] = "2026-12-20T10:00:00+00:00"
            for _ in range(2):
                self.advance_time(hours=6)
                run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertEqual({r["id"] for r in db.db["jobs"]}, {jid(u1), jid(u2)})
        self.assertTrue(all(r["created_at"] == "2026-12-20T10:00:00+00:00" for r in db.db["jobs"]))

    def test_university_and_nhs_normalisation_and_uk_university_placeholder(self):
        sponsors = {
            "the university of manchester": {"Skilled Worker"},
            "the university of cambridge": {"Skilled Worker"},
            "the university of sheffield": {"Skilled Worker"},
            "university of leeds (human resources)": {"Skilled Worker"},
            "imperial college london (hr)": {"Skilled Worker"},
            "university of durham": {"Skilled Worker"},
            "keele university - human resources": {"Skilled Worker"},
            "royal holloway and bedford new college": {"Skilled Worker"},
            "birkbeck college": {"Skilled Worker"},
            "university of teesside": {"Skilled Worker"},
            "university of ulster": {"Skilled Worker"},
            "school of oriental and african studies": {"Skilled Worker"},
            "university of hertfordshire higher education corporation": {"Skilled Worker"},
            "barts health national health service trust": {"Skilled Worker"},
            "oxford university hospitals nhs trust": {"Skilled Worker"},
            "mersey care nhs trust": {"Skilled Worker"},
        }
        for q in (
            "University of Manchester", "University of Cambridge", "University of Sheffield",
            "University of Leeds", "Imperial College London", "Durham University", "Keele University",
            "Royal Holloway, University of London", "Birkbeck, University of London", "Teesside University",
            "Ulster University", "SOAS University of London", "University of Hertfordshire",
            "Barts Health NHS Trust", "Oxford University Hospitals NHS Foundation Trust", "Mersey Care NHS Foundation Trust",
        ):
            self.assertEqual(uk_sponsors.match_sponsor(q, sponsors)[0], "licensed", q)

        # Verify audit-matcher report structure & absent candidate suggestions
        stored = {
            "id1": {"id": "id1", "company": "Unknown Uni Example", "url": "https://www.jobs.ac.uk/job/1", "title": "Lecturer", "description": LONG, "created_at": ago(days=2)},
            "id2": {"id": "id2", "company": "University of Manchester", "url": "https://www.jobs.ac.uk/job/2", "title": "Lecturer", "description": LONG, "created_at": ago(days=2)},
        }
        report = scout_cli.run_audit_matcher(sponsors=sponsors, stored_jobs=stored)
        self.assertEqual(len(report["absent_rows"]), 1)
        self.assertEqual(report["absent_rows"][0]["company"], "Unknown Uni Example")
        self.assertEqual(report["absent_rows"][0]["portal"], "jobs_ac_uk")

    def test_audit_matcher_live_supabase_hydrates_descriptions_and_enforces_refusal_gates(self):
        # Simulate live Supabase shape: get_stored_jobs_index() omits description/last_seen_at/sponsorship_confirmed!
        sponsors = {
            "acme limited": {"Skilled Worker"},
            "beta limited": {"Skilled Worker"},
            "gamma limited": {"Skilled Worker"},
            "delta limited": {"Skilled Worker"},
        }
        # Stub curated lists cleanly so curated check isolates the refusal & hydration assertions
        self.swap(scout_cli, "CUSTOM_COMPANY_MAPPING", {})
        self.swap(scout_cli, "PRIVATE_COMPANY_MAPPING", {})
        self.swap(scout_cli, "PRIORITY_TENANTS", set())
        self.swap(scout_cli, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(scout_cli, "WORKDAY_BOARDS", [{"company": "Acme Limited"}])
        self.swap(scout_cli, "FEED_BOARDS", {"teamtailor": [], "oracle": [{"company": "Beta Limited"}]})

        # 1. Per-platform refusal breach on reed (>25% across >=10 jobs & >=3 employers) while global <=15% -> FAIL!
        reed_jobs = [
            {
                "id": f"reed_{i}", "company": ["Acme Limited", "Beta Limited", "Gamma Limited", "Delta Limited"][i % 4],
                "title": "Software Engineer", "location": "London, UK", "url": f"https://www.reed.co.uk/jobs/eng/{i}",
                "visa_routes": "Skilled Worker", "created_at": ago(days=20), "last_seen_at": ago(days=1),
                "description": REFUSES if i < 4 else LONG, "sponsorship_confirmed": False,
            }
            for i in range(12)
        ]
        gh_jobs = [
            {
                "id": f"gh_{i}", "company": "Acme Limited",
                "title": "Software Engineer", "location": "London, UK", "url": f"https://boards.greenhouse.io/acme/jobs/{i}",
                "visa_routes": "Skilled Worker", "created_at": ago(days=20), "last_seen_at": ago(days=1),
                "description": LONG, "sponsorship_confirmed": False,
            }
            for i in range(30)
        ]
        db = FakeSupabase(jobs=reed_jobs + gh_jobs)
        install_supabase(db)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            res = scout_cli.run_audit_matcher(sponsors=sponsors)
        finally:
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertEqual(res["refusal_checked"], 42)
        self.assertEqual(len(res["refusal_portal_breaches"]), 1)
        self.assertEqual(res["refusal_portal_breaches"][0][0], "reed")
        self.assertFalse(res["passed"])

        # 2. Non-empty stored_jobs with 0 hydrated descriptions (>=80 chars) MUST FAIL loudly!
        stored_no_desc = {
            "id1": {"id": "id1", "company": "Acme Limited", "url": "https://boards.greenhouse.io/acme/jobs/1", "title": "Eng", "created_at": ago(days=2)},
        }
        res_empty = scout_cli.run_audit_matcher(sponsors=sponsors, stored_jobs=stored_no_desc, descriptions_by_id={})
        self.assertEqual(res_empty["refusal_checked"], 0)
        self.assertFalse(res_empty["passed"])

        # 2b. Foreign-location dry-run in audit-matcher: valid UK strings -> 0 hits; foreign row -> reported!
        stored_loc_audit = {
            "ni": {"id": "ni", "company": "Acme Limited", "url": "https://boards.greenhouse.io/acme/jobs/1", "title": "Eng", "location": "Belfast, Northern Ireland", "description": LONG, "created_at": ago(days=2)},
            "wt": {"id": "wt", "company": "Acme Limited", "url": "https://boards.greenhouse.io/acme/jobs/2", "title": "Eng", "location": "Washington, Tyne and Wear", "description": LONG, "created_at": ago(days=2)},
            "ln": {"id": "ln", "company": "Acme Limited", "url": "https://boards.greenhouse.io/acme/jobs/3", "title": "Eng", "location": "London or New York", "description": LONG, "created_at": ago(days=2)},
            "us": {"id": "us", "company": "Acme Limited", "url": "https://boards.greenhouse.io/acme/jobs/4", "title": "Eng", "location": "Cambridge, MA", "description": LONG, "created_at": ago(days=2)},
        }
        res_loc = scout_cli.run_audit_matcher(sponsors=sponsors, stored_jobs=stored_loc_audit)
        self.assertEqual([r["id"] for r in res_loc["foreign_location_rows"]], ["us"])

        # 3. Mixed 'Z' vs '+00:00' timestamps in ReReadBudget sort strictly by real UTC time!
        u_older_z = "https://acme.wd3.myworkdayjobs.com/C/job/London/OLD_Z"
        u_newer_off = "https://acme.wd3.myworkdayjobs.com/C/job/London/NEW_OFF"
        mix_idx = {
            jid(u_older_z): {"id": jid(u_older_z), "url": u_older_z, "created_at": "2026-10-01T10:00:00Z", "advert_checked_at": "2026-10-01T10:00:00Z", "advert_reread_attempted_at": None},
            jid(u_newer_off): {"id": jid(u_newer_off), "url": u_newer_off, "created_at": "2026-10-01T10:00:01+00:00", "advert_checked_at": "2026-10-01T10:00:01+00:00", "advert_reread_attempted_at": None},
        }
        b_mix = engine.ReReadBudget(mix_idx, enabled=True, per_platform_cap=1)
        self.assertEqual(b_mix.select_for_platform("workday", [jid(u_newer_off), jid(u_older_z)]), [jid(u_older_z)])

        # 4. Oracle two-phase listing excludes unlisted stale DB rows from consuming re-read slots!
        unlisted_ids = [jid(f"https://x.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/OLD_{i}") for i in range(40)]
        listed_url = oracle.job_page_url("x.fa.ocs.oraclecloud.com", "CX_1", "LIVE_1")
        listed_id = jid(listed_url)
        ora_idx = {
            uid: {"id": uid, "url": f"https://x.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/OLD_{i}", "created_at": "2026-10-01T00:00:00Z", "advert_checked_at": "2026-10-01T00:00:00Z", "advert_reread_attempted_at": None}
            for i, uid in enumerate(unlisted_ids)
        }
        ora_idx[listed_id] = {"id": listed_id, "url": listed_url, "created_at": "2026-11-15T00:00:00Z", "advert_checked_at": "2026-11-15T00:00:00Z", "advert_reread_attempted_at": None}
        s_ora = FakeSession(lambda u, p: FakeResponse(200, {"items": [{"TotalJobsCount": 1, "requisitionList": [{"Id": "LIVE_1", "Title": "Manager", "PrimaryLocationCountry": "GB"}]}]}))
        lb = run(oracle.list_oracle_board(s_ora, "x.fa.ocs.oraclecloud.com|CX_1", "Acme Limited", existing_ids=set(ora_idx.keys())))
        b_ora = engine.ReReadBudget(ora_idx, enabled=True)
        self.assertEqual(b_ora.select_for_platform("oracle", lb["listed_cached_ids"]), [listed_id])


# ------------------------------------------------------------------ Re-Reads, Completeness & Route Preservation
class ReReadAndCompletenessTests(Base):
    def test_ambiguous_stored_charity_worker_preserves_routes_company_and_unlikely_verdict(self):
        # Stored 'Charity Worker' job from an 'ambiguous' employer must NEVER be overwritten with 'Unknown' -> Skilled Worker!
        gh_url = "https://boards.greenhouse.io/alpha/jobs/1"
        wd_url = "https://canva.wd3.myworkdayjobs.com/careers/job/London/1"
        sponsors = {
            "alpha group ltd": {"Charity Worker"},
            "alpha holdings uk ltd": {"Charity Worker"},
            "canva uk operations limited": {"Skilled Worker"},
        }
        db = FakeSupabase(jobs=[
            {
                "id": jid(gh_url), "title": "Software Engineer", "company": "Alpha", "location": "London, UK",
                "url": gh_url, "salary": "£60,000", "visa_routes": "Charity Worker",
                "description": LONG, "sponsorship_confirmed": False,
                "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=2),
                "advert_checked_at": ago(days=1), "advert_reread_attempted_at": ago(days=1),
            },
            {
                "id": jid(wd_url), "title": "Account Executive", "company": "Canva", "location": "London, UK",
                "url": wd_url, "salary": "£60,000", "visa_routes": "Charity Worker, Religious Worker",
                "description": LONG, "sponsorship_confirmed": False,
                "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=2),
                "advert_checked_at": ago(days=1), "advert_reread_attempted_at": ago(days=1),
            },
        ])
        install_supabase(db)
        self.swap(dest_supabase, "create_client", lambda *_: db)

        async def fake_gh(session, company, **kw):
            return company, [
                {"title": "Software Engineer", "company": "Alpha", "location": "London, UK", "salary": "£60,000", "url": gh_url, "description": LONG, "_source_platform": "greenhouse"},
                {"title": "Account Executive", "company": "Canva", "location": "London, UK", "url": wd_url, "_already_in_db": True, "_source_platform": "workday"},
            ]
        fake_gh.__name__ = "fetch_greenhouse"
        offline_session = FakeSession(lambda u, p: FakeResponse(200, {}))
        self.swap(engine.aiohttp, "ClientSession", lambda *a, **kw: offline_session)
        self.swap(engine, "TENANT_SCRAPERS", [fake_gh])
        self.swap(engine, "CENTRALIZED_SCRAPERS", [])
        self.swap(engine, "WORKDAY_BOARDS", [])
        self.swap(engine, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(engine, "PRIORITY_TENANTS", {"alpha"})
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: (sponsors, {"alpha"}))

        profile = Profile(name="t", industry_keywords=[], target_terms=[], target_locations=[], destinations=[SupabaseDestination(type="supabase")])
        old, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            for _ in range(3):
                self.advance_time(hours=6)
                run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)

        by_id = {r["id"]: r for r in db.db["jobs"]}
        # Ambiguous Charity Worker row preserved verbatim AND verdict stays 'unlikely'!
        self.assertEqual(by_id[jid(gh_url)]["visa_routes"], "Charity Worker")
        self.assertEqual(by_id[jid(gh_url)]["company"], "Alpha")
        prepped = sync_d1.prepare_uk_records(db.db["jobs"], "2026-12-30")
        v_alpha = sync_d1.apply_verdict_to_record(prepped[jid(gh_url)], "2026-12-30")
        self.assertEqual(v_alpha["verdict"], "unlikely")
        # Licensed Canva cached touch immediately repaired stale 'Charity Worker, Religious Worker' -> 'Skilled Worker'!
        self.assertEqual(by_id[jid(wd_url)]["visa_routes"], "Skilled Worker")

    def test_stored_greenhouse_job_edited_to_refuse_is_removed_and_ordinary_edit_preserves_created_at(self):
        u_ref = "https://boards.greenhouse.io/acme/jobs/1"
        u_edit = "https://boards.greenhouse.io/acme/jobs/2"
        u_wrk = "https://apply.workable.com/acme/j/W1/"
        db = FakeSupabase(jobs=[
            {"id": jid(u_ref), "title": "Engineer", "company": "Acme Limited", "location": "London, UK", "salary": "£50,000",
             "url": u_ref, "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-01T10:00:00+00:00",
             "last_seen_at": ago(hours=4), "advert_checked_at": ago(hours=4), "advert_reread_attempted_at": ago(hours=4)},
            {"id": jid(u_edit), "title": "Data Engineer", "company": "Acme Limited", "location": "London, UK", "salary": "£50,000",
             "url": u_edit, "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-01T10:00:00+00:00",
             "last_seen_at": ago(hours=4), "advert_checked_at": ago(hours=4), "advert_reread_attempted_at": ago(hours=4)},
            {"id": jid(u_wrk), "title": "Backend Engineer", "company": "Acme Limited", "location": "London, UK", "salary": "£55,000",
             "url": u_wrk, "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-01T10:00:00+00:00",
             "last_seen_at": ago(hours=4), "advert_checked_at": ago(days=30), "advert_reread_attempted_at": ago(days=30)},
        ])
        install_supabase(db)
        self.swap(dest_supabase, "create_client", lambda *_: db)

        # Workable re-read propagates _confirmed_refusal=True on stored job!
        form_refuse = [{"fields": [{"id": "q", "label": "We cannot offer visa sponsorship. Do you have UK right to work?", "type": "boolean"}]}]
        s_wrk = FakeSession(lambda u, p: FakeResponse(200, form_refuse if u.endswith("/form") else {"jobs": [workable_job("W1")]}))
        self.swap(workable, "excludes_visa_sponsorship_in_form", lambda fields, title="": "cannot offer" in str(fields))
        _, wrk_jobs = run(workable.fetch_workable(s_wrk, "acme", existing_ids={jid(u_wrk)}, all_stored_ids={jid(u_wrk)}, reread_ids={jid(u_wrk)}))
        self.assertEqual(len(wrk_jobs), 1)
        self.assertTrue(wrk_jobs[0].get("_confirmed_refusal"))

        async def fake_gh(session, company, **kw):
            return company, [
                {"title": "Engineer", "company": "Acme Limited", "location": "London, UK", "salary": "£50,000", "url": u_ref, "description": REFUSES, "_source_platform": "greenhouse"},
                {"title": "Data Engineer", "company": "Acme Limited", "location": "Harwell", "salary": "£62,000", "url": u_edit, "description": LONG + " Updated.", "_source_platform": "greenhouse"},
                *wrk_jobs,
            ]
        fake_gh.__name__ = "fetch_greenhouse"
        offline_session = FakeSession(lambda u, p: FakeResponse(200, {}))
        self.swap(engine.aiohttp, "ClientSession", lambda *a, **kw: offline_session)
        self.swap(engine, "TENANT_SCRAPERS", [fake_gh])
        self.swap(engine, "CENTRALIZED_SCRAPERS", [])
        self.swap(engine, "WORKDAY_BOARDS", [])
        self.swap(engine, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(engine, "PRIORITY_TENANTS", {"acme"})
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: ({"acme limited": {"Skilled Worker"}}, {"acme"}))

        profile = Profile(name="t", industry_keywords=[], target_terms=[], target_locations=[], destinations=[SupabaseDestination(type="supabase")])
        old, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)

        by_id = {r["id"]: r for r in db.db["jobs"]}
        self.assertNotIn(jid(u_ref), by_id)
        self.assertNotIn(jid(u_wrk), by_id)
        self.assertIn(jid(u_edit), by_id)
        self.assertEqual(by_id[jid(u_edit)]["salary"], "£62,000")
        self.assertEqual(by_id[jid(u_edit)]["created_at"], "2026-12-01T10:00:00+00:00")
        self.assertEqual(by_id[jid(u_edit)]["location"], "Harwell, UK")

        # Single-platform NHS >25% refusal spike (>=10 checked, >=3 employers) QUARANTINES ONLY NHS (NOT cached in rejected_jobs, survives Run 2!)
        nhs_rows = [
            {"id": jid(f"https://www.jobs.nhs.uk/job/{i}"), "title": "Nurse", "company": f"Trust {i % 4} NHS Trust",
             "location": "London, UK", "salary": "£40,000", "url": f"https://www.jobs.nhs.uk/job/{i}",
             "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-01T10:00:00+00:00",
             "last_seen_at": ago(hours=2), "advert_checked_at": ago(days=30), "advert_reread_attempted_at": ago(days=30)}
            for i in range(12)
        ]
        gh_ok = [
            {"id": jid(f"https://boards.greenhouse.io/acme/jobs/{i}"), "title": "Eng", "company": "Acme Limited",
             "location": "London, UK", "salary": "£50,000", "url": f"https://boards.greenhouse.io/acme/jobs/{i}",
             "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-01T10:00:00+00:00",
             "last_seen_at": ago(hours=2), "advert_checked_at": ago(hours=2), "advert_reread_attempted_at": ago(hours=2)}
            for i in range(100)
        ]
        db_q = FakeSupabase(jobs=nhs_rows + gh_ok)
        install_supabase(db_q)
        self.swap(dest_supabase, "create_client", lambda *_: db_q)
        sponsors_q = {"acme limited": {"Skilled Worker"}, **{f"trust {i} nhs trust": {"Skilled Worker"} for i in range(4)}}

        async def fake_mix(session, company, **kw):
            return company, [
                {"title": r["title"], "company": r["company"], "location": r["location"], "url": r["url"],
                 "description": REFUSES if idx < 5 else LONG, "_source_platform": "tracjobs"}
                for idx, r in enumerate(nhs_rows)
            ] + [
                {"title": r["title"], "company": r["company"], "location": r["location"], "url": r["url"],
                 "description": LONG, "_source_platform": "greenhouse"}
                for r in gh_ok
            ]
        fake_mix.__name__ = "fetch_greenhouse"
        self.swap(engine, "TENANT_SCRAPERS", [fake_mix])
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: (sponsors_q, {"acme"}))
        old, tmp2 = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp2)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            run(engine.run_engine(Config(profiles=[profile]), []))
            # Quarantined NHS rows stay alive AND are NOT in rejected_jobs -> Run 2 still touches them!
            self.assertEqual(len(db_q.db["jobs"]), 112)
            self.assertEqual(self.store.rejected_ids("jobs.nhs.uk"), set())
            self.advance_time(hours=6)
            run(engine.run_engine(Config(profiles=[profile]), []))
            self.assertEqual(len(db_q.db["jobs"]), 112)
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)

        # B4: Global refusal breaker (>15% across >=20 full-screen-checked stored jobs) aborts BEFORE store.save() or send_to_supabase()!
        ref_20 = [
            {"id": jid(f"https://boards.greenhouse.io/acme/jobs/r{i}"), "title": "Engineer", "company": "Acme Limited",
             "location": "London, UK", "salary": "£50,000", "url": f"https://boards.greenhouse.io/acme/jobs/r{i}",
             "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-01T10:00:00+00:00",
             "last_seen_at": ago(hours=2), "advert_checked_at": ago(hours=2), "advert_reread_attempted_at": ago(hours=2)}
            for i in range(20)
        ]
        db_gb = FakeSupabase(jobs=[dict(r) for r in ref_20])
        install_supabase(db_gb)
        self.swap(dest_supabase, "create_client", lambda *_: db_gb)
        self.store = SourceStore()
        set_store(self.store)

        async def fake_global_spike(session, company, **kw):
            return company, [
                {"title": r["title"], "company": r["company"], "location": r["location"], "url": r["url"],
                 "description": REFUSES if idx < 5 else LONG, "_source_platform": "greenhouse"}
                for idx, r in enumerate(ref_20)
            ]
        fake_global_spike.__name__ = "fetch_greenhouse"
        self.swap(engine, "TENANT_SCRAPERS", [fake_global_spike])
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: ({"acme limited": {"Skilled Worker"}}, {"acme"}))
        old, tmp3 = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp3)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            with self.assertRaises(SystemExit):
                run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        # Zero writes occurred: all 20 rows untouched and _meta/register_count NOT written!
        self.assertEqual(len(db_gb.db["jobs"]), 20)
        self.assertFalse(any(op["kind"] in ("upsert", "delete", "update") for op in db_gb.ops))
        self.assertIsNone(self.store.get_meta("register_count").get("count"))

    def test_reread_queue_never_starves_same_platform_or_cross_platform(self):
        # 1. Same-platform starvation test: 150 failing Workday jobs listed BEFORE 1 older healthy Workday job
        #    AND 1 newer healthy Workday job behind the 150 failing ones!
        stored_idx = {}
        for i in range(150):
            u = f"https://acme.wd3.myworkdayjobs.com/C/job/London/FAIL_{i:03d}"
            stored_idx[jid(u)] = {
                "id": jid(u), "url": u, "created_at": "2026-11-10T10:00:00+00:00",
                "advert_checked_at": "2026-11-10T10:00:00+00:00", "advert_reread_attempted_at": None,
            }
        u_older = "https://acme.wd3.myworkdayjobs.com/C/job/London/HEALTHY_OLDER"
        u_newer = "https://acme.wd3.myworkdayjobs.com/C/job/London/HEALTHY_NEWER"
        stored_idx[jid(u_older)] = {
            "id": jid(u_older), "url": u_older, "created_at": "2026-11-01T10:00:00+00:00",
            "advert_checked_at": "2026-11-01T10:00:00+00:00", "advert_reread_attempted_at": None,
        }
        stored_idx[jid(u_newer)] = {
            "id": jid(u_newer), "url": u_newer, "created_at": "2026-11-20T10:00:00+00:00",
            "advert_checked_at": "2026-11-20T10:00:00+00:00", "advert_reread_attempted_at": None,
        }
        # Listing order puts all 150 failing jobs BEFORE both healthy jobs
        listed_order = [jid(f"https://acme.wd3.myworkdayjobs.com/C/job/London/FAIL_{i:03d}") for i in range(150)] + [jid(u_older), jid(u_newer)]
        # Run 1: oldest-first picks u_older IMMEDIATELY on Run 1!
        budget1 = engine.ReReadBudget(stored_idx, enabled=True)
        sel1 = budget1.select_for_platform("workday", listed_order)
        self.assertEqual(len(sel1), 30)
        self.assertEqual(sel1[0], jid(u_older))
        # Simulate 5 more runs advancing advert_reread_attempted_at on failing attempts -> u_newer reached by Run 6!
        reached_newer = False
        for run_num in range(1, 7):
            b = engine.ReReadBudget(stored_idx, enabled=True)
            sel = b.select_for_platform("workday", listed_order)
            if jid(u_newer) in sel:
                reached_newer = True
                break
            now_iso = source_store.NOW().isoformat()
            for sid in sel:
                stored_idx[sid]["advert_reread_attempted_at"] = now_iso
            self.advance_time(hours=6)
        self.assertTrue(reached_newer, "Newer healthy Workday job must be reached within 6 runs!")

        # 2. Cross-platform saturation: 5 saturated early platforms (5 x 30 = 150) + 6th platform (NHS) -> NHS selected on Run 1!
        cross_idx = {}
        listed_by_plat = {}
        for p_idx, (plat, host) in enumerate((
            ("workday", "https://a.wd3.myworkdayjobs.com/C/job/"),
            ("workable", "https://apply.workable.com/a/j/"),
            ("smartrecruiters", "https://jobs.smartrecruiters.com/a/"),
            ("rippling", "https://ats.rippling.com/a/jobs/"),
            ("oracle", "https://a.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/"),
            ("tracjobs", "https://www.jobs.nhs.uk/candidate/jobadvert/"),
        )):
            listed_by_plat[plat] = []
            for j in range(40):
                u = f"{host}{j}"
                cross_idx[jid(u)] = {"id": jid(u), "url": u, "created_at": "2026-11-01T10:00:00+00:00", "advert_checked_at": "2026-11-01T10:00:00+00:00", "advert_reread_attempted_at": None}
                listed_by_plat[plat].append(jid(u))
        b_cross = engine.ReReadBudget(cross_idx, enabled=True)
        for plat in ("workday", "workable", "smartrecruiters", "rippling", "oracle"):
            self.assertEqual(len(b_cross.select_for_platform(plat, listed_by_plat[plat])), 30)
        nhs_sel = b_cross.select_for_platform("tracjobs", listed_by_plat["tracjobs"])
        self.assertEqual(len(nhs_sel), 30)

        # 3. Off-slice unlisted stale jobs consume 0 slots
        b_off = engine.ReReadBudget(cross_idx, enabled=True)
        self.assertEqual(b_off.select_for_platform("workday", []), [])
        self.assertEqual(b_off.total_selected, 0)

        # 4. Pre-migration missing columns turn off rotating re-reads cleanly + PGRST204 upsert strips ONLY re-read columns!
        b_disabled = engine.ReReadBudget(cross_idx, enabled=False)
        self.assertEqual(b_disabled.select_for_platform("workday", listed_by_plat["workday"]), [])

        def fail_reread_col(q):
            if q.name == "jobs" and q.act[0] == "upsert":
                vals, _ = q.act[1]
                if any("advert_checked_at" in r for r in vals):
                    raise RuntimeError("PGRST204: Could not find the 'advert_checked_at' column of 'jobs' in the schema cache")
        db_pgrst = FakeSupabase(hook=fail_reread_col, jobs=[])
        install_supabase(db_pgrst)
        self.swap(dest_supabase, "create_client", lambda *_: db_pgrst)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            send_to_supabase([{
                "title": "Engineer", "company": "Acme Ltd", "location": "London, UK",
                "url": "https://boards.greenhouse.io/acme/jobs/1", "description": LONG,
                "sponsorship_confirmed": True, "closing_date": "2027-02-01",
            }])
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        self.assertEqual(len(db_pgrst.db["jobs"]), 1)
        self.assertTrue(db_pgrst.db["jobs"][0]["sponsorship_confirmed"])
        self.assertEqual(db_pgrst.db["jobs"][0]["closing_date"], "2027-02-01")

        # 5. B4: SmartRecruiters two-phase multi-company oldest-first re-read test!
        u_sr_a = "https://jobs.smartrecruiters.com/compA/101"
        u_sr_b = "https://jobs.smartrecruiters.com/compB/202"
        sr_idx = {
            jid(u_sr_a): {"id": jid(u_sr_a), "url": u_sr_a, "created_at": "2026-11-15T10:00:00+00:00", "advert_checked_at": "2026-11-15T10:00:00+00:00", "advert_reread_attempted_at": None},
            jid(u_sr_b): {"id": jid(u_sr_b), "url": u_sr_b, "created_at": "2026-10-01T10:00:00+00:00", "advert_checked_at": "2026-10-01T10:00:00+00:00", "advert_reread_attempted_at": None},
        }
        def sr_route(url, params):
            if "compA/postings?" in url:
                return FakeResponse(200, {"totalFound": 1, "content": [{"id": "101", "name": "Eng A", "location": {"city": "London"}, "ref": "https://api.smartrecruiters.com/v1/companies/compA/postings/101"}]})
            if "compB/postings?" in url:
                return FakeResponse(200, {"totalFound": 1, "content": [{"id": "202", "name": "Eng B", "location": {"city": "London"}, "ref": "https://api.smartrecruiters.com/v1/companies/compB/postings/202"}]})
            return FakeResponse(200, {"active": True, "jobAd": {"sections": {"jobDescription": {"title": "Role", "text": LONG}}}})
        s_sr = FakeSession(sr_route)
        sr_listed = []
        for co in ("compA", "compB"):
            _, rows_co = run(smartrecruiters.list_smartrecruiters_board(s_sr, co, existing_ids=set(sr_idx.keys()), store=self.store))
            sr_listed.extend(rows_co)
        b_sr = engine.ReReadBudget(sr_idx, enabled=True, per_platform_cap=1)
        sr_chosen = set(b_sr.select_for_platform("smartrecruiters", [jid(j["url"]) for j in sr_listed]))
        # Company B is older (Oct 1 vs Nov 15) -> selected BEFORE Company A across the platform!
        self.assertEqual(sr_chosen, {jid(u_sr_b)})
        sr_final = run(smartrecruiters.fetch_smartrecruiters_details(s_sr, sr_listed, reread_ids=sr_chosen))
        by_u = {j["url"]: j for j in sr_final}
        self.assertTrue(by_u[u_sr_b].get("_reread_attempted"))
        self.assertFalse(by_u[u_sr_b].get("_already_in_db", False))
        self.assertGreaterEqual(len(by_u[u_sr_b]["description"]), 80)
        self.assertTrue(by_u[u_sr_a].get("_already_in_db"))

    def test_reread_html_200_error_and_closed_pages_never_overwrite_stored_advert(self):
        # 1. NHS England & jobs.ac.uk HTTP 200 error & closed shells (>=80 chars!) rejected on re-read
        err_html = "<html><head><title>Sorry, there is a problem with the service</title></head><body><h1>Sorry, there is a problem with the service</h1><main><p>" + "Please try again later when NHS services resume. " * 4 + "</p></main></body></html>"
        closed_html = "<html><head><title>This job is no longer available</title></head><body><h1>This job is no longer available</h1><main><p>" + "The closing date for this vacancy has passed. " * 4 + "</p></main></body></html>"
        self.assertIsNone(tracjobs._extract_valid_nhs_detail(err_html, "Staff Nurse"))
        self.assertIsNone(tracjobs._extract_valid_nhs_detail(closed_html, "Staff Nurse"))

        # Valid NHS detail containing "maintenance" in title/body PASSES!
        valid_maint_html = "<html><head><title>Estates Maintenance Engineer</title></head><body><h1>Estates Maintenance Engineer</h1><main id='job_overview'><p>" + "Carry out planned preventative maintenance of hospital equipment and maintenance of clinical records. " * 3 + "</p></main></body></html>"
        self.assertIsNotNone(tracjobs._extract_valid_nhs_detail(valid_maint_html, "Estates Maintenance Engineer"))

        # jobs.ac.uk re-read NEVER falls back to full-page HTML when JSON-LD JobPosting is missing!
        jac_url = "https://www.jobs.ac.uk/job/ABC123"
        jac_id = jid(jac_url)
        list_html = '<div class="j-search-results"><div class="j-search-result__result"><div class="j-search-result__text"><a href="/job/ABC123">Research Fellow</a></div><div class="j-search-result__employer">University of Leeds</div></div></div>'
        s_jac = FakeSession(lambda u, p: FakeResponse(200, list_html if "/search/" in u else err_html))
        self.swap(jobs_ac_uk, "get_existing_job_ids_with_desc", lambda *a, **k: {jac_id}) if hasattr(jobs_ac_uk, "get_existing_job_ids_with_desc") else None
        self.swap(db_cache, "get_existing_job_ids_with_desc", lambda *a, **k: {jac_id})
        stored_idx = {jac_id: {"id": jac_id, "title": "Research Fellow", "url": jac_url, "created_at": "2026-11-01T10:00:00+00:00", "advert_checked_at": "2026-11-01T10:00:00+00:00", "advert_reread_attempted_at": None}}
        budget = engine.ReReadBudget(stored_idx, enabled=True)
        _, jac_jobs = run(jobs_ac_uk.fetch_jobs_ac_uk(s_jac, ["fellow"], reread_budget=budget, stored_jobs_index=stored_idx))
        self.assertEqual(len(jac_jobs), 1)
        self.assertTrue(jac_jobs[0].get("_already_in_db"))
        self.assertTrue(jac_jobs[0].get("_reread_attempted"))

        # 2. Positive re-read tests for NHS Scotland, Teaching Vacancies & MoJ (with placeholder stub titles & 'maintenance' text!)
        scot_ld = json.dumps({"@type": "JobPosting", "title": "Estates Maintenance Engineer", "hiringOrganization": {"name": "NHS Lothian"}, "description": "Planned maintenance of hospital systems. " * 6, "jobLocation": {"address": {"addressLocality": "Edinburgh"}}})
        scot_html = f"<html><head><title>Estates Maintenance Engineer</title></head><body><script type='application/ld+json'>{scot_ld}</script></body></html>"
        got_scot = nhs_scotland._extract_job_from_detail_html(scot_html, "https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=1", expected_title="Estates Maintenance Engineer", is_reread=True)
        self.assertEqual(got_scot["title"], "Estates Maintenance Engineer")
        # Placeholder stored title ('NHS Scotland Role') falls back to structural JSON-LD validation cleanly
        got_scot_ph = nhs_scotland._extract_job_from_detail_html(scot_html, "https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=1", expected_title="NHS Scotland Role", is_reread=True)
        self.assertEqual(got_scot_ph["title"], "Estates Maintenance Engineer")

        tv_ld = json.dumps({"@type": "JobPosting", "title": "Physics Teacher", "hiringOrganization": {"name": "Academy Trust"}, "description": "Teach GCSE and A-Level physics with maintenance of laboratory equipment. " * 4})
        tv_html = f"<html><head><title>Physics Teacher</title></head><body><script type='application/ld+json'>{tv_ld}</script></body></html>"
        got_tv = teaching_vacancies._extract_job_from_detail_html(tv_html, "https://teaching-vacancies.service.gov.uk/jobs/physics-1", expected_title="", is_reread=True)
        self.assertEqual(got_tv["title"], "Physics Teacher")

        moj_html = "<html><head><title>Prison Maintenance Officer</title></head><body><h1>Prison Maintenance Officer</h1><main><article><h2>Job Description</h2><p>" + "Ensure maintenance of secure estate facilities and supervise workshops. " * 4 + "</p></article></main></body></html>"
        moj_job = {"title": "Prison Maintenance Officer", "company": "Ministry of Justice", "location": "London, UK", "url": "https://jobs.justice.gov.uk/careers/JobDetail/1"}
        self.assertTrue(moj_justice._parse_detail_page(moj_html, moj_job, expected_title="Prison Maintenance Officer", is_reread=True))

    def test_html_200_shell_mid_listing_preserves_jobs_on_portals(self):
        shell = "<html><head><title>Just a moment...</title></head><body><div>Please verify you are human</div></body></html>"
        _, valid_nhs, _ = tracjobs._parse_tracjobs_page(shell)
        self.assertFalse(valid_nhs)
        _, _, valid_jac, _ = jobs_ac_uk._parse_search_page_with_meta(shell)
        self.assertFalse(valid_jac)
        _, valid_tv, _ = teaching_vacancies._parse_listing_page(shell)
        self.assertFalse(valid_tv)

        # B4: Run REAL connectors returning HTML-200 shell mid-listing + verify 26h/84h preservation in send_to_supabase()!
        jac_ok_p1 = '<div class="j-search-results">Showing 1-25 of 50 jobs found<div class="j-search-result__result"><div class="j-search-result__text"><a href="/job/J1">Lecturer</a></div><div class="j-search-result__employer">University of Leeds</div></div></div>'
        s_jac = FakeSession(lambda u, p: FakeResponse(200, jac_ok_p1 if "startIndex=1" in u else shell))
        self.swap(db_cache, "get_existing_job_ids_with_desc", lambda *a, **k: set())
        run(jobs_ac_uk.fetch_jobs_ac_uk(s_jac, []))
        self.assertFalse(self.store.read_since("portal", "jobs.ac.uk", ago(days=2)))

        tv_ok_p1 = '<html><body><main>40 jobs found<a href="/jobs/physics-teacher-1">Physics Teacher</a></main></body></html>'
        s_tv = FakeSession(lambda u, p: FakeResponse(200, tv_ok_p1 if "page=1" in u else shell))
        run(teaching_vacancies.fetch_teaching_vacancies(s_tv, []))
        self.assertFalse(self.store.read_since("portal", "teaching-vacancies.service.gov.uk", ago(days=2)))

        # Cross-page overlap on Teaching Vacancies fails closed (complete=False) on an isolated store!
        tv_dup_p1 = '<html><body><main>2 jobs found<a href="/jobs/math-teacher-1">Math</a></main></body></html>'
        tv_dup_p2 = '<html><body><main>2 jobs found<a href="/jobs/math-teacher-1">Math</a><a href="/jobs/chem-teacher-2">Chem</a></main></body></html>'
        dup_store = SourceStore()
        set_store(dup_store)
        s_tv_dup = FakeSession(lambda u, p: FakeResponse(200, tv_dup_p1 if "page=1" in u else (tv_dup_p2 if "page=2" in u else '<html><body><main>0 jobs found</main></body></html>')))
        run(teaching_vacancies.fetch_teaching_vacancies(s_tv_dup, []))
        self.assertFalse(dup_store.read_since("portal", "teaching-vacancies.service.gov.uk", ago(days=2)))
        # Restore main self.store so jobs.ac.uk and teaching_vacancies shell results remain intact for deletion check!
        set_store(self.store)

        # TracJobs mid-listing HTML-200 shell (page 1 OK, page 2 Cloudflare shell) -> complete=False!
        nhs_p1 = (
            '<html><body><h1>50 jobs found</h1><ul class="nhsuk-list search-results">'
            '<li data-test="search-result"><a data-test="search-result-job-title" href="/candidate/jobadvert/C1">Nurse</a></li></ul></body></html>'
        )
        s_nhs_shell = FakeSession(lambda u, p: FakeResponse(200, nhs_p1 if "page=1&" in u or u.endswith("page=1") else shell))
        run(tracjobs.fetch_tracjobs(s_nhs_shell, []))
        self.assertFalse(any(self.store.read_since("tracjobs", f"slice_{i}", ago(days=2)) for i in (0, 1, 2)))

        # TracJobs 1,340-page ceiling (> NHS_CEILING_JOBS -> complete=False, capped=True)!
        nhs_ceiling_p1 = (
            '<html><body><h1>15,000 jobs found</h1><ul class="nhsuk-list search-results">'
            '<li data-test="search-result"><a data-test="search-result-job-title" href="/candidate/jobadvert/C1">Nurse</a></li></ul></body></html>'
        )
        ceil_store = SourceStore()
        set_store(ceil_store)
        s_nhs_ceil = FakeSession(lambda u, p: FakeResponse(200, nhs_ceiling_p1 if "page=1" in u else '<html><body><ul class="nhsuk-list search-results"></ul></body></html>'))
        self.swap(tracjobs, "MAX_NHS_JOBS", 9000)
        run(tracjobs.fetch_tracjobs(s_nhs_ceil, []))
        self.assertTrue(ceil_store.get("tracjobs", "nhs_england")["extra"].get("capped"))
        self.assertFalse(any(ceil_store.read_since("tracjobs", f"slice_{i}", ago(days=2)) for i in (0, 1, 2)))
        set_store(self.store)

        # Verify send_to_supabase preserves unseen jobs past 26h/84h when portals failed with HTML-200 shells!
        stored_portals = [
            {"id": "jac_old", "url": "https://www.jobs.ac.uk/job/OLD1", "company": "University of Leeds", "last_seen_at": ago(hours=30), "created_at": ago(days=5)},
            {"id": "tv_old", "url": "https://teaching-vacancies.service.gov.uk/jobs/old-teacher-1", "company": "Academy", "last_seen_at": ago(hours=30), "created_at": ago(days=5)},
            {"id": "nhs_old", "url": "https://www.jobs.nhs.uk/candidate/jobadvert/OLD1", "company": "NHS Trust", "last_seen_at": ago(hours=90), "created_at": ago(days=5)},
        ]
        db_p = FakeSupabase(jobs=stored_portals)
        install_supabase(db_p)
        self.swap(dest_supabase, "create_client", lambda *_: db_p)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            send_to_supabase([
                {"url": "https://www.jobs.ac.uk/job/LIVE1", "_already_in_db": True},
                {"url": "https://teaching-vacancies.service.gov.uk/jobs/live-1", "_already_in_db": True},
                {"url": "https://www.jobs.nhs.uk/candidate/jobadvert/LIVE1", "_already_in_db": True},
            ])
        finally:
            del os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
        self.assertEqual({r["id"] for r in db_p.db["jobs"]}, {"jac_old", "tv_old", "nhs_old"})

    def test_smartrecruiters_page2_429_preserves_jobs_past_26h(self):
        # Page 1 returns 200 with totalFound=150; page 2 returns 429 -> complete=False!
        def route(url, params):
            if "offset=0" in url:
                return FakeResponse(200, {"totalFound": 150, "content": [{"id": str(i), "name": f"Eng {i}", "location": {"city": "London"}} for i in range(100)]})
            return FakeResponse(429)
        s = FakeSession(route)
        run(smartrecruiters.list_smartrecruiters_board(s, "acme", store=self.store))
        self.assertFalse(self.store.read_since("smartrecruiters", "acme", ago(days=2)))

        # 10-page cap (totalFound=1200) -> complete=False & extra["capped"]=True
        def route_cap(url, params):
            off = int(re.search(r"offset=(\d+)", url)[1])
            return FakeResponse(200, {"totalFound": 1200, "content": [{"id": str(off + i), "name": "Eng", "location": {"city": "London"}} for i in range(100)]})
        self.store = SourceStore()
        set_store(self.store)
        run(smartrecruiters.list_smartrecruiters_board(FakeSession(route_cap), "bigco", store=self.store))
        self.assertFalse(self.store.read_since("smartrecruiters", "bigco", ago(days=2)))
        self.assertTrue(self.store.get("smartrecruiters", "bigco")["extra"].get("capped"))

    def test_greenhouse_html_200_and_body_timeout_preserve_jobs_past_26h(self):
        # 1. HTML-on-200 -> complete=False
        s_html = FakeSession(lambda u, p: FakeResponse(200, "<html>Bad Gateway</html>"))
        run(greenhouse.fetch_greenhouse(s_html, "acme", store=self.store))
        self.assertFalse(self.store.read_since("greenhouse", "acme", ago(days=2)))

        # 2. Body timeout after HTTP 200 headers -> complete=False
        s_to = FakeSession(lambda u, p: FakeResponse(200, None, raise_on_read=asyncio.TimeoutError("body timeout")))
        run(greenhouse.fetch_greenhouse(s_to, "acme", store=self.store))
        self.assertFalse(self.store.read_since("greenhouse", "acme", ago(days=2)))

        # 3. Custom-domain Greenhouse URL still scores priority 3 via _source_platform!
        s_custom = FakeSession(lambda u, p: FakeResponse(200, {"jobs": [{"id": 1, "title": "Eng", "location": {"name": "London, UK"}, "absolute_url": "https://careers.customcompany.co.uk/jobs/1", "content": LONG}]}))
        _, jobs = run(greenhouse.fetch_greenhouse(s_custom, "custom", store=self.store))
        self.assertEqual(engine._source_priority(jobs[0]), 3)

    def test_html_200_and_missing_total_never_mark_complete(self):
        # Oracle missing TotalJobsCount
        s_or = FakeSession(lambda u, p: FakeResponse(200, {"items": [{"requisitionList": []}]}))
        run(oracle.fetch_oracle(s_or, "x.fa.ocs.oraclecloud.com|CX_1", "X"))
        self.assertFalse(self.store.read_since("oracle", "x.fa.ocs.oraclecloud.com|cx_1", ago(days=2)))
        # Workable HTML-on-200
        s_wk = FakeSession(lambda u, p: FakeResponse(200, "<html>Maintenance</html>"))
        run(workable.fetch_workable(s_wk, "acme"))
        self.assertFalse(self.store.read_since("workable", "acme", ago(days=2)))

    def test_job_posted_or_removed_mid_pagination_never_deletes_live_job(self):
        # Oracle duplicate job ID across pages (new job posted mid-pagination) -> complete=False!
        def route_dup(url, _):
            if "offset=0" in url:
                return FakeResponse(200, {"items": [{"TotalJobsCount": 26, "requisitionList": [{"Id": str(i), "Title": f"R{i}", "PrimaryLocationCountry": "GB"} for i in range(25)]}]})
            return FakeResponse(200, {"items": [{"TotalJobsCount": 26, "requisitionList": [{"Id": "24", "Title": "R24", "PrimaryLocationCountry": "GB"}]}]})
        run(oracle.fetch_oracle(FakeSession(route_dup), "x.fa.ocs.oraclecloud.com|CX_1", "X"))
        self.assertFalse(self.store.read_since("oracle", "x.fa.ocs.oraclecloud.com|cx_1", ago(days=2)))

        # Teamtailor single read with missing job (removed mid-read) -> 2-consecutive-reads guard keeps it!
        self.store.note_board("teamtailor", "acme.teamtailor.com", 200, uk_jobs=5, complete=True)
        self.assertFalse(self.store.read_twice_since("teamtailor", "acme.teamtailor.com", ago(hours=3)))
        self.advance_time(hours=6)
        self.store.note_board("teamtailor", "acme.teamtailor.com", 200, uk_jobs=5, complete=True)
        self.assertTrue(self.store.read_twice_since("teamtailor", "acme.teamtailor.com", ago(hours=9)))


# ------------------------------------------------------------------ Location & D1 Parity
class LocationAndD1ParityTests(Base):
    def test_rippling_and_workday_stored_jobs_bypass_connector_location_filter(self):
        # 1. B4: Real 3-run Workday + Rippling stored-job location-bypass test (edited to 'Filton'/'Harwell'/'Hybrid')!
        u_rip = "https://ats.rippling.com/acme/jobs/uuid-1"
        u_wd = "https://gsk.wd3.myworkdayjobs.com/Careers/job/Filton/ENG_1"
        s_rip = FakeSession(lambda u, p: FakeResponse(200, [{"uuid": "uuid-1", "name": "Engineer", "url": u_rip, "workLocation": {"label": "Harwell"}}]))
        _, rip_jobs = run(rippling.list_rippling_board(s_rip, "acme", existing_ids={jid(u_rip)}, store=self.store))
        self.assertEqual(len(rip_jobs), 1)
        self.assertEqual(rip_jobs[0]["url"], u_rip)

        # Workday connector returns stored job even when unfiltered locationsText is edited to 'Filton' (not in is_uk_location)!
        def make_wd_filton(_origin, _ref):
            class Reply:
                def __init__(self, code, body=None):
                    self.status_code, self.headers, self.body = code, {}, body
                def json(self):
                    return self.body
            class S:
                headers, cookies = {}, {}
                def get(self, url, **_):
                    return Reply(200, {"jobPostingInfo": {"title": "Engineer", "location": "Filton", "jobDescription": LONG}})
                def post(self, url, json=None, **_):
                    return Reply(200, {"total": 1, "facets": [], "jobPostings": [{"title": "Engineer", "externalPath": "/job/Filton/ENG_1", "locationsText": "Filton"}]})
                def close(self):
                    pass
            return S()

        self.swap(workday, "asyncio", types.SimpleNamespace(sleep=self.clock.sleep, to_thread=self._inline_thread))
        self.swap(workday, "time", self.clock)
        self.swap(workday, "_build_tenant_session", make_wd_filton)
        wd_boards = [dict(tenant="gsk", wd="wd3", site="Careers", company="GSK")]
        wd_jobs = run(workday.fetch_workday_boards(None, wd_boards, existing_ids={jid(u_wd)}, all_stored_ids={jid(u_wd)}))
        self.assertEqual([j["url"] for j in wd_jobs], [u_wd])

        # Run 3 engine cycles with these stored jobs -> both survive with created_at untouched and pass D1!
        db_b4 = FakeSupabase(jobs=[
            {"id": jid(u_rip), "title": "Engineer", "company": "Acme Limited", "location": "Oxford, UK", "url": u_rip,
             "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3)},
            {"id": jid(u_wd), "title": "Engineer", "company": "GSK Limited", "location": "Bristol, UK", "url": u_wd,
             "visa_routes": "Skilled Worker", "description": LONG, "created_at": "2026-12-20T10:00:00+00:00", "last_seen_at": ago(hours=3)},
        ])
        install_supabase(db_b4)
        self.swap(dest_supabase, "create_client", lambda *_: db_b4)
        async def fake_comb(session, company, **kw):
            return company, [
                {"title": "Engineer", "company": "Acme Limited", "location": "Harwell", "url": u_rip, "description": LONG, "_source_platform": "rippling"},
                {"title": "Engineer", "company": "GSK Limited", "location": "Filton", "url": u_wd, "description": LONG, "_source_platform": "workday"},
            ]
        fake_comb.__name__ = "fetch_greenhouse"
        offline_session = FakeSession(lambda u, p: FakeResponse(200, {}))
        self.swap(engine.aiohttp, "ClientSession", lambda *a, **kw: offline_session)
        self.swap(engine, "TENANT_SCRAPERS", [fake_comb])
        self.swap(engine, "CENTRALIZED_SCRAPERS", [])
        self.swap(engine, "WORKDAY_BOARDS", [])
        self.swap(engine, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(engine, "PRIORITY_TENANTS", {"acme"})
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: ({"acme limited": {"Skilled Worker"}, "gsk limited": {"Skilled Worker"}}, {"acme"}))
        profile = Profile(name="t", industry_keywords=[], target_terms=[], target_locations=[], destinations=[SupabaseDestination(type="supabase")])
        old, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            for _ in range(3):
                self.advance_time(hours=6)
                run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertEqual({r["id"] for r in db_b4.db["jobs"]}, {jid(u_rip), jid(u_wd)})
        self.assertTrue(all(r["created_at"] == "2026-12-20T10:00:00+00:00" for r in db_b4.db["jobs"]))
        self.assertEqual(set(sync_d1.prepare_uk_records(db_b4.db["jobs"], "2026-12-30").keys()), {jid(u_rip), jid(u_wd)})

        # 2. 4-step D1-safe location & foreign-relocation rule verified against sync_d1.prepare_uk_records()!
        surviving_cases = [
            ("Belfast, Northern Ireland", "Belfast, Northern Ireland", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Washington, Tyne and Wear", "Washington, Tyne and Wear", "https://boards.greenhouse.io/acme/jobs/1"),
            ("London or New York", "London or New York", "https://boards.greenhouse.io/acme/jobs/1"),
            ("London, New York", "London, New York", "https://boards.greenhouse.io/acme/jobs/1"),
            ("London, UK or New York, US", "London, UK or New York, US", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Remote, UK or US", "Remote, UK or US", "https://boards.greenhouse.io/acme/jobs/1"),
            ("London, United Kingdom & Ireland", "London, United Kingdom & Ireland", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Harlow", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Bedford", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Canary Wharf", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Harwell", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Frimley", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Hybrid", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Remote", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("3 Locations", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Harwell; Team - Platform", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Harwell; Team - Berlin", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Hybrid | Group - Germany", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Remote; Team - New York", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Hybrid | Group - Engineering", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Reading; Dublin", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Stevenage / Philadelphia", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Canada Water, London", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("Victoria, London", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("London, UK; Boston, MA", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
            ("", "Leeds, UK", "https://www.jobs.nhs.uk/candidate/jobadvert/1"),
            ("(Team - London)", "Leeds, UK", "https://www.jobs.nhs.uk/candidate/jobadvert/1"),
        ]
        for new_loc, stored_loc, url in surviving_cases:
            out_loc, is_foreign = engine._normalize_stored_location_for_d1(new_loc, stored_loc, url, company="Acme Ltd")
            self.assertFalse(is_foreign, f"Should survive: {new_loc!r}")
            self.assertTrue(out_loc, f"Must not blank location for {new_loc!r}")
            row = {"id": "id1", "title": "Engineer", "company": "Acme Ltd", "location": out_loc, "url": url, "visa_routes": "Skilled Worker", "created_at": "2026-12-20T10:00:00Z", "last_seen_at": "2026-12-29T10:00:00Z"}
            self.assertIn("id1", sync_d1.prepare_uk_records([row], "2026-12-29"), f"D1 dropped {new_loc!r} -> {out_loc!r}")
            if new_loc in ("", "(Team - London)"):
                self.assertEqual(out_loc, "Leeds, UK")

        # 2b. B1: Real 3-run engine survival + insert/stored parity test for Northern Ireland, Washington (Tyne & Wear), and multi-office UK strings!
        b1_locs = [
            "Belfast, Northern Ireland",
            "Washington, Tyne and Wear",
            "Washington, Tyne & Wear",
            "London or New York",
            "London, New York",
            "London, UK or New York, US",
            "Remote, UK or US",
            "London, UK & US",
            "London, UK / US",
            "London, United Kingdom & Ireland",
            # Round 2 B1.1: UK hyphenated towns, County Durham, and '(ON-SITE)' must NEVER trip state codes!
            "STOKE-ON-TRENT, UK",
            "BARROW-IN-FURNESS, UK",
            "DARLINGTON, CO DURHAM, UK",
            "London, UK (ON-SITE)",
            # Round 2 B1.2: Comma & 'and' multi-location lists with UK component
            "London, UK, Dublin, Ireland",
            "London, United Kingdom, New York, United States",
            "London, UK and New York, USA",
            "UK, Ireland",
            "London, New York, Remote",
            "London and New York",
            # Round 2 B1.3: UK towns sharing a foreign name with explicit UK marker
            "Perth, UK",
            "Perth, Scotland",
            "Boston, Lincolnshire, UK",
            "Waterloo, London, UK",
            "Wellington, Somerset, UK",
            "UK and Ireland",
            "London, UK, EMEA",
            # Round 3 B1: General multi-office London/UK + New York / Dublin lists + work modes
            "London, New York City",
            "London, New York, US",
            "London (Hybrid), New York",
            "London, New York (Hybrid)",
            "London, Manchester, New York",
            "London, Cambridge, New York",
            "Birmingham, London, New York",
            "Manchester, London, New York",
            "London / New York / Remote - US",
            "London, Manchester, Dublin",
            "Virginia Water, Surrey",
            # Round 3 B2: 'On-site' must NEVER match Canadian 'ON' in homonym regex!
            "Durham, On-site",
            "Cambridge, On-site",
            "York, On-site",
        ]
        for b_loc in b1_locs:
            self.assertTrue(engine.is_uk_location(b_loc, url="https://boards.greenhouse.io/acme/jobs/1"), f"is_uk_location must accept {b_loc!r}")
            out_l, is_f = engine._normalize_stored_location_for_d1(b_loc, b_loc, "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd")
            self.assertFalse(is_f, f"Stored path must not delete {b_loc!r}")
            self.assertTrue(out_l)

        db_b1 = FakeSupabase(jobs=[])
        install_supabase(db_b1)
        self.swap(dest_supabase, "create_client", lambda *_: db_b1)
        b1_items = [
            {"title": f"Engineer {i}", "company": "Acme Limited", "location": b_loc,
             "url": f"https://boards.greenhouse.io/acme/jobs/b1_{i}", "description": LONG, "_source_platform": "greenhouse"}
            for i, b_loc in enumerate(b1_locs)
        ]
        async def fake_b1(session, company, **kw):
            return company, [dict(x) for x in b1_items]
        fake_b1.__name__ = "fetch_greenhouse"
        self.swap(engine, "TENANT_SCRAPERS", [fake_b1])
        self.swap(engine, "fetch_sponsors_and_generate_tenants", lambda k, store=None: ({"acme limited": {"Skilled Worker"}}, {"acme"}))
        old, tmp_b1 = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp_b1)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            run(engine.run_engine(Config(profiles=[profile]), []))
            self.assertEqual(len(db_b1.db["jobs"]), len(b1_locs))
            for r in db_b1.db["jobs"]:
                r["created_at"] = "2026-12-20T10:00:00+00:00"
            for _ in range(2):
                self.advance_time(hours=6)
                run(engine.run_engine(Config(profiles=[profile]), []))
        finally:
            os.chdir(old)
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertEqual(len(db_b1.db["jobs"]), len(b1_locs))
        self.assertTrue(all(r["created_at"] == "2026-12-20T10:00:00+00:00" for r in db_b1.db["jobs"]))
        self.assertEqual(len(sync_d1.prepare_uk_records(db_b1.db["jobs"], "2026-12-30")), len(b1_locs))

        # Explicit policy test for 'London / NY' (and 'London/NY', 'London - NY'):
        # - Insert path refuses bare '<city> / <2-letter US state code>' without explicit UK marker.
        # - Stored path falls back safely to stored_loc (never deletes a live London+NY job as 410!).
        for lny in ("London / NY", "London/NY", "London - NY"):
            self.assertFalse(engine.is_uk_location(lny, url="https://boards.greenhouse.io/acme/jobs/1"), lny)
            out_lny, is_f_lny = engine._normalize_stored_location_for_d1(
                lny, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd"
            )
            self.assertFalse(is_f_lny, lny)
            self.assertEqual(out_lny, "London, UK", lny)

        # 2b-ii. Decorated / extra-town stored London+NY rows must fall back to stored_loc (NEVER delete live UK URL!)
        for lny_dec in (
            "Greater London, New York",
            "Greater London (Hybrid), New York",
            "London, Harlow, New York",
            "London, Harlow, New York City",
        ):
            out_ld, is_f_ld = engine._normalize_stored_location_for_d1(
                lny_dec, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd"
            )
            self.assertFalse(is_f_ld, lny_dec)
            self.assertEqual(out_ld, "London, UK", lny_dec)

        # 2b-iii. Halifax, Nova Scotia / Halifax, NS must be rejected as Canada, while Halifax, UK stays UK
        for hfx_ca in ("Halifax, Nova Scotia", "Halifax, NS", "Halifax, NS, Canada"):
            self.assertFalse(engine.is_uk_location(hfx_ca), hfx_ca)
            out_ca, is_f_ca = engine._normalize_stored_location_for_d1(
                hfx_ca, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd"
            )
            self.assertIsNone(out_ca, hfx_ca)
            self.assertTrue(is_f_ca, hfx_ca)
        self.assertTrue(engine.is_uk_location("Halifax, UK"))
        self.assertTrue(engine.is_uk_location("Halifax, West Yorkshire"))
        # Non-NY US full-state homonyms paired with a stored UK hub must still be deleted as foreign
        for us_hub in ("Glasgow, Kentucky", "Leeds, Alabama", "Edinburgh, Indiana"):
            out_uh, is_f_uh = engine._normalize_stored_location_for_d1(
                us_hub, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd"
            )
            self.assertIsNone(out_uh, us_hub)
            self.assertTrue(is_f_uh, us_hub)

        # 2c. B3: Real frozen base-vs-new comparison over a generated Cartesian matrix
        #     (UK city x foreign city/state x separator x work mode)!
        #     Frozen verbatim copy of origin/dev (aaa618d0) is_uk_location predicate:
        _base_uk_country = re.compile(r'\b(?:united kingdom|great britain|england|scotland|wales|northern ireland|u\.k\.|uk|gb)\b', re.I)
        _base_uk_city = re.compile(
            r'\b(?:'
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
            r'surrey|berkshire|hampshire|hertfordshire|essex|kent|sussex|yorkshire|'
            r'lancashire|cheshire|oxfordshire|cambridgeshire|warwickshire|devon|'
            r'cornwall|norfolk|suffolk|dorset|somerset|wiltshire|gloucestershire|'
            r'buckinghamshire|bedfordshire|northamptonshire|leicestershire|'
            r'nottinghamshire|derbyshire|staffordshire|shropshire|worcestershire|'
            r'herefordshire|cumbria|northumberland|merseyside|tyne and wear|'
            r'west midlands|east midlands|home counties|thames valley|greater london|'
            r'greater manchester'
            r')\b',
            re.I,
        )
        _base_postcode = re.compile(r'\b(?:[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})\b')
        _base_foreign = re.compile(
            r'\b(?:nigeria|lagos|abuja|usa|u\.s\.a\.|u\.s\.|united states|america|canada|ontario|quebec|'
            r'toronto|vancouver|new york|nyc|san francisco|los angeles|seattle|austin|boston|chicago|'
            r'california|texas|florida|massachusetts|virginia|north carolina|australia|sydney|melbourne|'
            r'perth|victoria|new zealand|wellington|india|singapore|ireland|dublin|germany|berlin|france|'
            r'paris|netherlands|amsterdam|spain|madrid|switzerland|zurich|poland|warsaw|emea|apac|global)\b',
            re.I,
        )
        _base_us_code = re.compile(r'(?:,\s*|\s[-/]\s|\()(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|ON|QC|BC|AB|NSW|QLD|VIC)(?:\b|\))')
        _base_homonym = re.compile(r'(?:london\s*,\s*(?:on|ontario|canada|ky|oh)\b|cambridge\s*,\s*(?:ma|massachusetts|on|ontario)\b|manchester\s*,\s*(?:nh|ct|mo|tn|ia|ky)\b|birmingham\s*,\s*(?:al|alabama|mi)\b|york\s*,\s*(?:pa|ne|sc|me|on)\b|new\s+south\s+wales\b|new\s+england\b|new\s+york\b)', re.I)
        _base_hub = re.compile(r'\b(?:london|edinburgh|manchester|belfast|glasgow|cardiff|bristol|birmingham|leeds|cambridge|oxford)\b', re.I)

        def _frozen_base_is_uk(location: str) -> bool:
            raw = (location or "").strip()
            if not raw:
                return False
            cleaned = _base_homonym.sub("", raw)
            if _base_uk_country.search(cleaned) or _base_postcode.search(cleaned):
                return True
            has_f = bool(_base_foreign.search(cleaned)) or bool(_base_us_code.search(cleaned))
            if not has_f:
                return bool(_base_uk_city.search(cleaned))
            if re.search(r'[;/|]|\s[-–]\s|\bor\b', raw, re.I):
                for seg in re.split(r'[;/|]|\s[-–]\s|\bor\b', raw, flags=re.I):
                    seg = seg.strip()
                    if not seg or _base_homonym.search(seg):
                        continue
                    if not _base_foreign.search(seg) and not _base_us_code.search(seg):
                        if _base_hub.search(seg):
                            return True
            return False

        # Exhaustive generated matrix: UK cities x foreign targets x separators x work modes
        uk_cities_m = ["London", "Manchester", "Edinburgh", "Belfast", "Cambridge", "Durham", "York", "Birmingham", "Leeds"]
        foreign_targets_m = [
            "New York", "New York City", "Dublin", "Berlin", "Paris", "San Francisco",
            "New York, US", "Boston, MA", "Ontario", "ON", "MA", "NC", "OR", "NY", "US",
            "New Hampshire", "Kentucky", "Maine",
        ]
        seps_m = ["; ", " / ", " - ", " or ", " and ", " & ", ", "]
        modes_m = ["", " (Hybrid)", " (Remote)", ", On-site"]

        # Explicitly enumerate the exact intended-refusal targets so zero real UK multi-office lists are hidden!
        intended_refusal_targets = {
            "Ontario", "ON", "MA", "NC", "OR", "NY", "US", "New Hampshire", "Kentucky", "Maine",
        }
        intended_ny_homonym_cities = {"Manchester", "Cambridge", "Durham", "York", "Birmingham"}
        stored_hub_cities = {"London", "Edinburgh", "Belfast", "Leeds"}

        matrix_count = 0
        for city in uk_cities_m:
            for target in foreign_targets_m:
                for sep in seps_m:
                    for mode in modes_m:
                        cand = f"{city}{sep}{target}{mode}"
                        matrix_count += 1
                        base_ok = _frozen_base_is_uk(cand)
                        new_ok = engine.is_uk_location(cand, url="https://boards.greenhouse.io/acme/jobs/1")
                        # 1. Mathematical insert/stored parity: EVERY new_ok==True MUST survive stored path!
                        if new_ok:
                            out_m, is_f_m = engine._normalize_stored_location_for_d1(
                                cand, cand, "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd"
                            )
                            self.assertFalse(is_f_m, f"Insert/stored parity violation: {cand!r}")
                            self.assertTrue(out_m)
                        # 2. Any base=True -> new=False MUST be an explicitly intended US/CA homonym refusal,
                        #    and its stored-path decision must match our hub-fallback vs foreign-delete policy!
                        if base_ok and not new_ok:
                            is_intended = (
                                (sep in (", ", " - ", " / ") and target in intended_refusal_targets)
                                or (sep == ", " and city in intended_ny_homonym_cities and target in ("New York", "New York City", "New York, US", "Boston, MA"))
                                or (sep in (" - ", " / ") and target in ("New York, US", "Boston, MA") and city in intended_ny_homonym_cities)
                            )
                            self.assertTrue(
                                is_intended,
                                f"Unintended base->new UK regression: {cand!r} (city={city!r}, sep={sep!r}, target={target!r}, mode={mode!r})",
                            )
                            out_fb, is_f_fb = engine._normalize_stored_location_for_d1(
                                cand, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd"
                            )
                            if city in stored_hub_cities and target == "NY" and sep in (", ", " - ", " / "):
                                # Hub + NY ('London / NY', 'Edinburgh - NY') falls back safely to stored_loc!
                                self.assertFalse(is_f_fb, f"Expected stored hub fallback for {cand!r}")
                                self.assertEqual(out_fb, "London, UK", f"Expected stored_loc for {cand!r}")
                            else:
                                # Genuine US/CA homonym target must delete via immediate_delete_ids
                                self.assertTrue(is_f_fb, f"Expected foreign delete for homonym {cand!r}")
                                self.assertIsNone(out_fb, f"Expected None loc for homonym {cand!r}")
        self.assertGreater(matrix_count, 3000)

        # Also assert explicit base UK corpus with explicit UK markers & UK postcodes
        base_uk_corpus = b1_locs + [
            "London", "Manchester", "Edinburgh", "Cardiff", "Glasgow", "Bristol", "Leeds", "Sheffield",
            "Birmingham", "Oxford", "Cambridge", "Reading", "Brighton", "Nottingham", "Leicester",
            "EC2A 4NE", "SW1A 1AA", "M1 1AE", "EH1 1YZ",
            "Remote - UK", "Remote - UK / EMEA", "London, UK; Berlin, Germany", "Munich - London",
            "London / Berlin", "London; New York", "United Kingdom", "England", "Scotland", "Wales",
            "Northern Ireland", "Greater London", "Greater Manchester", "West Midlands", "Tyne and Wear",
            "Stoke-on-Trent", "Canary Wharf", "Shoreditch", "Croydon", "Milton Keynes", "Milton Keynes, UK",
            "Perth, UK", "Boston, UK", "Waterloo, UK", "Wellington, UK", "Melbourne, Derbyshire, UK",
            "Portland, Dorset, UK", "London, UK (Hybrid)", "Manchester, UK (On-Site)",
            "London, United Kingdom; Amsterdam, Netherlands", "Bristol, England, United Kingdom",
        ]
        for uk_str in base_uk_corpus:
            self.assertTrue(engine.is_uk_location(uk_str, url="https://boards.greenhouse.io/acme/jobs/1"), f"Base UK string regressed on insert: {uk_str!r}")
            norm_u, is_f = engine._normalize_stored_location_for_d1(uk_str, uk_str, "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd")
            self.assertFalse(is_f, f"Base UK string regressed on stored path: {uk_str!r}")
            self.assertTrue(norm_u)

        # 3. Foreign relocations MUST be rejected on BOTH insert (is_uk_location) AND stored path (NEVER relabelled as UK!)
        all_50_us_codes = (
            "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA",
            "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
            "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT",
            "VA", "WA", "WV", "WI", "WY", "DC",
        )
        foreign_sweep = [
            "Cambridge, MA", "Durham, NC", "Boston, MA", "London, ON", "Birmingham, AL",
            "Remote - US", "Raleigh, NC", "Durham, North Carolina", "Worcester, Massachusetts",
            "Birmingham, United States", "Cambridge, USA", "New York, US",
            "Durham, New Hampshire", "London, Kentucky", "Bangor, Maine",
            "Manchester, New York", "Sydney, New South Wales, Australia",
            # Regression sweep: Oregon ', OR', bare ', US', and '<city> - / <STATE>' forms
            "London, OR", "Cambridge, OR", "Newport, OR", "Newport, OR, USA",
            "Newport, OR - Remote", "Newport, OR; Seattle, WA",
            "Cambridge, US", "London, US", "Durham, US", "Derby, US", "Oxford, US", "London (US)",
            "London - US", "US - London", "London/US", "Cambridge/MA", "Cambridge-MA",
            "Cambridge - MA", "Cambridge / MA", "Durham - NC", "Durham / NC",
            "Birmingham - AL", "Birmingham / AL", "London - ON", "London / ON",
            "Newcastle - NSW", "Worcester - MA", "Newport - OR",
        ] + [f"London, {code}" for code in all_50_us_codes if code != "NY"] + [f"Cambridge, {code}" for code in all_50_us_codes]
        for foreign_loc in foreign_sweep:
            self.assertFalse(
                engine.is_uk_location(foreign_loc, url="https://boards.greenhouse.io/acme/jobs/1"),
                f"is_uk_location must reject foreign homonym on insert: {foreign_loc!r}",
            )
            out_loc, is_foreign = engine._normalize_stored_location_for_d1(foreign_loc, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd")
            self.assertTrue(is_foreign, f"Must be treated as foreign relocation: {foreign_loc!r} (got {out_loc!r})")
            self.assertIsNone(out_loc)

        # 4. Weak/ambiguous hints (incl. lowercase English 'us') keep stored_loc without appending ', UK'
        for weak in ("EMEA", "Global", "Boston", "Gdynia", "Work with us - Remote"):
            out_loc, is_foreign = engine._normalize_stored_location_for_d1(weak, "London, UK", "https://boards.greenhouse.io/acme/jobs/1", company="Acme Ltd")
            self.assertFalse(is_foreign, weak)
            self.assertEqual(out_loc, "London, UK", weak)

        # 5. Parity test: _passes_d1_uk_check(loc, url, company) == sync_d1.is_uk_job(row) including \bnhs\b!
        parity_cases = [
            ("London, UK", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("Washington, Tyne & Wear", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("Washington, Tyne and Wear", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("Harlow", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("Harwell", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("Harwell, UK", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("SW1A 1AA", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
            ("Anywhere", "https://www.jobs.nhs.uk/job/1", "Hospital"),
            ("Anywhere", "https://example.com/job/1", "Barts NHS Trust"),
            ("Hybrid", "https://boards.greenhouse.io/a/jobs/1", "Acme"),
        ]
        for loc, url, comp in parity_cases:
            self.assertEqual(
                engine._passes_d1_uk_check(loc, url, comp),
                sync_d1.is_uk_job({"location": loc, "url": url, "company": comp}),
                f"D1 parity mismatch for {(loc, url, comp)}",
            )


# ------------------------------------------------------------------ Contracts & Caps
class SecurityContractsTests(Base):
    def test_tracjobs_cap_is_9000(self):
        self.assertEqual(tracjobs.MAX_NHS_JOBS, 9000)

    def test_discover_workflow_and_sql_security_contracts(self):
        wf = (Path(REPO_ROOT) / ".github" / "workflows" / "discover-boards.yml").read_text(encoding="utf-8")
        self.assertIn("cron: '43 2 * * *'", wf)
        self.assertIn("permissions: {}", wf)
        self.assertIn("contents: read", wf)
        self.assertIn("actions/checkout@11d5960a326750d5838078e36cf38b85af677262", wf)
        self.assertIn("persist-credentials: false", wf)
        self.assertIn("astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86", wf)
        self.assertIn("timeout-minutes: 90", wf)
        self.assertIn("cancel-in-progress: false", wf)
        self.assertNotIn("${{ inputs.", wf)

        mig = (Path(REPO_ROOT) / "sql" / "scraper-pack" / "1-migration.sql").read_text(encoding="utf-8").lower()
        self.assertIn("enable row level security", mig)
        self.assertIn("revoke all on public.job_sources, public.rejected_jobs from public, anon, authenticated", mig)
        self.assertIn("grant all on public.job_sources, public.rejected_jobs to service_role", mig)
        self.assertIn("job_sources_platform_status", mig)
        self.assertIn("rejected_jobs_checked_at", mig)
        self.assertIn("advert_checked_at", mig)
        self.assertIn("advert_reread_attempted_at", mig)

        add_sql = (Path(REPO_ROOT) / "sql" / "scraper-pack" / "2-sources-to-add.sql").read_text(encoding="utf-8")
        self.assertIn("marks and spencer group plc", add_sql)
        self.assertIn("Marks & Spencer", add_sql)

        readme = (Path(REPO_ROOT) / "sql" / "scraper-pack" / "README.md").read_text(encoding="utf-8")
        self.assertIn("audit-matcher", readme)
        self.assertIn("CAPPED_MAX_UNSEEN_DAYS", readme)
        self.assertNotIn("FinOps Budget", readme)
        self.assertNotIn("Phase 0 SEO", readme)

    def test_scrape_workflow_security_and_unbuffered_logging(self):
        wf = (Path(REPO_ROOT) / ".github" / "workflows" / "scrape.yml").read_text(encoding="utf-8")
        self.assertIn("permissions: {}", wf)
        self.assertIn("contents: read", wf)
        self.assertIn("persist-credentials: false", wf)
        self.assertIn("actions/checkout@11d5960a326750d5838078e36cf38b85af677262", wf)
        self.assertIn("ref: main", wf)
        self.assertIn("astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86", wf)
        self.assertNotIn('version: "latest"', wf)
        self.assertNotIn("version: 'latest'", wf)
        self.assertIn('PYTHONUNBUFFERED: "1"', wf)
        self.assertIn("if: success()", wf)


# ------------------------------------------------------------------ Matcher Hydration, NHS Trusts & Aggregators
class MatcherHydrationNhsAndAggregatorTests(Base):
    def test_private_mapping_stale_fallthrough_ta_override_rehydration_and_failed_supabase_guard(self):
        sponsors = {
            "jane street europe limited": {"Skilled Worker"},
            "anthropic limited": {"Skilled Worker"},
            "rubrik uk ltd": {"Skilled Worker"},
            "anduril industries uk limited": {"Skilled Worker"},
            "roofoods ltd t/a deliveroo": {"Skilled Worker"},
            "acme holdings ltd t/a acme brand": {"Skilled Worker"},
        }
        rows = [
            {"source_kind": "priority", "slug": "janestreet", "legal_name": "jane street", "is_active": True},
            {"source_kind": "priority", "slug": "anthropic", "legal_name": "anthropic uk", "is_active": True},
            {"source_kind": "priority", "slug": "rubrik", "legal_name": "rubrik inc", "is_active": True},
            {"source_kind": "priority", "slug": "andurilindustries", "legal_name": "anduril", "is_active": True},
            {"source_kind": "priority", "slug": "deliveroo", "legal_name": "roofoods ltd t/a deliveroo", "is_active": True},
            {"source_kind": "priority", "slug": "acme-brand", "legal_name": "acme holdings ltd t/a acme brand", "is_active": True},
        ]
        self.swap(uk_sponsors, "PRIORITY_TENANTS", set(uk_sponsors.PRIORITY_TENANTS))
        db = FakeSupabase(scraper_sources=rows)
        install_supabase(db)
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            loaded = uk_sponsors.hydrate_private_sponsor_sources(force=True, store=self.store)
            self.assertGreaterEqual(loaded, len(rows))
        finally:
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)

        # Built-in CUSTOM_COMPANY_MAPPING must NEVER be overwritten by Supabase rows!
        self.assertEqual(uk_sponsors.CUSTOM_COMPANY_MAPPING["janestreet"], "jane street europe limited")
        self.assertEqual(uk_sponsors.CUSTOM_COMPANY_MAPPING["anthropic"], "anthropic limited")

        # All 4 stale private mappings fall through and resolve as licensed!
        for company in ("janestreet", "anthropic", "rubrik", "andurilindustries"):
            self.assertEqual(uk_sponsors.match_sponsor(company, sponsors), ("licensed", ["Skilled Worker"]), company)
        # Valid verbatim t/a overrides resolve cleanly via _resolve_mapped_target!
        self.assertEqual(uk_sponsors.match_sponsor("deliveroo", sponsors), ("licensed", ["Skilled Worker"]))
        self.assertEqual(uk_sponsors.match_sponsor("acme-brand", sponsors), ("licensed", ["Skilled Worker"]))
        self.assertIn(("janestreet", "jane street"), uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS)
        self.assertIn(("rubrik", "rubrik inc"), uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS)

        # Failed zero-row RLS guard must NOT wipe already-loaded PRIVATE_COMPANY_MAPPING!
        self.store.set_meta("private_sources_count", {"count": 10})
        install_supabase(FakeSupabase(scraper_sources=[]))
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            with self.assertRaises(RuntimeError):
                uk_sponsors.hydrate_private_sponsor_sources(force=True, store=self.store)
        finally:
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertIn("acme-brand", uk_sponsors.PRIVATE_COMPANY_MAPPING)
        self.assertIn(("janestreet", "jane street"), uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS)

        # Re-hydrating with a smaller set clears removed keys & stale warning dedupe cache!
        smaller_rows = [
            {"source_kind": "priority", "slug": "deliveroo", "legal_name": "roofoods ltd t/a deliveroo", "is_active": True},
        ]
        install_supabase(FakeSupabase(scraper_sources=smaller_rows))
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x")
        try:
            uk_sponsors.hydrate_private_sponsor_sources(force=True, store=self.store)
        finally:
            os.environ.pop("SUPABASE_URL", None)
            os.environ.pop("SUPABASE_KEY", None)
        self.assertEqual(uk_sponsors.PRIVATE_COMPANY_MAPPING, {"deliveroo": "roofoods ltd t/a deliveroo"})
        self.assertEqual(uk_sponsors._WARNED_STALE_PRIVATE_MAPPINGS, set())

    def test_audit_matcher_private_mapping_rescued_warning_vs_unrescued_failure(self):
        sponsors = {
            "jane street europe limited": {"Skilled Worker"},
            "roofoods ltd t/a deliveroo": {"Skilled Worker"},
            "acme limited": {"Skilled Worker"},
        }
        stored = {
            "id1": {
                "id": "id1",
                "company": "Acme Limited",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "title": "Software Engineer",
                "location": "London, UK",
                "description": LONG,
                "created_at": ago(days=2),
            },
        }
        self.swap(scout_cli, "CUSTOM_COMPANY_MAPPING", {"janestreet": "jane street europe limited"})
        self.swap(scout_cli, "PRIORITY_TENANTS", set())
        self.swap(scout_cli, "WORKABLE_PRIORITY_TENANTS", set())
        self.swap(scout_cli, "WORKDAY_BOARDS", [])
        self.swap(scout_cli, "FEED_BOARDS", {"teamtailor": [], "oracle": []})

        # 1. Rescued stale PRIVATE_COMPANY_MAPPING -> warning in stale_private_mappings, passed=True!
        uk_sponsors.PRIVATE_COMPANY_MAPPING.clear()
        uk_sponsors.PRIVATE_COMPANY_MAPPING.update({
            "janestreet": "jane street",
            "deliveroo": "roofoods ltd t/a deliveroo",
        })
        res_ok = scout_cli.run_audit_matcher(sponsors=sponsors, stored_jobs=stored)
        self.assertTrue(res_ok["passed"])
        self.assertEqual(res_ok["bad_curated"], [])
        self.assertEqual(res_ok["stale_private_mappings"], [("janestreet", "jane street")])

        # 2. Unrescued stale PRIVATE_COMPANY_MAPPING -> fails in bad_curated with passed=False!
        uk_sponsors.PRIVATE_COMPANY_MAPPING.clear()
        uk_sponsors.PRIVATE_COMPANY_MAPPING.update({
            "janestreet": "jane street",
            "ghostco": "ghostco uk",
        })
        res_fail = scout_cli.run_audit_matcher(sponsors=sponsors, stored_jobs=stored)
        self.assertFalse(res_fail["passed"])
        self.assertEqual(res_fail["stale_private_mappings"], [("janestreet", "jane street")])
        self.assertIn(("PRIVATE_COMPANY_MAPPING", "ghostco", "absent"), res_fail["bad_curated"])

    def test_nhs_trust_normalisation_and_collision_guards(self):
        sponsors = {
            "oxford health nhs foundation trust": {"Skilled Worker"},
            "royal cornwall hospitals nhs trust": {"Skilled Worker"},
            "somerset university hospitals nhs foundation trust": {"Skilled Worker", "Global Business Mobility"},
            "birmingham & solihull mental health foundation nhs trust": {"Skilled Worker"},
            "imperial college healthcare nhs trust": {"Skilled Worker"},
            "kings college hospital nhs foundation trust": {"Skilled Worker"},
            "university college london hospitals nhs foundation trust": {"Skilled Worker"},
            "royal cornwall academy nhs trust": {"Skilled Worker"},
            "oxford college nhs trust": {"Skilled Worker"},
            "royal college nhs trust": {"Skilled Worker"},
            "king's college nhs trust": {"Skilled Worker"},
            "oxford nhs trust": {"Skilled Worker"},
        }
        # Foundation Trust <-> NHS Trust folding & omitted-NHS Foundation Trust lookup
        self.assertEqual(
            uk_sponsors.match_sponsor("Oxford Health NHS Trust", sponsors),
            ("licensed", ["Skilled Worker"]),
        )
        self.assertEqual(
            uk_sponsors.match_sponsor("Oxford Health Foundation Trust", sponsors),
            ("licensed", ["Skilled Worker"]),
        )
        # Inverted 'Foundation NHS Trust' register entry (matching live GOV.UK register spelling)
        for bs_variant in (
            "Birmingham and Solihull Mental Health Foundation Trust",
            "Birmingham & Solihull Mental Health Foundation Trust",
            "Birmingham and Solihull Mental Health NHS Foundation Trust",
            "Birmingham and Solihull Mental Health Trust",
        ):
            self.assertEqual(
                uk_sponsors.match_sponsor(bs_variant, sponsors),
                ("licensed", ["Skilled Worker"]),
                bs_variant,
            )
        # Collision guard on inverted Foundation NHS Trust when a private entity trades as the 'Foundation Trust' spelling
        sponsors_bs_clash = {
            "birmingham & solihull mental health foundation nhs trust": {"Skilled Worker"},
            "unrelated corp ltd t/a birmingham and solihull mental health foundation trust": {"Skilled Worker"},
        }
        self.assertEqual(
            uk_sponsors.match_sponsor("Birmingham and Solihull Mental Health Foundation Trust", sponsors_bs_clash),
            ("ambiguous", []),
        )
        # Narrow college exception for hospital/healthcare NHS trusts
        for hospital_trust in (
            "Imperial College Healthcare Trust",
            "King's College Hospital Trust",
            "University College London Hospitals Trust",
        ):
            self.assertEqual(
                uk_sponsors.match_sponsor(hospital_trust, sponsors),
                ("licensed", ["Skilled Worker"]),
                hospital_trust,
            )
        # Omitted NHS -> returns visa routes (NEVER org name!)
        self.assertEqual(
            uk_sponsors.match_sponsor("Royal Cornwall Hospitals Trust", sponsors),
            ("licensed", ["Skilled Worker"]),
        )
        self.assertEqual(
            uk_sponsors.match_sponsor("Somerset University Hospitals Trust", sponsors),
            ("licensed", ["Global Business Mobility", "Skilled Worker"]),
        )
        # Private legal suffix & non-NHS exclusion guards (incl. pure educational colleges!) stay absent
        for excluded in (
            "Royal Cornwall Hospitals Trust Ltd",
            "Oxford Health Foundation Trust Ltd",
            "Royal Cornwall Academy Trust",
            "Oxford College Trust",
            "Royal College Trust",
            "King's College Trust",
        ):
            self.assertEqual(uk_sponsors.match_sponsor(excluded, sponsors), ("absent", []), excluded)
        # <3 token omitted NHS trust is never indexed (incl. after 'foundation trust' -> 'trust')
        self.assertEqual(uk_sponsors.match_sponsor("Oxford Trust", sponsors), ("absent", []))
        self.assertEqual(uk_sponsors.match_sponsor("Oxford Foundation Trust", sponsors), ("absent", []))

        # Cross-entity trading_cores collision (for both 'Trust' and 'Foundation Trust' forms) -> ambiguous
        sponsors_trading_clash = {
            "royal cornwall hospitals nhs trust": {"Skilled Worker"},
            "unrelated corp ltd t/a royal cornwall hospitals trust": {"Skilled Worker"},
        }
        self.assertEqual(
            uk_sponsors.match_sponsor("Royal Cornwall Hospitals Trust", sponsors_trading_clash),
            ("ambiguous", []),
        )
        sponsors_ft_trading_clash = {
            "oxford health nhs foundation trust": {"Skilled Worker"},
            "unrelated corp ltd t/a oxford health foundation trust": {"Skilled Worker"},
        }
        self.assertEqual(
            uk_sponsors.match_sponsor("Oxford Health Foundation Trust", sponsors_ft_trading_clash),
            ("ambiguous", []),
        )

        # Cross-entity legal_cores & secondary_cores collision -> ambiguous
        sponsors_legal_clash = {
            "oxford health nhs foundation trust": {"Skilled Worker"},
            "oxford health trust": {"Skilled Worker"},
        }
        self.assertEqual(
            uk_sponsors.match_sponsor("Oxford Health Foundation Trust", sponsors_legal_clash),
            ("ambiguous", []),
        )
        sponsors_sec_clash = {
            "royal cornwall hospitals nhs trust": {"Skilled Worker"},
            "royal cornwall hospitals trust uk limited": {"Skilled Worker"},
        }
        self.assertEqual(
            uk_sponsors.match_sponsor("Royal Cornwall Hospitals Trust", sponsors_sec_clash),
            ("ambiguous", []),
        )
        sponsors_ft_sec_clash = {
            "oxford health nhs foundation trust": {"Skilled Worker"},
            "oxford health trust uk limited": {"Skilled Worker"},
        }
        self.assertEqual(
            uk_sponsors.match_sponsor("Oxford Health Foundation Trust", sponsors_ft_sec_clash),
            ("ambiguous", []),
        )

        # Multi-owner nhs_trust_cores collision -> ambiguous
        sponsors_multi_nhs = {"royal cornwall hospitals nhs trust": {"Skilled Worker"}}
        idx = uk_sponsors._get_sponsor_index(sponsors_multi_nhs)
        idx.nhs_trust_cores["royal cornwall hospitals trust"]["royal cornwall hospitals alt nhs trust"] = {"Skilled Worker"}
        self.assertEqual(
            uk_sponsors.match_sponsor("Royal Cornwall Hospitals Trust", sponsors_multi_nhs),
            ("ambiguous", []),
        )

    def test_seven_verified_uk_sponsor_aliases(self):
        sponsors = {
            "entain marketing (uk) limited": {"Skilled Worker"},
            "pa holdings limited": {"Skilled Worker"},
            "version 1 solutions limited": {"Skilled Worker"},
            "capital one (europe) plc": {"Skilled Worker"},
            "university college london": {"Skilled Worker"},
            "practice plus group health and rehabilitation services limited": {"Skilled Worker"},
            "priory group": {"Skilled Worker"},
        }
        for alias in (
            "Entain",
            "PA Consulting",
            "Version 1",
            "Capital One",
            "UCL",
            "Practice Plus Group - Health in Justice",
            "Priory Healthcare",
        ):
            self.assertEqual(uk_sponsors.match_sponsor(alias, sponsors), ("licensed", ["Skilled Worker"]), alias)

        # Genuinely absent entities remain intentionally unaliased
        for unaliased in (
            "xi'an jiaotong - liverpool university",
            "gitlab",
            "nhs professionals limited",
            "primary care careers",
            "aria care",
            "avery healthcare group ltd.",
        ):
            self.assertNotIn(unaliased, uk_sponsors.CUSTOM_COMPANY_MAPPING)

    def test_job_board_aggregator_detection_and_stored_exclusion_in_reed_and_adzuna(self):
        positives = (
            "eFinancialCareers",
            "e-FinancialCareers",
            "e-Financial Careers",
            "Totaljobs",
            "Totaljobs Group",
            "CV-Library",
            "Indeed",
            "Indeed.co.uk",
            "Monster",
            "Monster.com",
            "Jobsite",
            "Reed",
            "Reed.co.uk",
            "Reed Online",
            "Adzuna",
            "Glassdoor",
            "ZipRecruiter",
            "Jooble",
            "Jobrapido",
            "Primary Care Careers",
        )
        for name in positives:
            self.assertTrue(reed_api.is_job_board_aggregator(name), f"Expected aggregator: {name!r}")
            self.assertTrue(reed_api.is_recruitment_agency(name), f"Expected agency/aggregator: {name!r}")

        negatives = (
            "",
            " ",
            "A",
            "Reed Smith LLP",
            "Monster Energy UK",
            "Indeed Labs",
            "Macquarie Group",
            "Oxford Health NHS Trust",
        )
        for name in negatives:
            self.assertFalse(reed_api.is_job_board_aggregator(name), f"False positive aggregator: {name!r}")
        for direct in ("Reed Smith LLP", "Monster Energy UK", "Indeed Labs", "Macquarie Group", "Oxford Health NHS Trust"):
            self.assertFalse(reed_api.is_recruitment_agency(direct), f"False positive agency: {direct!r}")

        # End-to-end Reed API test: stored eFinancialCareers excluded, stored blank employer preserved!
        stored_efc_url = "https://www.reed.co.uk/jobs/quant/101"
        stored_blank_url = "https://www.reed.co.uk/jobs/lawyer/102"
        new_totaljobs_url = "https://www.reed.co.uk/jobs/analyst/103"
        new_direct_url = "https://www.reed.co.uk/jobs/associate/104"

        db = FakeSupabase(jobs=[
            {"id": jid(stored_efc_url), "title": "Quant", "company": "eFinancialCareers", "location": "London, UK",
             "url": stored_efc_url, "description": LONG, "created_at": ago(days=5)},
            {"id": jid(stored_blank_url), "title": "Lawyer", "company": "Macquarie Group", "location": "London, UK",
             "url": stored_blank_url, "description": LONG, "created_at": ago(days=5)},
        ])
        install_supabase(db)
        licence_gate.set_sponsors({"reed smith llp": {"Skilled Worker"}, "efinancialcareers ltd": {"Skilled Worker"}})
        reed_rows = [
            {"jobId": 101, "employerName": "eFinancialCareers", "jobTitle": "Quant", "jobUrl": stored_efc_url, "locationName": "London"},
            {"jobId": 102, "employerName": "", "jobTitle": "Lawyer", "jobUrl": stored_blank_url, "locationName": "London"},
            {"jobId": 103, "employerName": "Totaljobs", "jobTitle": "Analyst", "jobUrl": new_totaljobs_url, "locationName": "London"},
            {"jobId": 104, "employerName": "Reed Smith LLP", "jobTitle": "Associate", "jobUrl": new_direct_url, "locationName": "London"},
        ]
        s_reed = FakeSession(lambda u, p: FakeResponse(200, {"jobDescription": LONG} if "/jobs/" in u else {"results": reed_rows}))
        self.swap(reed_api, "REED_QUERIES", ["finance"])
        os.environ.update(SUPABASE_URL="x", SUPABASE_KEY="x", REED_API_KEY="test")
        try:
            _, reed_jobs = run(
                reed_api.fetch_reed_api(
                    s_reed,
                    [],
                    all_stored_ids={jid(stored_efc_url), jid(stored_blank_url)},
                )
            )
        finally:
            for k in ("SUPABASE_URL", "SUPABASE_KEY", "REED_API_KEY"):
                os.environ.pop(k, None)

        reed_urls = {j["url"] for j in reed_jobs}
        self.assertNotIn(stored_efc_url, reed_urls)
        self.assertNotIn(new_totaljobs_url, reed_urls)
        self.assertIn(stored_blank_url, reed_urls)
        self.assertIn(new_direct_url, reed_urls)

        # End-to-end Adzuna API test: stored eFinancialCareers excluded, stored blank employer preserved!
        adz_efc_url = "https://www.adzuna.co.uk/land/ad/9001?se=old1"
        adz_blank_url = "https://www.adzuna.co.uk/land/ad/9002?se=old2"
        adz_total_url = "https://www.adzuna.co.uk/land/ad/9003?se=new3"
        adz_direct_url = "https://www.adzuna.co.uk/land/ad/9004?se=new4"
        adz_map = {"9001": adz_efc_url, "9002": adz_blank_url}
        adz_rows = [
            {"id": "9001", "title": "Quant", "company": {"display_name": "eFinancialCareers"}, "location": {"display_name": "London"}, "redirect_url": "https://www.adzuna.co.uk/land/ad/9001?se=rot1", "description": LONG},
            {"id": "9002", "title": "Lawyer", "company": {"display_name": ""}, "location": {"display_name": "London"}, "redirect_url": "https://www.adzuna.co.uk/land/ad/9002?se=rot2", "description": LONG},
            {"id": "9003", "title": "Analyst", "company": {"display_name": "Totaljobs Group"}, "location": {"display_name": "London"}, "redirect_url": adz_total_url, "description": LONG},
            {"id": "9004", "title": "Manager", "company": {"display_name": "Monster Energy UK"}, "location": {"display_name": "London"}, "redirect_url": adz_direct_url, "description": LONG},
        ]
        s_adz = FakeSession(lambda u, p: FakeResponse(200, {"results": adz_rows}))
        self.swap(adzuna_api, "ADZUNA_QUERIES", ["finance"])
        os.environ.update(ADZUNA_APP_ID="id", ADZUNA_APP_KEY="key")
        try:
            _, adz_jobs = run(adzuna_api.fetch_adzuna_api(s_adz, [], stored_adzuna_by_ad_id=adz_map))
        finally:
            for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
                os.environ.pop(k, None)

        adz_urls = {j["url"] for j in adz_jobs}
        self.assertNotIn(adz_efc_url, adz_urls)
        self.assertNotIn(adz_total_url, adz_urls)
        self.assertIn(adz_blank_url, adz_urls)
        self.assertIn(adz_direct_url, adz_urls)


if __name__ == "__main__":
    unittest.main()
