"""The locally installed timing slates must never change pilot results."""
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from araclar import publish_rehearsal
from backend import db, pilot_videos
from backend.main import app
from backend.tests.test_browser import server
from backend.tests.test_pilot_videos import make_submission


class RehearsalGalleryTests(TestCase):
    demo = "/api/pilot/rehearsal"
    results = "/api/pilot/videos"

    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root), PICTAL_PILOT_SNAPSHOT="0"))
        self.snapshot = make_submission(self.root)
        self.folder = self.root / "pilot/videos"
        self.gallery = pilot_videos.rehearsal_path(self.folder)
        self.client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Session-Id": str(uuid4())})

    def test_install_read_and_detect_tampering(self):
        original = self.snapshot.read_bytes()
        before = self.client.get(self.results).json()
        self.assertEqual(self.client.get(self.demo).status_code, 404)
        with patch("socket.socket.connect", side_effect=AssertionError("network")):
            self.assertEqual(publish_rehearsal.install(), "installed")
            self.assertEqual(publish_rehearsal.install(), "verified")
        self.assertEqual(self.snapshot.read_bytes(), original)
        self.assertEqual(self.client.get(self.results).json(), before)
        self.assertEqual(list(self.folder.iterdir()), [self.gallery])
        self.assertEqual(self.client.get(self.demo + "?file=1").status_code, 422)
        self.assertIn(self.client.post(self.demo).status_code, (403, 405))
        response = self.client.get(self.demo)
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertTrue(report["synthetic"])
        self.assertFalse(report["network"] or report["submissions"] or report["allowed"])
        self.assertEqual(report["view"], "rehearsal")
        self.assertNotIn(str(self.root), response.text)
        self.assertNotIn("fixture.invalid", response.text)
        self.assertEqual([r["provider"] for r in report["items"]], ["higgsfield", "brioi", "loopling"])
        for row in report["items"]:
            self.assertEqual(row["state"], "ready")
            self.assertEqual(row["media"]["link"]["source"], "offline_result")
            suffix = f"/{row['provider']}/{row['media']['key']}"
            self.assertEqual(self.client.get(self.results + suffix).status_code, 404)
            url = self.demo + suffix
            video = self.gallery / (row["provider"] + ".mp4")
            actual = self.client.get(url, headers={"Range": "bytes=8-65"})
            self.assertEqual(actual.status_code, 206)
            self.assertEqual(actual.content, video.read_bytes()[8:66])
        if os.getenv("FILM_TEST_SOCKET"):
            with socket.create_server(("127.0.0.1", 0)) as listener, server(listener):
                subprocess.run(["node", "clients/linked-roundtrip.mjs"], cwd=db.ROOT,
                               env=dict(os.environ, PICTAL_PORT=str(listener.getsockname()[1])),
                               input=json.dumps(report).encode(), check=True, timeout=35)
        marker = self.gallery / "patterns.json"
        saved = marker.read_bytes()
        marker.write_bytes(b"{}")
        self.assertEqual(self.client.get(self.demo).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
        marker.write_bytes(saved)
        (self.gallery / "brioi.mp4").write_bytes(b"wrong")
        self.assertEqual(self.client.get(url).status_code, 404)
        with self.assertRaises(ValueError):
            publish_rehearsal.install()
        self.assertEqual(self.client.get(self.results).json(), before)
