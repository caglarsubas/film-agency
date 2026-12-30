"""Exercise cut-specific review notes with synthetic clips and a disposable database."""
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
class ContinuityBrowserTests(TestCase):
    def test_note_survives_navigation_and_recheck_stays_on_one_cut(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-continuity-"))).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        project = f"test-{uuid4().hex}"
        endpoint = f"{origin}/api/library/{project}/s04/clips/v1/continuity"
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
            if req.method == "POST" and (req.url == endpoint or
                                         req.url.startswith(endpoint + "/") and req.url.endswith("/status")):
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
        data["projects"][0]["id"] = project
        # Repeat identical cut coordinates across different clips, works and projects.
        for production in data["projects"]:
            for work in production["works"]:
                for clip in work["clips"]:
                    clip["markers"] = [dict(frame=i, title=dict(en=f"Shot {i}", tr=f"Plan {i}"))
                                       for i in (0, 4, 8)]
        catalog.write_text(json.dumps(data))
        before = snapshot(root)
        panel = page.locator("[data-continuity]")
        finding = panel.locator("[data-finding]")
        add = panel.locator("[data-finding-add]")
        owner = panel.locator("[data-finding-owner]")
        severity = panel.locator("[data-finding-severity]")
        observation = panel.locator("[data-finding-observation]")
        save = panel.locator("[data-finding-save]")
        first = "The shadow changes sides."
        second = "Check the eyeline."

        def open_review():
            page.locator("[data-boundary-open]").click()
            expect(panel).to_be_visible()
            expect(panel.locator("[data-cut-frame]")).to_have_count(1)
            expect(panel.locator('[data-cut-frame="4"]')).to_be_visible()

        def expect_draft():
            expect(owner).to_have_value("Editor")
            expect(severity).to_have_value("major")
            expect(observation).to_have_value(first)
            expect(save).to_be_enabled()

        def post(button, url):
            with page.expect_response(lambda r: r.url == url and r.request.method == "POST") as reply:
                button.click()
            self.assertTrue(reply.value.ok)
            result = reply.value.json()
            self.assertIs(result["allowed"], False)
            self.assertEqual(result["cut_frame"], 4)
            return result

        with server(listener):
            page.goto(origin)
            expect(page.locator("html")).to_have_attribute("lang", "en")
            open_review()
            add.click()
            owner.fill("Editor")
            severity.select_option(value="major")
            observation.fill(first)
            expect_draft()
            english = save.inner_text()
            page.locator("[data-boundary-next]").click()
            expect(panel.locator("[data-cut-frame]")).to_have_count(2)
            panel.locator('[data-cut-frame="8"]').click()
            add.click()
            expect(observation).to_have_value("")
            observation.fill(second)
            panel.locator('[data-cut-frame="4"]').click()
            expect_draft()

            for scope, key in (("clip", "v2"), ("work", "s06"), ("project", "p02")):
                page.locator(f'[data-library-{scope}="{key}"]').click()
                open_review()
                add.click()
                expect(observation).to_have_value("")
                expect(finding).to_have_count(0)
            page.locator(f'[data-library-project="{project}"]').click()
            page.locator('[data-library-work="s04"]').click()
            page.locator('[data-library-clip="v1"]').click()
            open_review()
            expect_draft()
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(save).not_to_have_text(english)
            page.reload()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            open_review()
            expect_draft()
            self.assertEqual(writes, [])
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))

            item = post(save, endpoint)
            self.assertEqual((item["owner"], item["severity"], item["observation"]), ("Editor", "major", first))
            expect(finding).to_have_attribute("data-status", "open")
            expect(finding).to_contain_text(first)
            expect(finding).to_contain_text("Editor")
            # A shared cut must show the same finding from either adjacent shot.
            page.locator("[data-boundary-next]").click()
            panel.locator('[data-cut-frame="4"]').click()
            expect(finding).to_contain_text(first)
            page.locator("[data-boundary-next]").click()
            expect(panel.locator('[data-cut-frame="4"]')).to_have_count(0)
            expect(finding).to_have_count(0)
            expect(observation).to_have_value(second)
            panel.locator("[data-finding-jump]").select_option(value="4")
            expect(finding).to_contain_text(first)
            status_url = f"{endpoint}/{item['request_id']}/status"
            toggle = finding.locator("[data-finding-toggle]")
            self.assertEqual(post(toggle, status_url)["status"], "rechecked")
            expect(finding).to_have_attribute("data-status", "rechecked")
            page.reload()
            open_review()
            expect(finding).to_have_attribute("data-status", "rechecked")
            expect(observation).to_be_hidden()
            self.assertEqual(post(toggle, status_url)["status"], "open")
            expect(finding).to_have_attribute("data-status", "open")
            expect(finding).to_contain_text(first)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            # Unverified positions are still available for orientation but
            # cannot be used to mark a finding as rechecked in the player.
            page.locator("[data-boundary-open]").click()
            page.evaluate("""() => Object.defineProperty(HTMLVideoElement.prototype,
                'requestVideoFrameCallback', {value: undefined, configurable: true})""")
            open_review()
            expect(panel.locator("[data-finding-toggle]")).to_be_disabled()
            expect(page.locator('[data-boundary-slot="after"]')).to_have_attribute("data-state", "unchecked")
            expect(finding).to_have_attribute("data-status", "open")
            context.close()

        self.assertEqual(writes, [endpoint, status_url, status_url])
        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(snapshot(root), before, "Review must leave media, drafts and the job queue untouched.")
