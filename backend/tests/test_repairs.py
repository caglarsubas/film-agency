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

from backend import collected, db, director, draft_pilot, reconstruct, repair_corrections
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

    def coverage(self, items):
        plan = self.current()
        comparison = dict(id=plan["id"], key=plan["key"], brief_key=plan["brief"]["key"], items=items)
        scene = dict(**self.scope, review_key=self.library.key, plans=[comparison])
        path = self.path.with_name("repair-coverage.json")
        path.write_text(json.dumps(dict(version=1, works=[scene])))
        path.chmod(0o600)
        return path

    def excerpt(self, **changes):
        return dict(dict(id="new", source="take", source_key=self.keys["new"], title="Another angle", shot="B",
                         guide_frame=3, start=1, end_exclusive=11, cue=4, use="timing",
                         finding="Missing the handle.", next_step="Keep the original."), **changes)

    def test_archive_take_never_counts_as_fresh_or_overrules_a_hold(self):
        self.post(self.feedback("alternate"))
        self.post(self.recheck("inconclusive"))
        self.edition("decision")
        before = self.get()
        item = self.excerpt()
        path = self.coverage([item])
        report = self.get()
        self.assertEqual(report["plans"][0].pop("coverage"), [dict(item, frames=12, fps=12, fit="short")])
        self.assertEqual(report, before)
        self.assertNotIn("coverage", json.dumps(self.get({})))
        for change in (dict(cue=11), dict(start=5), dict(guide_frame=1), dict(guide_frame=2),
                       dict(shot="A"), dict(source_key="0"*64), dict(use="approve"), dict(end_exclusive=13),
                       dict(id="take", source_key=self.keys["take"]), dict(cue=True), dict(shot="B", url="test")):
            with self.subTest(change=change):
                self.coverage([item | change])
                self.assertEqual(self.get(), before | dict(coverage_unavailable=True))
        self.coverage([item, item])
        self.assertEqual(self.get(), before | dict(coverage_unavailable=True))
        self.coverage([item])
        path.chmod(0o644)
        self.assertEqual(self.get(), before | dict(coverage_unavailable=True))
        path.chmod(0o600)
        for parent, key in (("work", "review_key"), ("plan", "key"), ("plan", "brief_key")):
            self.coverage([item])
            pack = json.loads(path.read_text())
            scene = pack["works"][0]
            (scene if parent == "work" else scene["plans"][0])[key] = "0"*64
            path.write_text(json.dumps(pack))
            self.assertEqual(self.get(), before | dict(coverage_unavailable=True))
        self.post(self.feedback() | dict(brief_key=before["plans"][0]["brief"]["key"]), 409)

    def test_archive_cut_fits_duration_independently_of_action(self):
        self.edition()
        lib = self.library
        clip = lib.work["clips"][2]
        self.coverage([self.excerpt(id="alt", source="cut", source_key=lib.projects()[0]["works"][0]["clips"][2]["review_key"])])
        self.assertTrue(self.get()["coverage_unavailable"])  # alternate id, same guide bytes
        data = b"older"
        media = lib.media.parent / "old.mp4"
        media.write_bytes(data)
        clip.update(source=dict(path="media/old.mp4", size=len(data), sha256=sha256(data).hexdigest()),
                    fps=10, frames=30)
        lib.write()
        key = lib.projects()[0]["works"][0]["clips"][2]["review_key"]
        for end, fit in ((20, "short"), (21, "exact"), (22, "long")):
            self.coverage([self.excerpt(id="alt", source="cut", source_key=key, end_exclusive=end, use="exclude")])
            item, = self.current()["coverage"]
            self.assertEqual((item["fit"], item["use"]), (fit, "exclude"))
        media.write_bytes(b"wrong")
        self.assertTrue(self.get()["coverage_unavailable"])

    def archive(self, historical=False):
        root = self.library.catalog.parent
        folder = root / "collected"
        folder.mkdir()
        digest = sha256(b"earlier").hexdigest()
        name = f"collected/{digest}.mp4"
        (root / name).write_bytes(b"earlier")
        fields = dict(provider="brioi", model="Example", job_key="a"*64, prompt_sha256="b"*64)
        decision = dict(**fields, kind="rehearsal", sha256=digest, evidence_sha256="c"*64,
                        project=self.scope["project"], work=None, revision=None, plans=["A"], archive_scope="S04-old")
        if historical:
            data = b"previous cut"
            proof = sha256(data).hexdigest()
            (folder / f"guide-{proof}.mp4").write_bytes(data)
            decision.update(kind="historical", plans=[], archive_scope=None,
                            window=dict(edit="s04-old", sha256=proof, size=len(data), fps=12, frames=60, start=2, stop=5))
        entry = dict(**fields, created=1, source=dict(path=name, sha256=digest, size=7), resolution=decision,
                     frames=20, fps=12, width=160, height=96, conflict=False, shots=[], suggestions=[])
        scans = [dict(provider=p, status="complete", seen=1, failed=0) for p in collected.PROVIDERS]
        index = dict(version=1, checked_at=1, providers=scans, items=[entry])
        path = folder / "collection.json"
        path.write_text(json.dumps(index))
        record = collected.read(root)
        item = self.excerpt(id=record.items[0].id, source=decision["kind"],
                            source_key=collected.archive_key(root, record, record.items[0]))
        return item, path, index

    def test_archive_rehearsal_checks_scope_and_revalidates_playback(self):
        self.edition()
        before = self.get()
        item, path, data = self.archive()
        self.coverage([item])
        report = self.get()
        self.assertEqual(report["plans"][0].pop("coverage")[0]["source"], "rehearsal")
        self.assertEqual(report, before)
        url = "/api/collected/clips/" + item["id"]
        params = dict(coverage_key=item["source_key"])
        self.assertEqual(self.client.get(url, params=params).content, b"earlier")
        self.assertEqual(self.client.get(url, params=dict(coverage_key="0"*64)).status_code, 409)
        row = data["items"][0]
        for change in (dict(fps=24), dict(conflict=True), dict(disputed=True), dict(damaged=True),
                       dict(resolution=row["resolution"] | dict(evidence_sha256="d"*64))):
            path.write_text(json.dumps(data | dict(items=[row | change])))
            self.assertEqual(self.get(), before | dict(coverage_unavailable=True))
            self.assertGreaterEqual(self.client.get(url, params=params).status_code, 400)
        for change in (dict(project=self.lesson["project"]), dict(archive_scope="S06-old")):
            path.write_text(json.dumps(data | dict(items=[row | dict(resolution=row["resolution"] | change)])))
            index = collected.read(path.parent.parent)
            key = collected.archive_key(path.parent.parent, index, index.items[0])
            self.coverage([dict(item, source_key=key)])
            self.assertEqual(self.get(), before | dict(coverage_unavailable=True))
        path.write_text(json.dumps(data | dict(items=[row, row | dict(job_key="e"*64, resolution=None)])))
        self.coverage([item])
        self.assertEqual(self.get(), before | dict(coverage_unavailable=True))

    def test_historical_clip_requires_the_original_screening(self):
        self.edition()
        item, path, _ = self.archive(historical=True)
        self.coverage([item])
        self.assertEqual(self.current()["coverage"][0]["source"], "historical")
        next(path.parent.glob("guide-*.mp4")).unlink()
        self.assertTrue(self.get()["coverage_unavailable"])
        self.assertNotIn("coverage", self.current())

    def direction(self, report, **changes):
        refs = [dict(card="transfer", clip="edit", frame=f, purpose=p, note="Watch the rim.")
                for f, p in ((1, "context"), (3, "keep"))]
        checks = [dict(kind=k, observation="Original cup moves.", test=t) for k, t in zip(
            ("action", "continuity", "timing", "joins"),
            ("Lift once.", "Keep grip.", "Two seconds.", "Match both ends."), strict=True)]
        key = repair_corrections.context_key(report, "transfer", [repair_corrections.Reference(**r) for r in refs])
        return dict(card="transfer", context_key=key, shot="B", mode="study", prompt="Full action at 25 fps.",
                    probe="Five seconds. Lift a cup once. Fincanı kaldır.", rationale="Check before replacing.",
                    checks=checks, references=refs) | changes

    def directions(self, *items):
        scene = dict(**self.scope, review_key=self.library.key, directions=items)
        path = self.path.with_name("repair-corrections.json")
        path.write_text(json.dumps(dict(version=1, works=[scene])))
        path.chmod(0o600)
        return path

    def test_local_direction_uses_three_exact_text_envelopes_and_no_evidence_in_payloads(self):
        self.edition()
        before = self.get()
        item = self.direction(before)
        self.directions(item)
        with patch.object(draft_pilot, "text_request", wraps=draft_pilot.text_request) as calls:
            data = self.get()
        packet = data["plans"][0].pop("correction")
        self.assertEqual(data, before)
        self.assertEqual(len(packet["variants"]), 3)
        self.assertEqual([c["status"] for c in packet["checks"]], ["unchecked"] * 4)
        self.assertEqual([c["owner"] for c in packet["checks"]], ["direction", "continuity", "editing", "qc"])
        self.assertNotIn(item["context_key"], json.dumps(packet))
        probes = [c.args for c in calls.call_args_list if c.args[-1] != draft_pilot.PROMPT]
        self.assertEqual([args[-1] for args in probes], [item["probe"]] * 3)
        for v, args, target in zip(packet["variants"], probes, draft_pilot.TARGETS, strict=True):
            request = draft_pilot.text_request(*args)
            body = request["payload"].get("params", request["payload"])
            self.assertEqual((body["duration"], body["resolution"], body["aspect_ratio"]), (5, "480p", "16:9"))
            self.assertEqual(v, dict(provider=target[0], model=target[1],
                                     request_sha256=sha256(draft_pilot.request_bytes(request)).hexdigest()))
            for excluded in (item["prompt"], item["rationale"], "Watch the rim.", self.lesson["feedback"]):
                self.assertNotIn(excluded, str(request))
        self.assertNotIn("correction", json.dumps(self.get({})))
        self.assertEqual(self.current()["correction"], packet)
        self.directions(dict(item, rationale="Check both angles."))
        self.assertNotEqual(self.current()["correction"]["key"], packet["key"])
        self.assertEqual(self.current()["correction"]["variants"], packet["variants"])
        self.post(self.feedback("inspect") | dict(brief_key=before["plans"][0]["brief"]["key"]))
        self.assertTrue(self.get()["corrections_unavailable"])
        self.assertNotIn("correction", self.current())

    def test_offline_agents_cannot_record_approval_or_reuse_stale_feedback(self):
        from backend.tests.test_repair_agents import record

        self.edition()
        self.directions(self.direction(self.get()))
        before = self.get()
        plan = before["plans"][0]
        raw = record(plan["correction"]["key"], self.scope, self.library.key)
        path = self.path.with_name("repair-agents.json")
        path.write_text(json.dumps(raw))
        path.chmod(0o600)
        current = self.get()
        result = current["plans"][0].pop("agent_review")
        self.assertEqual(current, before)
        self.assertTrue(result["requires_director"])
        self.assertFalse(result["allowed"])
        self.assertEqual(result["route"], "revise")
        self.assertNotIn("agent_review", json.dumps(self.get({})))
        path.write_text(json.dumps(raw | dict(approved=True)))
        self.assertEqual(self.get(), before | dict(agents_unavailable=True))
        path.write_text(json.dumps(raw))
        path.chmod(0o644)
        self.assertTrue(self.get()["agents_unavailable"])
        path.chmod(0o600)
        self.post(self.feedback("inspect") | dict(brief_key=plan["brief"]["key"]))
        self.assertTrue(self.get()["agents_unavailable"])
        self.assertEqual(self.current()["version"], 1)
        self.assertNotIn("agent_review", self.current())

    def test_study_never_releases_a_hold_or_bypasses_a_decision(self):
        for result, mode in (("partial", "study"), ("decision", "decision"), ("aligned", "preserve")):
            self.edition(result)
            before = self.get()
            item = self.direction(before)
            self.directions(item)
            if mode != "study":
                self.assertTrue(self.get()["corrections_unavailable"])
                self.directions(dict(item, mode=mode, probe=None))
            plan = self.current()
            self.assertTrue(plan["review_only"])
            self.assertIsNone(plan["prompt_delta"])
            self.assertEqual(len(plan["correction"]["variants"]), 3 if mode == "study" else 0)
            self.post(self.feedback("regenerate") | dict(brief_key=plan["brief"]["key"]), 409)
            self.path.with_name("repair-corrections.json").unlink()

    def test_rejects_malformed_or_stale_packets_without_touching_history(self):
        self.edition()
        before = self.get()
        item = self.direction(before)
        refs, checks = item["references"], item["checks"]
        for change in (dict(shot="A"), dict(context_key="c"*64), dict(probe=item["prompt"]), dict(probe=None),
                       dict(mode="preserve"), dict(allowed=True), dict(variants=[]), dict(checks=checks[:3]),
                       dict(probe="Read file:example"), dict(probe="Frame from https://example.invalid/frame"),
                       dict(checks=checks[1:]+[dict(checks[0], owner="director")]),
                       dict(checks=checks+[checks[0]]), dict(checks=checks[1:]+[dict(checks[0], status="passed")]),
                       dict(references=refs*2), dict(references=refs[:1]+[dict(refs[1], frame=12)]),
                       dict(references=refs[:1]+[dict(refs[1], card="foreign")]),
                       dict(references=refs[:1]+[dict(refs[1], clip="take")])):
            with self.subTest(change=change):
                self.directions(item | change)
                self.assertEqual(self.get(), before | dict(corrections_unavailable=True))
        path = self.directions(item, item)
        self.assertTrue(self.get()["corrections_unavailable"])
        self.directions(item)
        path.chmod(0o640)
        self.assertTrue(self.get()["corrections_unavailable"])
        self.directions(item)
        with patch.object(draft_pilot, "text_request", side_effect=ValueError):
            self.assertEqual(self.get(), before | dict(corrections_unavailable=True))
        self.edition("partial")
        self.assertTrue(self.get()["corrections_unavailable"])

    def test_archive_references_require_valid_source_frame_role_and_note(self):
        self.edition()
        source, _, _ = self.archive()
        self.coverage([source])
        before = self.get()
        item = self.direction(before)
        ref = dict(item["references"][1], clip=source["id"], frame=4, purpose="context")
        item["references"][1] = ref
        self.directions(item)
        self.assertIn("correction", self.current())
        for patch_ in (dict(frame=0), dict(frame=11), dict(purpose="keep")):
            self.directions(item | dict(references=[item["references"][0], ref | patch_]))
            self.assertTrue(self.get()["corrections_unavailable"])
        self.directions(item)
        self.coverage([source | dict(finding="Revised review.")])
        self.assertTrue(self.get()["corrections_unavailable"])
        self.coverage([source | dict(source_key="0"*64)])
        self.assertTrue(self.get()["coverage_unavailable"])
        self.assertTrue(self.get()["corrections_unavailable"])
