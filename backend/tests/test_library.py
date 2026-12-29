"""Synthetic data only. Run with no account, provider or private archive."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app


class LocalLibraryTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.root)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                   headers={"X-Session-Id": str(uuid4())}))
        self.file = self.root / "media/private-example.mp4"
        self.file.parent.mkdir()
        self.file.write_bytes(b"1234567890")
        self.source = dict(path="media/private-example.mp4", size=10,
                           sha256=sha256(self.file.read_bytes()).hexdigest())
        self.text = dict(en="Sample", tr="Örnek")
        self.clip = dict(id="one", title=self.text, description=self.text, group="cut", source=self.source,
                         fps=24, frames=240, width=1920, height=1080, markers=[dict(frame=0, title=self.text)])
        self.work = dict(id="scene", title="Example", revision="v1", stage="approved", clips=[self.clip],
                         summary=self.text, next=self.text, notes=[])
        self.project = dict(id="local", title="Test", subtitle="Test", kind="film", works=[self.work])
        self.catalog = dict(version=1, projects=[self.project])
        self.save()
        self.url = "/api/library/local/scene/clips/one"

    def save(self):
        (self.root / "catalog.json").write_text(json.dumps(self.catalog))

    def test_no_archive_or_invalid_configuration(self):
        with patch.dict(os.environ, PICTAL_LIBRARY=""):
            self.assertEqual(self.client.get("/api/library").json(), {"projects": [], "allowed": False})
            self.assertEqual(self.client.get(self.url).status_code, 404)
        with patch.dict(os.environ, PICTAL_LIBRARY="relative"):
            self.assertEqual(self.client.get("/api/library").status_code, 503)
        self.catalog["projects"].append(self.project)
        self.save()
        self.assertEqual(self.client.get("/api/library").status_code, 503)

    def test_no_bindings_or_private_source_data_in_response(self):
        reply = self.client.get("/api/library")
        self.assertEqual(reply.status_code, 200)
        for value in ("private-example", str(self.root), self.source["sha256"], "source"):
            self.assertNotIn(value, reply.text)
        self.assertFalse(reply.json()["allowed"])
        self.assertEqual(reply.headers["cache-control"], "no-store")
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertEqual(self.client.get(self.url, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.assertEqual(self.client.get(self.url, headers={"Origin": "https://example.org"}).status_code, 403)
        self.assertEqual(self.client.get("/api/library/local/poster").status_code, 404)

    def test_media_requires_project_work_and_clip_and_supports_seek(self):
        for part in ("local", "scene", "one"):
            self.assertEqual(self.client.get(self.url.replace(part, "other")).status_code, 404)
        reply = self.client.get(self.url, headers={"Range": "bytes=3-5", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual((reply.status_code, reply.content), (206, b"456"))
        self.assertEqual(reply.headers["content-range"], "bytes 3-5/10")
        self.assertEqual(reply.headers["cache-control"], "no-store")
        self.assertEqual(reply.headers["cross-origin-resource-policy"], "same-origin")
        self.assertEqual(reply.headers["content-type"], "video/mp4")
        self.assertEqual(self.client.head(self.url).headers["content-length"], "10")
        for invalid in ("bytes=1-3,4-6", "bytes=50-59"):
            self.assertEqual(self.client.get(self.url, headers={"Range": invalid}).status_code, 416)

    def test_changed_missing_and_symlink_sources_fail_closed(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.file.write_bytes(b"0123456789")
        self.assertEqual(self.client.get(self.url).status_code, 409)
        self.file.unlink()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        substitute = self.file.with_name("other.mp4")
        substitute.write_bytes(b"1234567890")
        self.file.symlink_to(substitute)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_catalog_rejects_invalid_references_and_marker_ranges(self):
        for path in ("../private.mp4", "https://example.org/a.mp4", "/secret.mp4", "media/file.txt"):
            self.clip["source"] = dict(self.source, path=path)
            self.save()
            response = self.client.get("/api/library")
            self.assertEqual(response.status_code, 503)
            self.assertNotIn(path, response.text)
        self.clip["source"] = self.source
        for frames in ([-1], [0, 240], [15, 10], [23, 23]):
            self.clip["markers"] = [dict(frame=i, title=self.text) for i in frames]
            self.save()
            self.assertEqual(self.client.get("/api/library").status_code, 503)
