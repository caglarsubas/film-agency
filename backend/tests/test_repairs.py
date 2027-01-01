"""Local repair history on an isolated synthetic catalog. No jobs or approvals."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from threading import Barrier
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

from psycopg.errors import RaiseException

from backend import db, director, reconstruct
from backend.tests import test_storyboard as storyboard


uid = storyboard.uid
URL = "/api/v1/repair-plans"


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run backend.local test on a disposable database.")
class RepairTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("unexpected network")))
        self.library = lib = storyboard.StoryboardTests()
        self.addCleanup(lib.doCleanups)
        lib.setUp()
        self.client = lib.client
        self.scope = dict(project=lib.project["id"], work="s04")

        def source(name):
            data = name.encode()
            (lib.media.parent / (name + ".mp4")).write_bytes(data)
            return dict(path=f"media/{name}.mp4", size=len(data), sha256=sha256(data).hexdigest())

        self.source = lib.cut | dict(id="past", source=source("past"))
        lib.peer["works"] = [lib.work | dict(id="past", clips=[self.source])]
        lib.work["clips"].extend([
            lib.take | dict(id="new", take="2", source=source("new")),
            lib.take | dict(id="other", plan="B", take="3", source=source("other")),
        ])
        lib.write()
        target, peer = lib.projects()
        self.keys = {c["id"]: c["take_key"] for c in target["works"][0]["clips"] if "take_key" in c}
        self.foreign = target["works"][1]["clips"][1]
        self.lesson = dict(id="history", source="Earlier cut", project=peer["id"], work="past", clip="past",
                           review_key=peer["works"][0]["clips"][0]["review_key"], frame=1, tag="contact",
                           title="Contact", feedback="Private source note", fix="Trim on release.",
                           outcome="A visible transfer.", rule="Follow both hands.", number=None, decision_key=None)
        self.plan = dict(id="transfer", marker=1, start=2, end_exclusive=5, title="Transfer", focus="Hands",
                         reason="The cup jumps.", preserve="Keep the lamp.", change="Delay the release.",
                         check="Trace the rim.", tags=["contact"], route="inspect", take_plan="A", brief_version=1)
        self.work = dict(**self.scope, clip="edit", review_key=lib.key, plans=[self.plan])
        self.pack = dict(version=1, lessons=[self.lesson], works=[self.work])
        self.path = lib.catalog.parent / "reviews" / "repair-lessons.json"
        self.path.parent.mkdir(mode=0o700)
        self.write()
        self.brief = lib.body | lib.reference | dict(frame=1, entry="Lift", exit="Lower", camera="Wide",
                                                      lighting="Soft", continuity="Match grip")
        lib.post(self.brief)

    def write(self):
        self.path.write_text(json.dumps(self.pack))
        self.path.chmod(0o600)

    def get(self, params=None, status=200):
        result = self.client.get(URL, params=self.scope if params is None else params, headers={"X-Session-Id": uid()})
        self.assertEqual(result.status_code, status, result.text[:150])
        for source in (self.source["source"], self.library.take["source"]):
            for field in ("path", "sha256"):
                self.assertNotIn(source[field], result.text)
        if status == 200:
            self.assertEqual(result.headers["cache-control"], "no-store")
            data = result.json()
            self.assertIs(data["allowed"], False)
            self.assertIs(data["network"], False)
            self.assertEqual(data["submissions"], 0)
            return data
        self.assertNotIn(self.lesson["feedback"], result.text)

    def current(self):
        return self.get()["plans"][0]

    def post(self, body, status=200):
        result = self.client.post(URL, json=body, headers={"X-Session-Id": uid()})
        self.assertEqual(result.status_code, status, result.text[:150])
        if status == 200:
            data = result.json()
            self.assertIs(data["allowed"], False)
            self.assertEqual(data["request_id"], body["request_id"])
            self.assertEqual(data["version"], body["base_version"] + 1)
            return data

    def feedback(self, route="regenerate"):
        plan = self.current()
        return dict(**self.scope, plan=plan["id"], key=plan["key"], base_version=plan["version"],
                    request_id=uid(), kind="feedback", frame=3, note="Watch the thumb.", route=route)

    def recheck(self, outcome="improved"):
        body = self.feedback()
        del body["route"]
        return body | dict(kind="recheck", outcome=outcome, take_id="new", take_key=self.keys["new"],
                           take_frame=7, adjacent=True, preserved=True, note="Checked the rim at both cuts.")

    def test_missing_pack_and_scoped_views(self):
        index = self.get({})
        self.assertEqual(len(index["works"]), 1)
        self.assertNotIn("lessons", index)
        self.assertNotIn("plans", index)
        self.assertNotIn(self.lesson["feedback"], json.dumps(index))
        scoped = self.get()
        self.assertEqual([r["id"] for r in scoped["lessons"]], ["history"])
        self.assertNotIn(self.lesson["review_key"], json.dumps(scoped))
        self.assertNotIn(self.lesson["project"], json.dumps(scoped))
        plan, = scoped["plans"]
        self.assertEqual(plan["reference"], "take")
        self.assertNotIn("take", plan["candidate_ids"])
        self.assertEqual(plan["lesson_ids"], ["history"])
        self.assertEqual((plan["state"], plan["version"], plan["events"]), ("planned", 0, []))
        self.assertFalse(plan.get("prompt_delta"))
        self.assertIn("new", plan["candidate_ids"])
        self.assertNotIn("foreign", plan["candidate_ids"])
        self.assertNotIn("other", plan["candidate_ids"])
        with patch.dict(os.environ, PICTAL_LIBRARY=""):
            self.assertEqual(self.get({})["works"], [])
        self.path.unlink()
        self.assertEqual(self.get({})["works"], [])
        self.assertFalse(self.path.exists())

    def test_scoping_validation_and_session(self):
        body = self.feedback()
        self.assertEqual(self.client.get(URL).status_code, 422)
        self.assertEqual(self.client.post(URL, json=body).status_code, 422)
        headers = {"X-Session-Id": uid()}
        self.assertEqual(self.client.request("GET", URL, json={}, headers=headers).status_code, 422)
        self.assertEqual(self.client.post(URL, json=body, params=self.scope, headers=headers).status_code, 422)
        for params in (dict(project=self.scope["project"]), dict(work="s04"), dict(live="true"),
                       [("project", self.scope["project"]), ("work", "s04"), ("work", "s06")]):
            self.get(params, 422)
        for change in (dict(project=self.lesson["project"]), dict(work="s06")):
            self.get(self.scope | change, 409)
            self.post(body | change, 409)
        for change in (dict(plan="other"), dict(key="0"*64), dict(frame=1), dict(frame=5)):
            self.post(body | change, 409)
        for change in (dict(frame=True), dict(base_version=False), dict(note=" "), dict(note="x"*601),
                       dict(kind="approve"), dict(route="submit"), dict(allowed=True), dict(outcome="improved")):
            self.post(body | change, 422)
        self.assertEqual(self.current()["version"], 0)

    def test_invalid_evidence_boundaries_and_source_identity(self):
        body = self.feedback()
        for row, change in ((self.pack, dict(allowed=True)), (self.plan, dict(end_exclusive=7)),
                            (self.plan, dict(start=0)), (self.plan, dict(marker=2)),
                            (self.plan, dict(tags=["unknown"])), (self.lesson, dict(review_key="0"*64)),
                            (self.work, dict(review_key="0"*64)), (self.lesson, dict(frame=12))):
            with self.subTest(change=change), patch.dict(row, change):
                self.write()
                self.get(status=409)
                self.post(body, 409)
        self.write()
        self.path.chmod(0o644)
        self.get(status=409)
        self.write()
        for file in (self.library.media.parent / "past.mp4", self.library.edit):
            original = file.read_bytes()
            file.write_bytes(b"else")
            self.get(status=409)
            self.post(body, 409)
            file.write_bytes(original)
        self.assertEqual(self.current()["events"], [])

    def test_route_changes_never_create_jobs_or_approval(self):
        def snapshot():
            with db.connect() as conn:
                counts = conn.execute("""SELECT (SELECT count(*) FROM queue_jobs) AS jobs,
                    (SELECT count(*) FROM queue_trials) AS trials, (SELECT count(*) FROM applications) AS apps,
                    (SELECT count(*) FROM storyboard_versions) AS briefs""").fetchone()
            return counts, self.path.read_bytes(), self.library.catalog.read_bytes(), self.library.edit.read_bytes()

        before = snapshot()
        for route in ("inspect", "edit", "alternate", "regenerate", "edit"):
            body = self.feedback(route)
            self.post(body)
            plan = self.current()
            self.assertEqual((plan["state"], plan["route"]), ("feedback", route))
            self.assertEqual(bool(plan.get("prompt_delta")), route == "regenerate")
            if route == "regenerate":
                self.assertTrue(plan["prompt_delta"].startswith("Guide frames 2–4. Hands\n"))
                for text in (self.plan["preserve"], self.plan["change"], self.plan["check"],
                             body["note"], self.lesson["rule"]):
                    self.assertIn(text, plan["prompt_delta"])
                for key in ("source", "feedback", "fix", "outcome"):
                    self.assertNotIn(self.lesson[key], plan["prompt_delta"])
            self.assertEqual(len(plan["events"]), plan["version"])
        self.assertEqual(before, snapshot())

    def test_recheck_requires_feedback_new_matching_take_and_both_checks(self):
        self.post(self.recheck(), 409)
        self.post(self.feedback())
        check = self.recheck()
        for change in (dict(take_id="take", take_key=self.keys["take"]),
                       dict(take_id="other", take_key=self.keys["other"]),
                       dict(take_id="foreign", take_key=self.foreign["take_key"]),
                       dict(take_key=self.keys["take"]), dict(take_frame=12)):
            self.post(check | change, 409)
        for change in (dict(adjacent=False), dict(preserved=False), dict(route="edit"),
                       dict(take_frame=True), dict(outcome="approved")):
            self.post(check | change, 422)
        saved = self.post(check)
        self.assertEqual(self.post(check), saved)
        after = self.current()
        self.assertEqual((after["state"], after["version"]), ("improved", 2))
        self.assertNotIn("new", after["candidate_ids"])
        self.assertFalse(after.get("prompt_delta"))
        self.post(self.recheck(), 409)

    def test_regressed_take_cannot_be_reused_for_a_later_correction(self):
        self.post(self.feedback())
        self.post(self.recheck("regressed") | dict(preserved=False))
        self.assertEqual(self.current()["state"], "regressed")
        self.post(self.feedback("alternate"))
        self.post(self.recheck(), 409)
        plan = self.current()
        self.assertEqual(plan["state"], "feedback")
        self.assertNotIn("new", plan["candidate_ids"])
        self.assertEqual([e["version"] for e in plan["events"]], [1, 2, 3])
        self.assertFalse(plan.get("prompt_delta"))

    def edition(self, result="different"):
        shots = [dict(code="A", start=0, end_exclusive=50, action="Wait."),
                 dict(code="B", start=50, end_exclusive=100, action="Use the second handle.")]
        check = dict(result=result, expected="Grasp once.", observed="Contact is repeated.",
                     next_step="Hold the handle.", points=[1, 3, 9])
        self.work["edition"] = dict(revision="v1", attempt=2, fps=25, frames=100, shots=shots,
                                    source_digest="a"*64, bindings=[dict(id="transfer", codes=["B"], assessment=check)])
        self.write()
        return self.work["edition"]

    def test_independent_clocks_and_earlier_feedback(self):
        original = self.feedback()
        self.post(original)
        edition = self.edition()
        self.assertNotIn("brief", self.get({})["works"][0])
        p = self.current()
        self.assertEqual((p["state"], p["route"], p["version"], p["prompt_delta"]), ("planned", "edit", 1, None))
        self.assertTrue(p["events"][0]["earlier"])
        self.assertEqual(p["key"], original["key"])
        self.assertEqual(p["brief"]["shots"], edition["shots"][1:])
        self.assertNotIn("source_digest", p["brief"])
        stamp = dict(brief_key=p["brief"]["key"])
        self.post(self.feedback(), 409)
        self.post(self.recheck() | stamp, 409)
        self.post(self.feedback() | stamp | dict(frame=50), 409)
        body = self.feedback() | stamp | dict(note="New observation.")
        self.post(body)
        self.post(body)
        p = self.current()
        self.assertEqual((p["state"], p["version"]), ("feedback", 2))
        for text in ("New observation.", "50–99", "Hold the handle.", "Use the second handle.", "Grasp once."):
            self.assertIn(text, p["prompt_delta"])
        for text in ("Wait.", self.plan["change"], original["note"], self.lesson["feedback"]):
            self.assertNotIn(text, p["prompt_delta"])
        self.post(self.recheck() | stamp)
        self.assertEqual(self.current()["state"], "improved")

    def test_older_comparisons_remain_visible_without_reusing_take_or_old_repair(self):
        self.post(self.feedback())
        self.post(self.recheck("inconclusive"))
        self.edition()
        p = self.current()
        self.assertEqual(p["state"], "planned")
        self.assertNotIn("new", p["candidate_ids"])
        self.assertTrue(all(e["earlier"] for e in p["events"]))
        self.post(self.feedback() | dict(brief_key=p["brief"]["key"]))
        self.assertNotIn("Checked the rim", self.current()["prompt_delta"])

    def test_checked_question_cannot_overrule_a_script_hold(self):
        self.plan["review_only"] = True
        for result in ("different", "aligned", "decision", "partial"):
            with self.subTest(result=result):
                self.edition(result)
                p = self.current()
                self.assertTrue(p["review_only"])
                self.post(self.feedback() | dict(brief_key=p["brief"]["key"]), 409)
        self.plan["review_only"] = False
        for result in ("aligned", "decision", "partial"):
            self.edition(result)
            p = self.current()
            self.assertTrue(p["review_only"])
            self.post(self.feedback() | dict(brief_key=p["brief"]["key"]), 409)
            self.post(self.feedback("inspect") | dict(brief_key=p["brief"]["key"]))
            self.assertIsNone(self.current()["prompt_delta"])

    def test_new_script_resets_current_cycle_and_rejects_outdated_writes(self):
        ed = self.edition()
        key = self.current()["brief"]["key"]
        self.post(self.feedback() | dict(brief_key=key))
        old = self.feedback() | dict(brief_key=key)
        for obj, difference in ((ed, dict(source_digest="b"*64)), (ed, dict(attempt=3)),
                                (ed["shots"][1], dict(action="New action.")),
                                (ed["bindings"][0]["assessment"], dict(points=[2, 3]))):
            with patch.dict(obj, difference):
                self.write()
                p = self.current()
                self.assertNotEqual(p["brief"]["key"], key)
                self.assertEqual((p["state"], p["prompt_delta"]), ("planned", None))
                self.post(old, 409)
        self.work.pop("edition")
        self.write()
        self.get(status=409)

    def test_missing_or_malformed_script_links_fail_closed(self):
        ed = self.edition()
        link = ed["bindings"][0]
        for row, difference in ((ed, dict(revision="v2")), (ed, dict(frames=101)),
                                (ed, dict(bindings=[])), (ed, dict(bindings=[link, link])),
                                (ed["shots"][0], dict(start=1)), (ed["shots"][1], dict(start=49)),
                                (ed["shots"][1], dict(code="A")), (link, dict(id="other")),
                                (link, dict(codes=["Z"])), (link, dict(codes=["B", "A"])),
                                (link, dict(codes=["A", "A"])), (link["assessment"], dict(result="approved")),
                                (link["assessment"], dict(points=[1, 8])), (link["assessment"], dict(points=[3, 12])),
                                (link["assessment"], dict(points=[3, 3])), (link["assessment"], dict(points=[4, 2]))):
            with self.subTest(difference=difference), patch.dict(row, difference):
                self.write()
                self.get(status=409)
        self.write()
        self.assertEqual(self.current()["version"], 0)

    def test_version_gap_or_script_hold_blocks_regeneration_without_closing_feedback(self):
        original = self.feedback()
        data = dict(state="measured", cases=[dict(kind="presence", points=[dict(frame=3, result="version_gap")])])
        with patch("backend.repairs.semantic.read_semantic", return_value=data):
            plan = self.current()
            self.assertTrue(plan["review_only"])
            self.assertNotEqual(plan["key"], original["key"])
            self.assertIn("F3 version gap", plan["reason"])
            self.post(self.feedback(), 409)
            self.post(self.feedback("inspect"))
        self.plan["review_only"] = True
        self.write()
        self.post(self.feedback(), 409)
        self.assertIsNone(self.current()["prompt_delta"])

    def test_failed_attempt_guides_next_correction(self):
        self.post(self.feedback())
        check = self.recheck("regressed")
        self.post(check)
        self.assertIsNone(self.current()["prompt_delta"])
        self.post(self.feedback())
        self.assertIn(check["note"], self.current()["prompt_delta"])

    def test_voice_only_take_is_excluded_from_picture_rechecks(self):
        lib = self.library
        original = next(c for c in lib.work["clips"] if c["id"] == "new")
        lib.work["clips"].extend([original | dict(id="voice-copy"), lib.take | dict(id="guide-copy", source=lib.cut["source"])])
        lib.write()
        row = self.library.archive_row(request_id=uid())
        row["archive"]["candidates"] = [dict(take_id="new", take_key=self.keys["new"], purpose="voice")]
        result = reconstruct.ingest(reconstruct.Manifest(rows=[row]), apply=True)
        self.assertEqual(result["new"], 1)
        self.assertEqual(self.current()["candidate_ids"], [])
        self.post(self.feedback("alternate"))
        self.post(self.recheck(), 409)

    def test_director_decision_needs_the_same_accepted_comparison(self):
        self.lesson.update(number=8, decision_key="e" * 24)
        self.write()
        self.get(status=409)
        case = dict(number=8, project=self.lesson["project"], id="result-" + "a" * 24)
        record = SimpleNamespace(**case, key=self.lesson["decision_key"])
        board = SimpleNamespace(cases=[record])
        view = dict(allowed=False, cases=[case], unavailable=0)
        with (patch.object(director, "board_at", return_value=board),
              patch.object(director, "comparisons", return_value=view)):
            self.get(status=409)
            case["decision"] = dict(number=8, status="accepted", recorded_at=1)
            scoped = self.get()
            self.assertEqual(scoped["lessons"][0]["number"], 8)
            self.assertNotIn(record.key, json.dumps(scoped))
            body = self.feedback()
            for change in (dict(project=self.scope["project"]), dict(id="result-" + "b" * 24)):
                with patch.dict(case, change):
                    self.get(status=409)
                    self.post(body, 409)
            record.key = "d" * 24
            self.get(status=409)
            self.post(body, 409)

    def test_alias_of_reference_or_compared_take_is_never_an_alternative(self):
        lib = self.library
        original = next(c for c in lib.work["clips"] if c["id"] == "new")
        lib.work["clips"].extend([lib.take | dict(id="alias", take="4"), original | dict(id="copy", take="5")])
        lib.write()
        self.assertEqual(self.current()["candidate_ids"], ["new"])
        self.post(self.feedback())
        check = self.recheck("regressed")
        for c in lib.projects()[0]["works"][0]["clips"]:
            if c["id"] in ("alias", "copy"):
                self.post(check | dict(take_id=c["id"], take_key=c["take_key"]), 409)
        self.post(check)
        self.assertEqual(self.current()["candidate_ids"], [])
        self.assertEqual(self.current()["route"], "inspect")

    def test_missing_candidate_never_validates_a_recheck(self):
        self.post(self.feedback("alternate"))
        check = self.recheck("inconclusive") | dict(adjacent=False, preserved=False)
        video = self.library.media.parent / "new.mp4"
        video.write_bytes(b"bad")
        self.post(check, 409)
        video.write_bytes(b"new")
        self.post(check)
        self.assertEqual(self.current()["state"], "inconclusive")
        self.assertEqual(self.current()["version"], 2)
        video.write_bytes(b"bad")
        self.assertEqual(self.current()["state"], "stale")
        self.post(self.feedback(), 409)

    def test_concurrent_feedback_is_idempotent_and_optimistic(self):
        def race(first, second):
            barrier = Barrier(2, timeout=5)

            def submit(body):
                barrier.wait()
                return self.client.post(URL, json=body, headers={"X-Session-Id": uid()}).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(submit, (first, second)))

        body = self.feedback()
        self.assertEqual(race(body, body), [200, 200])
        self.post(body | dict(note="Conflicting retry."), 409)
        self.post(body | dict(request_id=uid()), 409)
        self.assertEqual(race(self.feedback("edit"), self.feedback("inspect")), [200, 409])
        self.assertEqual(self.current()["version"], 2)

    def test_changed_lesson_cannot_inherit_history_or_edit_the_previous_record(self):
        first = self.feedback()
        self.post(first)
        with patch.dict(self.lesson, rule="Keep the hand in view."):
            self.write()
            plan = self.current()
            self.assertNotEqual(plan["key"], first["key"])
            self.assertEqual(plan["events"], [])
            self.post(first, 409)
        self.write()
        with db.connect() as conn:
            for sql in ("DELETE FROM repair_events", "UPDATE repair_events SET version=4"):
                with self.assertRaises(RaiseException), conn.transaction():
                    conn.execute(sql + " WHERE request_id=%s", (first["request_id"],))
        self.assertEqual(self.current()["version"], 1)

    def test_new_brief_invalidates_old_evidence_and_blocks_writes(self):
        self.post(self.feedback())
        check = self.recheck()
        self.library.post(self.brief | dict(base_version=1, request_id=uid(), entry="Turn"))
        plan = self.current()
        self.assertEqual(plan["state"], "stale")
        self.assertFalse(plan.get("prompt_delta"))
        self.post(check, 409)
        self.post(self.feedback("inspect"), 409)
