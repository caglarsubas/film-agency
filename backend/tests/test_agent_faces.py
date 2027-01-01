"""Synthetic host-side scalar checks. No remote models, user footage or face identification."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from araclar import agent_faces
from backend.tests.test_pilot_videos import make_clip


class FaceSensorTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("unexpected connection")))
        self.path = Path(self.enterContext(TemporaryDirectory())).resolve()/"fixture.mp4"
        self.path.touch()
        self.box = dict(x=.1, y=.2, w=.15, h=.23)

    def test_scalar_shape_top_left_spatial_order_and_missing_values(self):
        sample = self.box | dict(iris_left=.14, iris_right=.22, pitch=.15, yaw=.51, mouth=.19)
        rows = agent_faces._detections(json.dumps([dict(self.box, x=.42), sample]), 854)
        self.assertEqual(rows[0], sample)
        self.assertEqual(rows[1], dict(self.box, x=.42, pitch=None, yaw=None, mouth=None,
                                       iris_left=None, iris_right=None))

    def test_visibility_and_invalid_measurements(self):
        for invalid in (dict(x=.9), dict(y=-.1), dict(h=0), dict(w=.023), dict(w=True)):
            self.assertEqual(agent_faces._detections(json.dumps([self.box | invalid]), 854), [])
        sample = dict(self.box, yaw=1.5, pitch=.8, iris_left=-.56, iris_right=False, mouth=-1)
        row, = agent_faces._detections(json.dumps([sample]), 854)
        for name in ("yaw", "pitch", "iris_left", "iris_right", "mouth"):
            self.assertIsNone(row[name])

    def test_bad_windows_and_missing_sources_never_launch_tools(self):
        with patch.object(agent_faces, "_scan") as scan:
            for start, end in [(-1, 1), (2, 2), (2, 1), (1, 3602), (False, 1), (1., 3)]:
                with self.assertRaises(ValueError):
                    agent_faces.faces(self.path, start, end)
            link = self.path.with_name("link.mp4")
            link.symlink_to(self.path)
            for path in (link, self.path.with_name("missing.mp4"), Path("https:/invalid.example/video.mp4")):
                self.assertEqual(agent_faces.faces(path, 3, 5), {3: [], 4: []})
            scan.assert_not_called()

    def test_failed_sensor_keeps_empty_absolute_frame_keys(self):
        with patch.object(agent_faces.sys, "platform", "darwin"):
            for failure in (ValueError(), OSError(), subprocess.TimeoutExpired("sensor", 5)):
                with patch.object(agent_faces, "_scan", side_effect=failure) as scan:
                    self.assertEqual(agent_faces.faces(self.path, 9, 11), {9: [], 10: []})
                    scan.assert_called_once_with(self.path, 9, 11)

    @skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires local macOS Vision")
    def test_native_stream_and_truncated_range(self):
        if subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=10).returncode:
            self.skipTest("Local Swift toolchain unavailable")
        self.path.unlink()
        make_clip(self.path)
        # Direct scan distinguishes a successful empty detection from a failed helper.
        self.assertEqual(agent_faces._scan(self.path, 53, 56), {53: [], 54: [], 55: []})
        with self.assertRaises(ValueError):
            agent_faces._scan(self.path, 58, 61)
