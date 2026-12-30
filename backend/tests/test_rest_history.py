"""Offline fixture projections and the read-only local process boundary."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase, skipUnless
from unittest.mock import patch

from araclar import rest_history as history


def item(job="task_sample"):
    return dict(id=job, model="happywan", created=100, prompt_sha256="",
                url="https://vip.brioi.com/v1/videos/" + job + "/content")


def loop():
    return dict(id="vgen_sample", model="kling-4.5", created="2026-01-01T00:00:00Z",
                prompt_sha256="a"*64, url="https://media.loopling.ai/a.mp4?sig=test", draft=True)


def reply(row, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(row).encode())


class HistoryTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        app = root / "Tests.app"
        self.exe = app / "Contents/MacOS/Pictal History"
        self.exe.parent.mkdir(parents=True, mode=0o700)
        self.exe.touch(mode=0o700)
        self.enterContext(patch.object(history, "APP", app))
        self.enterContext(patch.object(history.sys, "platform", "darwin"))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.run = self.enterContext(patch.object(history.subprocess, "run"))

    def test_no_enumeration_or_fallback_for_bad_ids(self):
        for p in ("loopling", "brioi"):
            self.assertEqual(history.collect(p), ([], "known_only"))
            self.assertEqual(history.collect(p, ["x", {}, "", "task_/1", "task_../2", "vgen_x?arg=1"]),
                             ([], "partial"))
        self.assertEqual(history.collect("loopling", ["task_sample"]), ([], "partial"))
        self.assertEqual(history.collect("brioi", ["vgen_sample"]), ([], "partial"))
        self.assertEqual(history.collect("x", ["task_sample"]), ([], "unsupported"))
        self.run.assert_not_called()

    def test_known_jobs_only_and_no_ids_on_command_line(self):
        self.run.side_effect = [reply(item()), reply(loop())]
        self.assertEqual(history.collect("brioi", ["task_sample"] * 2), ([item()], "known_only"))
        self.assertEqual(history.collect("loopling", ["vgen_sample"]),
                         ([dict(loop(), created=1767225600)], "known_only"))
        self.assertEqual(self.run.call_count, 2)
        call = self.run.call_args
        self.assertEqual(call.args[0], [self.exe, "--video", "loopling"])
        self.assertEqual(call.kwargs["input"], b"vgen_sample")
        self.assertEqual(call.kwargs["env"], {"PATH": "/usr/bin:/bin"})

    def test_one_bad_or_missing_job_keeps_other_results(self):
        self.run.side_effect = [reply(item("task_wrong")), reply(item()), reply(item(), 4)]
        self.assertEqual(history.collect("brioi", ["task_first", "task_sample", "task_a", "task_b"]),
                         ([item()], "partial"))
        self.assertEqual(self.run.call_count, 3)

    def test_decline_extra_fields_invalid_metadata_and_swapped_urls(self):
        for changes in (dict(url=item("task_other")["url"]), dict(prompt="confidential"), dict(draft=1),
                        dict(model=""), dict(prompt_sha256="invalid"), dict(url=loop()["url"])):
            self.run.return_value = reply(dict(item(), **changes))
            self.assertEqual(history.collect("brioi", ["task_sample"]), ([], "partial"))

    def test_stop_on_account_and_rate_errors_or_unsafe_binary(self):
        for code, state in ((2, "not_configured"), (4, "unauthorized"), (5, "unavailable")):
            self.run.return_value = reply({"error": "sensitive"}, code)
            self.assertEqual(history.collect("brioi", ["task_a", "task_b"]), ([], state))
        self.assertEqual(self.run.call_count, 3)
        self.exe.chmod(0o777)
        self.assertEqual(history.collect("brioi", ["task_sample"]), ([], "partial"))
        self.assertEqual(self.run.call_count, 3)

    def test_reject_redirects_and_unapproved_origins(self):
        for bad in ("https://media.loopling.ai/a.mp4", "https://media.loopling.ai/b/../a.mp4?sig=k",
                    "https://media.loopling.ai/%2e/a.mp4?sig=k", "https://media.loopling.ai@elsewhere.invalid/a?sig=k",
                    "https://media.loopling.ai.elsewhere.invalid/a?sig=k", loop()["url"]+"#fragment",
                    loop()["url"]+"\n", item()["url"]+"?id=x", "http://media.loopling.ai/a.mp4?sig=k"):
            for p in ("brioi", "loopling"):
                self.assertFalse(history.allowed_url(p, bad))

    def test_brioi_stream_only_to_empty_private_stage(self):
        def stream(args, **kwargs):
            self.assertEqual(args, [self.exe, "--content", "brioi"])
            self.assertEqual(kwargs["input"], b"task_sample")
            os.write(kwargs["stdout"].fileno(), b"fixture")
            return subprocess.CompletedProcess(args, 0)
        self.run.side_effect = stream
        with TemporaryFile("wb") as out:
            history.download_content("task_sample", out)
            with self.assertRaises(ValueError):
                history.download_content("task_sample", out)
        self.run.assert_called_once()


@skipUnless(sys.platform == "darwin", "Native projection only builds on macOS")
class NativeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(TemporaryDirectory())) / "read_fixture"
        source = Path(history.__file__).with_name("provider_access.swift")
        subprocess.run(["/usr/bin/swiftc", "-D", "HISTORY_ONLY", "-D", "HISTORY_TEST", source, "-o", cls.exe],
                       check=True, timeout=90)

    def projection(self, account, row, job="task_sample"):
        result = subprocess.run([self.exe, account, job], input=json.dumps(row).encode(),
                                capture_output=True, timeout=5)
        if result.returncode:
            self.assertEqual(result.returncode, 3)
            self.assertFalse(result.stdout)
            return None
        return json.loads(result.stdout)

    def test_native_loopling_status_and_prompt_fingerprint(self):
        row = dict(id="vgen_sample", model="kling-4.5", status="succeeded",
                   request=dict(prompt="a test", draft=True, metadata={"private": True}),
                   created_at=loop()["created"], video={"url": loop()["url"], "content_type": "video/mp4"})
        self.assertEqual(self.projection("loopling", row, row["id"]),
                         dict(loop(), prompt_sha256=sha256(b"a test").hexdigest()))
        for changes in (dict(result_expired=True), dict(video_url="other"), dict(prompt="other"),
                        dict(status="running"), dict(error={"private": 1}), dict(video={"url":item()["url"]})):
            self.assertIsNone(self.projection("loopling", dict(row, **changes), row["id"]))

    def test_native_brioi_uses_known_job_stream_only(self):
        row = dict(id="task_sample", model="happywan", status="completed", created_at=100,
                   metadata={"url":"https://example.invalid/delivery.mp4"})
        self.assertEqual(self.projection("brioi", row), item())
        del row["model"]
        self.assertEqual(self.projection("brioi", row), dict(item(), model="unknown"))
        for changes in (dict(task_id="task_wrong"), dict(metadata={"url":item("task_other")["url"]}),
                        dict(id="task_else"), dict(status="queued"), dict(result_url=item()["url"]),
                        dict(metadata={}), dict(status="failed")):
            self.assertIsNone(self.projection("brioi", dict(row, **changes)))
        for job in ("task_a?a", "task_x\n", "task_/../x", "vgen_x"):
            self.assertIsNone(self.projection("brioi", dict(row, id=job), job))
