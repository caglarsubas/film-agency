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

    def preflight(self, key=None, status=200):
        result = self.client.get(self.url + "/preflight", params=dict(review_key=key or self.key),
                                 headers={"X-Session-Id": uid()})
        self.assertEqual(result.status_code, status)
        if status == 200:
            data = result.json()
            self.assertIs(data["allowed"], False)
            self.assertEqual(data["panel"], "unchecked")
            self.assertEqual(data["review_key"], key or self.key)
            return data

    def test_preflight_unmarked_intro_is_not_a_shot_or_a_cut(self):
        url = self.url + "/preflight"
        self.assertEqual(self.client.get(url, params=dict(review_key=self.key)).status_code, 422)
        self.assertEqual(self.client.get(url, headers={"X-Session-Id": uid()}).status_code, 422)
        self.cut["markers"] = self.cut["markers"][1:]
        self.write()
        self.preflight(status=409)
        key = self.projects()[0]["works"][0]["clips"][0]["review_key"]
        data = self.preflight(key)
        self.assertEqual(data["unmarked_frames"], 1)
        first, last = data["shots"]
        self.assertEqual((first["frame"], first["end_exclusive"], last["frame"], last["end_exclusive"]),
                         (1, 6, 6, 12))
        self.assertIsNone(first["incoming"])
        self.assertEqual(last["incoming"]["frame"], 6)
        self.assertCountEqual(last["incoming"]["missing"], ["previous_exit", "entry"])
        self.assertEqual(self.history(key=key), [])

    def test_preflight_uses_latest_notes_per_shot_without_inheriting_fields(self):
        full = self.body | dict(entry="Enter", exit="Leave", camera="Pan", lighting="Soft", continuity="Left")
        self.post(full)
        self.post(self.body | dict(request_id=uid(), frame=1, entry="Walk", exit="Turn"))
        first, second, last = self.preflight()["shots"]
        self.assertEqual((first["frame"], first["end_exclusive"], first["version"]), (0, 1, 1))
        self.assertEqual(first["missing"], [])
        self.assertEqual(second["incoming"]["missing"], [])
        self.assertEqual(last["version"], 0)
        self.assertCountEqual(last["missing"], ["intent", "entry", "exit", "camera", "lighting", "continuity"])
        self.assertEqual(last["incoming"]["missing"], ["entry"])
        self.post(full | dict(request_id=uid(), base_version=1, exit="  ", camera="\t", continuity=""))
        data = self.preflight()
        self.assertEqual(data["unmarked_frames"], 0)
        first, second, last = data["shots"]
        self.assertEqual([s["version"] for s in data["shots"]], [2, 1, 0])
        self.assertCountEqual(first["missing"], ["exit", "camera", "continuity"])
        self.assertEqual(second["incoming"]["missing"], ["previous_exit"])
        self.assertEqual(last["incoming"]["missing"], ["entry"])

    def test_preflight_checks_reference_against_original_take(self):
        self.post(self.body | self.reference)
        self.assertEqual([s["reference"] for s in self.preflight()["shots"]], ["verified", "none", "none"])
        with patch.dict(self.take, model="Replacement"):
            self.write()
            self.assertEqual(self.preflight()["shots"][0]["reference"], "changed")
        self.write()
        self.media.write_bytes(b"else")
        self.assertEqual(self.preflight()["shots"][0]["reference"], "changed")
        self.edit.write_bytes(b"else")
        self.preflight(status=409)

    def test_preflight_only_references_catalog_and_does_not_export_evidence(self):
        self.post(self.body | self.reference | dict(intent="Unpublished shot note"))
        data = self.preflight()
        self.assertEqual(data["edition"], db.EDITION)
        self.assertEqual(set(data["guidance"]), {"intent", "entry", "exit", "camera", "lighting",
                                                "continuity", "timing", "handoff", "reference", "review"})
        catalog = {r["id"] for r in db.RULES if r["when"] == "*"}
        for ids in data["guidance"].values():
            self.assertTrue(ids and set(ids) <= catalog)
        for hidden in ("Unpublished shot note", "take_key", "sha256", "take_pin", "owner", "observation",
                       self.take["source"]["path"], self.body["request_id"], "active"):
            self.assertNotIn(hidden, json.dumps(data))

    def test_preflight_counts_current_findings_on_each_cut_and_revision(self):
        url = self.url.removesuffix("storyboard") + "continuity"
        finding = dict(request_id=uid(), cut_frame=1, severity="blocker", owner="Editor",
                       observation="Direction changes.", review_key=self.key)
        self.post(finding, url=url)
        self.post(finding | dict(request_id=uid(), severity="minor"), url=url)
        self.post(finding | dict(request_id=uid(), cut_frame=6), url=url)

        def counts(key=None):
            return [(cut["frame"], cut["open"], cut["blockers"], cut["rechecked"])
                    for shot in self.preflight(key)["shots"] if (cut := shot["incoming"])]

        self.assertEqual(counts(), [(1, 2, 1, 0), (6, 1, 1, 0)])
        status_url = url + "/" + finding["request_id"] + "/status"
        event = dict(request_id=uid(), last_event_id=finding["request_id"], status="rechecked", review_key=self.key)
        self.post(event, url=status_url)
        self.assertEqual(counts(), [(1, 1, 0, 1), (6, 1, 1, 0)])
        self.post(event | dict(request_id=uid(), last_event_id=event["request_id"], status="open"), url=status_url)
        self.assertEqual(counts(), [(1, 2, 1, 0), (6, 1, 1, 0)])
        self.work["revision"] = "v2"
        self.write()
        self.preflight(status=409)
        fresh = self.projects()[0]["works"][0]["clips"][0]["review_key"]
        self.assertEqual(counts(fresh), [(1, 0, 0, 0), (6, 0, 0, 0)])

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

    def archive_row(self, **changes):
        archive = dict(evidence=["Local source"], review=["Choose a match"],
                       feedback=["Check the closing gesture."],
                       candidates=[dict(self.reference, purpose="voice")], signals=[dict(kind="framing", frame=0, through=0)])
        return dict(self.body, project=self.project["id"], work="s04", clip="edit",
                    end_exclusive=1, archive=archive) | changes

    def test_reconstruct_dry_run_replay_and_redaction(self):
        from backend.reconstruct import Manifest, ingest
        row = self.archive_row()
        batch = Manifest(rows=[row])
        self.assertEqual(ingest(batch)["new"], 1)
        self.assertEqual(self.history(), [])
        self.assertEqual(ingest(batch, apply=True)["new"], 1)
        self.assertEqual(ingest(batch, apply=True)["repeated"], 1)
        self.assertEqual(self.history()[0]["archive"], dict(row["archive"], topics=["motion"]))
        self.assertIsNone(self.history()[0]["take_id"])
        report = self.preflight()
        self.assertEqual(report["shots"][0]["after_cut"]["candidates"], 1)
        self.assertEqual(report["shots"][0]["after_cut"]["signals"], row["archive"]["signals"])
        for secret in ("Choose a match", "closing gesture", "Local source", self.reference["take_key"]):
            self.assertNotIn(secret, json.dumps(report))
        self.post(row, 422)
        self.post(dict(self.body, request_id=uid(), base_version=1, **self.reference))
        shot = self.preflight()["shots"][0]
        self.assertEqual((shot["reference"], shot["after_cut"]["source_version"]), ("verified", 1))
        self.assertEqual(ingest(batch, apply=True)["repeated"], 1)
        self.assertEqual(len(self.history()), 2)

    def test_reconstruct_rejects_rebinding_and_bad_evidence(self):
        from backend.reconstruct import Manifest, ingest
        from fastapi import HTTPException
        row = self.archive_row()
        for patch in [dict(archive=dict(row["archive"], review=[])), dict(base_version=1),
                      dict(archive=dict(row["archive"], evidence=[])), self.reference,
                      dict(archive=dict(row["archive"], topics=["approved"]))]:
            with self.assertRaises(ValueError):
                Manifest(rows=[row | patch])
        for patch in [dict(archive=dict(row["archive"], signals=[dict(kind="flash", frame=1, through=1)])),
                      dict(archive=dict(row["archive"], candidates=[dict(self.reference,take_id="foreign")])),
                      dict(end_exclusive=6), dict(clip="alt"),dict(work="s06"), dict(review_key="a"*64)]:
            with self.assertRaises((HTTPException,ValueError)):
                ingest(Manifest(rows=[row | patch]),apply=True)
        self.media.write_bytes(b"gone")
        with self.assertRaises(ValueError):
            ingest(Manifest(rows=[row]),apply=True)
        self.assertEqual(self.history(), [])

    def test_reconstruct_atomic_with_existing_user_notes(self):
        from backend.reconstruct import Manifest, ingest
        from fastapi import HTTPException
        row = self.archive_row()
        row["archive"].update(candidates=[], signals=None, review=[])
        first = row | self.reference
        with self.assertRaises(ValueError):
            ingest(Manifest(rows=[first, first]), apply=True)
        self.assertEqual(self.history(), [])
        self.post(dict(self.body, frame=1, request_id=uid(), intent="Existing"))
        with self.assertRaises(HTTPException):
            ingest(Manifest(rows=[first, dict(row, frame=1, end_exclusive=6, request_id=uid())]), apply=True)
        self.assertEqual([r["intent"] for r in self.history()], ["Existing"])
        ingest(Manifest(rows=[first]), apply=True)
        self.assertEqual(self.preflight()["shots"][0]["reference"], "verified")
