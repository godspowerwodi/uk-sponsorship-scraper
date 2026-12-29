from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent.parent
SRC_DIR = TESTS_DIR.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

SYNC_D1_PATH = REPO_ROOT / "scripts" / "sync_d1.py"
spec = importlib.util.spec_from_file_location("sync_d1_mod", SYNC_D1_PATH)
assert spec and spec.loader
sync_d1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync_d1)


class InMemoryD1Executor:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.fts_writes = 0

    def ensure_schema(self) -> None:
        sync_d1.ensure_d1_schema(self)

    def install_fts_write_counter(self) -> None:
        # Count every INSERT/DELETE on jobs_fts_docsize (touched whenever jobs_fts is written to)
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS _fts_touch_log (n INTEGER);
            CREATE TRIGGER IF NOT EXISTS _trg_fts_docsize_ins AFTER INSERT ON jobs_fts_docsize BEGIN
              INSERT INTO _fts_touch_log VALUES (1);
            END;
            CREATE TRIGGER IF NOT EXISTS _trg_fts_docsize_del AFTER DELETE ON jobs_fts_docsize BEGIN
              INSERT INTO _fts_touch_log VALUES (1);
            END;
            """
        )

    def reset_fts_counter(self) -> None:
        self.conn.execute("DELETE FROM _fts_touch_log")
        self.conn.commit()

    def get_fts_touch_count(self) -> int:
        cur = self.conn.execute("SELECT COUNT(*) FROM _fts_touch_log")
        return int(cur.fetchone()[0])

    def query(self, sql: str, params: List[Any] | None = None) -> List[Dict[str, Any]]:
        stripped = sql.strip()
        upper = stripped.upper()
        if params or upper.startswith(("SELECT", "PRAGMA")):
            cur = self.conn.execute(stripped, params or [])
            rows = [dict(r) for r in cur.fetchall()]
            self.conn.commit()
            return rows
        self.conn.executescript(stripped)
        self.conn.commit()
        return []


class SyncD1MigrationAndRefreshTests(unittest.TestCase):
    def test_legacy_table_migration_before_idx_jobs_verdict(self) -> None:
        """Regression test for the live D1 crash: legacy jobs table without verdict/posted_at/verdict_version
        must migrate cleanly via ALTER TABLE BEFORE idx_jobs_verdict is created, and replace old jobs_au."""
        d1 = InMemoryD1Executor()
        d1.conn.executescript(
            """
            CREATE TABLE jobs (
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              company TEXT NOT NULL,
              location TEXT NOT NULL,
              url TEXT NOT NULL,
              salary TEXT NOT NULL DEFAULT '',
              visa_routes TEXT NOT NULL DEFAULT 'Skilled Worker',
              created_at TEXT NOT NULL DEFAULT '',
              last_seen_at TEXT NOT NULL DEFAULT '',
              ts_ms INTEGER NOT NULL DEFAULT 0,
              salary_check TEXT NOT NULL DEFAULT 'Unlisted',
              salary_max INTEGER NOT NULL DEFAULT 0,
              role_level TEXT NOT NULL DEFAULT 'Mid Level',
              is_remote INTEGER NOT NULL DEFAULT 0,
              is_hybrid INTEGER NOT NULL DEFAULT 0,
              is_nhs INTEGER NOT NULL DEFAULT 0,
              is_uk_broad INTEGER NOT NULL DEFAULT 1,
              sponsorship_confirmed INTEGER NOT NULL DEFAULT 0,
              closing_date TEXT NOT NULL DEFAULT '',
              desc_plain TEXT NOT NULL DEFAULT '',
              sync_hash TEXT NOT NULL DEFAULT ''
            );
            CREATE VIRTUAL TABLE jobs_fts USING fts5(title, company, location, desc_plain, content='jobs', content_rowid='rowid');
            CREATE TRIGGER jobs_au AFTER UPDATE ON jobs BEGIN
              INSERT INTO jobs_fts(jobs_fts, rowid, title, company, location, desc_plain)
              VALUES ('delete', old.rowid, old.title, old.company, old.location, old.desc_plain);
              INSERT INTO jobs_fts(rowid, title, company, location, desc_plain)
              VALUES (new.rowid, new.title, new.company, new.location, new.desc_plain);
            END;
            """
        )

        # Must succeed with zero errors!
        d1.ensure_schema()
        cols = {r["name"] for r in d1.query("PRAGMA table_info(jobs)")}
        for col in ("posted_at", "verdict", "verdict_reasons", "in_uk_only", "verdict_version"):
            self.assertIn(col, cols)

    def test_narrow_verdict_refresh_zero_fts_writes_ote_fix_and_capped_summary_guard(self) -> None:
        d1 = InMemoryD1Executor()
        d1.ensure_schema()
        d1.install_fts_write_counter()

        raw_rows = [
            {
                "id": "job-it-sup",
                "title": "IT Support Engineer",
                "company": "Acme UK",
                "location": "London, UK",
                "url": "https://example.com/jobs/1",
                "salary": "£60,000",
                "visa_routes": "Unknown",
                "created_at": "2026-12-28T10:00:00Z",
                "sponsorship_confirmed": False,
            },
            {
                "id": "job-ote",
                "title": "Data Engineer",
                "company": "SalesTech UK",
                "location": "London, UK",
                "url": "https://example.com/jobs/2",
                "salary": "£30,000 + commission, OTE £70,000",
                "visa_routes": "Skilled Worker",
                "created_at": "2026-12-28T11:00:00Z",
                "sponsorship_confirmed": False,
            },
            {
                "id": "job-conf",
                "title": "Senior Software Engineer",
                "company": "Monzo Bank",
                "location": "London, UK",
                "url": "https://example.com/jobs/3",
                "salary": "£85,000",
                "visa_routes": "Skilled Worker",
                "created_at": "2026-12-28T12:00:00Z",
                "sponsorship_confirmed": False,
            },
            {
                "id": "job-gov-teach",
                "title": "Secondary Maths Teacher",
                "company": "Oakwood Academy Trust",
                "location": "London, UK",
                "url": "https://teaching-vacancies.service.gov.uk/jobs/secondary-maths-teacher",
                "salary": "£36,000 to £48,000",
                "visa_routes": "Skilled Worker",
                "created_at": "2026-12-28T13:00:00Z",
                "sponsorship_confirmed": True,
            },
        ]
        descs = {
            "job-it-sup": "Provide 2nd and 3rd line IT user support across our London office." * 3,
            "job-ote": "Build analytics pipelines and support commercial teams in London." * 3,
            "job-conf": "Build banking microservices in Go. We can sponsor visas for this role." * 3,
            "job-gov-teach": "Join our supportive Mathematics department teaching Key Stage 3, GCSE, and A-Level students across a thriving secondary school.",
        }

        # 1) Initial sync on 2026-12-28
        res1 = sync_d1.run_sync(
            d1,
            raw_rows,
            lambda ids: {i: descs[i] for i in ids},
            as_of="2026-12-28",
            allow_verdict_refresh=True,
        )
        self.assertEqual(res1["upserted"], 4)
        self.assertEqual(res1["summary_verdict_version"], "v6:pre2027")
        # Structured GOV.UK Teaching Vacancies row must keep confirmed verdict & sponsorship_confirmed=1 even with no visa wording in body
        gov_row = d1.query("SELECT verdict, sponsorship_confirmed FROM jobs WHERE id = 'job-gov-teach'")[0]
        self.assertEqual(gov_row["verdict"], "confirmed")
        self.assertEqual(gov_row["sponsorship_confirmed"], 1)
        # Live updates must NEVER populate expired_job_stubs
        self.assertEqual(d1.query("SELECT COUNT(*) AS c FROM expired_job_stubs")[0]["c"], 0)

        # Verify OTE row got guaranteed £30,000 salary_max & Below £41.7k
        ote_row = d1.query("SELECT salary_max, salary_check, verdict FROM jobs WHERE id = 'job-ote'")[0]
        self.assertEqual(ote_row["salary_max"], 30000)
        self.assertEqual(ote_row["salary_check"], "Below £41.7k")
        self.assertEqual(ote_row["verdict"], "unlikely")

        # 2) Dry-run on 2027-01-02 (0 writes, shows IT Support Engineer moving likely -> unlikely)
        d1.reset_fts_counter()
        dry = sync_d1.run_sync(
            d1,
            raw_rows,
            lambda _ids: (_ for _ in ()).throw(AssertionError("Dry-run must not fetch Supabase descriptions for existing D1 rows!")),
            as_of="2027-01-02",
            dry_run=True,
            allow_verdict_refresh=True,
        )
        self.assertTrue(dry["dry_run"])
        self.assertEqual(d1.get_fts_touch_count(), 0)

        # 3) Interrupted / capped refresh on 2027-01-02 (max_verdict_refreshes=1 of 3):
        #    Must perform 0 FTS writes, 0 Supabase fetches, AND leave uk_summary.verdict_version == ""!
        d1.reset_fts_counter()
        res_partial = sync_d1.run_sync(
            d1,
            raw_rows,
            lambda _ids: (_ for _ in ()).throw(AssertionError("Narrow refresh must read desc_plain from D1 with 0 Supabase fetches!")),
            as_of="2027-01-02",
            allow_verdict_refresh=True,
            max_verdict_refreshes=1,
        )
        self.assertEqual(res_partial["narrow_refreshed"], 1)
        self.assertEqual(res_partial["remaining_stale"], 3)
        self.assertEqual(res_partial["summary_verdict_version"], "")
        self.assertEqual(d1.get_fts_touch_count(), 0, "Narrow verdict UPDATE must trigger 0 FTS5 writes!")

        summary_partial = json.loads(d1.query("SELECT value FROM sync_meta WHERE key = 'uk_summary'")[0]["value"])
        self.assertEqual(summary_partial["verdict_version"], "")
        self.assertEqual(summary_partial["stale_verdict_rows"], 3)

        # 4) Complete remaining 3 narrow refreshes -> uk_summary.verdict_version stamps 'v6:2027tsl' & GOV.UK Teaching Vacancies stays confirmed!
        res_done = sync_d1.run_sync(
            d1,
            raw_rows,
            lambda _ids: {},
            as_of="2027-01-02",
            allow_verdict_refresh=True,
            max_verdict_refreshes=10,
        )
        self.assertEqual(res_done["narrow_refreshed"], 3)
        self.assertEqual(res_done["remaining_stale"], 0)
        self.assertEqual(res_done["summary_verdict_version"], "v6:2027tsl")
        self.assertEqual(d1.get_fts_touch_count(), 0)

        gov_after = d1.query("SELECT verdict, sponsorship_confirmed, verdict_version FROM jobs WHERE id = 'job-gov-teach'")[0]
        self.assertEqual(gov_after["verdict"], "confirmed")
        self.assertEqual(gov_after["sponsorship_confirmed"], 1)
        self.assertEqual(gov_after["verdict_version"], "v6:2027tsl")

        it_sup_after = d1.query("SELECT verdict, verdict_version FROM jobs WHERE id = 'job-it-sup'")[0]
        self.assertEqual(it_sup_after["verdict"], "unlikely")
        self.assertEqual(it_sup_after["verdict_version"], "v6:2027tsl")
        self.assertEqual(d1.query("SELECT COUNT(*) AS c FROM expired_job_stubs")[0]["c"], 0)

    def test_d1_dry_run_workflow_is_hardened_and_read_only(self):
        wf_path = Path(__file__).resolve().parent.parent.parent / ".github" / "workflows" / "d1-dry-run.yml"
        self.assertTrue(wf_path.exists(), "d1-dry-run.yml must exist")
        wf_text = wf_path.read_text(encoding="utf-8")
        self.assertIn("permissions:\n  contents: read", wf_text)
        self.assertIn("--dry-run", wf_text)
        self.assertIn("--as-of", wf_text)
        self.assertIn("AS_OF_DATE: ${{ inputs.as_of }}", wf_text)
        # Ensure untrusted workflow_dispatch input is NEVER interpolated directly inside a `run:` block
        run_section = wf_text.split("run: |", 2)[-1]
        self.assertNotIn("${{ inputs.", run_section)


if __name__ == "__main__":
    unittest.main()
