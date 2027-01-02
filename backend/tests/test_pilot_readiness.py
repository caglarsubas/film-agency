"""Fictional applications and trials in disposable clusters only."""
import os
from unittest import TestCase, skipUnless
from unittest.mock import patch

import psycopg

from backend import db, local, pilot_readiness, pilot_scope, queue_service


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Disposable database required")
class PilotReadinessTests(TestCase):
    def setUp(self):
        self.enterContext(local.temporary_cluster())

    def install(self):
        with db.connect() as conn:
            conn.execute("""INSERT INTO applications VALUES
                          ('D01','D01-S04',3,'v3',%s,'private-epoch','GEÇER','test',%s)""",
                         (db.EDITION, sorted(pilot_scope.ACTIVE)))
            conn.execute("UPDATE works SET current_attempt=3 WHERE project_id='D01' AND work_id='D01-S04'")
            self.scope = db.scope_for(conn, "D01", "D01-S04", 3, plan="PILOT480")

    def read(self, **options):
        result = pilot_readiness.observe(**options)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["max_live_spend_usd"], "0")
        self.assertEqual(result["submissions"], 0)
        self.assertNotIn("private-", str(result))
        return result

    def test_one_read_only_snapshot_and_no_local_epoch_as_panel_evidence(self):
        inspect = pilot_readiness._schema

        def check(conn):
            self.assertEqual(conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"], "on")
            isolation = conn.execute("SHOW transaction_isolation").fetchone()
            self.assertEqual(isolation["transaction_isolation"], "repeatable read")
            return inspect(conn)

        with patch.object(pilot_readiness, "_schema", side_effect=check), patch.object(db, "migrate") as migrate:
            self.assertFalse(self.read()["active_v3"])
            self.install()
            result = self.read()
            self.assertEqual(result["schema"], "verified")
            self.assertTrue(result["active_v3"] and result["pilot_trials_clear"] and result["provider_slots_clear"])
            self.assertIsNone(result["epoch_matches"])
            self.assertFalse(self.read(expected_epoch="other")["epoch_matches"])
            self.assertTrue(self.read(expected_epoch=self.scope.epoch)["epoch_matches"])
            migrate.assert_not_called()
        with db.connect() as conn:
            self.assertIsNone(conn.execute("SELECT FROM queue_jobs LIMIT 1").fetchone())

    def test_wrong_rules_or_demo_epoch_cannot_qualify(self):
        self.install()
        for epoch, active in (("demo-testing", sorted(pilot_scope.ACTIVE)), ("0", sorted(pilot_scope.ACTIVE)),
                              ("private-epoch", ["1.1"] * 70)):
            with db.connect() as conn:
                conn.execute("""UPDATE applications SET epoch=%s,active=%s
                                WHERE project_id='D01' AND work_id='D01-S04' AND attempt=3""", (epoch, active))
            result = self.read(expected_epoch=epoch)
            self.assertFalse(result["active_v3"] or result["epoch_matches"])

    def test_absent_or_divergent_migration_never_runs_repairs(self):
        with db.connect() as conn:
            conn.execute("UPDATE schema_migrations SET digest='bad' WHERE version LIKE '010%'")
        self.assertEqual(self.read()["schema"], "mismatch")
        with db.connect() as conn:
            conn.execute("DELETE FROM schema_migrations WHERE version LIKE '010%'")
        result = self.read()
        self.assertEqual(result["schema"], "missing")
        self.assertIsNone(result["pilot_trials_clear"])
        with patch.object(db, "connect", side_effect=psycopg.OperationalError("private-dsn")):
            self.assertEqual(self.read()["schema"], "unverified")

    def test_existing_take_and_provider_slot_are_independent_checks(self):
        self.install()
        with db.connect() as conn:
            job = queue_service._job(conn, self.scope)
        self.assertTrue(self.read()["jobs_consistent"])
        with db.connect() as conn:
            conn.execute("""INSERT INTO queue_trials
                          (trial_id,job_id,request_id,provider,model,mode,height,reference_kind,unit,quote_version,
                           estimate,tool,account_alias,fingerprint)
                          VALUES ('trial',%s,'req','brioi','test','test',480,'text','USD','fixture',0,
                                  'offline','private-test',repeat('a',64))""", (job.uid,))
        result = self.read()
        self.assertFalse(result["pilot_trials_clear"])
        self.assertTrue(result["provider_slots_clear"])
        with db.connect() as conn:
            conn.execute("UPDATE queue_trials SET state='claimed',preflight_id='test' WHERE trial_id='trial'")
            conn.execute("UPDATE queue_jobs SET epoch='other' WHERE job_id=%s", (job.uid,))
        result = self.read()
        self.assertFalse(result["jobs_consistent"] or result["provider_slots_clear"])

    def test_board_scopes_to_local_revision_without_exposing_epoch_or_account(self):
        from uuid import uuid4
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app, base_url="http://127.0.0.1")
        url = "/api/pilot/worker"
        self.assertEqual(client.get(url).status_code, 422)
        client.headers["X-Session-Id"] = str(uuid4())
        self.assertEqual(client.get(url + "?work=other").status_code, 422)
        self.assertEqual(client.request("GET", url, content="{}").status_code, 422)
        self.assertEqual(client.post(url).status_code, 405)
        self.assertEqual(client.get(url).json(), dict(state="unavailable", allowed=False))
        self.install()
        response = client.get(url)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), dict(
            revision="v3", state="bound", allowed=False, requires_director=True,
            takes=[dict(take=take, provider=name, billing="no_trial") for name, take in pilot_scope.TAKES.items()]))
