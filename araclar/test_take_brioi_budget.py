"""Single-take Budget policy with disposable PostgreSQL, synthetic MP4s and no network."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import brioi_budget as budget
from araclar.loopling_wire import LooplingWire
from araclar.pilot_higgsfield import HiggsfieldWire
from araclar.submission_transport import Transports
from araclar.submission_worker import Worker
from araclar.test_take_submission_gate import panel_fixture
from araclar.test_take_submission_loop import Exchange
from araclar.test_take_submission_review import _pixels, make_fixture
from backend import db, draft_pilot, local, pilot_queue, pilot_record, submission_queue as ledger
from backend.tests.test_submission_queue import approval
from backend.tests.test_provider_checks import model, balance


def uid():
    return str(uuid4())


def install_v3(conn):
    """Keep the original 68-rule v2 archive intact. Never touch a non-test cluster."""
    pilot_queue._temporary_only(conn)
    active = [r["id"] for r in db.RULES if r["when"] == "*" or r["when"] in pilot_record.FLAGS]
    conn.execute("""INSERT INTO applications
                    (project_id, work_id, attempt, revision, edition, epoch, result, summary, active)
                    VALUES ('D01', 'D01-S04', 3, 'v3', %s, %s, 'GEÇER', 'Synthetic review', %s)""",
                 (db.EDITION, "offline-v3-" + uid(), active))
    conn.execute("""UPDATE works SET current_attempt=3 WHERE project_id='D01'
                    AND work_id='D01-S04' AND current_attempt=2""")
    return db.scope_for(conn, "D01", "D01-S04", 3, plan="PILOT480")


class BudgetTests(TestCase):
    # Alternative amounts make the rehearsal independent of private account limits.
    cap, unit, multiplier = Decimal("0.24"), Decimal("0.08"), Decimal("0.5")
    kling = Decimal("0.30")

    @classmethod
    def setUpClass(cls):
        cls.network = cls.enterClassContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        cls.root = cls.enterClassContext(local.temporary_cluster())
        with db.connect() as conn:
            cls.scope = install_v3(conn)

    def setUp(self):
        self.scope_check = self.enterContext(patch("araclar.pilot_review.verify_worker_scope", return_value=None))
        self.policy = self.enterContext(patch("araclar.brioi_policy.check", return_value=None))
        self.limit = self.enterContext(patch("araclar.loopling_dispatch.pilot_limit",
            side_effect={"brioi": self.cap, "loopling": self.kling}.__getitem__))
        self.key = Mock(return_value=uid())
        self.expected = self.unit * self.multiplier * 5
        self.request = ledger.prepare(replace(self.scope, take="T02"), "brioi", "brioi-budget-pilot",
                                      draft_pilot.PROMPT, request_id=uid(),
                                      budget_key_sha=sha256(self.key.return_value.encode()).hexdigest())
        self.video = self.root / (uid() + ".mp4")
        self.exchange = Exchange(self.request, self.video)
        remote = replace(self.request.scope, work=self.request.remote_work)
        self.panel = Mock(side_effect=panel_fixture(remote, active_count=70))
        self.denied = Mock(side_effect=AssertionError("no fallback"))
        self.quota_reads = 0
        self.quota_drop_at = None
        self.final_units = None
        self.transport = Transports(rest_key=self.key, mcp_call=self.denied, https=self.https)
        self.check = Mock(side_effect=self.observe)
        self.decision = Mock(side_effect=self.accept)
        self.bill = Mock(return_value=ledger.Settlement(self.request.identity, self.exchange.job, self.expected))
        self.worker = Worker(panel_call=self.panel, quote=self.denied, director=self.decision,
                             settlement=self.bill, transports=self.transport, budget_check=self.check)

    def https(self, host, *, timeout):
        conn = self.exchange.https(host, timeout=timeout)
        regular = conn.getresponse.side_effect

        def respond():
            method, path = conn.request.call_args.args
            if path != "/api/usage/token/":
                return regular()
            self.assertEqual((host, method), ("vip.brioi.com", "GET"))
            self.assertIsNone(conn.request.call_args.kwargs["body"])
            self.quota_reads += 1
            units = int(self.cap * 500_000)
            used = int(self.quota_reads == self.quota_drop_at) if self.final_units is None else self.final_units
            body = dict(success=True, data=dict(unlimited_quota=False, total_granted=units,
                                               total_used=used, total_available=units-used))
            reply = Mock(status=200)
            reply.getheader.side_effect = {"Content-Type": "application/json"}.get
            reply.read.return_value = draft_pilot.request_bytes(body)
            return reply

        conn.getresponse.side_effect = respond
        return conn

    def tearDown(self):
        self.network.assert_not_called()
        self.denied.assert_not_called()
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            for table in ("output_receipts", "submission_media"):
                conn.execute(f"DELETE FROM {table} WHERE trial_id IN (SELECT trial_id FROM queue_trials "
                             "WHERE intent_sha IS NOT NULL)")
            conn.execute("DELETE FROM queue_trials WHERE intent_sha IS NOT NULL")

    def observe(self, request, challenge):
        now = datetime.now(timezone.utc)
        return budget.Observation(challenge, request.identity, self.request.budget_key_sha, now,
                                  now + timedelta(minutes=2), "custom", ("HappyWan | Budget",),
                                  True, self.cap, self.cap, self.unit, self.multiplier, self.expected)

    def accept(self, request, hold):
        return ledger.BudgetGrant(uid(), hold.identity, self.cap, hold.expires, True, self.expected)

    def test_requires_key_specific_route_and_original_request(self):
        r = self.request
        self.assertNotIn(r.budget_key_sha, repr(r))
        self.assertNotIn(self.key.return_value, str(r.wire))
        for change in (dict(account="other"), dict(provider="loopling"), dict(parent=uid()),
                       dict(scope=replace(r.scope, plan="other")), dict(scope=replace(r.scope, take="T03")),
                       dict(scope=replace(r.scope, attempt=2)), dict(scope=replace(r.scope, revision="v2")),
                       dict(scope=replace(r.scope, attempt=2, revision="v2")), dict(budget_key_sha=None),
                       dict(prompt=r.prompt + " Change."), dict(remote_work="other")):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                replace(r, **change).wire

    def test_current_v3_is_separate_from_archived_v2(self):
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            rows = conn.execute("""SELECT attempt, revision, cardinality(active) AS n, epoch
                                   FROM applications WHERE project_id='D01' AND work_id='D01-S04'
                                   AND attempt IN (2, 3) ORDER BY attempt""").fetchall()
            self.assertEqual([(r["attempt"], r["revision"], r["n"]) for r in rows],
                             [(2, "v2", 68), (3, "v3", 70)])
            self.assertEqual(rows[0]["epoch"], "demo-D01-S04-2")
            self.assertNotEqual(rows[0]["epoch"], rows[1]["epoch"])
            with self.assertRaises(ValueError):
                db.scope_for(conn, "D01", "D01-S04", 2, plan="PILOT480")

    def test_stale_release_or_missing_review_never_reaches_preflight_or_dispatch(self):
        remote = replace(self.scope, work=self.request.remote_work)
        for response in (panel_fixture(remote, active_count=68),
                         panel_fixture(replace(remote, attempt=2, revision="v2"), active_count=70),
                         lambda *_: dict(allowed=False, status="BLOCKED", reason="NO_RELEASE")):
            self.panel.reset_mock()
            self.panel.side_effect = response
            with self.assertRaises(ValueError):
                self.worker.submit(self.request)
            self.panel.assert_called_once_with("film_agency_status", {"work": self.request.remote_work})
            self.check.assert_not_called()
            self.decision.assert_not_called()
            self.key.assert_not_called()
            self.assertEqual(self.exchange.calls, [])
            with db.connect() as conn:
                self.assertIsNone(ledger.locked(conn, self.request))

    def test_substituted_rule_with_same_count_stops_before_provider_read(self):
        where = " WHERE project_id='D01' AND work_id='D01-S04' AND attempt=3"
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            original = conn.execute("SELECT active FROM applications" + where).fetchone()["active"]
            other = next(r["id"] for r in db.RULES if r["id"] not in original)
            conn.execute("UPDATE applications SET active=%s" + where, ([other, *original[1:]],))
        try:
            with self.assertRaisesRegex(ValueError, "Pilot rules changed"):
                self.worker.submit(self.request)
            self.check.assert_not_called()
            self.decision.assert_not_called()
            self.panel.assert_not_called()
            self.key.assert_not_called()
            self.assertEqual(self.exchange.calls, [])
        finally:
            with db.connect() as conn:
                pilot_queue._temporary_only(conn)
                conn.execute("UPDATE applications SET active=%s" + where, (original,))

    def test_missing_v3_scope_stops_before_quotation_and_director(self):
        self.scope_check.side_effect = ValueError("unverified v3")
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.check.assert_not_called()
        self.decision.assert_not_called()
        self.panel.assert_not_called()
        self.key.assert_not_called()
        self.assertEqual(self.exchange.calls, [])

    def test_v3_changed_after_connection_stops_before_post(self):
        self.scope_check.side_effect = [None, ValueError("scope changed")]
        result = self.worker.step(self.request)
        self.assertEqual(result["action"], "reconcile")
        self.assertEqual(self.worker.step(self.request), result)
        self.assertEqual(self.scope_check.call_count, 2)
        self.assertEqual(self.exchange.calls, [])

    def assert_only_status(self):
        self.assertTrue(self.panel.called)
        self.assertTrue(all(c.args == ("film_agency_status", {"work": self.request.remote_work})
                            for c in self.panel.call_args_list))

    def test_release_change_before_claim_and_after_connection(self):
        remote = replace(self.scope, work=self.request.remote_work)
        for change_on in (2, 4):
            original = panel_fixture(remote, active_count=70)
            reads = 0

            def changed(name, args):
                nonlocal reads
                reply = original(name, args)
                if name == "film_agency_status":
                    reads += 1
                    if reads == change_on:
                        reply.update(release="replacement")
                return reply

            self.panel.reset_mock()
            self.panel.side_effect = changed
            if change_on == 2:
                with self.assertRaisesRegex(ValueError, "panel_changed"):
                    self.worker.submit(self.request)
                self.assert_only_status()
            else:
                self.assertEqual(self.worker.submit(self.request)["action"], "reconcile")
            self.assertEqual(reads, change_on)
            self.assertEqual(self.exchange.calls, [])

    def test_missing_policy_blocks_before_check_and_grant(self):
        self.policy.side_effect = ValueError("unapproved")
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.check.assert_not_called()
        self.decision.assert_not_called()
        self.assert_only_status()

    def test_policy_invalidated_after_connection_prevents_post(self):
        self.policy.side_effect = [None, ValueError("changed")]
        self.assertEqual(self.worker.step(self.request)["action"], "reconcile")
        self.assertEqual(self.exchange.calls, [])
        self.assertEqual(self.policy.call_count, 2)

    def test_default_and_display_evidence_cannot_opt_in(self):
        for read in (None, Mock(return_value=dict(budget_only=True, allowed=False)),
                     Mock(return_value=approval(self.request)[1])):
            self.worker.budget_check = read
            with self.assertRaises(ValueError):
                self.worker.submit(self.request)
        self.decision.assert_not_called()
        self.assert_only_status()
        self.assertEqual(self.exchange.calls, [])

    def test_wrong_quota_group_key_or_timestamp_stops_before_grant(self):
        now = datetime.now(timezone.utc)
        for change in (dict(challenge=uid()), dict(intent="other"), dict(key_sha="0"*64),
                       dict(observed_at=now-timedelta(seconds=90)), dict(expires=now),
                       dict(expires=now+timedelta(minutes=30)), dict(strategy="auto"),
                       dict(groups=("HappyWan | Budget", "Other")), dict(pre_execution_limit=1),
                       dict(cap_usd=self.cap+1), dict(remaining_usd=self.cap-Decimal("0.01")),
                       dict(estimated_usd=Decimal("NaN")), dict(estimated_usd=self.expected+1),
                       dict(unit_usd=Decimal("1"), estimated_usd=5*self.multiplier)):
            self.check.side_effect = lambda *args: replace(self.observe(*args), **change)
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                self.worker.submit(self.request)
        self.decision.assert_not_called()
        self.assert_only_status()
        self.key.assert_not_called()

    def test_ordinary_grant_or_only_estimated_cost_cannot_authorize(self):
        def ordinary(r, h):
            return ledger.Grant(uid(), h.identity, h.usd, h.expires)
        for fn in (ordinary, lambda r, h: replace(self.accept(r, h), accept_live_rate=False),
                   lambda r, h: replace(self.accept(r, h), expected_usd=self.expected+1),
                   lambda r, h: replace(self.accept(r, h), ceiling_usd=self.expected)):
            self.decision.side_effect = fn
            with self.assertRaises(ValueError):
                self.worker.submit(self.request)
        self.assert_only_status()
        self.assertEqual(self.quota_reads, 4)
        self.assertEqual(self.exchange.calls, [])

    def test_usage_on_the_dedicated_key_blocks_before_director(self):
        self.quota_drop_at = 1
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.decision.assert_not_called()
        self.assert_only_status()
        self.assertEqual(self.exchange.calls, [])

    def test_one_unit_of_usage_after_connection_stops_dispatch(self):
        self.quota_drop_at = 2
        result = self.worker.step(self.request)
        self.assertEqual(result["action"], "reconcile")
        self.assertEqual(self.worker.step(self.request), result)
        self.assertEqual(self.quota_reads, 2)
        self.assertEqual(self.exchange.calls, [])

    def test_changed_terms_after_connection_prevent_post(self):
        def reprice(*args):
            row = self.observe(*args)
            return row if self.check.call_count == 1 else replace(
                row, unit_usd=self.unit/2, estimated_usd=self.expected/2)
        self.check.side_effect = reprice
        result = self.worker.step(self.request)
        self.assertEqual(result["action"], "reconcile")
        self.assertEqual(self.check.call_count, 2)
        self.assertNotEqual(*(c.args[1] for c in self.check.call_args_list))
        self.assertEqual(self.worker.step(self.request), result)
        self.assertEqual(self.exchange.calls, [])

    def test_different_key_cannot_submit_or_poll(self):
        self.key.return_value = uid()
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.decision.assert_not_called()
        with self.assertRaises(ValueError):
            self.worker._poll(self.request, self.exchange.job)
        self.assertEqual(self.exchange.calls, [])

    def test_lost_acknowledgment_never_repeats_post(self):
        with patch.object(self.exchange, "respond", side_effect=TimeoutError) as send:
            result = self.worker.step(self.request)
            self.assertEqual(result["action"], "reconcile")
            self.assertEqual(self.worker.step(self.request), result)
            send.assert_called_once()

    def test_wrong_group_echo_is_reconciled_without_a_new_attempt(self):
        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        changed = dict(id=self.exchange.job, model="happywan", status="completed",
                       metadata=dict(routing_group="HappyWan | Official", url="https://example.invalid/x"))
        with patch.object(self.transport, "poll", return_value=changed):
            self.assertEqual(self.worker.step(self.request)["action"], "reconcile")
        self.assertEqual(self.exchange.calls, ["POST"])
        self.bill.assert_not_called()

    def test_key_change_after_ack_cannot_rebind_the_request(self):
        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        self.key.return_value = uid()
        self.assertEqual(self.worker.step(self.request)["action"], "reconcile")
        with self.assertRaisesRegex(ValueError, "Stored request changed"):
            self.worker.step(replace(self.request, budget_key_sha=sha256(self.key.return_value.encode()).hexdigest()))
        self.assertEqual(self.exchange.calls, ["POST"])

    def test_refund_cannot_create_a_second_attempt(self):
        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        self.bill.return_value = ledger.Settlement(self.request.identity, self.exchange.job, Decimal("0"))
        failed = dict(id=self.exchange.job, model="happywan", status="failed")
        with patch.object(self.transport, "poll", return_value=failed):
            self.assertEqual(self.worker.step(self.request)["action"], "stop")
        with self.assertRaisesRegex(ValueError, "already used"):
            self.worker.step(replace(self.request, request_id=uid()))
        self.assertEqual(self.exchange.calls, ["POST"])

    @_pixels
    def test_over_cap_bill_stays_unsettled_then_reconciles_within_the_cap(self):
        make_fixture(self.video, variant=4)
        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        self.bill.return_value = ledger.Settlement(self.request.identity, self.exchange.job, self.cap+1)
        pending = self.worker.step(self.request)
        self.assertEqual(pending["action"], "reconcile")
        self.assertIsNone(pending["actual_usd"])
        self.bill.return_value = ledger.Settlement(self.request.identity, self.exchange.job, self.cap)
        done = self.worker.step(self.request)
        self.assertEqual(done["action"], "revise")
        self.assertEqual(Decimal(done["actual_usd"]), self.cap)
        with self.assertRaises(ValueError):
            self.worker.correction(self.request, take="T04", request_id=uid())
        self.assertEqual(self.exchange.calls, ["POST", "GET", "GET"])

    def kling_client(self, exchange):
        client = Mock(spec=LooplingWire)
        client.verify_quota.return_value = None
        end = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        cents = int(self.kling * 100)
        handle = uid()

        def tool(alias, name, args, *, before_send=None):
            self.assertEqual(alias, "loopling-pilot")
            if name == "clip_models":
                return dict(models=[dict(model="kling-4.5", audio="always", seconds=dict(min=3, max=10),
                            aspect_ratios=["16:9"], rates=[dict(resolution="480p",
                            usd_per_second="$" + str(self.kling / 5))])])
            if name == "clip_quote":
                return dict(price_cents=cents, price=f"${self.kling:.2f}", enough=True, quote=handle,
                            quote_ends_at=end, priced_as=dict(model="kling-4.5", duration=5,
                            resolution="480p", aspect_ratio="16:9", generate_audio=True))
            if name == "clip_make":
                self.assertEqual(args, dict(exchange.request.wire["payload"], quote=handle))
                before_send()
                return dict(id=exchange.job, status="queued", held_cents=cents)
            self.assertEqual(name, "clip_get")
            self.assertEqual(args["id"], exchange.job)
            return dict(id=exchange.job, status="succeeded", charged_cents=cents, duration_s=5,
                        video_url=f"https://media.loopling.ai/{exchange.job}.mp4?sig=synthetic",
                        video_expires_at=end)
        client.call.side_effect = tool
        return client

    def other_take(self, name, alias, take):
        request = ledger.prepare(replace(self.scope, take=take), name, alias, draft_pilot.PROMPT,
                                 request_id=uid(), loopling_mcp=name == "loopling")
        exchange = Exchange(request, self.root / (uid() + ".mp4"))
        panel = panel_fixture(replace(request.scope, work=request.remote_work), active_count=70)
        def higgsfield(account, tool, args):
            self.assertEqual(account, alias)
            if tool == "models_get":
                self.assertEqual(args, {"model_id": "seedance_2_5"})
                return model()
            if tool == "balance":
                self.assertEqual(args, {})
                return balance()
            if tool == "estimate_video_cost":
                self.assertEqual(args, request.wire["payload"])
                return dict(quote_ref="quote:fixture", cost=dict(credits=0, credits_exact=0))
            if tool == "generate_video":
                self.assertEqual(args, {"params": {"ref": "quote:fixture"}})
                exchange.calls.append(tool)
                return dict(results=[dict(id=exchange.job, type="video", model="seedance_2_5",
                                          status="queued", params={"prompt": request.prompt})])
            return exchange.mcp(account, tool, args)

        bridge = HiggsfieldWire(alias, higgsfield) if name == "higgsfield" else None
        transport = Transports(rest_key=self.denied, mcp_call=bridge.call if bridge else self.denied,
                               https=exchange.https)
        worker = Worker(panel_call=panel, quote=self.denied, higgsfield=bridge,
                        director=lambda r, h: ledger.Grant(uid(), h.identity, h.usd, h.expires),
                        settlement=lambda r, job: ledger.Settlement(r.identity, job, Decimal(0)),
                        transports=transport, loopling=self.kling_client(exchange) if name == "loopling" else None)
        return request, exchange, worker

    @_pixels
    def test_three_provider_pilot_through_archive_and_review(self):
        runs = [self.other_take("higgsfield", "included", "T01"),
                (self.request, self.exchange, self.worker),
                self.other_take("loopling", "loopling-pilot", "T03")]
        proofs = set()
        for variant, (request, exchange, worker) in enumerate(runs, 1):
            digest = make_fixture(exchange.video, variant=variant)
            self.assertEqual((request.scope.attempt, request.scope.revision, request.scope.take),
                             (3, "v3", "T0" + str(variant)))
            self.assertEqual(request.fingerprint, draft_pilot.build_pilot()["variants"][variant - 1]["payload_sha256"])
            self.assertEqual(worker.step(request)["action"], "poll")
            done = worker.step(request)
            self.assertEqual(done["action"], "revise")
            self.assertTrue(done["requires_director"])
            self.assertFalse(done["allowed"] or done["auto_retry"])
            self.assertEqual(done["review"]["sha256"], digest)
            self.assertEqual(done["review"]["media"]["frames"], 120)
            proofs.add(digest)
        self.assertEqual(len(proofs), 3)
        self.assertEqual([c.args[0] for c in self.scope_check.call_args_list],
                         [request for request, _, _ in runs for _ in range(2)])
        for request, _, worker in runs:
            with patch.object(worker, "director", side_effect=AssertionError("duplicate decision")), \
                 patch.object(worker, "quote", side_effect=AssertionError("duplicate quote")), \
                 self.assertRaisesRegex(ValueError, "already used"):
                worker.step(replace(request, request_id=uid()))
        self.assertEqual(self.quota_reads, 2)
        self.assertEqual(runs[0][1].calls, ["generate_video", "jobs_wait", "GET"])
        self.assertEqual(self.exchange.calls, ["POST", "GET", "GET"])
        self.assertEqual(runs[2][2].loopling.verify_quota.call_count, 2)
        self.assertEqual([c.args[1] for c in runs[2][2].loopling.call.call_args_list],
                         ["clip_models", "clip_quote", "clip_make", "clip_get"])
        with db.connect() as conn:
            rows = conn.execute("""SELECT j.attempt, j.revision, j.take, t.provider, t.estimate, t.actual_usd, t.tool,
                        r.receipt->>'sha' AS sha FROM queue_trials t JOIN queue_jobs j USING(job_id)
                        JOIN output_receipts r USING(trial_id) WHERE t.intent_sha IS NOT NULL ORDER BY j.take""").fetchall()
        self.assertEqual({(r["attempt"], r["revision"]) for r in rows}, {(3, "v3")})
        self.assertEqual([(r["take"], r["provider"], r["tool"]) for r in rows],
                         [("T01", "higgsfield", "generate_video"), ("T02", "brioi", "POST /v1/videos"),
                          ("T03", "loopling", "clip_make")])
        self.assertEqual({r["sha"] for r in rows}, proofs)
        with db.connect() as conn:
            trial = ledger.locked(conn, runs[0][0])
            self.assertEqual(trial["fingerprint"], ledger.digest({"params": {"ref": "quote:fixture"}}))
            self.assertNotEqual(trial["fingerprint"], runs[0][0].fingerprint)
        self.assertEqual([r["estimate"] for r in rows], [0, self.cap, self.kling])
        self.assertEqual([r["actual_usd"] for r in rows], [0, self.expected, self.kling])

    @_pixels
    def test_connected_billing_holds_until_the_exact_job_receipt_without_resubmission(self):
        from araclar.brioi_console import BrioiConsole
        from araclar.pilot_billing import Evidence, PilotBilling
        from araclar.test_take_brioi_console import console_reply

        # True charge differs from estimate and still fits under the dedicated cap.
        units = int(self.expected * 500_000) + 1
        actual = Decimal(units) / 500_000

        def logs(query):
            return console_reply(query, units=units)

        def final(req, job, challenge):
            return Evidence(challenge, req.identity, req.provider, req.account, job, req.target[3], "completed",
                            datetime.now(timezone.utc), dict(payment=dict(source="unlim", credits=None),
                                                            charge=dict(outcome="not_charged", credits=0)))

        hf = self.other_take("higgsfield", "included", "T01")
        ll = self.other_take("loopling", "loopling-pilot", "T03")
        receipt = Mock(side_effect=ValueError("waiting for task bill"))
        billing = PilotBilling.from_connections(higgsfield=hf[2].higgsfield, loopling=ll[2].loopling,
                                                 higgsfield_read=final, brioi_read=BrioiConsole(receipt).receipt(),
                                                 brioi_transport=self.transport)
        runs = (hf, (self.request, self.exchange, self.worker), ll)
        for variant, (request, exchange, worker) in enumerate(runs, 1):
            worker.settlement = billing
            make_fixture(exchange.video, variant=variant)
            self.assertEqual(worker.step(request)["action"], "poll")
            done = worker.step(request)
            if request.provider == "brioi":
                self.assertEqual(done["action"], "reconcile")
                self.assertIsNone(done["actual_usd"])
                receipt.side_effect = logs
                self.final_units = units - 1
                drift = worker.advance(request)
                self.assertEqual(drift["action"], "reconcile")
                self.assertIsNone(drift["actual_usd"])
                self.final_units = units
                done = worker.step(request)
            self.assertEqual(done["action"], "revise")
            self.assertEqual(Decimal(done["actual_usd"]), (0, actual, self.kling)[variant-1])
            self.assertFalse(done["auto_retry"] or done["allowed"])
        self.assertEqual(receipt.call_count, 5)
        self.assertEqual(self.quota_reads, 4)
        self.assertEqual(hf[1].calls, ["generate_video", "jobs_wait", "GET", "jobs_wait"])
        self.assertEqual(self.exchange.calls, ["POST", "GET", "GET", "GET", "GET"])
        self.assertEqual([c.args[1] for c in ll[2].loopling.call.call_args_list],
                         ["clip_models", "clip_quote", "clip_make", "clip_get", "clip_get"])
