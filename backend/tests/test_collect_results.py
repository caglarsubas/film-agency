"""Exercise completed-job collection, archive replay and the local read-only projection."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from araclar import collect_results as collector, director_frames, draft_archive, record_director, rest_history
from backend import collected, director, library
from backend.main import app
from backend.tests.test_pilot_videos import make_clip
from backend.tests.test_rest_history import item, loop


def generation():
    return dict(id=str(uuid4()), type="video", status="completed", model="seedance_2_5", createdAt=123.25,
                params={"draft": True, "prompt": "private test text"},
                results=dict(rawUrl=f"https://{draft_archive.HOST}/example.mp4"))


def pages(*rows):
    return [dict(cursor=None, items=list(rows), next_cursor=None)]


def digest(data):
    return sha256(data).hexdigest()


class CollectionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as folder:
            cls.media = {p: make_clip(Path(folder)/(p+".mp4"), color).read_bytes()
                         for p, color in zip(collected.PROVIDERS, ("blue", "red", "green"), strict=True)}

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.data = self.root / "collection-input"
        self.data.mkdir(mode=0o700)
        self.view = self.root / "collected/view"
        self.local = self.root / "library"
        self.local.mkdir()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.local)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                   headers={"X-Session-Id": str(uuid4())}))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("external network")))
        self.hg = generation()
        self.results = dict(higgsfield=self.hg, brioi=item(), loopling=dict(loop(), created=100))
        self.get = self.enterContext(patch.object(rest_history, "_read", side_effect=lambda p, j: self.results[p]))
        self.hg_get = self.enterContext(patch.object(draft_archive, "transfer",
            side_effect=lambda url, dst: dst.write_bytes(self.media["higgsfield"])))
        self.brioi = self.enterContext(patch.object(rest_history, "download_content",
            side_effect=lambda job, dst: dst.write(self.media["brioi"])))
        self.transport = self.enterContext(patch("http.client.HTTPSConnection"))
        self.response = self.transport.return_value.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.getheader.side_effect = lambda name, default=None: default
        self.response.read.side_effect = [self.media["loopling"], b""]
        self.assignments = [dict(provider=p, id=r["id"], model=r["model"], sha256=digest(self.media[p]),
                                 prompt_sha256=None, project="one", work="scene", revision="v1", plan="P1", take="T1")
                            for p, r in self.results.items()]
        label = dict(en="Example", tr="Deneme")
        self.clip = dict(id="existing", group="cut", title=label, description=label,
                         source=dict(path="edits/one.mp4", size=22, sha256="1"*64),
                         frames=60, width=854, height=480, fps=12.0)
        self.work = dict(id="scene", title="Scene", revision="v1", stage="review",
                         summary=label, next=label, notes=[], clips=[self.clip])
        self.catalog = dict(version=1, projects=[dict(id="one", title="Example", subtitle="Example",
                                                     kind="film", works=[self.work])])

    def inputs(self, rows):
        path = self.data / "assignments.json"
        path.write_text(json.dumps(rows))
        path.chmod(0o600)

    def mount(self):
        (self.local / "catalog.json").write_text(json.dumps(self.catalog))
        for folder, source in (("collected", self.view), ("incoming", self.root/"drafts/media")):
            shutil.copytree(source, self.local / folder, dirs_exist_ok=True)

    def report(self):
        self.mount()
        response = self.client.get("/api/collected")
        self.assertEqual(response.status_code, 200)
        for value in [self.hg["id"], "task_sample", "vgen_sample", "private test", "example.mp4", "sig=test",
                      "sha256", "job_key", "revision", "evidence", "history"]:
            self.assertNotIn(value, response.text)
        # A scope may be the word "source", never expose a source field.
        self.assertNotRegex(response.text, r'"source"\s*:')
        return response.json()

    def test_full_scan_each_provider_resolves_its_own_job_and_bytes(self):
        self.inputs(self.assignments)
        result = collector.collect(self.root, pages(self.hg))
        self.assertEqual((result["downloaded"], result["total"], result["damaged"]), (3, 3, 0))
        self.assertEqual([row["status"] for row in result["providers"]], ["complete","known_only","known_only"])
        self.transport.assert_called_once_with("media.loopling.ai", timeout=45)
        self.transport.return_value.request.assert_called_once_with(
            "GET", "/a.mp4?sig=test", headers={"Accept-Encoding": "identity"})
        self.brioi.assert_called_once()
        self.assertEqual(self.brioi.call_args[0][0], "task_sample")
        report = self.report()
        self.assertIs(report["allowed"], False)
        self.assertEqual(len(report["items"]), 3)
        for entry in report["items"]:
            self.assertEqual((entry["status"], entry["plan"], entry["take"]), ("linked", "P1", "T1"))
            path = "/api/collected/clips/" + entry["id"]
            expected = self.media[entry["provider"]]
            self.assertEqual(self.client.get(path).content, expected)
            partial = self.client.get(path, headers={"Range":"bytes=12-32"})
            self.assertEqual((partial.status_code, partial.content), (206, expected[12:33]))
            self.assertEqual(self.client.get("/api/library/one/scene/clips/" + entry["clip"]).content, expected)
            self.assertEqual(self.client.post(path).status_code, 405)
        for file in self.root.glob("collected/**/*.json"):
            self.assertNotIn("sig=test", file.read_text())
            self.assertNotIn("https://", file.read_text())
            self.assertNotIn("private test text", file.read_text())
        self.assertEqual(collector.collect(self.root, pages(self.hg, self.hg))["downloaded"], 0)
        self.assertEqual((self.hg_get.call_count,self.brioi.call_count,self.transport.call_count), (1,1,1))
        self.assertEqual(collector.collect(self.root)["total"], 3)
        self.assertEqual(self.get.call_count, 4)

    def test_conflicting_shots_stale_versions_and_repaired_evidence(self):
        row = self.assignments[0]
        self.inputs([row, dict(row, plan="P2")])
        collector.collect(self.root, pages(self.hg))
        result = self.report()["items"][0]
        self.assertEqual(result["reason"], "conflict")
        self.assertEqual([x["plan"] for x in result["candidates"]], ["P1", "P2"])
        for change in (dict(model="other"), dict(revision="v2"), dict(sha256="a"*64),
                       dict(prompt_sha256="b"*64), dict(sha256=None)):
            self.inputs([dict(row, **change)])
            collector.collect(self.root)
            self.assertEqual(self.report()["items"][0]["status"], "review")
        self.inputs([row])
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["status"], "linked")
        self.work["revision"] = "v2"
        self.assertEqual(self.report()["items"][0]["status"], "review")
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)

    def audit(self, kind="shared", plans=("P1", "P2"), *, proof=None, evidence=None, **changes):
        item = self.assignments[0]
        decision = dict(provider=item["provider"], model=item["model"], sha256=item["sha256"],
                        job_key=collected.job_key(item["provider"], item["id"]),
                        prompt_sha256=digest(self.hg["params"]["prompt"].encode()),
                        kind=kind, project="one", work="scene", revision="v1", plans=list(plans))
        decision.update(changes)
        fields = evidence or dict(history={"record": 1}, visual={"frames": [2, 8]})
        raw = json.dumps(dict(resolution=decision, **fields) if proof is None else proof).encode()
        file = self.data / "evidence" / (digest(raw) + ".json")
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(raw)
        file.chmod(0o600)
        inputs = self.data / "resolutions.json"
        inputs.write_text(json.dumps([dict(decision, evidence_sha256=digest(raw))]))
        inputs.chmod(0o600)
        return file

    def test_shared_use_requires_exact_assignment_set_and_bound_evidence(self):
        row = dict(self.assignments[0], take=None)
        rows = [row, dict(row, plan="P2")]
        self.inputs(rows)
        proof = self.audit()
        collector.collect(self.root, pages(self.hg))
        result = self.report()["items"][0]
        self.assertEqual((result["status"],result["reason"],result["plans"]), ("linked","shared",["P1","P2"]))
        self.assertIsNone(result["plan"])
        self.assertIsNone(result["take"])
        self.assertEqual(result["candidates"], [])
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 2)
        proof.write_bytes(b"{}")
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        for changes in ({"proof":{}}, {"model":"wrong"}, {"sha256":"a"*64}, {"prompt_sha256":None},
                        {"revision":"v2"}, {"plans":["P1","P3"]}, {"kind":"alternate"}):
            self.audit(**changes)
            collector.collect(self.root)
            self.assertEqual(self.report()["items"][0]["reason"], "conflict")
            self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)
        self.audit()
        for records in (rows[:1],rows+[dict(row,plan="P3")],rows+[self.assignments[0]],[]):
            self.inputs(records)
            collector.collect(self.root)
            self.assertEqual(self.report()["items"][0]["reason"], "conflict")

    def test_observed_window_verifies_both_files_and_stays_out_of_current_work(self):
        collector.collect(self.root, pages(self.hg))
        data = self.media["brioi"]
        window = dict(edit="guide-v2", start=10, stop=34, fps=12.0, frames=60, size=len(data), sha256=digest(data))
        guide = self.view / ("guide-" + digest(data) + ".mp4")
        guide.write_bytes(data)
        self.audit("historical", [], work=None, revision=None, window=window)
        collector.collect(self.root)
        row = self.report()["items"][0]
        self.assertEqual((row["status"], row["reason"], row["work"], row["plan"]), ("linked","historical",None,None))
        self.assertEqual(row["window"], dict(edit="guide-v2",start=10,stop=34,fps=12.0))
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)
        url = "/api/collected/clips/" + row["id"] + "/guide"
        self.assertEqual(self.client.get(url, headers={"Range":"bytes=4-20"}).content, data[4:21])
        self.assertEqual(self.client.post(url).status_code, 405)
        guide.write_bytes(b"x" * len(data))
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        self.assertEqual(self.client.get(url).status_code, 409)
        with self.assertRaises(ValueError):
            collected.Window(**dict(window,stop=61))

    def test_legacy_targets_do_not_become_current_picture_takes(self):
        collector.collect(self.root, pages(self.hg))
        for kind in ("voice_test", "rehearsal"):
            self.audit(kind, ["A02"], work=None, revision=None)
            collector.collect(self.root)
            row = self.report()["items"][0]
            self.assertEqual((row["status"],row["reason"],row["archive_plans"]), ("linked",kind,["A02"]))
            self.assertTrue(all(row[k] is None for k in ("work","clip","plan","take")))
            self.assertNotIn("plans", row)
            self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)
            self.audit(kind, ["A02"])
            with self.assertRaises(ValueError):
                collector.collect(self.root)

    def test_archive_record_needs_separate_evidence_and_no_catalog_target(self):
        collector.collect(self.root, pages(self.hg))
        settings = dict(kind="archive_record", plans=["A02"], archive_scope="Run-2",
                        project=None, work=None, revision=None)
        history = dict(record_sha256="a"*64)
        visual = dict(source_frames=60, matched_frames=56, reference_sha256="b"*64)
        for change in (dict(matched_frames=1), dict(matched_frames=61), dict(source_frames=61),
                       dict(reference_sha256="a"*64), dict(reference_sha256=None)):
            self.audit(**settings, evidence=dict(history=history, visual=dict(visual, **change)))
            collector.collect(self.root)
            self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        self.audit(**settings, evidence=dict(history=history, visual=visual))
        collector.collect(self.root)
        row = self.report()["items"][0]
        self.assertEqual((row["status"], row["reason"], row["archive_scope"], row["archive_plans"]),
                         ("linked", "archive_record", "Run-2", ["A02"]))
        self.assertTrue(all(row[k] is None for k in ("project", "work", "clip", "plan", "take")))
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)
        self.inputs(self.assignments[:1])
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        for change in (dict(project="one"), dict(archive_scope=None), dict(archive_scope="../bad"),
                       dict(plans=[]), dict(kind="other_project", plans=[])):
            self.audit(**dict(settings, **change))
            with self.assertRaises(ValueError):
                collector.collect(self.root)

    def test_local_rescan_selects_only_noted_or_explicit_sources_and_never_mutates_index(self):
        from araclar import review_collected

        collector.collect(self.root, pages(self.hg))
        self.audit("rehearsal", ["A2"], work=None, revision=None, match_note="count_mismatch")
        collector.collect(self.root)
        index = self.view / "collection.json"
        prior = index.read_bytes()
        result = self.report()["items"][0]["id"]
        rows = review_collected.review(self.root)
        self.assertEqual([r["id"] for r in rows], [result])
        self.assertTrue(rows[0]["holds"])
        self.assertEqual(rows[0]["holds"][0]["state"], "identical_gray")
        self.assertEqual(review_collected.review(self.root, result), rows)
        with self.assertRaises(ValueError):
            review_collected.review(self.root, "missing")
        self.assertEqual(index.read_bytes(), prior)

    def test_continuity_is_bound_to_source_and_private_notes_are_never_projected(self):
        collector.collect(self.root, pages(self.hg))
        cue = dict(scope="source", check="inventory", frames=[0, 15, 59], length=60, fps=12.0,
                   inventory=dict(expected=6, opening=7, closing=6))

        def review(**changes):
            evidence = dict(history={"private": 1}, visual={"private": 2}, continuity=dict(cue, **changes))
            path = self.audit("rehearsal", ["A2"], work=None, revision=None, match_note="count_mismatch",
                              evidence=evidence)
            collector.collect(self.root)
            return path, self.report()["items"][0]

        path, row = review()
        self.assertEqual(row["continuity"], cue)
        self.assertNotIn("private", str(row))
        path.write_text("{}")
        collector.collect(self.root)
        self.assertNotIn("continuity", self.report()["items"][0])
        for bad in (dict(length=61), dict(fps=24), dict(guide_frames=[1, 5]), dict(frames=[1, 60]),
                    dict(frames=[5, 1]), dict(frames=[3, 3]), dict(frames=[True, 3]), dict(comment="private"),
                    dict(check="unknown"), dict(scope="approved"), dict(inventory=None),
                    dict(inventory=dict(expected=6, opening=6, closing=5)), dict(scope="limited")):
            with self.subTest(bad=bad):
                _, row = review(**bad)
                self.assertEqual(row["reason"], "conflict")
                self.assertNotIn("continuity", row)
        for target, reason in ((60, "conflict"), (72, "rehearsal")):
            _, row = review(check="duration", inventory=None, target_frames=target)
            self.assertEqual(row["reason"], reason)

    def test_cut_context_needs_the_pinned_interval_and_a_valid_guide(self):
        collector.collect(self.root, pages(self.hg))
        data = self.media["brioi"]
        window = dict(edit="old", start=10, stop=30, fps=12.0, frames=60, size=len(data), sha256=digest(data))
        guide = self.view / ("guide-" + digest(data) + ".mp4")
        guide.write_bytes(data)
        for frames in ([30, 35], [12, 60], [12, 35]):
            cue = dict(scope="edit", check="set_change", frames=[0, 15], length=60, fps=12.0,
                       guide_frames=frames)
            self.audit("historical", [], work=None, revision=None, window=window, match_note="layer",
                       evidence=dict(history={"a": 1}, visual={"b": 1}, continuity=cue))
            collector.collect(self.root)
            row = self.report()["items"][0]
            self.assertEqual(row.get("continuity"), cue if frames == [12, 35] else None)
        guide.write_bytes(b"x" * len(data))
        self.assertNotIn("continuity", self.report()["items"][0])

    def director_card(self):
        collector.collect(self.root, pages(self.hg))
        data = self.media["brioi"]
        window = dict(edit="older", start=10, stop=30, fps=12.0, frames=60, size=len(data), sha256=digest(data))
        (self.view / ("guide-" + digest(data) + ".mp4")).write_bytes(data)
        cue = dict(scope="review", check="eyeline", frames=[0, 59], length=60, fps=12.0, guide_frames=[9, 10])
        proof = self.audit("historical", [], work=None, revision=None, window=window, match_note="layer",
                           evidence=dict(history={"record": 1}, visual={"checked": 1}, continuity=cue))
        collector.collect(self.root)
        row, = self.report()["items"]
        self.assertEqual(row["continuity"], cue)
        # The guide can show adjacent context outside the matching interval.
        pair = dict(title=dict(en="Compare the turn", tr="Dönüşü karşılaştır"),
                    left=dict(label=dict(en="Last source", tr="Son kaynak"), kind="source", frame=59),
                    right=dict(label=dict(en="Before cut", tr="Kesme öncesi"), kind="guide", frame=9))
        return director.Card(id=row["id"], proof=proof.stem, project="one", number=1, basis="director",
                             title=dict(en="Doorway", tr="Kapı eşiği"),
                             history=dict(en="Keep the original axis.", tr="İlk aksı koru."),
                             observation=dict(en="The actor turns.", tr="Oyuncu dönüyor."),
                             recommendation=dict(en="Check the door.", tr="Kapıyı kontrol et."), pairs=[pair])

    def test_director_board_is_separate_read_only_and_uses_verified_images(self):
        url = "/api/collected/director"
        card = self.director_card()
        self.assertEqual(self.client.get(url).json(), dict(allowed=False, cases=[], unavailable=0))
        index = self.view / "collection.json"
        original = index.read_bytes()
        board = director_frames.prepare(self.root, [card])
        self.assertEqual(index.read_bytes(), original)
        self.assertEqual(director.Board.model_validate_json((self.view / "director.json").read_bytes()), board)
        report = self.report()
        for value in (card.title.en, card.history.tr, card.observation.en, card.recommendation.tr, card.proof, "still-"):
            self.assertNotIn(value, str(report))
        before = {p: p.read_bytes() for p in self.local.rglob("*") if p.is_file()}
        request = self.client.build_request("GET", url)
        del request.headers["X-Session-Id"]
        self.assertEqual(self.client.send(request).status_code, 422)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        for value in (card.proof, self.hg["id"], "private test", "still-", "sha256"):
            self.assertNotIn(value, response.text)
        result = response.json()
        self.assertIs(result["allowed"], False)
        self.assertEqual(result["unavailable"], 0)
        case, = result["cases"]
        self.assertEqual((case["id"], case["basis"], case["history"]), (card.id, "director", card.history.model_dump()))
        pair, = case["pairs"]
        images = board.cases[0].images
        self.assertNotEqual(images[0].digest, images[1].digest)
        self.assertEqual(self.client.post(url).status_code, 405)
        for side, frame, kind, edit, photo in (("left", 59, "source", None, images[0]),
                                                ("right", 9, "guide", "older", images[1])):
            row = pair[side]
            self.assertEqual((row["frame"], row["kind"], row["edit"], row["fps"]), (frame, kind, edit, 12.0))
            image = self.client.get(row["url"])
            self.assertEqual(image.headers["content-type"], "image/jpeg")
            self.assertTrue(image.content.startswith(b"\xff\xd8"))
            self.assertEqual(digest(image.content), photo.digest)
            self.assertEqual(self.client.get(row["url"], headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            self.assertEqual(self.client.post(row["url"]).status_code, 405)
        self.assertEqual({p: p.read_bytes() for p in self.local.rglob("*") if p.is_file()}, before)

    def test_director_stale_files_and_replaced_evidence_hide_case_and_old_url(self):
        url = "/api/collected/director"
        card = self.director_card()
        case, = director_frames.prepare(self.root, [card]).cases
        self.mount()
        entry, = collected.read(self.local).items
        still = self.client.get(url).json()["cases"][0]["pairs"][0]["left"]["url"]
        hidden = dict(allowed=False, cases=[], unavailable=1)
        for media in (entry.source, entry.resolution.window.media(), case.images[0].source()):
            file = self.local / media.path
            good = file.read_bytes()
            file.write_bytes(b"x" * len(good))
            self.assertEqual(self.client.get(url).json(), hidden)
            self.assertIn(self.client.get(still).status_code, (404, 409))
            file.write_bytes(good)
            self.assertEqual(self.client.get(still).status_code, 200)
        change = library.Text(en="Inspect both angles.", tr="İki açıyı da incele.")
        new = card.model_copy(update={"recommendation": change})
        director_frames.prepare(self.root, [new])
        self.mount()
        self.assertEqual(self.client.get(still).status_code, 404)
        updated = self.client.get(url).json()["cases"][0]["pairs"][0]["left"]["url"]
        self.assertNotEqual(updated, still)
        # A valid replacement proof for the same media must not inherit old notes.
        proof = json.loads((self.data / "evidence" / (card.proof + ".json")).read_bytes())
        window = proof.pop("resolution")["window"]
        proof["history"]["record"] = 2
        self.audit("historical", [], work=None, revision=None, window=window, match_note="layer", evidence=proof)
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["status"], "linked")
        self.assertEqual(self.client.get(url).json(), hidden)
        self.assertEqual(self.client.get(updated).status_code, 404)

    def test_editorial_acceptance_is_atomic_idempotent_and_bound_to_reviewed_card(self):
        card = self.director_card()
        case, = director_frames.prepare(self.root, [card]).cases
        original = (self.view / "collection.json").read_bytes()
        ledger = self.view / "director-decisions.json"
        for keys in ([], [case.key, "a" * 24], [case.key] * 2):
            with self.assertRaises(ValueError):
                record_director.record(self.root, keys)
            self.assertFalse(ledger.exists())
        self.assertEqual(record_director.record(self.root, [case.key]), 1)
        saved = ledger.read_bytes()
        self.assertEqual(record_director.record(self.root, [case.key]), 0)
        self.assertEqual(ledger.read_bytes(), saved)
        self.assertEqual((self.view / "collection.json").read_bytes(), original)
        report = self.report()
        self.assertFalse(report["allowed"])
        url = "/api/collected/director"
        shown = self.client.get(url).json()
        self.assertFalse(shown["allowed"])
        stamp = shown["cases"][0]["decision"]
        self.assertEqual(stamp, dict(number=case.number, status="accepted", recorded_at=director.ledger(
            self.view).decisions[0].recorded_at))
        self.assertEqual(report["items"][0]["continuity"]["decision"], stamp)
        self.assertEqual(self.client.post(url).status_code, 405)
        ledger.write_bytes(b"{}")
        self.assertNotIn("decision", self.report()["items"][0]["continuity"])
        self.assertEqual(self.client.get(url).status_code, 503)
        ledger.write_bytes(saved)
        other = card.model_copy(update={"recommendation": library.Text(en="Hold.", tr="Bekle.")})
        director_frames.prepare(self.root, [other])
        self.assertNotIn("decision", self.report()["items"][0]["continuity"])
        self.assertNotIn("decision", self.client.get(url).json()["cases"][0])
        with self.assertRaises(ValueError):
            record_director.record(self.root, [case.key])

    def test_editorial_acceptance_requires_verified_stills(self):
        case, = director_frames.prepare(self.root, [self.director_card()]).cases
        record_director.record(self.root, [case.key])
        (self.view / Path(case.images[0].source().path).name).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            record_director.record(self.root, [case.key])
        self.assertNotIn("decision", self.report()["items"][0]["continuity"])

    def test_repeated_focus_cannot_cross_the_frame_boundary(self):
        for update in (dict(left=-.1), dict(top=.9), dict(fraction=0)):
            with self.assertRaises(ValueError):
                director.Focus(**dict(dict(left=.2,top=.2,fraction=.3), **update))

    def test_director_rejects_out_of_range_frames_and_duplicate_cards(self):
        card = self.director_card()
        for side in ("left", "right"):
            bad = card.model_copy(deep=True)
            getattr(bad.pairs[0], side).frame = 60
            with self.assertRaises((ValueError, RuntimeError)):
                director_frames.prepare(self.root, [bad])
        with self.assertRaises((ValueError, RuntimeError)):
            director_frames.prepare(self.root, [card.model_copy(update={"project": "two"})])
        self.assertFalse((self.view / "director.json").exists())
        case, = director_frames.prepare(self.root, [card]).cases
        before = (self.view / "director.json").read_bytes()
        with self.assertRaises((ValueError, RuntimeError)):
            director_frames.prepare(self.root, [card, card.model_copy(update={"number": 2})])
        with self.assertRaises(ValueError):
            director.Board(version=1, cases=[case, case.model_copy(update={"id": "result-" + "a"*24})])
        self.assertEqual((self.view / "director.json").read_bytes(), before)

    def test_comparison_screening_is_context_only_and_has_an_independent_clock(self):
        card = self.director_card()
        entry = self.media["brioi"]
        side = card.pairs[0].right
        side.kind = "reference"
        side.reference = director.Reference(project="one",edit="earlier",sha256=digest(entry),size=len(entry),
                                            fps=12.0,frames=60)
        for key, wrong in (("project","two"), ("fps",24.0), ("frames",59)):
            bad = card.model_copy(deep=True)
            setattr(bad.pairs[0].right.reference,key,wrong)
            with self.assertRaises(ValueError):
                director_frames.prepare(self.root,[bad])
        director_frames.prepare(self.root,[card])
        self.mount()
        data = self.client.get("/api/collected/director").json()
        reference = data["cases"][0]["pairs"][0]["right"]
        self.assertEqual((reference["id"],reference["edit"]), (None,"earlier"))
        self.assertEqual(self.client.get(reference["url"]).status_code,200)

    def test_director_comparison_requires_an_independent_pin_within_the_same_project(self):
        card = self.director_card()
        second = dict(generation(), params=dict(self.hg["params"], draft=False))
        self.hg_get.side_effect = lambda url, dst: dst.write_bytes(self.media["loopling"])
        collector.collect(self.root, pages(second))
        decisions = self.data / "resolutions.json"
        original = json.loads(decisions.read_text())
        self.assignments[0].update(id=second["id"], sha256=digest(self.media["loopling"]))

        def compare(project):
            pin = self.audit("rehearsal", ["A1"], project=project, work=None, revision=None)
            decisions.write_text(json.dumps(original + json.loads(decisions.read_text())))
            collector.collect(self.root)
            self.mount()
            other, = [e for e in collected.read(self.local).items if e.id != card.id]
            self.assertEqual(other.resolution.evidence_sha256, pin.stem)
            card.pairs[0].right = director.Moment(label=card.title, kind="source", frame=0,
                                                  other=director.Pin(id=other.id, proof=pin.stem))
            return other.id

        compare("two")
        with self.assertRaises((ValueError, RuntimeError)):
            director_frames.prepare(self.root, [card])
        other_id = compare("one")
        director_frames.prepare(self.root, [card])
        self.mount()
        url = "/api/collected/director"
        pair, = self.client.get(url).json()["cases"][0]["pairs"]
        self.assertEqual((pair["left"]["id"], pair["right"]["id"]), (card.id, other_id))
        compare("two")
        self.assertEqual(self.client.get(url).json()["unavailable"], 1)
        self.assertEqual(self.client.get(pair["left"]["url"]).status_code, 404)

    def test_director_can_identify_a_failed_rehearsal_without_promoting_it(self):
        collector.collect(self.root, pages(self.hg))
        settings = dict(kind="rehearsal", plans=["A2"], work=None, revision=None,
                        archive_scope="test", match_note="failed_rehearsal")
        self.audit(**settings)
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        self.audit(**settings, evidence=dict(history={"director_decision": "failed_rehearsal"},
                                             visual={"frames": [0, 59]}))
        collector.collect(self.root)
        row = self.report()["items"][0]
        self.assertEqual((row["status"], row["match_note"], row["archive_plans"]),
                         ("linked", "failed_rehearsal", ["A2"]))
        self.assertTrue(all(row[k] is None for k in ("work", "plan", "clip", "take")))
        self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)
        for update in (dict(kind="voice_test"), dict(archive_scope=None), dict(kind="alternate")):
            self.audit(**dict(settings, **update))
            with self.assertRaises(ValueError):
                collector.collect(self.root)

    def test_review_note_does_not_link_or_expose_unverified_details(self):
        collector.collect(self.root, pages(self.hg))
        args = dict(kind="project_only", plans=[], work=None, revision=None)
        proof = self.audit(**args, match_note="action_mismatch")
        collector.collect(self.root)
        row = self.report()["items"][0]
        self.assertEqual((row["status"], row["match_note"], row["plan"]), ("review", "action_mismatch", None))
        proof.unlink()
        collector.collect(self.root)
        row = self.report()["items"][0]
        self.assertEqual(row["reason"], "conflict")
        self.assertNotIn("match_note", row)
        for note in ("layer", "discarded", "free_text"):
            self.audit(**args, match_note=note)
            with self.assertRaises(ValueError):
                collector.collect(self.root)

    def test_earlier_use_preserves_unnumbered_clip_and_blocks_overrides(self):
        collector.collect(self.root, pages(self.hg))
        data = self.media["higgsfield"]
        self.clip.update(group="take", provider="higgsfield", model="Seedance 2.5",
                         source=dict(path=f"incoming/{self.hg['id']}.mp4", size=len(data), sha256=digest(data)))
        self.audit("rehearsal", ["A"], archive_scope="Old-1", work=None, revision=None)
        collector.collect(self.root)
        row = self.report()["items"][0]
        self.assertEqual((row["reason"], row["archive_scope"], row["clip"], row["work"]),
                         ("rehearsal", "Old-1", None, None))
        clip, = library.snapshot()[1][0].works[0].clips
        self.assertEqual((clip.id, clip.display_plan), ("existing", None))
        self.clip.update(plan="A", take="T2")
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        self.clip.update(plan=None, take=None)
        self.audit("rehearsal", ["A"], project="different", work=None, revision=None)
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")

    def test_scoped_candidates_and_older_work_are_review_only(self):
        collector.collect(self.root, pages(self.hg))
        for kind, plans, scope in (("visual_candidate", ["P2","P1"], {}),
                                   ("project_only", [], dict(work=None, revision=None)),
                                   ("other_project", [], dict(project=None, work=None, revision=None))):
            self.audit(kind, plans, **scope)
            collector.collect(self.root)
            row = self.report()["items"][0]
            self.assertEqual((row["status"], row["reason"], row["plan"], row["clip"]), ("review",kind,None,None))
            self.assertEqual([item["plan"] for item in row["candidates"]], plans)
            self.assertNotIn("plans", row)
            self.assertEqual(len(library.snapshot()[1][0].works[0].clips), 1)

    def test_alternate_keeps_pins_and_never_supersedes_a_recorded_job(self):
        collector.collect(self.root, pages(self.hg))
        body = self.media["higgsfield"]
        self.clip.update(group="take",provider="higgsfield",model="Seedance 2.5",
                         source=dict(path=f"incoming/{self.hg['id']}.mp4",size=len(body),sha256=digest(body)))
        self.mount()
        old = library.base_catalog(self.local)[0].works[0]
        pin = library.reference_key("one",old,old.clips[0])
        for kind,plans in (("alternate",["P2"]), ("alternate",["P2","P3"]), ("edit_source",["P2"])):
            self.audit(kind, plans)
            collector.collect(self.root)
            row = self.report()["items"][0]
            self.assertEqual((row["reason"],row["plans"],row["clip"],row["take"]), (kind,plans,"existing",None))
            work = library.snapshot()[1][0].works[0]
            self.assertEqual(len(work.clips), 1)
            self.assertEqual(library.reference_key("one",work,work.clips[0]),pin)
            self.assertEqual(work.clips[0].display_plan, "P2" if len(plans)==1 else None)
        self.inputs(self.assignments[:1])
        collector.collect(self.root)
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")

    def test_same_length_corruption_blocks_link_and_playback(self):
        self.inputs(self.assignments[:1])
        collector.collect(self.root, pages(self.hg))
        video = next((self.root/"drafts/media").glob("*.mp4"))
        good = self.report()["items"][0]
        video.write_bytes(b"x" * video.stat().st_size)
        self.assertEqual(collector.collect(self.root)["damaged"], 1)
        bad = self.report()
        self.assertFalse(bad["items"][0]["playable"])
        self.assertEqual(bad["providers"][0]["archived"], 0)
        self.assertEqual(bad["items"][0]["reason"], "conflict")
        self.assertEqual(self.client.get("/api/collected/clips/"+good["id"]).status_code, 409)
        video.write_bytes(self.media["higgsfield"])
        self.assertEqual(collector.collect(self.root)["damaged"], 0)
        self.assertEqual(self.report()["items"], [good])

    def test_prompt_only_is_never_promoted_and_slot_collisions_need_review(self):
        other = dict(generation(), params=dict(self.hg["params"], draft=False))
        self.inputs(self.assignments[:1])
        self.hg_get.side_effect = lambda url, dst: dst.write_bytes(
            self.media["brioi"] if dst.parent == self.view else self.media["higgsfield"])
        collector.collect(self.root, pages(self.hg,other))
        self.assertCountEqual([x["reason"] for x in self.report()["items"]], ["exact_job","prompt_only"])
        self.inputs(self.assignments[:1]+[dict(self.assignments[0], id=other["id"], sha256=digest(self.media["brioi"]))])
        collector.collect(self.root)
        self.assertEqual([x["reason"] for x in self.report()["items"]], ["conflict","conflict"])

    def test_pagination_rejection_and_expiry_preserve_verified_results(self):
        p = dict(cursor=None, next_cursor=123.25, items=[self.hg])
        q = dict(cursor=123.25, next_cursor=None, items=[])
        self.assertEqual(collector.higgsfield([p, q])[1], "complete")
        for invalid in ([p], [p, p], [p, dict(q, next_cursor=123.25)], [p,dict(q,error="failure")]):
            rows,status,_ = collector.higgsfield(invalid)
            self.assertEqual((len(rows),status), (1,"partial"))
        self.inputs(self.assignments[:1])
        collector.collect(self.root, pages(self.hg))
        invalid = dict(self.hg, model="conflicting")
        report = collector.collect(self.root, pages(self.hg, invalid))
        self.assertEqual(report["providers"][0]["failed"], 1)
        for _ in range(2):
            self.assertEqual(collector.collect(self.root, pages())["total"], 1)
            self.assertEqual(self.report()["items"][0]["reason"], "conflict")
        collector.collect(self.root, pages(self.hg))
        self.assertEqual(self.report()["items"][0]["status"], "linked")

    def test_wrong_host_or_redirect_never_archived_others_continue(self):
        self.inputs(self.assignments)
        self.response.status = 302
        report = collector.collect(self.root, pages(dict(self.hg, results={"rawUrl":"https://other.invalid/x.mp4"})))
        self.assertEqual((report["total"],report["downloaded"]), (1,1))
        self.assertEqual([p["failed"] for p in report["providers"]], [1,0,1])
        self.hg_get.assert_not_called()
        self.response.read.assert_not_called()
        self.assertEqual(self.report()["items"][0]["provider"], "brioi")

    def test_bad_clip_states_and_failed_lookups(self):
        self.inputs(self.assignments)
        self.get.side_effect = ValueError("not_configured")
        result = collector.collect(self.root, pages(dict(self.hg,status="failed"),
            dict(self.hg, type="image"),dict(self.hg,results={"previewSource":"input"})))
        self.assertEqual(result["total"], 0)
        self.assertEqual([s["failed"] for s in result["providers"]],[3,1,1])
        self.assertEqual(result["providers"][1]["status"],"not_configured")
        self.hg_get.assert_not_called()
        self.transport.assert_not_called()

    def test_existing_catalog_pin_unchanged_while_visible_shot_updates(self):
        self.inputs(self.assignments[:1])
        collector.collect(self.root, pages(self.hg))
        body = self.media["higgsfield"]
        self.clip.update(group="take",provider="higgsfield",model="Seedance 2.5",
                         source=dict(path=f"incoming/{self.hg['id']}.mp4",size=len(body),sha256=digest(body)))
        self.mount()
        old = library.base_catalog(self.local)[0].works[0]
        pin = library.reference_key("one", old,old.clips[0])
        clips = self.client.get("/api/library").json()["projects"][0]["works"][0]["clips"]
        self.assertEqual(len(clips), 1)
        self.assertEqual((clips[0]["plan"],clips[0]["take_key"]), ("P1",pin))
        self.clip.update(provider="brioi")
        self.assertEqual(self.report()["items"][0]["reason"], "conflict")

    def test_invalid_index_does_not_break_base_catalog_or_leak_private_data(self):
        collector.collect(self.root, pages(self.hg))
        self.mount()
        path = self.local / "collected/collection.json"
        path.write_text(path.read_text().replace("incoming/","../"))
        reply = self.client.get("/api/collected")
        self.assertEqual(reply.status_code, 503)
        self.assertNotIn(self.hg["id"], reply.text)
        self.assertEqual(self.client.get("/api/library").status_code, 200)
        self.assertEqual(self.client.post("/api/collected").status_code, 405)

    def test_connected_tool_adapter_only_reads_completed_videos_stops_on_lost_cursor(self):
        first = dict(items=[self.hg], next_cursor=123.25)
        fetch = Mock(side_effect=[dict(structuredContent=first), RuntimeError("offline")])
        result = collector.collect(self.root, collector.history_pages(fetch))
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args_list[0].kwargs, dict(type="video", only_completed=True, size=100))
        self.assertEqual(fetch.call_args_list[1].kwargs, dict(type="video", only_completed=True, size=100, cursor=123.25))
        self.assertEqual(result["providers"][0]["status"], "partial")
        self.assertEqual(result["total"], 1)

    def test_daily_draft_reconciliation_and_later_remote_evidence(self):
        self.inputs(self.assignments[:1])
        draft = dict(id=self.hg["id"], type="video", status="completed", draft=True, model=self.hg["model"],
                     created=self.hg["createdAt"], url=self.hg["results"]["rawUrl"])
        result = draft_archive.daily(self.root/"drafts", [draft])
        self.assertEqual(result["verified"], 1)
        self.hg_get.reset_mock()
        for _ in range(2):
            self.assertEqual(collector.collect(self.root)["total"], 1)
            self.assertEqual(self.report()["items"][0]["status"], "linked")
        self.get.assert_not_called()
        self.assertEqual(collector.collect(self.root, pages(self.hg))["downloaded"], 0)
        self.hg_get.assert_not_called()
        self.assertFalse(collected.read(self.local).items[0].prompt_sha256)
        self.mount()
        self.assertTrue(collected.read(self.local).items[0].prompt_sha256)
