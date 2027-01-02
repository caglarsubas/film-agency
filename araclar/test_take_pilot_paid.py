"""Synthetic host bindings. No keychain, local archives, live services or queue writes."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import brioi_budget
from araclar.pilot_paid import PaidBindings
from araclar.test_take_submission_transport import BUDGET, CAP, QUOTA


class PaidTests(TestCase):
    def setUp(self):
        self.network = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.a = Mock(return_value="sk-" + "A" * 24)
        self.b = Mock(return_value="lpl_" + "B" * 24)
        self.terms = Mock()
        self.mcp = Mock()
        self.https = Mock()
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.getheader.side_effect = {"Content-Type": "application/json"}.get
        self.bindings = PaidBindings(brioi_key=self.a, loopling_key=self.b, budget_read=self.terms,
                                     mcp_call=self.mcp, https=self.https)
        self.brioi = replace(BUDGET, budget_key_sha=sha256(self.a.return_value.encode()).hexdigest())
        self.loopling = replace(BUDGET, scope=replace(BUDGET.scope, take="T03"),
                                provider="loopling", account="loopling-pilot", budget_key_sha=None,
                                loopling_mcp=True)

    def tearDown(self):
        self.network.assert_not_called()
        self.mcp.assert_not_called()

    def test_no_ambient_or_generic_accounts(self):
        for request in (self.brioi, self.loopling):
            for delta in (dict(prompt="replacement"), dict(account="default"),
                          dict(scope=replace(request.scope, attempt=2)), dict(loopling_mcp=not request.loopling_mcp)):
                with self.subTest(delta=list(delta)), self.assertRaises(ValueError):
                    self.bindings.verify(replace(request, **delta))
        transport = self.bindings.transports
        for req in (self.loopling, replace(self.brioi, account="other"), replace(self.brioi, prompt="other")):
            with self.assertRaises(ValueError):
                # Supply an otherwise valid generic REST payload.
                payload = self.loopling.payload if req.provider == "loopling" else self.brioi.payload
                if req.prompt == "other":
                    payload = payload.replace(self.brioi.prompt.encode(), b"other")
                transport.submit(req.provider, req.account, payload, "trial", before_send=lambda: None,
                                 budget_key_sha=req.budget_key_sha)
        with self.assertRaises(ValueError):
            self.bindings.loopling.call("other", "clip_models", {})
        with self.assertRaises(ValueError):
            transport.poll("loopling", self.loopling.account, "vgen_sample")
        self.a.assert_not_called()
        self.b.assert_not_called()
        self.https.assert_not_called()
        self.terms.assert_not_called()

    def test_pins_only_the_selected_loader_and_rejects_rotation(self):
        self.assertEqual(self.bindings.brioi_key_sha(), self.brioi.budget_key_sha)
        self.a.assert_called_once_with()
        self.b.assert_not_called()
        self.bindings.verify(self.loopling)
        self.b.assert_called_once_with()
        self.a.return_value = "sk-" + "C" * 24
        self.b.return_value = "lpl_" + "D" * 24
        with self.assertRaises(ValueError):
            self.bindings.brioi_key_sha()
        with self.assertRaises(ValueError):
            self.bindings.verify(self.loopling)
        self.https.assert_not_called()
        self.terms.assert_not_called()

    def test_private_errors_and_invalid_loader_results_are_closed(self):
        for req, loader, other in ((self.brioi, self.a, self.b.return_value),
                                   (self.loopling, self.b, self.a.return_value)):
            for value in (other, loader.return_value + "\n", "", b"bytes", None, RuntimeError("private value")):
                loader.side_effect = [value]
                with self.assertRaisesRegex(ValueError, "Pilot credential unavailable") as err:
                    self.bindings.verify(req)
                self.assertIsNone(err.exception.__context__)
                self.assertIsNone(err.exception.__cause__)
        self.https.assert_not_called()

    def test_brioi_budget_challenge_intent_and_key_are_bound(self):
        now = datetime.now(timezone.utc)
        challenge = str(uuid4())
        row = brioi_budget.Observation(challenge, self.brioi.identity, self.brioi.budget_key_sha,
                                       now, now + timedelta(minutes=1), "custom", ("HappyWan | Budget",),
                                       True, CAP, CAP, Decimal("0.08"), Decimal("0.5"), Decimal("0.20"))
        self.terms.return_value = row
        self.assertIs(self.bindings.budget_check(self.brioi, challenge), row)
        self.terms.assert_called_once_with(self.brioi, challenge)
        for bad in (None, dict(allowed=True), replace(row, challenge=str(uuid4())), replace(row, intent="stale"),
                    replace(row, key_sha="changed"), RuntimeError("private")):
            self.terms.side_effect = [bad]
            with self.assertRaisesRegex(ValueError, "No matching Budget observation") as err:
                self.bindings.budget_check(self.brioi, challenge)
            self.assertIsNone(err.exception.__context__)
        self.terms.reset_mock()
        with self.assertRaises(ValueError):
            self.bindings.budget_check(self.loopling, challenge)
        with self.assertRaises(ValueError):
            self.bindings.budget_check(replace(self.brioi, budget_key_sha="a" * 64), challenge)
        self.terms.assert_not_called()
        self.b.assert_not_called()
        self.https.assert_not_called()

    def test_worker_quota_calls_use_only_the_pinned_routes(self):
        self.response.read.return_value = json.dumps(QUOTA).encode()
        self.bindings.transports.verify_budget_quota(self.brioi, CAP)
        self.https.assert_called_once_with("vip.brioi.com", timeout=30)
        self.assertEqual(self.conn.request.call_args.args, ("GET", "/api/usage/token/"))
        self.assertEqual(self.conn.request.call_args.kwargs["headers"]["Authorization"], "Bearer " + self.a.return_value)
        self.b.assert_not_called()
        self.https.reset_mock()
        key = dict(id="synthetic", ink_limit=24, ink_charged=0, ink_reserved=0)
        self.response.read.return_value = json.dumps(dict(object="account", user_id="fixture", key=key,
                                                         ink=dict(balance=24))).encode()
        self.bindings.loopling.verify_quota(self.loopling.account, CAP)
        self.https.assert_called_once_with("loopling.ai", timeout=10)
        self.assertEqual(self.conn.request.call_args.args, ("GET", "/v1/me"))
        self.assertEqual(self.conn.request.call_args.kwargs["headers"]["Authorization"], "Bearer " + self.b.return_value)
        self.a.assert_called_once_with()
        self.b.assert_called_once_with()

    def test_before_send_is_still_mandatory_on_both_paid_routes(self):
        transport = self.bindings.transports
        reject = Mock(return_value=False)
        with self.assertRaises(ValueError):
            transport.submit("brioi", self.brioi.account, self.brioi.payload, "trial",
                             before_send=reject, budget_key_sha=self.brioi.budget_key_sha)
        reject.assert_called_once_with()
        with self.assertRaises(ValueError):
            self.bindings.loopling.call(self.loopling.account, "clip_make",
                                        dict(self.loopling.wire["payload"], quote="test"), before_send=reject)
        self.assertEqual(reject.call_count, 2)
        self.conn.request.assert_not_called()
