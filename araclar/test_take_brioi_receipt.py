"""Synthetic exact-task log joins. No account, provider, database or key access."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar.brioi_receipt import BrioiReceipt, Logs, Task, Usage
from araclar.loopling_wire import LooplingWire
from araclar.pilot_billing import BillingPending, Evidence, PilotBilling
from araclar.pilot_higgsfield import HiggsfieldWire
from araclar.test_take_submission_transport import BUDGET, CAP
from backend import submission_queue as ledger


JOB = "task_sample"


def sample(request, job, challenge):
    common = dict(challenge=challenge, intent=request.identity, observed_at=datetime.now(timezone.utc),
                  account=request.account, key_sha=request.budget_key_sha, task_id=job, model=request.target[3],
                  group="HappyWan | Budget", state="completed")
    task = Task(**common)
    bill = Usage(**common, usage_id="example-bill", status="settled", charged_units=81001, held_units=0,
                 refunded_units=0, adjustment_count=0, units_per_usd=500_000)
    return Logs(tasks=(task,), usage=(bill,), tasks_complete=True, usage_complete=True)


class BrioiReceiptTests(TestCase):
    def setUp(self):
        self.net = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.db = self.enterContext(patch("backend.db.connect", side_effect=AssertionError("offline")))
        self.read = Mock(side_effect=sample)
        self.reader = BrioiReceipt(self.read)
        self.hf = Mock(spec=HiggsfieldWire)
        self.ll = Mock(spec=LooplingWire)
        self.billing = PilotBilling.from_connections(higgsfield=self.hf, loopling=self.ll, brioi_read=self.reader)

    def tearDown(self):
        self.net.assert_not_called()
        self.db.assert_not_called()
        self.assertFalse(self.hf.mock_calls)
        self.assertFalse(self.ll.mock_calls)

    def change(self, *, task=None, usage=None, **logs):
        def read(*args):
            data = sample(*args)
            rows = replace(data, tasks=(replace(data.tasks[0], **(task or {})),),
                           usage=(replace(data.usage[0], **(usage or {})),))
            return replace(rows, **logs)
        self.read.side_effect = read

    def invoice(self):
        return self.reader(BUDGET, JOB, str(uuid4()))

    def settle(self, state="completed"):
        return self.billing(BUDGET, JOB, state=state, ceiling=CAP)

    def test_exact_join_only_exposes_minimal_charge_and_preserves_precision(self):
        result = self.invoice()
        self.assertIs(type(result), Evidence)
        self.read.assert_called_once_with(BUDGET, JOB, result.challenge)
        self.assertEqual(result.receipt, dict(status="settled", charged_units=81001,
                                              held_units=0, units_per_usd=500_000))
        self.assertEqual(self.settle(), ledger.Settlement(BUDGET.identity, JOB, Decimal("0.162002")))
        self.assertNotEqual(result.challenge, self.read.call_args.args[2])
        self.change(usage=dict(charged_units=120001))
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.settle()

    def test_complete_singletons_required_even_for_identical_rows(self):
        for name in ("tasks", "usage"):
            for copies in (0, 2):
                def repeated(*args):
                    data = sample(*args)
                    return replace(data, **{name: getattr(data, name) * copies})
                self.read.side_effect = repeated
                with self.subTest(name=name, copies=copies), self.assertRaisesRegex(ValueError, "unverified"):
                    self.invoice()
            for flag in (False, 1, None):
                self.change(**{name + "_complete": flag})
                with self.assertRaisesRegex(ValueError, "unverified"):
                    self.invoice()
        for bad in (dict(total_used=81001), None, [dict(charged_units=81001)]):
            self.read.side_effect = [bad]
            with self.assertRaisesRegex(ValueError, "unverified"):
                self.invoice()

    def test_neither_timestamp_nor_equal_amount_identifies_a_task(self):
        now = datetime.now(timezone.utc)
        for source in ("task", "usage"):
            for delta in (dict(intent=replace(BUDGET, request_id=str(uuid4())).identity), dict(challenge=str(uuid4())),
                          dict(task_id="task_other"), dict(key_sha="0"*64), dict(model="other"), dict(group="premium"),
                          dict(account="other"), dict(state="running"), dict(state="failed"),
                          dict(observed_at=now - timedelta(seconds=1)), dict(observed_at=now + timedelta(minutes=2)),
                          dict(observed_at=now.replace(tzinfo=None))):
                self.change(**{source: delta})
                with self.subTest(source=source, field=list(delta)), self.assertRaisesRegex(ValueError, "unverified"):
                    self.invoice()
        old = sample(BUDGET, JOB, str(uuid4()))
        self.read.side_effect = [old]
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.invoice()

    def test_held_or_pending_charges_cannot_release_budget(self):
        for delta in (dict(status="pending"), dict(status="held", charged_units=0), dict(held_units=1)):
            self.change(usage=delta)
            with self.assertRaises(BillingPending):
                self.settle()

    def test_refunds_adjustments_missing_ids_and_ambiguous_amounts_fail_closed(self):
        for delta in (dict(refunded_units=1), dict(adjustment_count=1), dict(refunded_units=False),
                      dict(usage_id=""), dict(usage_id="bill\n"), dict(usage_id=None), dict(status="estimated"),
                      dict(status="refunded"), dict(charged_units=-1), dict(charged_units=True),
                      dict(charged_units=81001.0), dict(held_units=False), dict(held_units=-1),
                      dict(units_per_usd=100), dict(units_per_usd=500000.0), dict(charged_units=None)):
            self.change(usage=delta)
            with self.subTest(field=list(delta)), self.assertRaisesRegex(ValueError, "unverified"):
                self.invoice()

    def test_failed_task_requires_matching_terminal_state_and_explicit_bill(self):
        self.change(task=dict(state="failed"), usage=dict(state="failed", charged_units=0))
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.settle()
        self.assertEqual(self.settle("failed").actual_usd, 0)
        def missing(*args):
            data = sample(*args)
            return replace(data, tasks=(replace(data.tasks[0], state="failed"),), usage=())
        self.read.side_effect = missing
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.settle("failed")

    def test_bad_request_job_or_challenge_fails_before_lookup(self):
        challenge = str(uuid4())
        for request, job, nonce in ((replace(BUDGET, account="default"), JOB, challenge),
                                    (replace(BUDGET, prompt="changed"), JOB, challenge),
                                    (replace(BUDGET, budget_key_sha=None), JOB, challenge),
                                    (replace(BUDGET, scope=replace(BUDGET.scope, revision="v2")), JOB, challenge),
                                    (BUDGET, "../task_other", challenge), (BUDGET, JOB, "invalid")):
            with self.assertRaisesRegex(ValueError, "unverified"):
                self.reader(request, job, nonce)
        self.read.assert_not_called()

    def test_reader_errors_and_record_contents_stay_private(self):
        data = sample(BUDGET, JOB, str(uuid4()))
        for row in (data, *data.tasks, *data.usage):
            self.assertNotIn(JOB, repr(row))
            self.assertNotIn(BUDGET.budget_key_sha, repr(row))
        self.read.side_effect = RuntimeError("private provider log")
        with self.assertRaisesRegex(ValueError, "^Budget task charge unverified$") as err:
            self.invoice()
        self.assertIsNone(err.exception.__context__)
        self.assertIsNone(err.exception.__cause__)
        self.read.assert_called_once()
