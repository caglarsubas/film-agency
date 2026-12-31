"""Exercise the operator command and inspect the disposable rehearsal lifecycle."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import pilot_rehearsal
from araclar.draft_archive import Failure
from backend import db, draft_pilot, pilot_videos


SAFE = dict(synthetic=True, allowed=False, network=False, max_live_spend_usd="0", submissions=0)
SUCCESS = dict(SAFE, comparisons=1, jobs=3, trials=3, dry_run=3, blocked_claims=3,
               linked=3, verified=3, idempotent=True, failed=0)


class PilotRehearsalTests(TestCase):
    def test_command_only_reports_aggregates_and_ignores_ambient_settings(self):
        with TemporaryDirectory() as untouched:
            env = dict(PATH=os.environ["PATH"], FILM_DATA_DIR=untouched, FILM_TEST_SOCKET=untouched,
                       FILM_SOCKET=untouched, PICTAL_PILOT_SNAPSHOT="1", PGSERVICE="not-a-service")
            for args, expected in (([], SUCCESS), (["--refresh"], dict(SAFE, failed=1))):
                result = subprocess.run([sys.executable, "-B", "-m", "araclar.pilot_rehearsal", *args],
                                        cwd=db.ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
                self.assertEqual(result.returncode, expected["failed"])
                self.assertEqual(result.stderr, b"")
                self.assertEqual(len(result.stdout.splitlines()), 1)
                self.assertEqual(json.loads(result.stdout), expected)
                self.assertEqual(list(Path(untouched).iterdir()), [])

    def test_disposable_playback_and_synchronized_markers(self):
        env = dict(PATH=os.environ["PATH"], PICTAL_PILOT_SNAPSHOT="1", PGPASSFILE=os.devnull)
        with patch.dict(os.environ, env, clear=True), patch("socket.socket.connect", side_effect=AssertionError("network")):
            with pilot_rehearsal.rehearsal() as (root, summary):
                self.assertEqual(summary, SUCCESS)
                self.assertEqual(db.data_root(), root)
                self.assertNotIn("FILM_TEST_SOCKET", os.environ)
                items = pilot_videos._catalog()[0]["items"]
                for row, channel in zip(items, [2, 0, 1], strict=True):
                    self.assertEqual(row["state"], "ready")
                    path = root / "pilot" / "videos" / (row["provider"] + ".mp4")
                    # Decode the strip above the ruler at start, midpoint and end.
                    result = subprocess.run([
                        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
                        "-i", str(path), "-vf", "select='eq(n,0)+eq(n,60)+eq(n,119)',crop=854:2:0:386",
                        "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
                    ], check=True, capture_output=True, timeout=30)
                    width = 854 * 3
                    self.assertEqual(len(result.stdout), 3 * width * 2)
                    for i, x in enumerate((68, 428, 782)):
                        offset = 2 * i * width
                        line = result.stdout[offset:offset + width]
                        self.assertEqual(line[:3].index(max(line[:3])), channel)
                        self.assertGreater(min(line[x * 3:x * 3 + 3]), 220)
                        self.assertLess(max(line[(x - 15) * 3:(x - 14) * 3]), 210)
            self.assertFalse(root.exists())
            self.assertEqual(dict(os.environ), env)

    def test_refuses_dirty_or_shared_media_directory_before_start(self):
        with TemporaryDirectory() as tmp, patch.object(pilot_rehearsal.local, "temporary_cluster") as start:
            root = Path(tmp).resolve()
            (root / "existing").touch()
            with self.assertRaises(Failure):
                pilot_rehearsal.rehearse(root)
            self.assertEqual([p.name for p in root.iterdir()], ["existing"])
            (root / "existing").unlink()
            root.chmod(0o750)
            with self.assertRaises(Failure):
                pilot_rehearsal.rehearse(root)
            start.assert_not_called()

    def test_changed_policy_aborts_without_output_or_cluster(self):
        with TemporaryDirectory() as tmp, patch.object(pilot_rehearsal.local, "temporary_cluster") as start:
            root = Path(tmp).resolve()
            pilot = draft_pilot.build_pilot()
            for field in ("allowed", "network", "auto_retry", "auto_fallback"):
                with patch.object(draft_pilot, "build_pilot", return_value={**pilot, field: True}):
                    with self.assertRaises(Failure):
                        pilot_rehearsal.rehearse(root)
            self.assertEqual(list(root.iterdir()), [])
            start.assert_not_called()
