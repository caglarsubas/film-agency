"""Synthetic marked edits and a disposable PostgreSQL database only."""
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
class ContinuityTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))
        self.file = root / "media/sample.mp4"
        self.file.parent.mkdir()
        self.file.write_bytes(b"synthetic")
        self.source = dict(path="media/sample.mp4", size=9, sha256=sha256(b"synthetic").hexdigest())
        text = dict(en="Example", tr="Örnek")
        self.clip = dict(id="edit", group="cut", title=text, description=text, source=self.source,
                         width=160, height=96, frames=12, fps=12,
                         markers=[dict(frame=i, title=text) for i in (1, 4, 5, 9)])
        self.work = dict(id="s04", title="Scene", revision="v1", stage="review", summary=text, next=text,
                         notes=[], clips=[self.clip, self.clip | dict(id="alt"), self.clip | dict(id="solo",
                                          markers=self.clip["markers"][:1])])
        self.project = dict(id=uuid4().hex, title="Film", subtitle="Example", kind="film",
                            works=[self.work, self.work | dict(id="s06")])
        self.peer = self.project | dict(id=uuid4().hex)
        self.catalog = root / "catalog.json"
        self.save()
        self.url = f"/api/library/{self.project['id']}/s04/clips/edit/continuity"
        self.key = self.projects()[0]["works"][0]["clips"][0]["review_key"]
        self.body = dict(request_id=uid(), cut_frame=4, severity="major", owner="Editor",
                         observation="Direction changes.", review_key=self.key)

    def save(self):
        self.catalog.write_text(json.dumps(dict(version=1, projects=[self.project, self.peer])))

    def projects(self):
        return self.client.get("/api/library", headers={"X-Session-Id": uid()}).json()["projects"]

    def post(self, body, status=200, url=None):
        reply = self.client.post(url or self.url, json=body, headers={"X-Session-Id": uid()})
        self.assertEqual(reply.status_code, status)
        if status == 200:
            self.assertFalse(reply.json()["allowed"])
        return reply.json()

    def history(self, status=200, key=None, url=None):
        reply = self.client.get(url or self.url, params={"review_key": key or self.key},
                                headers={"X-Session-Id": uid()})
        self.assertEqual(reply.status_code, status)
        if status == 200:
            self.assertFalse(reply.json()["allowed"])
            return reply.json()["items"]

    def test_read_across_sessions_does_not_write_to_queue_or_catalog(self):
        def snapshot():
            with db.connect() as conn:
                return self.catalog.read_bytes(), self.file.read_bytes(), conn.execute("""
                    SELECT (SELECT count(*) FROM queue_jobs) AS jobs, (SELECT count(*) FROM queue_trials) AS trials,
                           (SELECT count(*) FROM applications) AS applications""").fetchone()
        before = snapshot()
        item = self.post(self.body | dict(owner=" Editor ", observation=" Direction changes. "))
        self.assertEqual(self.post(self.body), item)
        self.assertEqual(item["owner"], "Editor")
        self.assertEqual(item["observation"], self.body["observation"])
        self.assertEqual((item["status"], item["last_event_id"]), ("open", self.body["request_id"]))
        self.assertEqual(item["updated_at"], item["created_at"])
        self.assertEqual(self.history(), [{k: v for k, v in item.items() if k != "allowed"}])
        for term in (self.source["sha256"], self.source["path"], str(self.file.parent), "source"):
            self.assertNotIn(term, json.dumps([self.projects(), item]))
        self.assertEqual(snapshot(), before)

    def test_only_real_cuts_and_valid_fields(self):
        self.assertNotIn("review_key", self.projects()[0]["works"][0]["clips"][2])
        self.assertEqual(self.client.post(self.url, json=self.body).status_code, 422)
        self.assertEqual(self.client.get(self.url, params={"review_key": self.key}).status_code, 422)
        for frame in (0, 1, 3, 12, True, 5.0, "5"):
            self.post(self.body | dict(cut_frame=frame), 422)
        for bad in (dict(owner="  "), dict(owner="x"*81), dict(observation="x"*1001), dict(observation=" "),
                    dict(observation="x\x00y"), dict(severity="approved"), dict(allowed=True), dict(status="open")):
            self.post(self.body | bad, 422)
        self.assertEqual(self.history(), [])
        for cut, severity in zip((9, 5, 4), ("blocker", "minor", "note"), strict=True):
            self.post(self.body | dict(request_id=uid(), cut_frame=cut, severity=severity))
        self.assertEqual([item["cut_frame"] for item in self.history()], [4, 5, 9])

    def test_project_work_clip_and_event_isolation(self):
        item = self.post(self.body)
        self.post(self.body | dict(observation="Replacement"), 409)
        self.post(self.body | dict(cut_frame=9), 409)
        project, peer = self.projects()
        for replacement, work, index in ((peer, 0, 0), (project, 1, 0), (project, 0, 1)):
            scene = replacement["works"][work]
            target = scene["clips"][index]
            url = f"/api/library/{replacement['id']}/{scene['id']}/clips/{target['id']}/continuity"
            self.history(409, url=url)
            self.assertEqual(self.history(key=target["review_key"], url=url), [])
            self.post(self.body | dict(review_key=target["review_key"]), 409, url)
            self.post(dict(request_id=uid(), last_event_id=item["request_id"], status="rechecked",
                           review_key=target["review_key"]), 409, url + "/" + item["request_id"] + "/status")
        self.history(404, url=self.url.replace("s04", "s01"))

    def test_playback_pinned_to_the_markers_on_screen(self):
        url = self.url.removesuffix("/continuity")
        self.assertEqual(self.client.get(url, params={"version": self.key}).content, b"synthetic")
        self.clip["markers"][2]["frame"] = 6
        self.save()
        self.assertEqual(self.client.get(url, params={"version": self.key}).status_code, 409)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_stale_cut_and_changed_bytes_never_inherit_findings(self):
        self.post(self.body)
        for obj, name, change in ((self.work, "revision", "v2"), (self.clip, "fps", 24),
                                  (self.clip, "frames", 13), (self.clip["markers"][2], "frame", 6)):
            with patch.dict(obj, {name: change}):
                self.save()
                self.history(409)
                self.post(self.body, 409)
                key = self.projects()[0]["works"][0]["clips"][0]["review_key"]
                self.assertEqual(self.history(key=key), [])
        self.save()
        self.file.write_bytes(b"different")
        self.history(409)
        self.post(self.body, 409)
        self.source["sha256"] = sha256(b"different").hexdigest()
        self.save()
        self.history(409)
        self.assertEqual(self.history(key=self.projects()[0]["works"][0]["clips"][0]["review_key"]), [])

    def test_recheck_reopen_and_immutable_evidence(self):
        first = self.post(self.body)
        finding = first["request_id"]
        url = self.url + "/" + finding + "/status"
        event = dict(request_id=uid(), review_key=self.key, last_event_id=finding, status="rechecked")
        self.post(event | dict(status="approved"), 422, url)
        self.post(event | dict(status="open"), 409, url)
        changed = self.post(event, url=url)
        self.assertEqual(changed["last_event_id"], event["request_id"])
        self.assertEqual(changed["status"], "rechecked")
        self.post(self.body | dict(request_id=event["request_id"]), 409)
        reopened = self.post(event | dict(request_id=uid(), last_event_id=event["request_id"], status="open"), url=url)
        self.assertEqual(self.post(event, url=url), changed)
        self.assertEqual(self.post(self.body), first)
        self.assertEqual(self.history(), [{k: v for k, v in reopened.items() if k != "allowed"}])
        with db.connect() as conn:
            total = conn.execute("SELECT count(*) AS n FROM continuity_events WHERE finding_id=%s", (finding,))
            self.assertEqual(total.fetchone()["n"], 3)
            for cmd in ("DELETE FROM continuity_events", "UPDATE continuity_events SET status='open'"):
                with self.assertRaises(RaiseException), conn.transaction():
                    conn.execute(cmd + " WHERE finding_id=%s", (finding,))

    def test_concurrent_creation_and_competing_rechecks(self):
        def race(url, bodies):
            barrier = Barrier(2, timeout=5)

            def send(body):
                barrier.wait()
                return self.client.post(url, json=body, headers={"X-Session-Id": uid()}).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(send, bodies))

        self.assertEqual(race(self.url, [self.body, self.body]), [200, 200])
        finding = self.body["request_id"]
        url = self.url + "/" + finding + "/status"
        transitions = [dict(request_id=uid(), review_key=self.key, last_event_id=finding, status="rechecked")
                       for _ in range(2)]
        self.assertEqual(race(url, transitions), [200, 409])
        self.assertEqual([item["status"] for item in self.history()], ["rechecked"])
