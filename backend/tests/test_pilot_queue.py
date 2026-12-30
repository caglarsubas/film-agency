"""Metin pilotu yalnız tek kullanımlık PostgreSQL kümelerinde çalışır."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4

from psycopg.errors import CheckViolation

from backend import db, draft_pilot, local, pilot_queue, queue_service as queue
from m3 import contract as m


class PilotCommandTests(unittest.TestCase):
    def test_cli_isolated_and_only_aggregate_counts(self):
        with TemporaryDirectory() as folder:
            env = dict(PATH=os.environ["PATH"], FILM_DATA_DIR=folder, FILM_TEST_SOCKET=folder,
                       FILM_SOCKET=folder, PICTAL_LIBRARY=folder, PGSERVICE="unused-sentinel")
            result = subprocess.run([sys.executable, "-B", "-m", "backend.pilot_queue"],
                                    cwd=db.ROOT, env=env, stdin=subprocess.DEVNULL,
                                    timeout=60, capture_output=True, check=True)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(result.stderr, b"")
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertEqual(json.loads(result.stdout), dict(
            synthetic=True, allowed=False, network=False, max_live_spend_usd="0",
            comparisons=1, jobs=3, trials=3, dry_run=3, blocked_claims=3, idempotent=True, failed=0))


@unittest.skipUnless(os.getenv("FILM_TEST_SOCKET"), "Ayrı test kümesi gerekli.")
class PilotQueueTests(unittest.TestCase):
    def setUp(self):
        self.pilot = draft_pilot.build_pilot()
        self.conn = db.connect()
        self.addCleanup(self.conn.close)  # Her test sonunda bekleyen işlemi geri alır.

    def test_distinct_jobs_linked_to_one_comparison_and_exact_request_bytes(self):
        result = pilot_queue.rehearse_pilot(self.conn, self.pilot)
        with patch.object(draft_pilot, "preview", wraps=draft_pilot.preview) as preview:
            self.assertEqual(result, pilot_queue.rehearse_pilot(self.conn, self.pilot))
        self.assertEqual([call.args[0].trial_id for call in preview.call_args_list],
                         [t["trial_id"] for t in result["trials"]])
        self.assertIs(result["allowed"], False)
        rows = self.conn.execute("""SELECT j.*, t.*, c.simulations, c.payload
            FROM queue_trials t JOIN queue_jobs j USING (job_id)
            JOIN comparison_plans c ON c.request_id=t.pilot_comparison_id
            WHERE c.request_id=%s AND c.project_id=j.project_id AND c.work_id=j.work_id
            AND c.plan=j.plan ORDER BY j.take""", (result["comparison_id"],)).fetchall()
        self.assertEqual([r["take"] for r in rows], ["T01", "T02", "T03"])
        self.assertEqual([r["provider"] for r in rows], ["higgsfield", "brioi", "loopling"])
        self.assertEqual([str(r["estimate"]) for r in rows], ["0", "0.05", "0.05"])
        for field in ("job_id", "trial_id", "request_id"):
            self.assertEqual(len({r[field] for r in rows}), 3)
        self.assertEqual(rows[0]["payload"]["prompt"], self.pilot["prompt"])
        for row, sim, v in zip(rows, rows[0]["simulations"], self.pilot["variants"], strict=True):
            for field in ("job_id", "trial_id", "take", "fingerprint"):
                self.assertEqual(sim[field], row[field])
            self.assertEqual(row["fingerprint"], v["request_sha256"])
            self.assertEqual(sim["payload_sha256"], v["payload_sha256"])
            self.assertEqual(row["reference_kind"], "text")
            self.assertEqual(row["quote_version"], v["quote_version"])
            self.assertEqual(row["state"], "dry_run")
            self.assertIsNone(row["actual_usd"])
            self.assertIsNone(row["preflight_id"])
            self.assertEqual(row["replay_key"], row["trial_id"] if row["provider"] == "loopling" else None)

    def test_pilot_cannot_join_an_existing_ordinary_trial(self):
        scope = db.scope_for(self.conn, "D01", "D01-S04", 2, pilot_queue.PLAN, "T03")
        ordinary = queue.simulate_route(self.conn, scope, m.choose("HappyWan", 480, "standard"), str(uuid4()))
        with self.assertRaisesRegex(ValueError, "ayrı iş"):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)
        self.assertIn(ordinary, queue.list_trials(self.conn, scope))
        self.assertFalse(self.conn.execute(
            "SELECT 1 FROM queue_trials WHERE pilot_comparison_id IS NOT NULL").fetchone())

    def test_ordinary_trial_cannot_join_pilot_even_if_it_has_a_new_request_id(self):
        pilot_queue.rehearse_pilot(self.conn, self.pilot)
        scope = db.scope_for(self.conn, "D01", "D01-S04", 2, pilot_queue.PLAN, "T01")
        with self.assertRaisesRegex(ValueError, "ayrı iş"):
            queue.simulate_route(self.conn, scope, m.choose("HappyWan", 480, "standard"), str(uuid4()))

    def test_incomplete_preview_rolls_back_all_variants(self):
        preview = draft_pilot.preview

        def drop_replay_key(trial):
            return dict(preview(trial), headers={})

        with patch.object(draft_pilot, "preview", side_effect=drop_replay_key), \
                self.assertRaisesRegex(ValueError, "önizlemesi"):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)
        self.assert_no_pilot_rows()

    def assert_no_pilot_rows(self):
        for table in ("comparison_plans", "queue_jobs"):
            self.assertFalse(self.conn.execute(
                f"""SELECT 1 FROM {table} WHERE plan=%s AND project_id='D01' AND work_id='D01-S04'
                    AND take IN ('GROUP','T01','T02','T03')""", (pilot_queue.PLAN,)).fetchone())

    def test_pilot_cannot_be_claimed_or_consume_capacity(self):
        result = pilot_queue.rehearse_pilot(self.conn, self.pilot)
        other = db.scope_for(self.conn, "D02", "D02-S04", 2, take=str(uuid4()))
        for trial in result["trials"]:
            scope = db.scope_for(self.conn, "D01", "D01-S04", 2, result["plan"], trial["take"])
            key = trial["trial_id"]
            with self.assertRaisesRegex(ValueError, "yalnızca prova"):
                queue.claim(self.conn, scope, key, str(uuid4()))
            with self.assertRaises(ValueError):
                queue.recover(self.conn, other, key)
            with self.assertRaises(CheckViolation), self.conn.transaction():
                self.conn.execute("""UPDATE queue_trials SET state='claimed', preflight_id=%s
                    WHERE trial_id=%s""", (str(uuid4()), key))
            self.assertEqual(queue.recover(self.conn, scope, key), "NO_DISPATCH")
        route = m.choose("HappyWan", 480, "standard")
        ordinary = queue.simulate_route(self.conn, other, route, str(uuid4()))
        self.assertEqual(queue.claim(self.conn, other, ordinary["trial_id"], str(uuid4()))["state"], "claimed")

    def test_rollback_on_conflict_in_third_request_preserves_foreign_job(self):
        foreign = db.scope_for(self.conn, "D02", "D02-S04", 2, take=str(uuid4()))
        key = self.pilot["pilot_id"] + ":T03"
        existing = queue.simulate_route(self.conn, foreign, m.choose("Kling 4.5", 480, "text_or_frames"), key)
        with self.assertRaises(ValueError):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)
        self.assertIn(existing, queue.list_trials(self.conn, foreign))
        self.assert_no_pilot_rows()

    def test_refuse_changed_request_non_test_socket_or_stale_application(self):
        changed = deepcopy(self.pilot)
        changed["variants"][-1]["request"]["payload"]["prompt"] = "Değişiklik"
        with self.assertRaises(ValueError):
            pilot_queue.rehearse_pilot(self.conn, changed)
        with patch.dict(os.environ, FILM_TEST_SOCKET=""), self.assertRaises(ValueError):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)
        self.conn.execute("UPDATE works SET current_attempt=1 WHERE project_id='D01' AND work_id='D01-S04'")
        with self.assertRaises(ValueError):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)

    def test_unmapped_plan_or_wrong_remote_code_never_creates_a_comparison(self):
        with patch.object(pilot_queue, "PLAN", "P99"), self.assertRaisesRegex(ValueError, "panel"):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)
        self.conn.execute("UPDATE panel_mapping SET remote_work='wrong' WHERE work_id='D01-S04'")
        with self.assertRaisesRegex(ValueError, "panel"):
            pilot_queue.rehearse_pilot(self.conn, self.pilot)
        self.assertFalse(self.conn.execute(
            "SELECT 1 FROM queue_trials WHERE pilot_comparison_id IS NOT NULL").fetchone())

    def test_concurrent_replay_and_restart_keep_the_same_three_trials(self):
        start = Barrier(2, timeout=5)

        def run(_):
            with db.connect() as conn:
                start.wait()
                return pilot_queue.rehearse_pilot(conn, self.pilot)

        # Yalnız bu teste ait küme durdurulur. Dış test kümesine dokunulmaz.
        with local.temporary_cluster():
            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.map(run, range(2))
            self.assertEqual(first, second)
            local.stop()
            local.start()
            with db.connect() as conn:
                self.assertEqual(first, pilot_queue.rehearse_pilot(conn, self.pilot))
                counts = conn.execute("""SELECT (SELECT count(*) FROM comparison_plans) AS parents,
                    (SELECT count(*) FROM queue_jobs) AS jobs, count(*) AS trials FROM queue_trials""").fetchone()
                self.assertEqual(counts, dict(parents=1, jobs=3, trials=3))
