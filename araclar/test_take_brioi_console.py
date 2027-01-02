"""Trusted local operator protocol and independent pinned reads, all synthetic."""
from decimal import Decimal
import os
from threading import Thread
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from araclar.brioi_console import BrioiConsole
from araclar.pilot_host import PilotHost
from araclar.submission_transport import Transports
from araclar.test_take_submission_transport import BUDGET, CAP

JOB = "task_example"


def console_reply(query, *, units=81001):
    row = dict(query, authenticated=True, key_verified=True, account=BUDGET.account)
    if query["operation"] == "lookup":
        entry = dict(task_id=query["task_id"], group="HappyWan | Budget", model="happywan", state="completed")
        if query["view"] == "usage":
            entry.update(usage_id="fixture-1", status="settled", charged_units=units, held_units=0,
                         refunded_units=0, adjustment_count=0, units_per_usd=500_000)
        row.update(entries=[entry], complete=True, total=1)
    return row


class ConsoleTests(TestCase):
    def setUp(self):
        self.net = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.db = self.enterContext(patch("backend.db.connect", side_effect=AssertionError("offline")))
        self.secret = self.enterContext(patch("araclar.pilot_host.MacPilotAccounts"))
        self.read = Mock(side_effect=console_reply)
        self.console = BrioiConsole(self.read)
        self.director = Mock()
        self.options = dict(panel_call=Mock(), higgsfield_call=Mock(), director=self.director)
        self.worker = PilotHost.mac(**self.options, brioi_console=self.console)._worker
        self.transport = self.worker.transports
        self.assertIsInstance(self.transport, Transports)
        self.task = dict(id=JOB, model="happywan", status="completed",
                         metadata=dict(url="https://vip.brioi.com/v1/videos/" + JOB + "/content"))
        self.poll = self.enterContext(patch.object(self.transport, "poll", return_value=self.task))
        self.usage = self.enterContext(patch.object(self.transport, "verify_budget_usage", return_value=None))

    def tearDown(self):
        self.net.assert_not_called()
        self.db.assert_not_called()
        self.assertFalse(self.secret.return_value.mock_calls)
        self.options["panel_call"].assert_not_called()
        self.options["higgsfield_call"].assert_not_called()

    def settle(self):
        return self.worker.settlement(BUDGET, JOB, state="completed", ceiling=CAP)

    def test_check_both_views_before_decision_without_exposing_job_or_key(self):
        self.worker.director(BUDGET, "example")
        self.director.assert_called_once_with(BUDGET, "example")
        queries = [r.args[0] for r in self.read.call_args_list]
        self.assertEqual([q["view"] for q in queries], ["task", "usage"])
        for q in queries:
            self.assertEqual(q.keys(), {"view", "operation", "challenge"})
            self.assertEqual(q["operation"], "access")
        self.assertNotEqual(queries[0]["challenge"], queries[1]["challenge"])
        self.poll.assert_not_called()
        self.usage.assert_not_called()

    def test_unknown_or_ambiguous_log_client_stops_before_director(self):
        for value in (dict(brioi_console=Mock()), dict(brioi_console=self.console, brioi_read=Mock())):
            with self.assertRaises(ValueError):
                PilotHost.mac(**self.options, **value)
        for key, bad in (("key_verified", 1), ("authenticated", False), ("account", "other"),
                         ("challenge", "old"), ("untrusted", "private")):
            def read(q):
                return dict(console_reply(q), **({key: bad} if q["view"] == "usage" else {}))
            self.read.side_effect = read
            with self.assertRaisesRegex(ValueError, "^Budget log access unverified$"):
                self.worker.director(BUDGET, "example")
        self.director.assert_not_called()

    def test_three_sources_must_agree_and_no_secret_crosses_local_pipe(self):
        self.assertEqual(self.settle().actual_usd, Decimal("0.162002"))
        self.poll.assert_called_once_with("brioi", BUDGET.account, JOB, budget_key_sha=BUDGET.budget_key_sha)
        self.usage.assert_called_once_with(BUDGET, CAP, Decimal("0.162002"))
        queries = [r.args[0] for r in self.read.call_args_list]
        self.assertEqual([q["view"] for q in queries], ["task", "usage"])
        self.assertEqual(queries[0]["challenge"], queries[1]["challenge"])
        for q in queries:
            self.assertEqual(q.keys(), {"view", "operation", "challenge", "task_id"})
            self.assertEqual((q["operation"], q["task_id"]), ("lookup", JOB))
        self.director.assert_not_called()

    def test_missing_ambiguous_or_forged_bills_never_fall_back_to_totals(self):
        for delta in ({"entries": []}, {"complete": 1}, {"total": True}, {"total": 2}, {"key_verified": False},
                      {"challenge": "old"}, {"entries": [{"cost": 0}]}, {"error": "private"}):
            def read(q):
                return dict(console_reply(q), **(delta if q["view"] == "usage" else {}))
            self.read.side_effect = read
            with self.assertRaisesRegex(ValueError, "^Pilot charge unverified$"):
                self.settle()
        for delta in ({"task_id": "other"}, {"adjustment_count": 1}, {"charged_units": 120001},
                      {"group": "other"}, {"status": "held"}, {"charged_units": True}):
            def read(q):
                data = console_reply(q)
                if q["view"] == "usage":
                    data["entries"][0].update(delta)
                return data
            self.read.side_effect = read
            with self.assertRaises(ValueError):
                self.settle()
        self.poll.assert_not_called()
        self.usage.assert_not_called()

    def test_corroboration_rejects_stale_job_or_counter_mismatch(self):
        for change in (dict(id="task_other"), dict(model=None), dict(status="failed"), dict(status="queued"),
                       dict(group="Premium"), dict(request={"prompt": "other", "model": "happywan"})):
            self.poll.return_value = dict(self.task, **change)
            with self.assertRaises(ValueError):
                self.settle()
        self.usage.assert_not_called()
        self.poll.return_value = self.task
        self.usage.side_effect = RuntimeError("private")
        with self.assertRaisesRegex(ValueError, "^Pilot charge unverified$") as err:
            self.settle()
        self.assertIsNone(err.exception.__context__)
        self.usage.assert_called_once()

    def test_private_pipe_is_bounded_non_replayable_and_duplicate_safe(self):
        def access(transform):
            src, out = os.pipe()
            inp, dst = os.pipe()
            with os.fdopen(src, "rb") as source, os.fdopen(dst, "wb") as sink, \
                    os.fdopen(inp, "rb") as requests, os.fdopen(out, "wb", buffering=0) as replies:
                def operator():
                    for i in range(2):
                        line = requests.readline(513)
                        if not line:
                            return
                        response = json.dumps(console_reply(json.loads(line))).encode() + b"\n"
                        replies.write(transform(response))
                        if transform(response) != response:
                            return
                thread = Thread(target=operator, daemon=True)
                thread.start()
                try:
                    BrioiConsole.pipe(source, sink).check_access()
                finally:
                    sink.close()
                    thread.join(1)
        access(lambda value: value)
        for change in (lambda value: b"{}\n", lambda value: b" " * 8192 + b"\n",
                       lambda value: value.replace(b"{", b'{"authenticated":true,'),
                       lambda value: value.replace(b'"challenge": "', b'"challenge": "old'),
                       lambda value: value + b"{}\n"):
            with self.assertRaisesRegex(ValueError, "^Budget log access unverified$"):
                access(change)

    def test_partial_or_stalled_console_has_a_deadline(self):
        source, sink = Mock(), Mock()
        source.fileno.return_value = 40
        sink.fileno.return_value = 41
        with patch("araclar.brioi_console.select", side_effect=[([], [41], []), ([40], [], []), ([], [], [])]), \
                patch("araclar.brioi_console.os.write", side_effect=lambda _, b: len(b)), \
                patch("araclar.brioi_console.os.read", return_value=b"{") as read, \
                self.assertRaisesRegex(ValueError, "^Budget log access unverified$"):
            BrioiConsole.pipe(source, sink).check_access()
        read.assert_called_once()
