"""Follow one synthetic shot through planning, review and model comparison."""
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from backend import db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class StoryboardBrowserTests(TestCase):
    def test_shot_drafts_versions_and_handoffs(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-storyboard-"))).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        project = f"test-{uuid4().hex}"
        endpoint = f"{origin}/api/library/{project}/s04/clips/v1/storyboard"
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to an installed Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block")
        context.set_default_timeout(7000)
        blocked, errors, writes = [], [], []

        def local_only(route):
            req = route.request
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                return route.continue_()
            if req.url == endpoint and req.method == "POST":
                writes.append(req.url)
                return route.continue_()
            blocked.append((req.method, req.resource_type))
            route.abort()

        context.route("**/*", local_only)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_library(root, "libx264" if h264 else "libvpx-vp9")
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        production = data["projects"][0]
        production["id"] = project
        work, other = production["works"]
        for scene in (work, other):
            scene["clips"][0]["markers"] = [
                dict(frame=i, title=dict(en=f"Shot {i}", tr=f"Plan {i}"))
                for i in ((0, 4, 5, 9) if scene is work else (0, 1, 2, 3, 4, 5, 6, 9))]
        work["clips"][1].update(group="take", markers=[], provider="higgsfield",
                                model="Seedance 2.5", plan="P02", take="T01")
        work["clips"].append(dict(work["clips"][1], id="v3", provider="brioi", take="T02"))
        catalog.write_text(json.dumps(data))
        before = snapshot(root)

        board = page.locator("[data-storyboard]")
        launch = page.locator("[data-storyboard-open]")
        shot = board.locator('[data-board-shot="4"]')
        span = board.locator("[data-board-range]")
        version = board.locator("[data-board-version]")
        take = board.locator("[data-board-take]")
        save = board.locator("[data-board-save]")
        notes = dict(intent="Hold the glance.", entry="Looking left.", exit="Eyes close.",
                     camera="Locked.", lighting="Side light.", continuity="Check eye direction.")

        def field(name):
            return board.locator(f'[data-board-field="{name}"]')

        def check_shot():
            expect(span).to_contain_text("4–4")
            for name, text in notes.items():
                expect(field(name)).to_have_value(text)
            expect(take).to_have_value("v2")

        def save_version(number):
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "POST") as reply:
                save.click()
            self.assertTrue(reply.value.ok)
            self.assertIs(reply.value.json()["allowed"], False)
            expect(version).to_have_value(str(number))

        with server(listener):
            page.goto(origin)
            expect(page.locator("html")).to_have_attribute("lang", "en")
            page.locator('[data-library-clip="v2"]').click()
            # Opening from an unmarked take uses the explicit source edit selector.
            launch.click()
            expect(board.locator("[data-board-edit]")).to_have_value("v1")
            page.locator("[data-storyboard-close]").click()
            page.locator('[data-library-clip="v1"]').click()
            launch.click()
            expect(board.locator("[data-board-shot]")).to_have_count(4)
            checks = board.locator("[data-board-checks]")
            checks.click()
            report = board.locator("[data-shot-checks]")
            shot_row = report.locator('[data-check-shot="4"]')
            expect(report).to_contain_text("No shooting permission")
            expect(shot_row).to_contain_text("No saved brief")
            expect(shot_row).to_contain_text("Previous closing action")
            expect(shot_row).to_contain_text("No findings recorded")
            report.locator(".check-guidance summary").click()
            expect(report.locator('[data-check-rule="1.9"]')).to_contain_text("Before shooting")
            report.locator("[data-check-topic]").select_option(value="camera")
            expect(report.locator('[data-check-rule="7.3"]')).to_contain_text("When footage exists")
            report.locator("[data-check-filter]").select_option(value="cuts")
            expect(report.locator("[data-check-shot]")).to_have_count(3)
            report.locator("[data-check-filter]").select_option(value="blockers")
            expect(report.locator("[data-check-shot]")).to_have_count(0)
            sheet = board.locator("[data-board-sheet]")
            sheet.click()
            expect(board.locator("[data-boundary-slot]")).to_have_count(4)
            expect(board.locator('[data-frame="4"][data-state="ready"]')).to_be_enabled(timeout=14000)
            board.locator('[data-frame="4"]').click()
            expect(span).to_contain_text("4–4")
            for name, text in notes.items():
                field(name).fill(text)
            take.select_option(value="v2")
            check_shot()
            board.locator('[data-board-shot="5"]').click()
            expect(span).to_contain_text("5–8")
            expect(field("intent")).to_have_value("")
            shot.click()
            check_shot()
            page.locator('[data-library-work="s06"]').click()
            expect(page.locator("h1")).to_have_text("S06")
            expect(board).to_be_visible()
            sheet.click()
            expect(board.locator("[data-sheet-shot]")).to_have_count(6)
            board.get_by_role("button", name="Next page").click()
            expect(board.locator("[data-sheet-shot]")).to_have_count(2)
            board.locator('[data-sheet-shot="6"]').click()
            expect(span).to_contain_text("6–8")
            expect(field("intent")).to_have_value("")
            page.locator('[data-library-work="s04"]').click()
            expect(page.locator("h1")).to_have_text("S04")
            expect(board).to_be_visible()
            shot.click()
            check_shot()
            english = save.inner_text()
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(save).not_to_have_text(english)
            page.reload()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            check_shot()
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            self.assertEqual(writes, [])
            save_version(1)
            field("intent").fill("A single blink.")
            checks.click()
            expect(shot_row).to_contain_text("Taslak hariç")
            expect(shot_row).to_contain_text("Altı not kayıtlı")
            expect(shot_row).to_contain_text("Referans dosyası eşleşiyor")
            expect(shot_row).to_contain_text("Önceki bitiş hareketi")
            pair = shot_row.locator("[data-check-pair]")
            pair.locator("summary").click()
            expect(pair).to_contain_text("Looking left.")
            expect(pair).to_contain_text("Check eye direction.")
            expect(pair).to_contain_text("Not yok")
            report.locator(".check-guidance summary").click()
            expect(report.locator('[data-check-rule="1.9"]')).to_contain_text("Çekimden önce")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            shot_row.locator("[data-check-open]").click()
            expect(version).to_have_value("draft")
            version.select_option(value="1")
            check_shot()
            expect(field("intent")).not_to_be_editable()
            version.select_option(value="draft")
            expect(field("intent")).to_have_value("A single blink.")
            save_version(2)
            version.select_option(value="1")
            check_shot()
            expect(field("intent")).not_to_be_editable()
            version.select_option(value="2")
            expect(field("intent")).to_be_editable()
            expect(field("intent")).to_have_value("A single blink.")
            checks.click()
            expect(shot_row).to_contain_text("v2")
            shot_row.locator("[data-check-cut]").click()
            expect(page.locator("[data-boundary-review]")).to_be_visible()
            expect(page.locator("#markers")).to_have_value("4")
            expect(page.locator('[data-cut-frame="4"]')).to_have_attribute("aria-pressed", "true")
            launch.click()
            expect(span).to_contain_text("4–4")
            expect(version).to_have_value("2")
            board.locator("[data-board-compare]").click()
            expect(page.locator("[data-compare-plan]")).to_have_value("P02")
            expect(page.locator("[data-compare-take]")).to_have_value("T01")
            expect(page.locator('[data-compare-clip="higgsfield"]')).to_have_value("v2")
            alternative = page.locator('[data-compare-clip="brioi"]')
            expect(alternative).to_have_value("")
            page.locator("[data-compare-take]").fill("T02")
            expect(alternative).to_have_value("v3")
            page.locator("[data-compare-close]").click()
            expect(span).to_contain_text("4–4")
            expect(field("intent")).to_have_value("A single blink.")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            field("intent").fill("A private tab edit.")
            page.locator("[data-storyboard-close]").click()
            expect(page.locator("video[data-screening]")).to_be_visible()
            self.assertEqual(snapshot(root), before)

            # Reuse all IDs and frames under a new revision. Neither saved
            # versions nor the tab's unsaved edit should follow it.
            work["revision"] = "v3"
            catalog.write_text(json.dumps(data))
            before = snapshot(root)
            page.reload()
            launch.click()
            shot.click()
            expect(field("intent")).to_have_value("")
            expect(version.locator('option[value="2"]')).to_have_count(0)
            # History-derived flags and candidate playback must never save a draft.
            from backend import library
            from backend.reconstruct import Manifest, ingest
            scope = library.Catalog.model_validate(data).projects[0].works[0]
            edit, sample = scope.clips[:2]
            archive = dict(evidence=["Edit ledger"], review=["Check original sample."],
                           candidates=[dict(take_id=sample.id, take_key=library.reference_key(project,scope,sample),
                                            purpose="voice")],
                           feedback=["Check speech."], signals=[dict(kind="framing",frame=6,through=6)])
            row = dict(project=project, work=scope.id, clip=edit.id, request_id=str(uuid4()), base_version=0,
                       review_key=library.review_key(project,scope,edit), frame=5, end_exclusive=9, archive=archive, **notes)
            ingest(Manifest(rows=[row]), apply=True)
            folder = root / "reviews" / "analysis"
            folder.mkdir(parents=True)
            sample_review = dict(version=2, review_key=row["review_key"], frames=edit.frames, captions=None,
                                 speech_windows=None, audio_windows=None, source_frames=2, voice_windows=None,
                                 cues=[dict(kind="source_scale", frame=2, through=3, value=48)],
                                 comparisons=[dict(frame=4, source="Source log", feedback="Check gesture.",
                                                   observed="One hand", status="review", next="Check the next angle.")])
            (folder / (row["review_key"]+".json")).write_text(json.dumps(sample_review))
            from backend.tests.test_semantic import example, point, rule
            folder = root / "reviews" / "semantic"
            folder.mkdir()
            observations = example(row["review_key"], sorted({0, *(m.frame for m in edit.markers)}), edit.frames)
            observations["cases"] = [
                rule(point(1,"A","A"), point(4,"B","A"), point(8,"B","B")),
                rule(point(2,"B","B"), point(9,"B",None,"offscreen"))]
            (folder / (row["review_key"]+".json")).write_text(json.dumps(observations))
            before = snapshot(root)
            page.reload()
            board.locator("[data-semantic-open]").click()
            expect(board.locator("[data-semantic-rule]")).to_have_count(2)
            expect(board.locator("[data-semantic]")).to_contain_text("private note")
            board.locator("[data-semantic-at='8']").click()
            expect(board.locator("[data-semantic-pair] [data-frame='8']")).to_have_count(1)
            board.locator("[data-semantic-filter]").select_option("review")
            expect(board.locator("[data-semantic-rule]")).to_have_count(1)
            expect(board.locator("[data-semantic-pair] [data-frame='9']")).to_have_count(1)
            board.locator("[data-semantic-filter]").select_option("measure")
            expect(board.locator("[data-semantic-rule]")).to_have_count(0)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            board.locator("[data-analysis-open]").click()
            expect(board.locator("[data-semantic]")).to_have_count(0)
            board.locator("[data-analysis-case] summary").click()
            expect(board.locator("[data-analysis-case]")).to_contain_text("One hand")
            board.locator("[data-analysis-filter]").select_option("source")
            board.locator("[data-analysis-cue]").click()
            expect(board.locator("[data-analysis-frames] [data-frame='2']")).to_have_count(1)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            board.locator("[data-analysis-open]").click()
            board.locator("[data-board-checks]").click()
            board.locator("[data-check-filter]").select_option("flagged")
            expect(board.locator("[data-check-open]")).to_have_count(1)
            board.locator("[data-check-open]").click()
            expect(board.locator("[data-archive-flag]")).to_contain_text("original sample")
            board.locator("[data-preview-candidate]").click()
            expect(board.locator("[data-after-cut] audio")).to_be_visible()
            expect(take).to_have_value("")
            board.locator("[data-measurements] summary").click()
            board.locator("[data-measure-frame]").click()
            expect(board.locator("[data-after-frames] .boundary-slot")).to_have_count(3)
            board.locator("[data-archive-sources] summary").click()
            expect(board.locator("[data-archive-sources]")).to_contain_text("Edit ledger")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            context.close()

        self.assertEqual(writes, [endpoint, endpoint])
        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(snapshot(root), before)
