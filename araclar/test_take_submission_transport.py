"""Synthetic transport contracts. Every external boundary is a test double."""
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from araclar.submission_transport import Transports, archive
from backend import draft_pilot, provider_http


ACCOUNT = "sample-1"
REPLAY = "7d8cd1e2-3882-403e-a627-10e9f22be431"
REST = (("brioi", "vip.brioi.com", "/v1/videos", "task_sample"),
        ("loopling", "loopling.ai", "/v1/video/generations", "vgen_sample"))
BODIES = {v["provider"]: v["request"]["payload"] for v in draft_pilot.build_pilot()["variants"]}


class TransportTests(TestCase):
    def setUp(self):
        self.https = Mock()
        self.conn = self.https.return_value
        self.reply = self.conn.getresponse.return_value
        self.reply.status = 200
        self.headers = {"Content-Type": "application/json; charset=utf-8"}
        self.reply.getheader.side_effect = self.headers.get
        self.key = Mock(return_value="synthetic")
        self.mcp = Mock()
        self.before_send = Mock(return_value=None)
        self.service = Transports(rest_key=self.key, mcp_call=self.mcp, https=self.https)

    def submit(self, provider, replay=REPLAY):
        return self.service.submit(provider, ACCOUNT, draft_pilot.request_bytes(BODIES[provider]), replay,
                                   before_send=self.before_send)

    def test_send_check_is_required_and_keyword_only(self):
        args = ("brioi", ACCOUNT, draft_pilot.request_bytes(BODIES["brioi"]), REPLAY)
        with self.assertRaises(TypeError):
            self.service.submit(*args)
        with self.assertRaises(TypeError):
            self.service.submit(*args, self.before_send)
        with self.assertRaises(ValueError):
            self.service.submit(*args, before_send=None)
        self.assert_no_calls()

    def test_expiry_during_key_lookup_or_tls_prevents_post(self):
        for provider, expires in [("brioi", "key"), ("loopling", "connect")]:
            steps = []
            self.https.reset_mock()
            self.key.side_effect = lambda *a: steps.append("key") or "synthetic"
            self.conn.connect.side_effect = lambda: steps.append("connect")

            def verify():
                steps.append("check")
                if expires in steps:
                    raise ValueError("private denial")
            self.before_send.side_effect = verify
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$") as err:
                self.submit(provider)
            self.assertIsNone(err.exception.__context__)
            self.assertEqual(steps, ["key", "connect", "check"])
            self.conn.request.assert_not_called()
            self.conn.getresponse.assert_not_called()
            self.conn.close.assert_called_once()
        self.mcp.assert_not_called()

    def test_expired_or_ambiguous_decision_stops_every_route(self):
        for provider in BODIES:
            for refusal in [False, True, {"allowed": False}, ValueError("private denial")]:
                self.before_send.reset_mock()
                self.before_send.side_effect = [refusal]
                with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                    self.submit(provider)
                self.before_send.assert_called_once_with()
                self.mcp.assert_not_called()
                self.conn.request.assert_not_called()

    def test_rest_exact_pinned_posts_and_payload_free_lookups(self):
        for provider, host, endpoint, job in REST:
            for operation, status in [("POST", 201), ("POST", 202), ("GET", 200)]:
                self.https.reset_mock()
                self.key.reset_mock()
                self.before_send.reset_mock()
                self.reply.status = status
                self.reply.read.return_value = json.dumps(dict(id=job, status="queued", value=.07)).encode()
                if operation == "POST":
                    result = self.submit(provider)
                    path = endpoint
                else:
                    result = self.service.poll(provider, ACCOUNT, job)
                    path = endpoint + "/" + job
                self.assertEqual(result, dict(id=job, status="queued", value=Decimal(".07")))
                self.key.assert_called_once_with(provider, ACCOUNT)
                self.https.assert_called_once_with(host, timeout=30)
                self.conn.request.assert_called_once()
                self.conn.close.assert_called_once()
                self.conn.set_debuglevel.assert_called_once_with(0)
                self.reply.read.assert_called_once_with(provider_http.MAX_BYTES + 1)
                call = self.conn.request.call_args
                self.assertEqual(call.args, (operation, path))
                headers = call.kwargs["headers"]
                self.assertEqual(headers["Authorization"], "Bearer synthetic")
                if operation == "POST":
                    self.before_send.assert_called_once_with()
                    self.conn.connect.assert_called_once_with()
                    self.assertEqual(call.kwargs["body"], draft_pilot.request_bytes(BODIES[provider]))
                    self.assertEqual(headers["Content-Type"], "application/json")
                else:
                    self.before_send.assert_not_called()
                    self.assertIsNone(call.kwargs["body"])
                    self.assertNotIn("Content-Type", headers)
                if provider == "loopling" and operation == "POST":
                    self.assertEqual(headers["Idempotency-Key"], REPLAY)
                else:
                    self.assertNotIn("Idempotency-Key", headers)
        self.mcp.assert_not_called()

    def test_connected_mcp_receives_one_unlimited_request_or_one_immediate_job_lookup(self):
        result = dict(results=[dict(id="one-1", status="queued")])
        self.mcp.return_value = dict(structuredContent=result, isError=False)
        self.assertEqual(self.submit("higgsfield"), result)
        self.mcp.assert_called_once_with(ACCOUNT, "generate_video", BODIES["higgsfield"])
        self.mcp.reset_mock()
        self.mcp.return_value = dict(jobs=[dict(job_id="one-1", status="pending")])
        self.assertEqual(self.service.poll("higgsfield", ACCOUNT, "one-1"), self.mcp.return_value)
        self.before_send.assert_called_once_with()
        self.mcp.assert_called_once_with(ACCOUNT, "jobs_wait",
                                         dict(jobs=[dict(index=0, job_id="one-1")], timeout_seconds=0))
        self.https.assert_not_called()
        self.key.assert_not_called()

    def test_preflight_bytes_must_be_canonical_and_match_the_route(self):
        for provider, data in BODIES.items():
            payload = draft_pilot.request_bytes(data)
            altered = [dict(duration=5.), dict(resolution="720p"), dict(aspect_ratio="9:16"),
                       dict(model="different"), dict(prompt=" "), dict(reference="file.mp4")]
            if provider == "higgsfield":
                altered += [dict(use_unlim=False), dict(use_credits=0), dict(continue_usage_limit=True),
                            dict(count=True), dict(count=2)]
            for change in altered:
                wrong = {"params": data["params"] | change} if provider == "higgsfield" else data | change
                with self.subTest(provider=provider, change=change), self.assertRaises(ValueError):
                    self.service.submit(provider, ACCOUNT, draft_pilot.request_bytes(wrong), REPLAY, before_send=self.before_send)
            for malformed in (b"[]", b'{"a":1,"a":2}', b'{"number":NaN}', b"\xff", b" " + payload,
                              payload + b"\n", payload.decode(), payload * 1000, None):
                with self.assertRaises(ValueError):
                    self.service.submit(provider, ACCOUNT, malformed, REPLAY, before_send=self.before_send)
        with self.assertRaises(ValueError):
            self.service.submit("brioi", ACCOUNT, draft_pilot.request_bytes(BODIES["loopling"]), REPLAY, before_send=self.before_send)
        self.assert_no_calls()

    def test_paths_job_ids_and_loopling_replay_key_are_bounded_before_key_access(self):
        for provider, job in [("other", "task_ok"), ("brioi", "vgen_wrong"), ("loopling", "task_wrong"),
                              ("higgsfield", "1?token=2"), ("loopling", "vgen_a/../b"), ("brioi", "task_x\r\nY"),
                              ("higgsfield", "x"*129), ("higgsfield", None)]:
            with self.assertRaises(ValueError):
                self.service.poll(provider, ACCOUNT, job)
        for value in (None, "", "x\r\ny", "a b", "../account", "x"*129):
            with self.assertRaises(ValueError):
                self.submit("loopling", value)
            with self.assertRaises(ValueError):
                self.service.poll("brioi", value, "task_ok")
        with self.assertRaises(ValueError):
            self.service.submit("other", ACCOUNT, b"{}", REPLAY, before_send=self.before_send)
        self.assert_no_calls()

    def assert_no_calls(self):
        self.before_send.assert_not_called()
        self.key.assert_not_called()
        self.mcp.assert_not_called()
        self.https.assert_not_called()

    def test_no_redirect_or_retry_or_error_body_and_always_close(self):
        for code in (204, 301, 302, 307, 308, 401, 403, 429, 500, 503):
            self.https.reset_mock()
            self.reply.status = code
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                self.submit("loopling")
            self.conn.request.assert_called_once()
            self.reply.read.assert_not_called()
            self.conn.close.assert_called_once()
        self.conn.getresponse.side_effect = TimeoutError("sensitive URL")
        self.https.reset_mock()
        with self.assertRaisesRegex(ValueError, "^transport_uncertain$") as err:
            self.submit("brioi")
        self.assertIsNone(err.exception.__context__)
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()
        self.mcp.assert_not_called()

    def test_invalid_keys_and_bridge_errors_are_opaque(self):
        for key in ("a b", "line\nbreak", "", None, "x"*4097):
            self.key.return_value = key
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                self.submit("brioi")
        self.key.side_effect = RuntimeError("synthetic credential")
        self.mcp.side_effect = RuntimeError("private prompt")
        for provider in ("loopling", "higgsfield"):
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$") as err:
                self.submit(provider)
            self.assertIsNone(err.exception.__context__)
        self.mcp.assert_called_once()
        self.https.assert_not_called()

    def test_malformed_or_unbounded_response_is_inconclusive(self):
        for raw in (b'{"a":1,"a":2}', b"null", b'{"n":Infinity}', b"\xff", b" "*provider_http.MAX_BYTES + b"{}"):
            self.reply.read.return_value = raw
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                self.service.poll("loopling", ACCOUNT, "vgen_x")
        self.reply.read.return_value = b"{}"
        for extra in ({"Content-Type": "text/html"}, {"Content-Type": "application/json", "Content-Encoding": "gzip"}):
            self.headers.update(extra)
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                self.submit("brioi")
        for result in (None, [], dict(isError=True, structuredContent={}), dict(structuredContent=[]),
                       dict(payload="x"*provider_http.MAX_BYTES), dict(n=float("nan"))):
            self.mcp.return_value = result
            with self.assertRaisesRegex(ValueError, "^transport_uncertain$"):
                self.submit("higgsfield")

    def test_stream_once_only_brioi_content_receives_the_account_header(self):
        with TemporaryDirectory() as tmp:
            self.headers.update({"Content-Type": "video/mp4", "Content-Length": "7"})
            for provider, job, host, target in [
                ("brioi", "task_clip", "vip.brioi.com", "/v1/videos/task_clip/content"),
                ("loopling", "vgen_clip", "media.loopling.ai", "/jobs/clip.mp4?test=a%2Fb"),
                ("higgsfield", "one-1", archive.HOST, "/video/clip.mp4"),
            ]:
                path = Path(tmp) / provider
                path.touch(mode=0o600)
                self.key.reset_mock()
                self.https.reset_mock()
                self.reply.read.side_effect = [b"part", b"ial", b""]
                self.service.download(provider, ACCOUNT, job, "https://" + host + target, path)
                self.assertEqual(path.read_bytes(), b"partial")
                self.https.assert_called_once_with(host, timeout=45)
                self.conn.close.assert_called_once()
                self.conn.request.assert_called_once()
                call = self.conn.request.call_args
                self.assertEqual(call.args, ("GET", target))
                self.assertEqual(set(call.kwargs), {"headers"})
                if provider == "brioi":
                    self.key.assert_called_once_with(provider, ACCOUNT)
                    self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer synthetic")
                else:
                    self.key.assert_not_called()
                    self.assertNotIn("Authorization", call.kwargs["headers"])
            self.mcp.assert_not_called()

    def test_conflicting_job_url_unsafe_targets_or_nonprivate_files_never_connect(self):
        fixed = "https://vip.brioi.com/v1/videos/task_clip/content"
        with TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            stage.touch(mode=0o600)
            for provider, job, url in [
                ("brioi", "task_other", fixed), ("brioi", "task_clip", fixed + "?redirect=1"),
                ("loopling", "vgen_a", fixed), ("higgsfield", "one-1", "https://other.invalid/file.mp4"),
                ("higgsfield", "one-1", "https://" + archive.HOST + "/../video.mp4"),
                ("loopling", "vgen_clip", "https://media.loopling.ai.example.invalid/file.mp4?x=1"),
                ("loopling", "vgen_clip", "https://media.loopling.ai/file.mp4"),
            ]:
                with self.assertRaisesRegex(ValueError, "^download_failed$"):
                    self.service.download(provider, ACCOUNT, job, url, stage)
            other = Path(tmp) / "other"
            other.symlink_to(stage)
            for unsafe in (other, Path(tmp) / "missing"):
                with self.assertRaises(ValueError):
                    self.service.download("brioi", ACCOUNT, "task_clip", fixed, unsafe)
            stage.chmod(0o644)
            with self.assertRaises(ValueError):
                self.service.download("brioi", ACCOUNT, "task_clip", fixed, stage)
            stage.chmod(0o600)
            stage.write_bytes(b"preserve")
            with self.assertRaises(ValueError):
                self.service.download("brioi", ACCOUNT, "task_clip", fixed, stage)
            self.assertEqual(stage.read_bytes(), b"preserve")
            self.assert_no_calls()

    def test_download_rejects_redirect_truncation_wrong_type_compression_and_excess_without_retry(self):
        with TemporaryDirectory() as tmp, patch.object(archive, "MAX_BYTES", 8):
            for index, (status, headers, parts) in enumerate([
                (307, {}, []), (503, {}, []), (200, {"Content-Type": "text/html"}, []),
                (200, {"Content-Encoding": "gzip"}, []), (200, {"Content-Length": "10"}, []),
                (200, {"Content-Length": "7"}, [b"short", b""]),
                (200, {"Transfer-Encoding": "chunked"}, [b"12345678", b"9", b""]),
                (200, {"Content-Length": "6", "Transfer-Encoding": "chunked"}, []),
                (200, {}, [b""]), (200, {}, [TimeoutError("private URL")]),
            ]):
                self.https.reset_mock()
                self.reply.status = status
                self.headers.clear()
                self.headers.update({"Content-Type": "video/mp4"} | headers)
                self.reply.read.side_effect = parts
                stage = Path(tmp) / str(index)
                stage.touch(mode=0o600)
                with self.assertRaisesRegex(ValueError, "^download_failed$") as err:
                    self.service.download("loopling", ACCOUNT, "vgen_1", "https://media.loopling.ai/a.mp4?x=1", stage)
                self.assertIsNone(err.exception.__context__)
                self.conn.request.assert_called_once()
                self.conn.close.assert_called_once()
                self.assertLessEqual(stage.stat().st_size, 8)
                if not parts:
                    self.reply.read.assert_not_called()
