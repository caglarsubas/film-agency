"""The local binding may change only in an isolated PostgreSQL test cluster."""
from copy import deepcopy
import os
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from backend import db, local, panel, pilot_binding, pilot_queue, pilot_readiness, queue_service
from backend.pilot_mapping import PILOT, PLAN


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Disposable database required")
class PilotBindingTests(TestCase):
    def setUp(self):
        self.enterContext(local.temporary_cluster())
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
        self.status = dict(project="film-agency", work=PILOT.remote_work, production=PILOT.production,
                           attempt=3, revision="v3", edition=PILOT.edition, epoch="test-epoch",
                           ruleVersion="1.0", status="AVAILABLE_FOR_CHECK", decision="APPROVED", allowed=False,
                           active=70, excluded=15, total=85, plans=[dict(scene=PILOT.scene, plan=PLAN)],
                           release="private-release")

    def records(self):
        with db.connect() as conn:
            return conn.execute("SELECT * FROM applications ORDER BY project_id,work_id,attempt").fetchall()

    def test_identity_preserved_no_permission_or_job_recorded(self):
        original = self.records()
        read = Mock(return_value=self.status)
        first = pilot_binding.bind(read)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(first, dict(state="bound", revision="v3", attempt=3, allowed=False,
                                     requires_director=True, submissions=0, max_live_spend_usd="0"))
        rows = self.records()
        self.assertEqual(len(rows), len(original) + 1)
        self.assertEqual([r for r in rows if r["attempt"] != 3], original)
        self.assertNotIn("private-release", str(rows))
        self.assertTrue(pilot_readiness.observe(expected_epoch="test-epoch")["epoch_matches"])
        self.assertEqual(pilot_binding.bind(read), dict(first, state="unchanged"))
        self.assertEqual(read.call_count, 4)
        self.assertEqual(self.records(), rows)
        with db.connect() as conn:
            self.assertIsNone(conn.execute("SELECT FROM queue_jobs LIMIT 1").fetchone())
            self.assertEqual(db.scope_for(conn, "D01", "D01-S06", 2).attempt, 2)
        with self.assertRaises(ValueError):
            pilot_binding.bind(lambda: dict(self.status, epoch="other"))
        self.assertEqual(self.records(), rows)

    def test_invalid_status_never_opens_transaction(self):
        for delta in (dict(reason="NO_RELEASE"), dict(status="BLOCKED"), dict(isError=True),
                      dict(release=""), dict(epoch="0"), dict(epoch=PILOT.epoch), dict(error="private"),
                      dict(work="other"), dict(edition="x"), dict(allowed=True), dict(attempt=3.0),
                      dict(ruleVersion="other"), dict(active_release="other"), dict(scene="S06"),
                      dict(plans=[]), dict(active=70.0), dict(excluded=14), dict(decision="REVOKED")):
            with self.subTest(delta=delta), patch.object(db, "connect") as connect:
                with self.assertRaises(ValueError):
                    pilot_binding.bind(lambda: dict(self.status, **delta))
                connect.assert_not_called()
        with self.assertRaises(ValueError):
            pilot_binding.bind(lambda: {})

    def test_second_read_failure_or_changed_release_rolls_back_activation(self):
        for after in (dict(self.status, release="other"), dict(self.status, epoch="different"),
                      dict(self.status, reason="NO_RELEASE"), ConnectionError("private-error")):
            with self.subTest(after=after), self.assertRaises(ValueError) as raised:
                pilot_binding.bind(Mock(side_effect=[self.status, after]))
            self.assertNotIn("private", str(raised.exception))
            self.assertEqual(panel.snapshot(PILOT.project, PILOT.local_work), PILOT)
            self.assertFalse(any(r["attempt"] == 3 for r in self.records()))

    def test_mutating_same_reply_object_or_stale_read_fails(self):
        status = deepcopy(self.status)

        def read():
            status["release"] += "x"
            return status

        with self.assertRaisesRegex(ValueError, "changed"):
            pilot_binding.bind(read)
        with patch.object(pilot_binding, "monotonic", side_effect=[0, 1000]), self.assertRaises(ValueError):
            pilot_binding.bind(lambda: self.status)
        self.assertEqual(panel.snapshot(PILOT.project, PILOT.local_work), PILOT)

    def test_busy_provider_during_second_read_rolls_back(self):
        def concurrent():
            with db.connect() as conn:
                scope = db.scope_for(conn, "D02", "D02-S04", 2)
                job = queue_service._job(conn, scope)
                conn.execute("""INSERT INTO queue_trials
                              (trial_id,job_id,request_id,provider,model,mode,height,reference_kind,unit,quote_version,
                               estimate,tool,account_alias,fingerprint,state,preflight_id)
                              VALUES ('trial',%s,'req','brioi','test','test',480,'text','USD','fixture',0,
                                      'offline','test',repeat('a',64),'claimed','mock')""", (job.uid,))
            return self.status

        source = iter((lambda: self.status, concurrent))
        with self.assertRaisesRegex(ValueError, "queue conflict"):
            pilot_binding.bind(lambda: next(source)())
        self.assertFalse(any(r["attempt"] == 3 for r in self.records()))
        self.assertFalse(pilot_readiness.observe()["provider_slots_clear"])

    def test_inactive_v3_cannot_be_overwritten(self):
        with db.connect() as conn:
            conn.execute("""INSERT INTO applications VALUES
                          ('D01','D01-S04',3,'v3',%s,'other','GEÇER','test',ARRAY['1.1'])""", (db.EDITION,))
        original = self.records()
        with self.assertRaises(ValueError):
            pilot_binding.bind(lambda: self.status)
        self.assertEqual(panel.snapshot(PILOT.project, PILOT.local_work), PILOT)
        self.assertEqual(self.records(), original)
