"""Synthetic per-job billing. No credentials, account reads, media or queue writes."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
import json
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import draft_archive, submission_worker
from araclar.loopling_wire import LooplingWire
from araclar.pilot_billing import BillingPending, Evidence, PilotBilling
from araclar.pilot_higgsfield import HiggsfieldWire
from araclar.test_take_submission_transport import BUDGET, CAP
from backend import submission_queue as ledger


HF = replace(BUDGET, provider="higgsfield", scope=replace(BUDGET.scope, take="T01"),
             account="sample-1", budget_key_sha=None)
LL = replace(BUDGET, provider="loopling", scope=replace(BUDGET.scope, take="T03"),
             account="loopling-pilot", budget_key_sha=None, loopling_mcp=True)
NO_CHARGE = dict(payment=dict(source="unlimited", credits=None), charge=dict(outcome="not_charged", credits=0))
BILLED = dict(status="settled", charged_units=103001, held_units=0, units_per_usd=500_000)
CLIP = dict(charged_cents=23, held_cents=0)


def proof(request, job, challenge):
    receipt = dict(higgsfield=NO_CHARGE, brioi=BILLED, loopling=CLIP)[request.provider]
    return Evidence(challenge, request.identity, request.provider, request.account, job, request.target[3],
                    "completed", datetime.now(timezone.utc), receipt, request.budget_key_sha)


class BillingTests(TestCase):
    def setUp(self):
        self.net = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.db = self.enterContext(patch("backend.db.connect", side_effect=AssertionError("offline")))
        self.reader = Mock(side_effect=proof)
        self.billing = PilotBilling(self.reader)

    def tearDown(self):
        self.net.assert_not_called()
        self.db.assert_not_called()

    def check(self, request=BUDGET, *, job="task_sample", state="completed", ceiling=CAP, **delta):
        self.reader.side_effect = lambda *args: replace(proof(*args), **delta)
        return self.billing(request, job, state=state, ceiling=ceiling)

    def test_terminal_receipts_are_job_bound_and_exact_even_with_low_decimal_precision(self):
        for request, job, cap, cost in ((HF, "test-job", Decimal(0), "0"), (BUDGET, "task_test", CAP, "0.206002"),
                                        (LL, "clip_9", CAP, "0.23")):
            with self.subTest(provider=request.provider), localcontext() as context:
                context.prec = 2
                result = self.check(request, job=job, ceiling=cap)
                self.assertEqual(result, ledger.Settlement(request.identity, job, Decimal(cost)))
                self.assertEqual(self.reader.call_args.args[:2], (request, job))
                ledger._uuid(self.reader.call_args.args[2])
        self.assertEqual(self.reader.call_count, 3)

    def test_replayed_or_unbound_observations_are_rejected(self):
        self.reader.side_effect = None
        self.reader.return_value = proof(BUDGET, "task_sample", str(uuid4()))
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.billing(BUDGET, "task_sample")
        now = datetime.now(timezone.utc)
        for delta in (dict(intent=replace(BUDGET, request_id=str(uuid4())).identity),
                      dict(intent=replace(BUDGET, job="different").identity), dict(challenge=str(uuid4())),
                      dict(provider="loopling"), dict(account="another"), dict(provider_job="task_other"),
                      dict(model="another"), dict(key_sha="0" * 64), dict(key_sha=None),
                      dict(observed_at=now + timedelta(minutes=1)), dict(observed_at=now - timedelta(minutes=1)),
                      dict(observed_at=now.replace(tzinfo=None))):
            with self.subTest(field=list(delta)), self.assertRaisesRegex(ValueError, "unverified"):
                self.check(**delta)
        self.assertEqual(len({c.args[2] for c in self.reader.call_args_list}), self.reader.call_count)
        for terminal in ("running", "sent", "failed", "uncertain"):
            self.reader.side_effect = lambda *args: replace(proof(*args), state=terminal)
            with self.assertRaisesRegex(ValueError, "unverified"):
                self.billing(BUDGET, "task_sample", state="completed", ceiling=CAP)

    def test_wrong_route_job_or_reservation_is_rejected_before_reads(self):
        for request in (replace(BUDGET, prompt="changed"), replace(BUDGET, budget_key_sha=None),
                        replace(BUDGET, scope=replace(BUDGET.scope, revision="v2")), replace(LL, loopling_mcp=False),
                        replace(BUDGET, account="another"), replace(HF, account="loopling-pilot")):
            with self.assertRaises(ValueError):
                self.billing(request, "task_1")
        for request in (HF, BUDGET, LL):
            with self.assertRaises(ValueError):
                self.billing(request, "../other")
        for change in (dict(state="running"), dict(ceiling=Decimal(0)), dict(ceiling=True),
                       dict(ceiling=Decimal("NaN")), dict(ceiling=0.24)):
            with self.assertRaises(ValueError):
                self.check(**change)
        self.reader.assert_not_called()

    def test_estimates_balances_ambiguity_and_missing_fields_cannot_be_settled(self):
        for receipt in (dict(total_used=5000, total_available=115000), dict(estimated_usd="0.10"),
                        dict(BILLED, status="estimated"), dict(BILLED, units_per_usd=500_000.0),
                        dict(BILLED, units_per_usd=100), dict(BILLED, adjustments=[{}]), dict(BILLED, held_units=False),
                        dict(BILLED, charged_units=120001), dict(BILLED, charged_units=-1),
                        dict(BILLED, charged_units=1.5), dict(BILLED, charged_units=True), [BILLED, BILLED], {},
                        dict(ink_charged=12, ink_reserved=0), None):
            with self.subTest(receipt=receipt), self.assertRaisesRegex(ValueError, "unverified"):
                self.check(receipt=receipt)
        self.assertEqual(self.check(receipt=dict(BILLED, charged_units=120000)).actual_usd, CAP)

    def test_higgsfield_requires_unlimited_and_explicit_final_zero(self):
        for receipt in (dict(payment=NO_CHARGE["payment"]), dict(charge=NO_CHARGE["charge"]),
                        dict(NO_CHARGE, payment=dict(source="credits", credits=0)),
                        dict(NO_CHARGE, payment=dict(source="unlim", credits=1)),
                        dict(NO_CHARGE, charge=dict(outcome="not_charged")),
                        dict(NO_CHARGE, charge=dict(outcome="charged", credits=0)),
                        dict(NO_CHARGE, charge=dict(outcome="not_charged", credits=False)),
                        dict(NO_CHARGE, charge=dict(outcome="not_charged", credits=1)),
                        dict(NO_CHARGE, charge=dict(outcome="not_charged", credits=0, held=1))):
            with self.subTest(receipt=receipt), self.assertRaisesRegex(ValueError, "unverified"):
                self.check(HF, ceiling=Decimal(0), receipt=receipt)

    def test_pending_or_held_never_implies_zero(self):
        for request, receipt in ((HF, dict(NO_CHARGE, charge=dict(outcome="pending", credits=0))),
                                 (BUDGET, dict(BILLED, charged_units=0, status="pending")),
                                 (BUDGET, dict(BILLED, held_units=1)), (LL, dict(CLIP, held_cents=1))):
            with self.subTest(provider=request.provider), self.assertRaises(BillingPending):
                self.check(request, ceiling=Decimal(0) if request is HF else CAP, receipt=receipt)
        for receipt in (dict(charged_cents=0), dict(CLIP, charged_cents=25), dict(CLIP, held_cents=-1),
                        dict(CLIP, charged_cents=True), dict(CLIP, held_cents=0.0)):
            with self.assertRaisesRegex(ValueError, "unverified"):
                self.check(LL, receipt=receipt)

    def test_failed_job_still_needs_a_bill_and_failed_loopling_must_have_zero_charge(self):
        def failed(*args):
            return replace(proof(*args), state="failed", receipt=receipt)
        self.reader.side_effect = failed
        for receipt in (None, CLIP):
            with self.assertRaises(ValueError):
                self.billing(LL, "clip_9", state="failed", ceiling=CAP)
        receipt = dict(CLIP, charged_cents=0)
        self.assertEqual(self.billing(LL, "clip_9", state="failed", ceiling=CAP).actual_usd, 0)
        receipt = BILLED
        self.assertEqual(self.billing(BUDGET, "task_sample", state="failed", ceiling=CAP).actual_usd,
                         Decimal("0.206002"))

    def test_reader_failure_is_private_and_never_retried(self):
        self.reader.side_effect = RuntimeError("private account metadata")
        with self.assertRaisesRegex(ValueError, "^Pilot charge unverified$") as err:
            self.billing(BUDGET, "task_sample")
        self.assertIsNone(err.exception.__context__)
        self.assertIsNone(err.exception.__cause__)
        self.reader.assert_called_once()
        self.assertNotIn("task_sample", repr(proof(BUDGET, "task_sample", str(uuid4()))))

    def test_worker_preserves_reservation_when_billing_is_pending(self):
        row = dict(state="completed", trial_id="sample", provider_job="task_sample", actual_usd=None, estimate=CAP)
        self.reader.side_effect = lambda *args: replace(proof(*args), receipt=dict(BILLED, status="pending"))
        unused = Mock(side_effect=AssertionError("unexpected worker call"))
        worker = submission_worker.Worker(panel_call=unused, quote=unused, director=unused, settlement=self.billing,
                                          transports=Mock(spec=submission_worker.Transports))
        with patch.object(submission_worker, "_read", return_value=row):
            result = worker._finish(BUDGET)
        self.assertEqual(result["action"], "reconcile")
        self.assertIsNone(result["actual_usd"])
        self.assertIs(result["auto_retry"], False)
        unused.assert_not_called()
        self.reader.assert_called_once()

    def connected(self, brioi_read=None):
        self.invoke = Mock()
        self.https = Mock()
        self.conn = self.https.return_value
        self.reply = self.conn.getresponse.return_value
        self.reply.status = 200
        self.reply.getheader.side_effect = {"Content-Type": "application/json"}.get
        hf = HiggsfieldWire(HF.account, self.invoke)
        ll = LooplingWire(lambda _: "lpl_" + "Z"*24, https=self.https)
        return PilotBilling.from_connections(higgsfield=hf, loopling=ll, brioi_read=brioi_read)

    def test_bound_higgsfield_jobs_wait_only_and_no_charge_inference(self):
        client = self.connected()
        item = dict(index=0, job_id="job_1", model=HF.target[3], status="completed",
                    result_url=f"https://{draft_archive.HOST}/jobs/job_1.mp4")
        self.invoke.return_value = dict(jobs=[dict(item, **NO_CHARGE)])
        result = client(HF, "job_1", state="completed", ceiling=Decimal(0))
        self.assertEqual(result, ledger.Settlement(HF.identity, "job_1", Decimal(0)))
        self.invoke.assert_called_once_with(HF.account, "jobs_wait",
                                           dict(jobs=[dict(index=0, job_id="job_1")], timeout_seconds=0))
        for row in (item, dict(item, payment=NO_CHARGE["payment"]), dict(item, **NO_CHARGE, job_id="job_2"),
                    dict(item, **NO_CHARGE, params={"prompt": "changed"}), dict(item, **NO_CHARGE, hold=1)):
            self.invoke.return_value = dict(jobs=[row])
            with self.assertRaisesRegex(ValueError, "unverified"):
                client(HF, "job_1", state="completed", ceiling=Decimal(0))
        self.https.assert_not_called()

    def test_bound_loopling_clip_get_only_and_rejects_inconsistent_receipts(self):
        client = self.connected()
        end = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        row = dict(id="clip_3", status="succeeded", charged_cents=21, duration_s=5,
                   video_url="https://media.loopling.ai/temporary/video.mp4?sig=fixture", video_expires_at=end)

        def bill(data):
            self.reply.read.return_value = json.dumps(dict(jsonrpc="2.0", id=1,
                                                          result=dict(structuredContent=data))).encode()
            return client(LL, "clip_3", state="completed", ceiling=CAP)

        self.assertEqual(bill(row), ledger.Settlement(LL.identity, "clip_3", Decimal("0.21")))
        self.conn.request.assert_called_once()
        body = json.loads(self.conn.request.call_args.kwargs["body"])
        self.assertEqual(body["params"], dict(name="clip_get", arguments=dict(id="clip_3", wait_s=0)))
        for changes in (dict(id="clip_4"), dict(prompt="changed"), dict(held_cents=1), dict(charged_cents=25),
                        dict(charged_cents=None), dict(charged_cents=1, adjustments=[{}])):
            with self.assertRaisesRegex(ValueError, "unverified"):
                bill(dict(row, **changes))
        with self.assertRaises(BillingPending):
            bill(dict(id="clip_3", status="running", held_cents=24))
        self.invoke.assert_not_called()

    def test_bound_connections_require_queue_context_and_separate_brioi_job_evidence(self):
        client = self.connected()
        with self.assertRaises(ValueError):
            client(LL, "clip_3")
        with self.assertRaises(ValueError):
            client(HF, "job_1", state="failed")
        with self.assertRaises(ValueError):
            client(BUDGET, "task_1", state="completed", ceiling=CAP)
        self.https.assert_not_called()
        self.invoke.assert_not_called()
        client = self.connected(self.reader)
        self.assertEqual(client(BUDGET, "task_1", state="completed", ceiling=CAP).actual_usd, Decimal("0.206002"))
        self.reader.assert_called_once()
        self.https.assert_not_called()
        self.invoke.assert_not_called()

    def test_compact_status_needs_separate_matching_final_receipt(self):
        client = self.connected()
        item = dict(index=0, job_id="job_1", model=HF.target[3], status="completed",
                    result_url=f"https://{draft_archive.HOST}/jobs/job_1.mp4", file_name="sample.mp4")
        self.invoke.return_value = dict(jobs=[item], timed_out=False)
        client = PilotBilling.from_connections(higgsfield=client._hf, loopling=client._ll,
                                               higgsfield_read=self.reader)
        result = client(HF, "job_1", state="completed", ceiling=Decimal(0))
        self.assertEqual(result.actual_usd, 0)
        self.reader.side_effect = lambda *args: replace(proof(*args), provider_job="job_2")
        with self.assertRaises(ValueError):
            client(HF, "job_1", state="completed", ceiling=Decimal(0))
        self.invoke.return_value = dict(jobs=[dict(item, payment=dict(source="credits", credits=1))])
        with self.assertRaises(ValueError):
            client(HF, "job_1", state="completed", ceiling=Decimal(0))
        self.assertEqual(self.reader.call_count, 2)

    def test_conflicting_clip_price_leaves_original_trial_open(self):
        row = dict(state="completed", trial_id="sample", provider_job="clip_9", actual_usd=None, estimate=CAP)
        unused = Mock(side_effect=AssertionError("no new job"))
        worker = submission_worker.Worker(panel_call=unused, quote=unused, director=unused, settlement=self.billing,
                                          transports=Mock(spec=submission_worker.Transports))
        with patch.object(submission_worker, "_read", return_value=row):
            result = worker._finish(LL, observed_charge=Decimal("0.22"))
        self.assertEqual(result["action"], "reconcile")
        self.assertIsNone(result["actual_usd"])
        self.reader.assert_called_once()
        unused.assert_not_called()
