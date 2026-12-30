"""Exercise the standalone CLI without a running application or panel."""
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

from backend import db, panel_rehearsal as rehearsal


class PanelRehearsalTests(TestCase):
    def test_cli_uses_its_own_cluster_and_emits_only_synthetic_counts(self):
        with TemporaryDirectory() as folder:
            env = dict(PATH=os.environ["PATH"], FILM_DATA_DIR=folder, FILM_TEST_SOCKET=folder,
                       FILM_SOCKET=folder, PICTAL_LIBRARY=folder, PGSERVICE="unused-sentinel")
            result = subprocess.run([sys.executable, "-B", "-m", "backend.panel_rehearsal"],
                                    cwd=db.ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=60, check=True)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(result.stderr, b"")
        self.assertEqual(len(result.stdout.splitlines()), 1)
        summary = json.loads(result.stdout)
        self.assertEqual(summary, dict(synthetic=True, allowed=False, matched=3, stale_refused=3,
                                       wrong_scope_refused=3, changed_decision_refused=3, failed=0))
        self.assertIs(summary["allowed"], False)

    def test_mismatch_or_cluster_failure_returns_nonzero_without_echoing_details(self):
        counts = dict.fromkeys(rehearsal.CASES, 3)
        counts["matched"] -= 1
        for outcome, failed in ((counts, 1), (OSError("private-sentinel"), 12)):
            output = StringIO()
            with patch.object(sys, "argv", ["bridge"]), redirect_stdout(output), \
                    patch.object(rehearsal, "_run", side_effect=[outcome]):
                self.assertNotEqual(rehearsal.main(), 0)
            self.assertNotIn("private-sentinel", output.getvalue())
            self.assertEqual(json.loads(output.getvalue())["failed"], failed)

    def test_bridge_must_stay_scoped_read_only_and_return_no_permission(self):
        work = "D01-S04"
        requests = [req for req, _ in rehearsal._script(work, "matched")]
        final = dict(result=dict(state="matched", missing=[], different=[], allowed=False))

        def exchange(messages, code=0):
            child = Mock(returncode=None)
            child.wait = AsyncMock(return_value=code)
            child.stdin.drain = AsyncMock()
            lines = [json.dumps(message).encode() + b"\n" for message in messages] + [b""]
            child.stdout.readline = AsyncMock(side_effect=lines)
            with patch.object(asyncio, "create_subprocess_exec", return_value=child) as launch:
                self.assertFalse(asyncio.run(rehearsal._exchange(Path("/unused"), work, "matched")))
                env = launch.call_args.kwargs["env"]
                self.assertEqual(env["FILM_TEST_SOCKET"], "/unused/socket")
                self.assertIn("default_transaction_read_only=on", env["PGOPTIONS"])
                return child.stdin.write.call_count

        self.assertEqual(exchange([dict(tool="unrequested")]), 0)
        self.assertEqual(exchange([requests[0], dict(tool="film_agency_inbox", arguments={})]), 1)
        self.assertEqual(exchange([*requests, dict(result=dict(final["result"], allowed=True))]), 3)
        self.assertEqual(exchange([*requests, final, dict(extra=True)]), 3)
        self.assertEqual(exchange([*requests, final], code=2), 3)
