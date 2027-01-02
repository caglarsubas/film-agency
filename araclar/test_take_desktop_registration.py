"""Synthetic registrations only. No local account, Studio, or Mac host needed."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest import TestCase
from unittest.mock import patch

from araclar import desktop_host_check as probe


class DesktopRegistrationTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, HOME="/tmp/fixture", SECRET_FIXTURE="private", clear=True))
        self.read = self.enterContext(patch.object(subprocess, "check_output"))
        self.node = Path("/test/bin/node")
        self.transport = dict(type="stdio", command=str(self.node), args=[str(probe.MCP), "--desktop"],
                              env={"PICTAL_PORT": "8777"}, env_vars=[], cwd=None)
        self.entry = dict(name="pictal_studio", enabled=True, disabled_reason=None,
                          enabled_tools=["pictal_desktop_context"], disabled_tools=None,
                          startup_timeout_sec=None, tool_timeout_sec=None, transport=self.transport)

    def verify(self, **overrides):
        self.read.return_value = json.dumps(dict(self.entry, **overrides)).encode()
        probe._verify_registration(Path("/test/codex"), self.node)

    def test_scoped_lookup_runs_without_writes_network_or_inherited_secrets(self):
        self.verify()
        cmd, = self.read.call_args.args
        self.assertEqual(cmd[:2], ["/usr/bin/sandbox-exec", "-p"])
        self.assertIn("(deny network*)", cmd[2])
        self.assertIn("(deny file-write*)", cmd[2])
        self.assertEqual(cmd[3:], ["/test/codex", "mcp", "get", "pictal_studio", "--json"])
        opts = self.read.call_args.kwargs
        self.assertEqual(set(opts["env"]), {"HOME", "PATH", "LANG"})
        self.assertEqual(opts["stderr"], subprocess.DEVNULL)
        self.assertEqual(opts["stdin"], subprocess.DEVNULL)

    def test_wrong_tools_or_transport_fail_closed(self):
        for changes in (dict(name="other"), dict(enabled=1), dict(enabled=False),
                        dict(enabled_tools=None), dict(enabled_tools=[probe.READ, probe.WRITE]),
                        dict(disabled_tools=[probe.READ]), dict(unexpected="private")):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                self.verify(**changes)
        for changes in (dict(command="node"), dict(args=[str(probe.MCP)]),
                        dict(args=[str(probe.MCP), "--desktop", "--allow-proposals"]),
                        dict(env={"PICTAL_PORT": "8778"}), dict(env_vars=["SECRET_FIXTURE"]),
                        dict(env={"PICTAL_PORT": "8777", "NODE_OPTIONS": "private"}),
                        dict(cwd="/tmp"), dict(type="http"), dict(url="private")):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                self.verify(transport=dict(self.transport, **changes))
        with patch.dict(os.environ, CODEX_HOME="/tmp/elsewhere"), self.assertRaises(ValueError):
            self.verify()

    def test_registration_cannot_target_a_fixture_or_enable_writes(self):
        for args in (["--port", "19000"], ["--rehearsal", "--port", "19000"]):
            with patch.object(sys, "argv", ["check", "--registered", "--client", "chatgpt", *args]), \
                    redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exit_status:
                probe.main()
            self.assertEqual(exit_status.exception.code, 2)
        self.read.assert_not_called()

    def test_mismatch_cannot_start_mcp_or_expose_cli_output(self):
        out, err = StringIO(), StringIO()
        self.read.return_value = b'{"secret":"private"}'
        with patch.object(sys, "argv", ["check", "--registered", "--client", "chatgpt"]), \
                patch.object(sys, "platform", "darwin"), patch.object(probe, "BUNDLED", sys.executable), \
                patch.object(probe.shutil, "which", return_value=sys.executable), patch.object(subprocess, "Popen") as start, \
                redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(probe.main(), 1)
        self.read.assert_called_once()
        start.assert_not_called()
        self.assertNotIn("private", out.getvalue() + err.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report["state"], "unverified")
        self.assertFalse(report["ui_verified"] or report["allowed"])

    def test_registered_result_is_a_read_only_runtime_check(self):
        with patch.object(probe, "_host") as host:
            ctx = host.return_value.__enter__.return_value
            ctx.call.return_value = dict(revision="v3", proposals_enabled=False, brief="private")
            result = probe.check("chatgpt", 8777, registered=True)
            host.assert_called_once_with("chatgpt", 8777, proposals=False, registered=True)
            ctx.call.assert_called_once_with(probe.READ)
            self.assertTrue(result["registration_verified"] and result["isolated_runtime"])
            self.assertFalse(result["ui_verified"] or result["model_turns"] or result["allowed"])
            self.assertNotIn("private", json.dumps(result))
            ctx.call.return_value["proposals_enabled"] = True
            with self.assertRaises(ValueError):
                probe.check("chatgpt", 8777, registered=True)
