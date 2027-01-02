"""Offline wire contract. Every credential, quote, job and server here is synthetic."""
from decimal import Decimal
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from araclar.loopling_wire import LooplingWire
from backend import draft_pilot, provider_http


class WireTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.settings = draft_pilot.build_pilot()["variants"][2]["request"]["payload"]
        self.make = dict(self.settings, quote="synthetic-opaque-handle")
        self.get = dict(id="clip_abc123", wait_s=0)
        self.before = Mock(return_value=None)
        self.key = Mock(return_value="lpl_" + "X" * 25)
        self.https = Mock()
        self.conn = self.https.return_value
        self.reply = self.conn.getresponse.return_value
        self.reply.status = 200
        self.headers = {"Content-Type": "application/json; charset=UTF-8"}
        self.reply.getheader.side_effect = self.headers.get
        self.data = {"id": self.get["id"], "status": "queued", "held_cents": 20}
        self.reply.read.return_value = self.rpc(dict(structuredContent=self.data))
        self.client = LooplingWire(self.key, https=self.https)

    def rpc(self, result, **kw):
        return json.dumps(dict({"result": result, "jsonrpc": "2.0", "id": 1}, **kw)).encode()

    def submit(self):
        return self.client.call("fixture", "clip_make", self.make, before_send=self.before)

    def quota(self, **changes):
        key = dict(id="mock-key", prefix=self.key.return_value[:12], ink_limit=20, ink_charged=0, ink_reserved=0)
        data = dict(object="account", user_id="mock-user", key=key, ink=dict(balance=20))
        data.update(changes)
        return data

    def check(self):
        return self.client.verify_quota("loopling-pilot", Decimal("0.20"))

    def test_quota_is_uncached_same_key_get_with_no_raw_return(self):
        self.reply.read.return_value = json.dumps(self.quota()).encode()
        self.assertIsNone(self.check())
        self.assertIsNone(self.check())
        self.assertEqual(self.conn.request.call_count, 2)
        self.assertEqual(self.conn.close.call_count, 2)
        for call in self.conn.request.call_args_list:
            self.assertEqual(call.args, ("GET", "/v1/me"))
            self.assertNotIn("body", call.kwargs)
            headers = call.kwargs["headers"]
            self.assertEqual(headers["Authorization"], "Bearer " + self.key.return_value)
            self.assertIn("no-cache", headers["Cache-Control"])
        for changed in (self.quota(user_id="different"), self.quota(key=dict(self.quota()["key"], id="other"))):
            self.reply.read.return_value = json.dumps(changed).encode()
            with self.assertRaisesRegex(ValueError, "^quota_unverified$"):
                self.check()
        self.key.return_value = "lpl_" + "Z"*22
        with self.assertRaises(ValueError):
            self.client.call("loopling-pilot", "clip_models", {})
        self.assertEqual(self.conn.request.call_count, 4)

    def test_quota_rejects_incomplete_ambiguous_or_unavailable_account(self):
        row = self.quota()["key"]
        invalid = [self.quota(user_id=""), self.quota(error="private"), self.quota(success=False),
                   self.quota(object="wallet"), self.quota(ink={}), self.quota(key={})]
        for field in ("ink_limit", "ink_reserved", "ink_charged"):
            for value in (None, 1, -1, False, float(row[field]), str(row[field])):
                invalid.append(self.quota(key=dict(row, **{field: value})))
        for changes in (dict(prefix="unexpected"), dict(id=""), dict(ink_limit=21), dict(ink_limit=19)):
            invalid.append(self.quota(key=dict(row, **changes)))
        for value in (True, -1, 19, 20.0, "21", None):
            invalid.append(self.quota(ink=dict(balance=value)))
        for data in invalid:
            self.reply.read.return_value = json.dumps(data).encode()
            with self.assertRaisesRegex(ValueError, "^quota_unverified$") as error:
                self.check()
            self.assertIsNone(error.exception.__context__)
        raw = json.dumps(self.quota()).encode()
        self.reply.read.return_value = raw.replace(b'"ink_limit": 20', b'"ink_limit": 21,"ink_limit": 20')
        with self.assertRaises(ValueError):
            self.check()
        self.reply.read.return_value = raw
        self.headers["Content-Type"] = "text/event-stream"
        with self.assertRaises(ValueError):
            self.check()
        self.headers["Content-Type"] = "application/json"
        self.reply.status = 302
        with self.assertRaises(ValueError):
            self.check()

    def test_reject_wrong_quota_scope_before_reading_key(self):
        with self.assertRaises(ValueError):
            self.client.verify_quota("playground", Decimal("0.20"))
        for limit in (None, True, 0.2, "0.20", Decimal("-1"), Decimal("NaN"), Decimal("0.201"), Decimal(0)):
            with self.assertRaises(ValueError):
                self.client.verify_quota("loopling-pilot", limit)
        self.key.assert_not_called()
        self.https.assert_not_called()

    def test_one_fixed_endpoint_and_dispatch_check_after_connect(self):
        log = []
        self.conn.connect.side_effect = lambda: log.append("connected")
        self.before.side_effect = lambda: log.append("checked")
        self.conn.request.side_effect = lambda *a, **kw: log.append("requested")
        self.assertEqual(self.submit(), self.data)
        self.assertEqual(log, ["connected", "checked", "requested"])
        self.key.assert_called_once_with("fixture")
        self.https.assert_called_once_with("loopling.ai", timeout=30)
        self.conn.set_debuglevel.assert_called_once_with(0)
        self.conn.close.assert_called_once()
        call = self.conn.request.call_args
        self.assertEqual(call.args, ("POST", "/mcp"))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + self.key.return_value)
        self.assertEqual(json.loads(call.kwargs["body"]), dict(jsonrpc="2.0", id=1, method="tools/call",
                                                               params=dict(name="clip_make", arguments=self.make)))

    def test_models_quote_and_lookup_never_dispatch(self):
        self.headers["Content-Type"] = "text/event-stream"
        result = dict(content=[dict(type="text", text=json.dumps(self.data))])
        self.reply.read.return_value = b": keepalive\r\nevent: message\r\ndata: " + self.rpc(result) + b"\r\n\r\n"
        for tool, args in (("clip_models", {}), ("clip_quote", self.settings), ("clip_get", self.get)):
            self.https.reset_mock()
            self.assertEqual(self.client.call("fixture", tool, args), self.data)
            self.conn.request.assert_called_once()
            body = json.loads(self.conn.request.call_args.kwargs["body"])
            self.assertEqual(body["params"], dict(name=tool, arguments=args))
        self.before.assert_not_called()

    def test_wrong_account_tool_settings_or_handle_denied_before_key_access(self):
        bad = [("invalid/path", "clip_get", self.get, None), ("fixture", "other", {}, None),
               ("fixture", "clip_make", self.make, None), ("fixture", "clip_quote", self.make, None),
               ("fixture", "clip_quote", dict(self.settings, duration=5.), None),
               ("fixture", "clip_models", {"other": True}, None),
               ("fixture", "clip_get", dict(self.get, id="../abc"), None),
               ("fixture", "clip_get", dict(self.get, wait_s=False), None),
               ("fixture", "clip_get", self.get, self.before)]
        for changes in (dict(prompt="private"), dict(resolution="720p"), dict(model="other"), dict(count=True)):
            bad.append(("fixture", "clip_make", dict(self.make, **changes), self.before))
        for handle in ("", "observed", None, "x"*201, "bad\r\n", " ", " bad"):
            bad.append(("fixture", "clip_make", dict(self.make, quote=handle), self.before))
        for account, name, args, callback in bad:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.client.call(account, name, args, before_send=callback)
        self.key.assert_not_called()
        self.https.assert_not_called()
        self.before.assert_not_called()

    def test_failed_key_or_preflight_never_sends(self):
        for key in (None, "lpl_bad", "x"*24, "lpl_"+"x"*25+"\n"):
            self.key.return_value = key
            with self.assertRaises(ValueError):
                self.submit()
        self.https.assert_not_called()
        self.key.return_value = "lpl_" + "x"*25
        self.before.return_value = False
        with self.assertRaises(ValueError):
            self.submit()
        self.before.side_effect = RuntimeError("sensitive information")
        with self.assertRaises(ValueError):
            self.submit()
        self.assertEqual(self.conn.close.call_count, 2)
        self.conn.request.assert_not_called()

    def test_failed_reads_are_opaque_and_not_retried(self):
        for status in (201, 302, 307, 401, 402, 429, 503):
            self.https.reset_mock()
            self.reply.status = status
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                self.submit()
            self.conn.request.assert_called_once()
            self.reply.read.assert_not_called()
            self.conn.close.assert_called_once()
        self.https.reset_mock()
        self.conn.getresponse.side_effect = TimeoutError("private")
        with self.assertRaisesRegex(ValueError, "^transport_uncertain$") as error:
            self.submit()
        self.assertIsNone(error.exception.__context__)
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()

    def test_reject_ambiguous_rpc_envelopes_and_mcp_errors(self):
        text = dict(type="text", text='{"held_cents":1}')
        content = dict(content=[text])
        for raw in (self.rpc(content, id=2), self.rpc(content, id=True), self.rpc(content, jsonrpc="1.0"),
                    self.rpc(content, error="private"), self.rpc(dict(content, isError=True)),
                    self.rpc(dict(content, error="private")), self.rpc(dict(structuredContent=dict(error="blocked"))),
                    self.rpc(dict(content=[text, text])), self.rpc(dict(content=[dict(text, type="image")])),
                    self.rpc(dict(content, structuredContent=dict(held_cents=True))),
                    self.rpc(dict(content=[dict(text, text='{"held_cents":1,"held_cents":2}')])),
                    self.rpc(content).replace(b'"id": 1', b'"id": 1, "id": 1'), b'[]', b'\xff'):
            self.reply.read.return_value = raw
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.submit()
        self.reply.read.return_value = self.rpc(dict(content, structuredContent=dict(held_cents=1)))
        self.assertEqual(self.submit(), {"held_cents": 1})

    def test_refuse_ambiguous_events_and_oversized_or_truncated_documents(self):
        raw = self.rpc(dict(structuredContent=self.data))
        self.headers["Content-Type"] = "text/event-stream"
        event = b"data:" + raw + b"\n\n"
        for malformed in (event+event, b"event: error\n"+event, b"retry:100\n"+event, b"data: []"):
            self.reply.read.return_value = malformed
            with self.assertRaises(ValueError):
                self.submit()
        for headers in ({"Content-Type": "text/html"}, {"Content-Length": str(len(raw)+1)},
                        {"Content-Encoding": "gzip"}, {"Transfer-Encoding": "chunked", "Content-Length": "8"}):
            self.headers.clear()
            self.headers.update({"Content-Type": "application/json"} | headers)
            self.reply.read.return_value = raw
            with self.assertRaises(ValueError):
                self.submit()
        self.headers.clear()
        self.headers["Content-Type"] = "application/json"
        self.reply.read.return_value = b" "*provider_http.MAX_BYTES + raw
        with self.assertRaises(ValueError):
            self.submit()
        self.reply.read.assert_called_with(provider_http.MAX_BYTES + 1)
