"""MCP quote, approval, claim, send, recovery and archive on disposable local fixtures."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import loopling_dispatch
from araclar.loopling_wire import LooplingWire
from araclar.submission_transport import Transports
from araclar.submission_worker import Worker
from araclar.test_take_brioi_budget import install_v3
from araclar.test_take_submission_gate import panel_fixture
from araclar.test_take_submission_review import _pixels, make_fixture
from backend import db, draft_pilot, local, pilot_queue, submission_queue as ledger


class DispatchTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        cls.root = cls.enterClassContext(local.temporary_cluster())
        with db.connect() as conn:
            cls.scope = install_v3(conn)

    def setUp(self):
        self.enterContext(patch("araclar.pilot_review.verify_worker_scope", return_value=None))
        self.limit = self.enterContext(patch("araclar.loopling_dispatch.pilot_limit", return_value=Decimal("0.20")))
        self.request = self.new_take()
        self.events = []
        self.quota = dict(id="mock-key", ink_limit=20, ink_charged=0, ink_reserved=0)
        self.quota_reads = []
        self.clip = "clip_" + str(uuid4())
        self.handle = "ephemeral-synthetic-" + str(uuid4())
        self.issued = datetime.now(timezone.utc)
        self.key = Mock(return_value="lpl_" + "X"*21)
        self.panel = Mock(side_effect=panel_fixture(replace(self.scope, work=self.request.remote_work), active_count=70))
        self.director = Mock(side_effect=lambda request, quote:
                             ledger.Grant(str(uuid4()), quote.identity, quote.usd, quote.expires))
        self.client = LooplingWire(self.key, https=self.connect)
        self.no_rest = Mock(side_effect=AssertionError("no other routes"))
        self.transport = Transports(rest_key=self.no_rest, mcp_call=self.no_rest, https=self.media)
        self.worker = Worker(panel_call=self.panel, quote=self.no_rest, director=self.director,
                             settlement=self.no_rest, transports=self.transport, loopling=self.client)
        self.cents = 20
        self.on_send = None
        self.lose = False

    def new_take(self):
        scope = replace(self.scope, take="T03")
        return ledger.prepare(scope, "loopling", "loopling-pilot", draft_pilot.PROMPT,
                              request_id=str(uuid4()), loopling_mcp=True)

    def tearDown(self):
        self.no_rest.assert_not_called()
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            for table in ("output_receipts", "submission_media"):
                conn.execute(f"DELETE FROM {table} WHERE trial_id IN (SELECT trial_id FROM queue_trials "
                             "WHERE account_alias='loopling-pilot')")
            conn.execute("DELETE FROM queue_trials WHERE account_alias='loopling-pilot'")

    def connect(self, host, *, timeout):
        self.assertEqual(host, "loopling.ai")
        conn = Mock()
        if self.on_send and len(self.events) == 2:
            conn.connect.side_effect = self.on_send
            self.on_send = None
        def reply():
            response = Mock(status=200)
            response.getheader.side_effect = {"Content-Type": "application/json"}.get
            if conn.request.call_args.args == ("GET", "/v1/me"):
                self.quota_reads.append(len(self.events))
                response.read.return_value = json.dumps(dict(
                    object="account", user_id="mock-account", key=self.quota, ink=dict(balance=20))).encode()
                return response
            self.assertEqual(conn.request.call_args.args, ("POST", "/mcp"))
            op = json.loads(conn.request.call_args.kwargs["body"])["params"]
            self.events.append(op)
            data = self.respond(op["name"])
            response.read.return_value = json.dumps(dict(jsonrpc="2.0", id=1,
                                                       result=dict(structuredContent=data))).encode()
            return response
        conn.getresponse.side_effect = reply
        return conn

    def respond(self, name):
        end = (self.issued + timedelta(minutes=20)).isoformat()
        if name == "clip_models":
            return dict(models=[dict(model="kling-4.5", audio="always", seconds=dict(min=3, max=45),
                                     aspect_ratios=["16:9"], rates=[dict(resolution="480p",
                                     usd_per_second=f"${Decimal(self.cents)/500}")])])
        if name == "clip_quote":
            return dict(price_cents=self.cents, price=f"${self.cents/100:.2f}", quote=self.handle,
                        quote_ends_at=end, enough=True, priced_as=dict(model="kling-4.5", duration=5,
                        aspect_ratio="16:9", resolution="480p", generate_audio=True))
        if name == "clip_make":
            if self.lose:
                raise TimeoutError("private")
            return dict(id=self.clip, status="queued", held_cents=self.cents)
        self.assertEqual(name, "clip_get")
        return dict(id=self.clip, status="succeeded", charged_cents=self.cents, duration_s=5,
                    video_url=f"https://media.loopling.ai/{self.clip}.mp4?sig=fixture", video_expires_at=end)

    def media(self, host, *, timeout):
        self.assertEqual(host, "media.loopling.ai")
        conn = Mock()
        data = self.video.read_bytes()
        response = Mock(status=200)
        response.getheader.side_effect = {"Content-Type": "video/mp4", "Content-Length": str(len(data))}.get
        response.read.side_effect = BytesIO(data).read
        conn.getresponse.return_value = response
        self.download = conn
        return conn

    @_pixels
    def test_exact_quote_through_review_and_cumulative_limit(self):
        self.video = self.root / "clip.mp4"
        make_fixture(self.video, corrected=False, variant=3)
        ack = self.worker.step(self.request)
        self.assertEqual(ack["action"], "poll")
        self.assertEqual(self.events[-1]["name"], "clip_make")
        self.assertEqual(self.quota_reads, [0, 2])
        exact = dict(self.events[1]["arguments"], quote=self.handle)
        self.assertEqual(self.events[2]["arguments"], exact)
        check = self.panel.call_args_list[2].args[1]
        self.assertEqual(check["tool"], "clip_make")
        self.assertEqual(check["fingerprint"], ledger.digest(exact))
        self.assertNotIn(self.handle, str(self.panel.call_args_list))
        self.assertEqual(self.worker.submit(self.request), ack)
        self.assertEqual(len(self.events), 3)
        done = self.worker.step(self.request)
        self.assertEqual(self.events[-1], dict(name="clip_get", arguments=dict(id=self.clip, wait_s=0)))
        self.assertEqual(done["state"], "completed")
        self.assertEqual(Decimal(done["actual_usd"]), Decimal("0.20"))
        self.assertEqual(done["action"], "revise")
        self.assertFalse(done["allowed"])
        self.assertTrue(done["requires_director"])
        self.assertNotIn("Authorization", self.download.request.call_args.kwargs["headers"])
        with db.connect() as conn:
            row = ledger.locked(conn, self.request)
            self.assertNotIn(self.handle, str(row))
            self.assertEqual(row["fingerprint"], check["fingerprint"])
            with self.assertRaises(ValueError):
                ledger.locked(conn, replace(self.request, loopling_mcp=False))
        self.handle = "different-quote"
        self.cents = 1
        with self.assertRaisesRegex(ValueError, "Pilot take already used"):
            self.worker.submit(self.new_take())
        self.assertEqual(sum(e["name"] == "clip_make" for e in self.events), 1)

    @_pixels
    def test_settled_clip_reconciles_missing_media_without_resubmitting(self):
        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        with patch.object(self.transport, "download", side_effect=TimeoutError):
            pending = self.worker.step(self.request)
        self.assertEqual(pending["action"], "reconcile_media")
        self.assertEqual(Decimal(pending["actual_usd"]), Decimal("0.20"))
        with patch.object(self.client, "call", side_effect=TimeoutError):
            self.assertEqual(self.worker.step(self.request), pending)
            self.assertEqual(self.worker.submit(self.request), pending)
        self.video = self.root / "recovered.mp4"
        make_fixture(self.video, corrected=False, variant=2)
        self.assertEqual(self.worker.step(self.request)["action"], "revise")
        self.assertEqual(sum(e["name"] == "clip_make" for e in self.events), 1)

    def test_reserved_alias_cannot_bypass_cap_on_another_plan_or_rest(self):
        for plan in (self.scope.plan, "OTHER"):
            scope = replace(self.request.scope, plan=plan)
            for mcp in (False, True):
                if plan != self.scope.plan or not mcp:
                    with self.assertRaises(ValueError):
                        replace(self.request, scope=scope, loopling_mcp=mcp).wire
        self.assertFalse(self.events)

    def test_above_limit_rejected_before_director_or_preflight(self):
        self.cents = 21
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.director.assert_not_called()
        self.panel.assert_called_once_with("film_agency_status", {"work": self.request.remote_work})
        self.assertEqual([e["name"] for e in self.events], ["clip_models", "clip_quote"])

    def test_charged_key_blocks_even_free_quote_and_director_decision(self):
        self.quota["ink_charged"] = 1
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.assertEqual(self.quota_reads, [0])
        self.assertFalse(self.events)
        self.director.assert_not_called()
        self.panel.assert_called_once_with("film_agency_status", {"work": self.request.remote_work})

    def test_new_hold_after_connect_blocks_send_and_stays_on_hold(self):
        self.on_send = lambda: self.quota.update(ink_reserved=1)
        result = self.worker.submit(self.request)
        self.assertEqual(result["action"], "reconcile")
        self.assertEqual(self.worker.step(self.request), result)
        self.assertEqual(self.quota_reads, [0, 2])
        self.assertEqual([item["name"] for item in self.events], ["clip_models", "clip_quote"])

    def test_key_rotated_during_connection_cannot_send(self):
        self.on_send = lambda: setattr(self.key, "return_value", "lpl_" + "Y"*21)
        self.assertEqual(self.worker.submit(self.request)["action"], "reconcile")
        self.assertEqual(self.quota_reads, [0])
        self.assertEqual([item["name"] for item in self.events], ["clip_models", "clip_quote"])

    def test_no_approval_no_send_or_claim(self):
        self.director.side_effect = None
        self.director.return_value = None
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.panel.assert_called_once_with("film_agency_status", {"work": self.request.remote_work})
        with db.connect() as conn:
            self.assertIsNone(ledger.locked(conn, self.request))

    def test_key_change_and_summary_sentinel_are_rejected(self):
        self.handle = "observed"
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.key.return_value = "lpl_" + "Y"*21
        with self.assertRaises(ValueError):
            self.worker.submit(self.request)
        self.assertEqual(len(self.events), 2)
        self.director.assert_not_called()

    def test_limit_rechecked_after_connect(self):
        self.on_send = lambda: setattr(self.limit, "return_value", Decimal("0.19"))
        result = self.worker.submit(self.request)
        self.assertEqual(result["action"], "reconcile")
        self.assertEqual(len(self.events), 2)

    def test_no_retry_on_unknown_ack_or_fallback(self):
        self.lose = True
        result = self.worker.submit(self.request)
        self.assertEqual(result["action"], "reconcile")
        self.assertEqual(self.worker.step(self.request), result)
        self.assertEqual(len(self.events), 3)
        self.worker.loopling = None
        with self.assertRaises(ValueError):
            self.worker.submit(self.new_take())
        self.assertEqual(len(self.events), 3)

    def test_pending_charge_counts_across_accounts_and_transports(self):
        from backend.tests.test_submission_queue import approval

        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        other = replace(self.new_take(), account="separate-rest", loopling_mcp=False)
        gate = Mock()
        gate.check.return_value = None
        with self.assertRaisesRegex(ValueError, "Different pilot take or route"):
            ledger.claim(*approval(other), gate, ceiling=self.limit)
        gate.check.assert_not_called()

    def test_single_clip_handle_cannot_be_reused_even_with_headroom(self):
        self.cents = 5
        self.assertEqual(self.worker.step(self.request)["action"], "poll")
        with self.assertRaisesRegex(ValueError, "Pilot take already used"):
            self.worker.step(self.new_take())
        self.assertEqual(sum(e["name"] == "clip_make" for e in self.events), 1)

    def test_handle_and_account_substitution(self):
        offer = loopling_dispatch.prepare(self.request, self.client, Decimal("0.20"))
        self.assertNotIn(self.handle, repr(offer))
        with self.assertRaises(ValueError):
            replace(offer, handle="another").payload(self.request)
        with self.assertRaises(ValueError):
            offer.payload(replace(self.request, account="playground"))
        with self.assertRaises(ValueError):
            offer.payload(replace(self.request, loopling_mcp=False))
