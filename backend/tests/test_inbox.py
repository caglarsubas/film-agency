"""Temporary receipts and synthetic bytes only. No network or private catalog."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import inbox


class InboxTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.root)))
        self.enterContext(patch.object(inbox, "monotonic", return_value=100))
        self.addCleanup(inbox._index.cache_clear)
        app = FastAPI()
        app.include_router(inbox.router)
        self.client = self.enterContext(TestClient(app))
        self.headers = {"X-Session-Id": str(uuid4())}
        text = dict(en="Example", tr="Örnek")
        source = dict(path="media/clip.mp4", size=6, sha256=sha256(b"linked").hexdigest())
        clip = dict(id="clip", group="cut", title=text, description=text, source=source,
                    width=160, height=96, frames=12, fps=24.0)
        work = dict(id="scene", title="Scene", revision="v1", stage="review",
                    summary=text, next=text, notes=[], clips=[clip])
        project = dict(id="project", title="Example", subtitle="A", kind="series", works=[work])
        (self.root / "catalog.json").write_text(json.dumps(dict(version=1, projects=[project])))
        self.catalog_video = self.root / source["path"]
        self.catalog_video.parent.mkdir()
        self.catalog_video.write_bytes(b"linked")
        (self.root / "incoming").mkdir()
        (self.root / "receipts").mkdir()

    def add(self, data, present=True, **changes):
        key = str(uuid4())
        row = dict(id=key, bytes=len(data), sha256=sha256(data).hexdigest(), frames=12,
                   fps=24.0, width=160, height=96, created=100, model="Demo/Vision 1.2")
        row.update(changes)
        (self.root / "receipts" / f"{key}.json").write_text(json.dumps(row))
        path = self.root / "incoming" / f"{key}.mp4"
        if present:
            path.write_bytes(data)
        return path

    def listing(self):
        response = self.client.get("/api/inbox", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_opt_in_and_session(self):
        self.assertEqual(self.client.get("/api/inbox").status_code, 422)
        self.assertEqual(self.client.post("/api/inbox").status_code, 405)
        with patch.dict(os.environ, PICTAL_LIBRARY=""):
            self.assertEqual(self.listing(), dict(allowed=False, linked=0, pending=0, unavailable=0, clips=[]))
            self.assertEqual(self.client.get("/api/inbox/clips/unknown").status_code, 404)
        with patch.dict(os.environ, PICTAL_LIBRARY="relative"):
            self.assertEqual(self.client.get("/api/inbox", headers=self.headers).status_code, 503)

    def test_counts_projection_and_dynamic_refresh(self):
        self.add(b"linked", present=False)
        self.add(b"linked", present=False, bytes=999)
        self.add(b"missing", present=False)
        old = self.add(b"older")
        new = self.add(b"newer", created=200)
        reply = self.listing()
        self.assertIs(reply["allowed"], False)
        self.assertEqual((reply["linked"], reply["pending"], reply["unavailable"]), (1, 2, 2))
        first, second = reply["clips"]
        self.assertIn("00:03:20 UTC", first["title"]["en"])
        self.assertIn("00:01:40 UTC", second["title"]["tr"])
        self.assertIn("Vision 1.2", first["description"]["en"])
        self.assertEqual(first["group"], "take")
        for private in (old.stem, new.stem, "source", "path", ".mp4", str(self.root),
                        sha256(b"newer").hexdigest(), "sha256", "incoming/"):
            self.assertNotIn(private, json.dumps(reply))
        self.assertNotEqual(first["id"], second["id"])
        self.add(b"third", created=300)
        self.assertEqual(self.listing()["clips"][1:], [first, second])

    def test_suggestions_never_restore_hidden_or_missing_clips(self):
        a, b = self.add(b"first"), self.add(b"second")
        keys = [item["id"] for item in self.listing()["clips"]]
        folder = self.root / "reviews"
        folder.mkdir()
        index = folder / "groups.json"
        stale = "draft-" + "0" * 24
        groups = [dict(basis="single", clips=[stale]), dict(basis="visual", clips=keys)]
        index.write_text(json.dumps(dict(version=1, groups=groups)))
        result = self.listing()
        self.assertEqual(result["review_groups"], [dict(number=2, basis="visual", clips=keys)])
        self.assertNotIn(stale, json.dumps(result))
        a.unlink()
        self.add(b"third")
        result = self.listing()
        available = [clip["id"] for clip in result["clips"] if clip["id"] in keys]
        self.assertEqual(result["pending"], 2)
        self.assertEqual(result["review_groups"], [dict(number=2, basis="single", clips=available)])
        b.unlink()
        self.assertEqual(self.listing()["review_groups"], [])

    def test_invalid_group_index_fails_closed_without_blocking_playback(self):
        self.add(b"first")
        clip = self.listing()["clips"][0]
        folder = self.root / "reviews"
        folder.mkdir()
        index = folder / "groups.json"
        first = dict(basis="single", clips=[clip["id"]])
        for groups in ([first, first], [first | dict(basis="time")], [first | dict(clips=["../outside"])],
                       [first | dict(project="untrusted")], [first | dict(basis="approved")]):
            index.write_text(json.dumps(dict(version=1, groups=groups)))
            result = self.listing()
            self.assertTrue(result["review_groups_unavailable"])
            self.assertNotIn("review_groups", result)
            self.assertEqual(result["clips"], [clip])
        index.unlink()
        index.symlink_to(self.root / "catalog.json")
        self.assertTrue(self.listing()["review_groups_unavailable"])

    def test_broken_catalog_source_falls_back_only_to_available_incoming(self):
        incoming = self.add(b"linked")
        self.add(b"linked", present=False)
        self.assertEqual(self.listing()["linked"], 2)
        self.catalog_video.unlink()
        for state in ("missing", "empty", "wrong_size", "symlink"):
            with self.subTest(state=state):
                if state == "symlink":
                    self.catalog_video.symlink_to(incoming)
                elif state != "missing":
                    self.catalog_video.write_bytes(b"" if state == "empty" else b"short")
                with patch.object(inbox.library, "content_hash", side_effect=AssertionError("List hash")):
                    reply = self.listing()
                self.assertEqual((reply["linked"], reply["pending"], reply["unavailable"]), (0, 1, 1))
                url = "/api/inbox/clips/" + reply["clips"][0]["id"]
                self.assertEqual(self.client.get(url).content, b"linked")
                self.catalog_video.unlink(missing_ok=True)
        self.catalog_video.write_bytes(b"linked")
        self.assertEqual(self.listing()["linked"], 2)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_safe_complex_model_labels_keep_clips_playable(self):
        models = ("Group/Family/Model", "Group/Family/Model/v1", "LongModel" * 10)
        for name in models:
            self.add(b"playable", model=name)
        reply = self.listing()
        self.assertEqual((reply["pending"], reply["unavailable"]), (len(models), 0))
        for clip in reply["clips"]:
            self.assertTrue(clip["description"]["en"].startswith("Video draft ·"))
            self.assertTrue(clip["description"]["tr"].startswith("Video taslağı ·"))
            self.assertEqual(self.client.get("/api/inbox/clips/" + clip["id"]).content, b"playable")
        for name in models:
            self.assertNotIn(name, json.dumps(reply))

    def test_reject_bad_receipts_symlinks_and_nonmatching_files(self):
        self.add(b"bad", bytes=12)
        self.add(b"bad", model="https://private.invalid/video")
        self.add(b"bad", model=str(uuid4()))
        self.add(b"bad", extra="sensitive")
        self.add(b"bad", id=str(uuid4()))
        self.add(b"bad", frames=0)
        missing = self.add(b"bad", present=False)
        missing.symlink_to(self.root / "catalog.json")
        (self.root / "receipts" / "malformed.json").write_text("{")
        (self.root / "receipts" / "symlink.json").symlink_to(self.root / "catalog.json")
        (self.root / "incoming" / "unlisted.mp4").write_bytes(b"unlisted")
        reply = self.listing()
        self.assertEqual(reply, dict(allowed=False, linked=0, pending=0, unavailable=9, clips=[]))

    def test_range_cache_and_media_revalidation(self):
        path = self.add(b"12345678")
        url = "/api/inbox/clips/" + self.listing()["clips"][0]["id"]
        with patch.object(inbox, "_receipt", side_effect=AssertionError("Unneeded scan")):
            self.assertEqual(self.client.head(url).headers["content-length"], "8")
            response = self.client.get(url, headers={"Range": "bytes=2-4"})
            self.assertEqual((response.status_code, response.content), (206, b"345"))
            self.assertEqual(self.client.get(url, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            self.assertEqual(self.client.get("/api/inbox/clips/" + path.stem).status_code, 404)
            path.write_bytes(b"abcdefgh")
            self.assertEqual(self.client.get(url).status_code, 409)
            path.unlink()
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_check_report_does_not_expose_unrecognized_fields(self):
        path = self.root / "receipts" / "last-check"
        record = dict(checked_at=1000, receipts=2, verified=1, verified_bytes=10, errors=1)
        path.write_text(json.dumps(record))
        result = self.listing()
        self.assertEqual(result["check"], record)
        self.assertEqual(result["unavailable"], 0)
        for bad in (dict(verified=3), dict(checked_at=10**14), dict(extra="private"),
                    dict(verified_bytes=-1), dict(verified=True)):
            path.write_text(json.dumps(record | bad))
            self.assertNotIn("check", self.listing())
        path.unlink()
        path.symlink_to(self.root / "catalog.json")
        self.assertNotIn("check", self.listing())
