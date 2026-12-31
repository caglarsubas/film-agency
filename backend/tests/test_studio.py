"""Read-only production reporting on disposable, fictional edits and takes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import db
from backend.main import app
from backend.tests.test_browser import server


def uid():
    return str(uuid4())


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Temporary PostgreSQL only")
class ProductionChecks(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.root)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                   headers={"X-Session-Id": uid()}))
        (self.root / "media").mkdir()
        self.media = self.root / "media/sample.mp4"
        self.media.write_bytes(b"sample")
        text = dict(en="Bridge", tr="Köprü")
        source = dict(path="media/sample.mp4", size=6, sha256=sha256(b"sample").hexdigest())
        self.edit = dict(id="a", title=text, description=text, group="cut", source=source,
                         frames=100, fps=24, width=160, height=96,
                         markers=[dict(frame=f, title=text) for f in (4, 6, 12)])
        take = dict(self.edit, id="take", group="take", markers=[], plan="P01", take="T01",
                    provider="brioi", model="HappyWan")
        work = dict(id="w", title="First", revision="v1", stage="review", summary=text, next=text,
                    notes=[], clips=[self.edit, dict(self.edit, id="mix", group="mix"),
                                     dict(self.edit, id="short", markers=[]),
                                     dict(self.edit, id="other", fps=25), take,
                                     dict(take, id="unlabelled", provider="loopling", plan=None)])
        self.project = uuid4().hex
        project = dict(id=self.project, title="Example", subtitle="Local", kind="film",
                       works=[work, dict(work, id="x")])
        (self.root / "catalog.json").write_text(json.dumps(dict(version=1, projects=[
            project, dict(project, id=uid())])))
        self.path = f"/api/library/{self.project}/w/clips/a/"
        self.scope = dict(project=self.project, work="w")
        self.key = self.listing()["edits"][0]["review_key"]

    def listing(self):
        result = self.client.get("/api/v1/productions").json()
        self.assertFalse(result["allowed"])
        return result["projects"][0]["works"][0]

    def report(self, **query):
        res = self.client.get("/api/v1/shot-checks", params=query)
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("sample.mp4", res.text)
        data = res.json()
        self.assertIs(data["allowed"], False)
        self.assertEqual((data["panel"], data["edition"]), ("unchecked", db.EDITION))
        return data["projects"]

    def test_scoped_semantic_counts_and_private_text(self):
        from backend.tests.test_semantic import example
        path = self.root / "reviews" / "semantic" / (self.key + ".json")
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(example(self.key, [0,4,6,12], 100)))
        work = self.report(**self.scope)[0]["works"][0]
        self.assertEqual(work["edits"][0]["semantic"]["conflict"], 1)
        self.assertNotIn("semantic",work["edits"][1])
        self.assertNotIn("private note", json.dumps(work))
        params = dict(review_key=self.key)
        detail = self.client.get(self.path+"storyboard/preflight", params=params).json()
        self.assertNotIn("private note",json.dumps(detail))
        self.assertEqual(detail["semantic"]["cases"][0]["status"],"conflict")
        private = self.client.get(self.path+"storyboard",params=params).json()
        self.assertEqual(private["semantic"]["cases"][0]["source"],"private note")
        self.assertFalse(private["allowed"])

    def test_timing_is_per_work_and_counts_exclude_unmarked_media(self):
        row = self.listing()
        self.assertEqual((row["unmarked_edits"], row["takes"], row["labelled_takes"]), (1, 2, 1))
        self.assertEqual([c["timing_group"] for c in row["edits"]], [1, 1, 2])
        self.assertNotIn("checks", row["edits"][0])
        single, = self.report(**self.scope, clip="mix")
        edit, = single["works"][0]["edits"]
        self.assertEqual((edit["unmarked_frames"], edit["shots"], edit["timing_group"]), (4, 3, 1))
        self.assertEqual(edit["checks"]["cuts_without_findings"], 2)
        self.assertEqual(edit["checks"]["missing_briefs"], 3)
        self.assertEqual(edit["checks"]["missing_handoffs"], 2)

    def test_aggregate_matches_latest_pinned_detail_and_isolates_shared_frames(self):
        for frame, entry, exit in [(4, "", "Step"), (6, "Walk", "")]:
            saved = self.client.post(self.path + "storyboard", json=dict(
                review_key=self.key, request_id=uid(), frame=frame, base_version=0, intent="",
                entry=entry, exit=exit, camera="", lighting="", continuity=""))
            self.assertEqual(saved.status_code, 200)
        for severity in ["blocker", "note"]:
            made = self.client.post(self.path + "continuity", json=dict(
                review_key=self.key, request_id=uid(), cut_frame=6, owner="Unlisted",
                severity=severity, observation="Missing movement."))
            self.assertEqual(made.status_code, 200)
        projects = self.report()
        rows = [edit for p in projects for w in p["works"] for edit in w["edits"]]
        self.assertEqual(len(rows), 12)
        first = rows[0]["checks"]
        self.assertEqual(first, dict(cuts=2, partial_briefs=2, missing_briefs=1, missing_handoffs=1,
                                     verified_references=0, changed_references=0, open_findings=2,
                                     blockers=1, rechecked=0, cuts_without_findings=1))
        self.assertTrue(all(e["checks"]["open_findings"] == 0 and e["checks"]["missing_briefs"] == 3
                            for e in rows[1:]))
        self.assertNotIn("Unlisted", json.dumps(projects))
        detail = self.client.get(self.path + "storyboard/preflight", params=dict(review_key=self.key)).json()
        self.assertEqual(first["missing_handoffs"], sum(bool(s["incoming"]["missing"]) for s in detail["shots"][1:]))
        self.assertEqual(detail["shots"][0]["title"], self.edit["title"])

    def test_unavailable_source_never_returns_an_empty_pass(self):
        self.media.write_bytes(b"broken")
        self.assertEqual(self.listing()["edits"][0]["review_key"], self.key)
        row = self.report(**self.scope)[0]["works"][0]["edits"][0]
        self.assertEqual(row["state"], "unavailable")
        self.assertIsNone(row["checks"])
        self.assertEqual(self.client.get(self.path + "storyboard/preflight",
                                         params={"review_key": self.key}).status_code, 409)

    def test_invalid_scope_cannot_broaden_query_and_schema_requires_session(self):
        for params, status in [({"work":"w"}, 422), ({"project":self.project, "clip":"a"}, 422),
                               ({"projects":"all"}, 422), ({"project":"absent"}, 404),
                               (dict(self.scope, clip="short"), 404)]:
            self.assertEqual(self.client.get("/api/v1/shot-checks", params=params).status_code, status)
        for resource in ("openapi.json", "productions", "shot-checks", "takes", "comparisons"):
            route = "/api/v1/" + resource
            self.assertEqual(self.client.get(route, headers={"X-Session-Id":"bad"}).status_code, 422)
            self.assertEqual(self.client.post(route).status_code, 405)
        paths = self.client.get("/api/v1/openapi.json").json()["paths"]
        self.assertIn("/api/v1/shot-checks", paths)
        ids = [op["operationId"] for path in paths.values() for op in path.values()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_take_pagination_and_settings_leave_notes_and_prompts_out(self):
        def page(**fields):
            return self.client.get("/api/v1/takes", params=dict(self.scope, **fields)).json()
        first = page(limit=1)
        self.assertEqual((first["total"], first["next_offset"]), (2, 1))
        self.assertIsNone(page(limit=1, offset=1)["next_offset"])
        self.assertEqual(page(provider="brioi")["items"], first["items"])
        self.assertNotIn("source", json.dumps(first))
        self.assertEqual(len(first["items"][0]["take_key"]), 64)
        self.assertEqual(self.client.get("/api/v1/takes", params=dict(self.scope, limit=101)).status_code, 422)
        response = self.client.post(f"/api/comparisons/{self.project}/w", json=dict(
            request_id=uid(), revision="v1", prompt="Private", seconds=4, aspect="16:9", plan="P01",
            take="T01", variants=[dict(provider="brioi", model="HappyWan", mode="standard", height=480,
                                         seed=0, clip_id="take", override="Private input", note="Private note")]))
        self.assertEqual(response.status_code, 200)
        report = self.client.get("/api/v1/comparisons", params=self.scope).json()
        self.assertNotIn("Private", json.dumps(report))
        self.assertEqual(report["items"][0]["variants"][0]["model"], "HappyWan")
        self.assertIs(report["allowed"], False)

    def test_saved_draft_summary_excludes_payload_and_stale_claims(self):
        rows = [dict(provider=p, model=model, mode=mode, height=480, seed=None,
                     clip_id=None, override="Hidden text" if i == 2 else "", note="Hidden note")
                for i, (p, model, mode) in enumerate([("brioi", "HappyWan", "standard"),
                                                     ("higgsfield", "Seedance 2.5", "unlimited"),
                                                     ("loopling", "Kling 4.5", "text_or_frames")])]
        path = f"/api/comparisons/{self.project}/w"
        data = dict(request_id=uid(), revision="v1", prompt="Hidden prompt", seconds=5, aspect="16:9",
                    plan="P01", take="T01", variants=rows)
        self.assertEqual(self.client.post(path, json=data).status_code, 200)
        full = self.client.get(path + "/" + data["request_id"] + "/draft").json()
        def summary():
            return self.client.get("/api/v1/comparisons", params=self.scope).json()["items"][0]
        report = summary()
        for secret in ("Hidden", "payload", "prompt", data["request_id"]):
            self.assertNotIn(secret, json.dumps(report))
        check = report["text_draft"]
        self.assertFalse(check["allowed"] or check["network"] or check["submissions"])
        self.assertEqual(check["variants"], [{k: v for k, v in item.items() if k != "payload"}
                                            for item in full["variants"]])
        rows[1].update(seed=0)
        self.assertEqual(self.client.post(path, json=dict(data, request_id=uid())).status_code, 200)
        self.assertNotIn("text_draft", summary())

    def test_cli_mcp_retries_and_api_use_one_local_history(self):
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root)))

        def counts():
            with db.connect() as conn:
                return conn.execute("""SELECT (SELECT count(*) FROM queue_jobs) AS jobs,
                    (SELECT count(*) FROM queue_trials) AS trials,
                    (SELECT count(*) FROM applications) AS applications""").fetchone()

        before = counts()
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        port = listener.getsockname()[1]
        with server(listener):
            conn = HTTPConnection("127.0.0.1", port, timeout=8)
            conn.request("GET", "/api/v1/productions", headers={"X-Session-Id":uid()})
            self.assertEqual(conn.getresponse().status, 200)
            conn.close()
            subprocess.run(["node", "clients/roundtrip.mjs"], cwd=db.ROOT, timeout=45, check=True,
                           env=dict(PATH=os.environ["PATH"], FILM_TEST_SOCKET=os.environ["FILM_TEST_SOCKET"],
                                    PICTAL_TEST_PROJECT=self.project, PICTAL_PORT=str(port)))
        self.assertEqual(before, counts())
        self.assertEqual(self.report(**self.scope)[0]["works"][0]["edits"][0]["checks"]["blockers"], 1)

    def test_numeric_analysis_matching_scope_and_stale_files(self):
        folder=self.root/"reviews"/"analysis"
        folder.mkdir(parents=True)
        path=folder/(self.key+".json")
        data=dict(version=2,frames=100,review_key=self.key,source_frames=None,captions=None,speech_windows=None,
                  audio_windows=None,voice_windows=None,cues=[dict(kind="change",frame=2,through=2,value=11)])
        path.write_text(json.dumps(data))

        def read(suffix="preflight"):
            res=self.client.get(self.path+"storyboard/"+suffix,params=dict(review_key=self.key))
            self.assertEqual(res.status_code,200)
            self.assertFalse(res.json()["allowed"])
            return res.json()["analysis"]
        self.assertEqual(read()["cues"][0]["frame"],2)
        data["comparisons"]=[dict(frame=5,source="Record",feedback="Private direction",
                                  observed="Gesture",status="review",next="Watch again")]
        path.write_text(json.dumps(data))
        self.assertEqual(read()["comparisons"], [dict(frame=5,status="review")])
        local = self.client.get(self.path+"storyboard",params=dict(review_key=self.key))
        self.assertEqual(local.json()["analysis"]["comparisons"],data["comparisons"])
        self.assertNotIn("Private direction",json.dumps(self.report(**self.scope)))
        self.assertEqual(self.report(**self.scope)[0]["works"][0]["edits"][0]["analysis"]["cues"],1)
        for change in (dict(frames=99),dict(review_key="a"*64),dict(private="Hidden"),
                       dict(cues=[dict(kind="speech_trim",frame=0,through=9,value=1,take_id="take",take_key="a"*64)]),
                       dict(cues=[dict(kind="border",frame=0,through=100,value=1)])):
            path.write_text(json.dumps(data|change))
            self.assertEqual(read(),dict(state="unavailable"))
        path.unlink()
        self.assertIsNone(read())
