"""PostgreSQL reservation boundaries. Disposable cluster, fictional decisions, no transport."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import os
from threading import Barrier
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

from psycopg.errors import CheckViolation

from backend import db, local, queue_service as simulation, submission_queue as worker
from m3 import contract


def uid():
    return str(uuid4())


def approval(request):
    included = request.provider == "higgsfield"
    price = Decimal("0" if included else "0.023")
    expires = datetime.now(timezone.utc) + timedelta(minutes=5)
    quote = worker.Quote(request.identity, "synthetic-offer", "unlimited" if included else "binding",
                         price, price, expires)
    grant = worker.Grant(uid(), quote.identity, price, expires)
    return request, quote, grant


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Separate PostgreSQL test cluster required")
class SubmissionQueueTests(TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep the runner's demo decisions intact. Claim opens its own transactions.
        cls.enterClassContext(local.temporary_cluster())
        with db.connect() as conn:
            conn.execute("""UPDATE applications SET epoch='test-only-' || work_id
                            WHERE work_id IN ('D01-S04','D02-S04') AND attempt=2""")
            conn.execute("""UPDATE panel_mapping SET remote_work='test-panel-' || work_id
                            WHERE work_id IN ('D01-S04','D02-S04')""")

    def setUp(self):
        self.gate = Mock(spec=["check"])
        self.gate.check.return_value = None
        with db.connect() as conn:
            self.scope = db.scope_for(conn, "D01", "D01-S04", 2, plan=uid())
            self.other = db.scope_for(conn, "D02", "D02-S04", 2, plan=self.scope.plan)

    def tearDown(self):
        # Free only this test's synthetic provider slots in the nested cluster.
        with db.connect() as conn:
            conn.execute("""DELETE FROM queue_trials t USING queue_jobs j
                            WHERE j.job_id=t.job_id AND j.plan=%s""", (self.scope.plan,))

    def request(self, provider="brioi", scope=None, **kwargs):
        return worker.prepare(scope or self.scope, provider, "test-account", "A blue square rises.",
                              request_id=uid(), **kwargs)

    def race(self, first, second):
        start = Barrier(2, timeout=5)

        def reserve(args):
            start.wait()
            try:
                return worker.claim(*args, self.gate)
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, [first, second]))
        self.assertEqual(results.count(None), 1)
        self.gate.check.assert_called_once()
        with db.connect() as conn:
            rows = conn.execute(simulation._JOIN + " WHERE j.plan=%s", (self.scope.plan,)).fetchall()
            self.assertEqual([r["trial_id"] for r in rows], [v for v in results if v])

    def test_final_check_reloads_mapping_and_committed_claim(self):
        request, quote, grant = approval(self.request())
        trial = worker.claim(request, quote, grant, self.gate)
        with db.connect() as conn:
            worker.before_send(conn, request, trial, quote, grant)
            with self.assertRaisesRegex(ValueError, "Reservation"):
                worker.before_send(conn, request, trial, quote, replace(grant, decision_id=uid()))
            with self.assertRaisesRegex(ValueError, "mapping"):
                worker.before_send(conn, replace(request, remote_work="changed"), trial, quote, grant)
            simulation._event(conn, worker.locked(conn, request), "sent", "task_confirmed")
            with self.assertRaisesRegex(ValueError, "Reservation"):
                worker.before_send(conn, request, trial, quote, grant)

    def test_other_take_becomes_uncertain_before_dispatch(self):
        first = approval(self.request())
        worker.claim(*first, self.gate)
        with db.connect() as conn:
            simulation._event(conn, worker.locked(conn, first[0]), "sent", "task_first")
        req, quote, grant = approval(self.request("loopling", replace(self.scope, take="T02")))
        trial = worker.claim(req, quote, grant, self.gate)
        with db.connect() as conn:
            simulation._event(conn, worker.locked(conn, first[0]), "uncertain", "task_first")
        with db.connect() as conn, self.assertRaisesRegex(ValueError, "reconcile"):
            worker.before_send(conn, req, trial, quote, grant)

    def test_non_raising_denial_rolls_back(self):
        args = approval(self.request())
        for denied in (False, {"allowed": False}):
            self.gate.check.return_value = denied
            with self.assertRaisesRegex(ValueError, "Invalid preflight"):
                worker.claim(*args, self.gate)
            with db.connect() as conn:
                self.assertIsNone(worker.locked(conn, args[0]))

    def test_same_request_simultaneous_claim(self):
        args = approval(self.request())
        self.race(args, args)

    def test_same_provider_different_projects_share_capacity(self):
        self.race(approval(self.request()), approval(self.request(scope=self.other)))

    def test_same_shot_different_takes_and_providers_cannot_race_a_lost_ack(self):
        alternative = self.request("loopling", replace(self.scope, take="T02"))
        self.race(approval(self.request()), approval(alternative))

    def test_lost_claim_is_reconciled_from_a_new_connection_and_blocks_fallback(self):
        req, quote, grant = approval(self.request("loopling"))
        trial = worker.claim(req, quote, grant, self.gate)
        # Simulate losing the process at the durable boundary, before any acknowledgement.
        with db.connect() as conn:
            row = worker.locked(conn, req)
            count = conn.execute("""SELECT cardinality(active) AS n FROM applications
                                    WHERE work_id='D01-S04' AND attempt=2""").fetchone()["n"]
            self.gate.check.assert_called_once_with(replace(req.scope, work=req.remote_work),
                                                    req.wire["operation"], req.fingerprint,
                                                    row["preflight_id"], active_count=count)
            self.assertEqual(len({trial, req.request_id, row["preflight_id"], grant.decision_id}), 4)
            self.assertEqual(row["trial_id"], trial)
            self.assertEqual(row["replay_key"], trial)
            self.assertEqual(row["quote_version"], quote.identity)
            self.assertEqual(row["estimate"], quote.usd)
            self.assertEqual(str(row["director_request"]), grant.decision_id)
            self.assertNotIn(req.prompt, str(row))
            self.assertNotIn(quote.reference, str(row))
            self.assertEqual(worker.snapshot(row), dict(trial_id=trial, state="claimed", action="reconcile",
                                                        actual_usd=None, allowed=False, requires_director=True,
                                                        auto_retry=False))
            for change in (dict(prompt="Changed"), dict(account="other"), dict(job=uid())):
                with self.assertRaises(ValueError):
                    worker.locked(conn, replace(req, **change))
        alternative = self.request("higgsfield", replace(self.scope, take="T02"))
        for state in ("claimed", "uncertain", "failed", "completed"):
            with db.connect() as conn:
                conn.execute("""UPDATE queue_trials SET state=%s, provider_job=%s WHERE trial_id=%s""",
                             (state, "vgen_sample" if state in ("failed", "completed") else None, trial))
                self.assertEqual(worker.snapshot(worker.locked(conn, req))["action"], "reconcile")
            with self.assertRaises(ValueError):
                worker.claim(*approval(alternative), self.gate)
        self.gate.check.assert_called_once()

    def test_used_request_and_decision_cannot_authorize_an_independent_job(self):
        req, quote, grant = approval(self.request())
        worker.claim(req, quote, grant, self.gate)
        other = self.request("loopling", self.other)
        duplicate = replace(other, request_id=req.request_id)
        with self.assertRaises(ValueError):
            worker.claim(*approval(duplicate), self.gate)
        other, offer, decision = approval(other)
        with self.assertRaises(ValueError):
            worker.claim(other, offer, replace(decision, decision_id=grant.decision_id), self.gate)
        self.gate.check.assert_called_once()
        self.assertTrue(worker.claim(other, offer, decision, self.gate))

    def test_mismatched_grant_stale_price_wrong_cap_or_estimate_never_reaches_gate(self):
        req, quote, grant = approval(self.request())
        expired = datetime.now(timezone.utc) - timedelta(minutes=1)
        for invalid in (replace(quote, expires=expired), replace(quote, available_usd=Decimal("0.02")),
                        replace(quote, kind="account_rate"), replace(quote, usd=Decimal("0")),
                        replace(quote, usd=Decimal("NaN")), replace(quote, usd=Decimal("0.0000000000001"))):
            with self.assertRaises(ValueError):
                worker.claim(req, invalid, replace(grant, quote=invalid.identity), self.gate)
        for bad in (replace(grant, expires=expired), replace(grant, quote="a"*64),
                    replace(grant, ceiling_usd=Decimal("0.02")), replace(grant, decision_id="old")):
            with self.assertRaises(ValueError):
                worker.claim(req, quote, bad, self.gate)
        with self.assertRaises(ValueError):
            worker.claim(req, replace(quote, usd=Decimal("0.01")), grant, self.gate)
        with self.assertRaises(ValueError):
            worker.claim(replace(req, account="different"), quote, grant, self.gate)
        self.gate.check.assert_not_called()
        with db.connect() as conn:
            self.assertIsNone(worker.locked(conn, req))

    def test_unlimited_requires_both_zero_and_director_decision(self):
        req, quote, grant = approval(self.request("higgsfield"))
        for bad in (replace(quote, kind="binding"), replace(quote, available_usd=Decimal(1), usd=Decimal(1))):
            with self.assertRaises(ValueError):
                worker.claim(req, bad, replace(grant, quote=bad.identity, ceiling_usd=Decimal(1)), self.gate)
        with self.assertRaises(ValueError):
            worker.claim(req, quote, None, self.gate)
        self.gate.check.assert_not_called()
        self.assertTrue(worker.claim(req, quote, grant, self.gate))

    def test_gate_failure_rolls_back_reservation_no_reused_preflight(self):
        args = approval(self.request())
        self.gate.check.side_effect = ValueError("synthetic refusal")
        with self.assertRaisesRegex(ValueError, "synthetic refusal"):
            worker.claim(*args, self.gate)
        with db.connect() as conn:
            self.assertIsNone(worker.locked(conn, args[0]))
        self.gate.check.side_effect = None
        worker.claim(*args, self.gate)
        self.assertEqual(len({c.args[3] for c in self.gate.check.call_args_list}), 2)

    def test_expiry_during_preflight_rolls_back(self):
        class Clock(datetime):
            offset = timedelta()

            @classmethod
            def now(cls, tz=None):
                return super().now(tz) + cls.offset

        req, quote, grant = approval(self.request())
        expires = Clock.now(timezone.utc) + timedelta(minutes=1)
        quote = replace(quote, expires=expires)
        grant = replace(grant, quote=quote.identity, expires=expires)
        self.gate.check.side_effect = lambda *a, **kw: setattr(Clock, "offset", timedelta(minutes=2))
        with patch.object(worker, "datetime", Clock), self.assertRaisesRegex(ValueError, "Expired"):
            worker.claim(req, quote, grant, self.gate)
        self.gate.check.assert_called_once()
        with db.connect() as conn:
            self.assertIsNone(worker.locked(conn, req))

    def test_changed_epoch_panel_or_fixture_decision_never_reaches_gate(self):
        with db.connect() as conn:
            demo = db.scope_for(conn, "D01", "D01-S06", 2, plan=self.scope.plan)
        req = self.request()
        for changed in (self.request(scope=demo), replace(req, remote_work="other"),
                        replace(req, scope=replace(req.scope, epoch="superseded"))):
            with self.assertRaises(ValueError):
                worker.claim(*approval(changed), self.gate)
        self.gate.check.assert_not_called()

    def test_worker_and_rehearsal_cannot_access_each_others_entries(self):
        req = self.request()
        route = contract.choose("HappyWan", 480, "standard")
        trial = worker.claim(*approval(req), self.gate)
        with db.connect() as conn:
            self.assertNotIn(trial, {r["trial_id"] for r in simulation.list_trials(conn, req.scope)})
            for action in (lambda: simulation.claim(conn, req.scope, trial, uid()),
                           lambda: simulation.recover(conn, req.scope, trial),
                           lambda: simulation.record_event(conn, req.scope, trial, "sent", "task_x"),
                           lambda: simulation.simulate_route(conn, req.scope, route, uid())):
                with self.assertRaises(ValueError):
                    action()
            other_id = uid()
            simulation.simulate_route(conn, self.other, route, other_id)
        alt = self.request("loopling", self.other)
        with db.connect() as conn:
            self.assertIsNone(worker.locked(conn, replace(alt, request_id=other_id)))
        with self.assertRaises(ValueError):
            worker.claim(*approval(alt), self.gate)

    def test_migration_refuses_partial_reservations_or_proposals_before_settlement(self):
        trial = worker.claim(*approval(self.request()), self.gate)
        with db.connect() as conn:
            for sql in ("director_request=NULL", "intent_sha=NULL", "unit='included'",
                        "claimed_at=NULL", "proposal_sha=repeat('a',64)"):
                with self.assertRaises(CheckViolation), conn.transaction():
                    conn.execute("UPDATE queue_trials SET " + sql + " WHERE trial_id=%s", (trial,))

    def test_next_take_requires_same_shot_and_exact_proposed_text_after_settlement(self):
        req = self.request()
        parent = worker.claim(*approval(req), self.gate)
        scope = replace(self.scope, take="T02")
        prompt = "The square moves more slowly."
        with self.assertRaises(ValueError):
            worker.prepare(scope, req.provider, req.account, prompt, request_id=uid(), parent=parent)
        with db.connect() as conn:
            conn.execute("""UPDATE queue_trials SET state='completed',provider_job='task_done',
                            actual_usd=estimate, proposal_sha=%s WHERE trial_id=%s""",
                         (sha256(prompt.encode()).hexdigest(), parent))
        for view, provider, text in [(scope, req.provider, prompt + " Later."), (scope, "loopling", prompt),
                                     (self.other, req.provider, prompt), (self.scope, req.provider, prompt)]:
            with self.assertRaises(ValueError):
                worker.prepare(view, provider, req.account, text, request_id=uid(), parent=parent)
        child = worker.prepare(scope, req.provider, req.account, prompt, request_id=uid(), parent=parent)
        self.assertEqual(child.parent, parent)
        self.gate.check.assert_called_once()
