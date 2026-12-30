"""Exercise local blueprints with a disposable catalog and PostgreSQL cluster."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.errors import RaiseException

from backend import db
from backend.main import app


def uid():
    return str(uuid4())


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class StoryboardTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))
        (root / "media").mkdir()
        self.catalog = root / "catalog.json"
        self.media = root / "media/take.mp4"
        self.edit = root / "media/edit.mp4"
        text = dict(en="Example", tr="Örnek")

        def clip(path, group):
            data = path.stem.encode()
            path.write_bytes(data)
            source = dict(path="media/"+path.name, size=len(data), sha256=sha256(data).hexdigest())
            return dict(id=path.stem, group=group, title=text, description=text, source=source,
                        width=160, height=96, frames=12, fps=12)

        self.cut = clip(self.edit, "cut") | dict(markers=[dict(frame=i, title=text) for i in (0, 1, 6)])
        self.take = clip(self.media, "take") | dict(provider="brioi", model="Sample", plan="A", take="1")
        self.work = dict(id="s04", title="Scene", revision="v1", stage="review", summary=text, next=text,
                         notes=[], clips=[self.cut, self.take, self.cut | dict(id="alt")])
        other = self.work | dict(id="s06", clips=[self.cut, self.take | dict(id="foreign")])
        self.project = dict(id=uuid4().hex, title="Film", subtitle="Example", kind="film", works=[self.work, other])
        self.peer = self.project | dict(id=uuid4().hex)
        self.write()
        self.url = f"/api/library/{self.project['id']}/s04/clips/edit/storyboard"
        clips = self.projects()[0]["works"][0]["clips"]
        self.key = clips[0]["review_key"]
        self.reference = dict(take_id="take", take_key=clips[1]["take_key"])
        self.body = dict(request_id=uid(), frame=0, base_version=0, review_key=self.key,
                         intent="Hold", entry="", exit="", camera="", lighting="", continuity="", take_id=None)

    def write(self):
        self.catalog.write_text(json.dumps(dict(version=1, projects=[self.project, self.peer])))

    def projects(self):
        return self.client.get("/api/library", headers={"X-Session-Id": uid()}).json()["projects"]

    def post(self, body, status=200, url=None):
        result = self.client.post(url or self.url, json=body, headers={"X-Session-Id": uid()})
        self.assertEqual(result.status_code, status)
        if status == 200:
            self.assertIs(result.json()["allowed"], False)
        return result.json()

    def history(self, status=200, key=None, url=None):
        result = self.client.get(url or self.url, params=dict(review_key=key or self.key),
                                 headers={"X-Session-Id": uid()})
        self.assertEqual(result.status_code, status)
        if status == 200:
            self.assertIs(result.json()["allowed"], False)
            return result.json()["items"]

    def test_per_marker_versions_replay_and_immutable_history(self):
        def snapshot():
            with db.connect() as conn:
                return self.catalog.read_bytes(), self.edit.read_bytes(), self.media.read_bytes(), conn.execute("""
                    SELECT (SELECT count(*) FROM queue_jobs) AS jobs, (SELECT count(*) FROM queue_trials) AS trials,
                           (SELECT count(*) FROM applications) AS applications""").fetchone()
        before = snapshot()
        first = self.post(self.body | dict(intent="  Hold  "))
        self.assertEqual(first["intent"], "Hold")
        self.assertFalse(first["take_available"] or first["take_missing"])
        self.assertIsNone(first["take_key"])
        second = self.post(self.body | dict(request_id=uid(), base_version=1, camera="Pan", lighting="Soft",
                                            entry="Still", exit="Turn", continuity="Left"))
        third = self.post(self.body | self.reference | dict(request_id=uid(), frame=1, intent=""))
        self.assertEqual(self.post(self.body), first)
        self.assertEqual([item["version"] for item in (first, second, third)], [1, 2, 1])
        self.assertEqual(self.history(), [third, second, first])
        self.assertTrue(third["take_available"])
        self.assertEqual(third["take_key"], self.reference["take_key"])
        self.assertFalse(third["take_missing"])
        for value in ("sha256", "take_pin", self.take["source"]["sha256"], self.take["source"]["path"]):
            self.assertNotIn(value, json.dumps(self.history()))
        with db.connect() as conn:
            for command in ("DELETE FROM storyboard_versions", "UPDATE storyboard_versions SET version=3"):
                with self.assertRaises(RaiseException), conn.transaction():
                    conn.execute(command + " WHERE request_id=%s", (first["request_id"],))
        self.assertEqual(before, snapshot())

    def test_validation_and_session_headers(self):
        self.assertEqual(self.client.post(self.url, json=self.body).status_code, 422)
        self.assertEqual(self.client.get(self.url, params=dict(review_key=self.key)).status_code, 422)
        for bad in (dict(intent="  "), dict(frame=2), dict(frame=12), dict(frame=True), dict(frame=0.0),
                    dict(base_version=-1), dict(base_version=False), dict(allowed=True), dict(lighting="a\x00b"),
                    dict(entry="x"*1001), dict(take_id="../take"), dict(take_id="take"),
                    dict(take_key=self.reference["take_key"]), dict(take_id="take", take_key="bad")):
            self.post(self.body | bad, 422)
        for bad in (dict(take_id="foreign"), dict(take_id="alt"), dict(take_id="missing"), dict(base_version=2)):
            self.post(self.body | self.reference | bad, 409)
        self.assertEqual(self.history(), [])

    def test_revision_frame_map_content_and_scope_isolation(self):
        saved = self.post(self.body)
        project, peer = self.projects()
        for replacement, work, index in ((peer, 0, 0), (project, 1, 0), (project, 0, 2)):
            scene = replacement["works"][work]
            target = scene["clips"][index]
            url = f"/api/library/{replacement['id']}/{scene['id']}/clips/{target['id']}/storyboard"
            self.history(409, url=url)
            self.post(self.body, 409, url)
            self.assertEqual(self.history(key=target["review_key"], url=url), [])
            self.post(self.body | dict(review_key=target["review_key"]), 409, url)
        for obj, key, value in ((self.work, "revision", "v2"), (self.cut["markers"][1], "frame", 2)):
            with patch.dict(obj, {key: value}):
                self.write()
                self.history(409)
                self.post(self.body, 409)
                fresh = self.projects()[0]["works"][0]["clips"][0]["review_key"]
                self.assertEqual(self.history(key=fresh), [])
        self.write()
        self.assertEqual(self.history(), [saved])
        self.edit.write_bytes(b"else")
        self.history(409)
        self.post(self.body, 409)

    def test_new_or_restored_draft_cannot_follow_a_replaced_take(self):
        project, peer = self.projects()
        self.assertNotIn("take_key", project["works"][0]["clips"][0])
        peer_key = peer["works"][0]["clips"][1]["take_key"]
        draft = self.body | self.reference
        self.post(draft | dict(take_key=peer_key), 409)
        path = self.url.removesuffix("edit/storyboard")
        params = dict(take_key=draft["take_key"])
        self.assertEqual(self.client.get(path+"take", params=params).content, b"take")
        self.assertEqual(self.client.head(path+"edit", params=params).status_code, 409)
        self.assertEqual(self.client.head(path+"take", params=dict(take_key=peer_key)).status_code, 409)
        self.take["model"] = "Another"
        self.write()
        self.post(draft, 409)
        self.assertEqual(self.client.get(path+"take", params=params).status_code, 409)
        self.assertEqual(self.client.get(path+"take").status_code, 200)
        self.assertEqual(self.history(), [])
        fresh = self.projects()[0]["works"][0]["clips"][1]["take_key"]
        self.assertEqual(self.post(draft | dict(take_key=fresh))["take_key"], fresh)

    def test_stale_take_is_redacted_without_rebinding_or_losing_notes(self):
        payload = self.body | self.reference
        saved = self.post(payload)
        missing = saved | dict(take_id=None, take_key=None, take_available=False, take_missing=True)
        for field, value in (("model", "Other"), ("provider", "loopling"), ("plan", "B"), ("take", "2")):
            with patch.dict(self.take, {field: value}):
                self.write()
                self.assertEqual(self.history(), [missing])
                self.post(payload, 409)
        self.write()
        self.assertEqual(self.history(), [saved])
        self.media.write_bytes(b"else")
        self.assertEqual(self.history(), [missing])
        self.post(payload | dict(request_id=uid(), base_version=1), 409)
        self.take["source"]["sha256"] = sha256(b"else").hexdigest()
        self.write()
        self.assertEqual(self.history(), [missing])
        self.post(payload | dict(request_id=uid(), base_version=1), 409)
        fresh = self.projects()[0]["works"][0]["clips"][1]["take_key"]
        updated = self.post(payload | dict(request_id=uid(), base_version=1, take_key=fresh))
        self.assertEqual(self.history(), [updated, missing])
        self.work["clips"].remove(self.take)
        self.write()
        self.assertTrue(all(item["take_missing"] for item in self.history()))
        self.post(payload | dict(request_id=uid(), base_version=2), 409)

    def test_concurrent_saves_and_conflicting_retries(self):
        def race(bodies):
            barrier = Barrier(2, timeout=5)

            def save(body):
                barrier.wait()
                return self.client.post(self.url, json=body, headers={"X-Session-Id": uid()}).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(save, bodies))

        self.assertEqual(race([self.body, self.body]), [200, 200])
        for change in (dict(frame=6), dict(camera="Pan"), self.reference, dict(base_version=1)):
            self.post(self.body | change, 409)
        edits = [self.body | dict(request_id=uid(), base_version=1, camera=c) for c in ("Pan", "Zoom")]
        self.assertEqual(race(edits), [200, 409])
        self.assertEqual([item["version"] for item in self.history()], [2, 1])
