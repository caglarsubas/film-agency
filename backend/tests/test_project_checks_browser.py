"""Check synthetic project evidence and navigate to the same version on the board."""
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import db
from backend.main import app
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class ProjectChecksBrowserTests(TestCase):
    def test_project_coverage_drilldown_and_stale_versions(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-project-checks-"))).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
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
        blocked, errors = [], []

        def readonly(route):
            request = route.request
            if request.url.startswith(origin + "/") and request.method in ("GET", "HEAD"):
                return route.continue_()
            blocked.append((request.method, request.resource_type))
            route.abort()

        context.route("**/*", readonly)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_library(root, "libx264" if h264 else "libvpx-vp9")
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        production = data["projects"][0]
        production["id"] = project = "test-" + uuid4().hex
        first, second = production["works"]
        markers = [dict(frame=i, title=dict(en=f"Shot {i}", tr=f"Plan {i}")) for i in (1, 6, 9)]
        first["clips"][0].update(markers=markers)
        # A mix shares timing with the edit. An absent version must not look clean.
        first["clips"][1].update(group="mix", markers=markers)
        first["clips"].append(dict(first["clips"][0], id="lost", source={
            **first["clips"][0]["source"], "path": "media/absent.mp4"}))
        second["clips"][0].update(markers=markers[1:])
        catalog.write_text(json.dumps(data))

        # Seed the isolated application before exercising the read-only UI.
        with TestClient(app, base_url="http://127.0.0.1") as client:
            headers = {"X-Session-Id": str(uuid4())}
            work = client.get("/api/library", headers=headers).json()["projects"][0]["works"][0]
            url = f"/api/library/{project}/s04/clips/v2/"
            key = work["clips"][1]["review_key"]
            brief = dict(request_id=str(uuid4()), review_key=key, frame=1, base_version=0, intent="Pause.",
                         entry="", exit="", camera="", lighting="", continuity="")
            finding = dict(request_id=str(uuid4()), review_key=key, cut_frame=6, severity="blocker",
                           owner="Editor", observation="Missing frame.")
            self.assertEqual(client.post(url + "storyboard", headers=headers, json=brief).status_code, 200)
            self.assertEqual(client.post(url + "continuity", headers=headers, json=finding).status_code, 200)
        before = snapshot(root)

        report = page.locator("[data-project-checks]")
        launch = page.locator("[data-project-checks-open]")
        works = report.locator("[data-project-work]")
        edits = works.first.locator("[data-project-edit]")
        board = page.locator("[data-storyboard]")
        with server(listener):
            page.goto(origin)
            launch.click()
            expect(works).to_have_count(2)
            expect(edits).to_have_count(3)
            expect(edits.first).to_contain_text("Edit · 3 ranges · Timing 1")
            expect(edits.first.locator("[data-project-opening]")).to_contain_text("Unmarked start · 1")
            expect(edits.first.locator("[data-project-findings]")).to_contain_text("None recorded")
            mix = edits.nth(1)
            expect(mix).to_contain_text("Mix · 3 ranges · Timing 1")
            expect(mix.locator("[data-project-briefs]")).to_contain_text("2 missing")
            expect(mix.locator("[data-project-briefs]")).to_contain_text("1 partial")
            expect(mix.locator("[data-project-cuts]")).to_contain_text("2 / 2")
            expect(mix.locator("[data-project-findings]")).to_contain_text("Blockers 1")
            expect(edits.last.locator("[data-project-unavailable]")).to_be_visible()
            expect(edits.last.locator("button")).to_have_count(0)
            expect(report).not_to_contain_text("absent.mp4")
            expect(report).not_to_contain_text(project)
            expect(report).not_to_contain_text(key)

            works.last.locator("[data-project-edit-open]").click()
            expect(page.locator("h1")).to_have_text("S06")
            expect(board.locator("[data-board-shot]")).to_have_count(2)
            launch.click()
            mix.locator("[data-project-edit-open]").click()
            expect(page.locator("h1")).to_have_text("S04")
            expect(board.locator("[data-board-edit]")).to_have_value("v2")
            expect(board.locator('[data-board-field="intent"]')).to_have_value("Pause.")
            launch.click()
            page.set_viewport_size({"width": 320, "height": 820})
            page.get_by_role("button", name="TR", exact=True).click()
            page.get_by_role("switch", name="Koyu tema").click()
            page.reload()
            expect(page.locator("h1")).to_have_text("Proje kontrolleri")
            expect(mix).to_contain_text("Miks · 3 aralık")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.locator('[data-library-project="p02"]').click()
            launch.click()
            expect(report.locator("[data-project-skipped]")).to_contain_text("· 1")
            expect(report.locator("[data-project-edit]")).to_have_count(0)
            page.locator(f'[data-library-project="{project}"]').click()
            expect(edits).to_have_count(3)
            self.assertEqual(snapshot(root), before)

            # A refresh must not open an edit under the previous marker map.
            first["clips"][1]["markers"] = markers[1:]
            catalog.write_text(json.dumps(data))
            before = snapshot(root)
            report.locator("[data-project-checks-refresh]").click()
            expect(report.get_by_role("alert")).to_contain_text("Katalog değişti")
            expect(report.locator("[data-project-edit-open]")).to_have_count(0)
            report.locator("[data-project-checks-back]").click()
            expect(page.locator("video[data-screening]")).to_be_visible()
            context.close()

        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(snapshot(root), before)
