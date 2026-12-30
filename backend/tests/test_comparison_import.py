"""Attach an existing synthetic take to one comparison column without leaving the draft."""
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from araclar.take_archive import register
from backend import db
from backend.library import ArchivedTake
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_comparison_browser import TAKES, make_comparison_library
from backend.tests.test_library_browser import snapshot


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class ComparisonImportTests(TestCase):
    def test_attach_one_verified_take_without_submitting_the_draft(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-attach-"))).resolve()
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        project = f"test-{uuid4().hex}"
        library = origin + "/api/library"
        media = f"{library}/{project}/s04/clips/"
        endpoint = f"{origin}/api/comparisons/{project}/s04"
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to an installed Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block", viewport={"width": 1550, "height": 1000})
        context.set_default_timeout(7000)
        reads, writes, blocked, errors = [], [], [], []
        saving = False

        def local_only(route):
            req = route.request
            if saving and not writes and req.method == "POST" and req.url == endpoint:
                writes.append(req.post_data_json)
                return route.continue_()
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                if req.resource_type in ("fetch", "xhr") or req.method == "HEAD":
                    reads.append((req.method, req.url))
                return route.continue_()
            blocked.append((req.method, req.resource_type))
            route.abort()

        context.route("**/*", local_only)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_comparison_library(root, project, "libx264" if h264 else "libvpx-vp9")
        # Leave the MP4 on this temporary volume but out of the starting catalog.
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        clips = data["projects"][0]["works"][0]["clips"]
        withheld = next(c for c in clips if c["provider"] == "brioi")
        clips.remove(withheld)
        catalog.write_text(json.dumps(data))
        source = root / withheld["source"]["path"]
        before = snapshot(root)
        shared, override, note = ("test-" + uuid4().hex for _ in range(3))

        def control(name, provider=None):
            key = f'="{provider}"' if provider else ""
            return page.locator(f"[data-compare-{name}{key}]")

        def check_fields(take="T03"):
            expect(control("prompt")).to_have_value(shared)
            expect(control("override", "brioi")).to_have_value(override)
            expect(control("note", "brioi")).to_have_value(note)
            expect(control("seed", "loopling")).to_have_value("0")
            expect(control("take")).to_have_value(take)
            for provider in ("higgsfield", "loopling"):
                expect(control("clip", provider)).to_have_value(f"test-{provider}")
                expect(control("video", provider)).to_have_js_property("videoWidth", TAKES[provider][2])

        def refresh(result, expected_id="", take="T03", rejected_id=None):
            with page.expect_response(lambda r: r.url == library and r.request.method == "GET") as listing:
                page.locator('button[data-import-refresh="brioi"]').click()
            self.assertTrue(listing.value.ok)
            self.assertIs(listing.value.json()["allowed"], False)
            status = page.locator('[data-import-status="brioi"]')
            expect(status).to_have_attribute("data-result", result)
            expect(control("clip", "brioi")).to_have_value(expected_id)
            def pinned_url(clip_id):
                items = listing.value.json()["projects"][0]["works"][0]["clips"]
                item, = [c for c in items if c["id"] == clip_id]
                self.assertRegex(item["take_key"], "^[0-9a-f]{64}$")
                return media + clip_id + "?take_key=" + item["take_key"]

            requests = [("GET", library)]
            if result == "linked" or rejected_id:
                requests.append(("HEAD", pinned_url(rejected_id or expected_id)))
            self.assertEqual(reads, requests)
            if expected_id:
                video = control("video", "brioi")
                expect(video).to_have_js_property("src", pinned_url(expected_id))
                video.evaluate("async v => { await v.play(); v.pause() }")
                expect(video).to_have_js_property("videoWidth", TAKES["brioi"][2])
                expect(video).to_have_js_property("error", None)
            else:
                expect(control("video", "brioi")).to_have_count(0)
            reads.clear()
            check_fields(take)
            expect(control("prompt")).to_be_editable()
            self.assertEqual((writes, blocked), ([], []))

        with patch.dict(os.environ, PICTAL_LIBRARY=str(root)), server(listener):
            page.goto(origin)
            control("open").click()
            control("prompt").fill(shared)
            control("take").fill("T03")
            control("override", "brioi").fill(override)
            control("note", "brioi").fill(note)
            control("seed", "loopling").fill("0")
            control("route", "brioi").select_option(value='["HappyWan",480,"standard"]')
            check_fields()
            reads.clear()
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            for provider in ("higgsfield", "loopling"):
                button = control("import", provider)
                expect(button).to_have_text("Yerel MP4 ekle")
                button.click()
                labels = json.loads(page.locator(f'[data-import-labels="{provider}"]').input_value())
                self.assertEqual((labels["provider"], labels["take"]), (provider, "T03"))
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                button.click()
            page.get_by_role("button", name="EN", exact=True).click()
            page.set_viewport_size({"width": 1550, "height": 1000})
            page.locator('button[data-compare-import="brioi"]').click()
            labels = page.locator('textarea[data-import-labels="brioi"]')
            expect(labels).to_be_visible()
            expect(labels).to_have_js_property("readOnly", True)
            fields = json.loads(labels.input_value())
            self.assertEqual(fields, dict(project=project, work="s04", revision="v2", plan="P01",
                                          take="T03", provider="brioi", model="HappyWan"))
            self.assertEqual(reads, [], "Opening the instructions must not refresh the catalog.")
            refresh("missing")
            self.assertEqual(snapshot(root), before)

            # Catalog entries that resemble a receipt or belong to another revision do not qualify.
            work = data["projects"][0]["works"][0]
            clips.append(withheld | {"id": "local-" + "1" * 32, "take": "T03"})
            catalog.write_text(json.dumps(data))
            refresh("missing")
            clips.pop()
            work["revision"] = "v3"
            catalog.write_text(json.dumps(data))
            refresh("stale")
            work["revision"] = "v2"
            catalog.write_text(json.dumps(data))

            # A matching provider and shot alone are insufficient.
            self.assertEqual(register(root, source, fields | {"model": "Kling 4.5"}), "archived")
            refresh("missing")
            self.assertEqual(register(root, source, fields), "archived")
            receipts = [ArchivedTake.model_validate_json(f.read_bytes()) for f in (root / "takes").glob("*.json")]
            (attached,) = [r.key for r in receipts if r.model == fields["model"]]
            # The catalog checks the size. HEAD also checks the digest before linking.
            mp4 = root / "takes" / f"{attached}.mp4"
            original = mp4.read_bytes()
            mp4.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            refresh("error", rejected_id=attached)
            mp4.write_bytes(original)
            archived = snapshot(root)
            self.assertEqual(archived[1], before[1])
            refresh("linked", attached)
            # A failed attempt to change the take must keep the last verified selection.
            control("take").fill("T04")
            refresh("missing", attached, take="T04")
            control("take").fill("T03")

            saving = True
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "POST") as saved:
                control("save").click()
            saving = False
            self.assertTrue(saved.value.ok)
            item = saved.value.json()
            self.assertIs(item["allowed"], False)
            expect(control("version")).to_have_attribute("data-compare-version", "1")
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "GET") as history:
                page.reload()
            result = history.value.json()
            self.assertIs(result["allowed"], False)
            self.assertEqual(result["items"], [item])
            self.assertEqual(len(writes), 1)
            for plan in (writes[0], item):
                self.assertEqual({v["provider"]: v["clip_id"] for v in plan["variants"]}, {
                    "higgsfield": "test-higgsfield", "brioi": attached, "loopling": "test-loopling",
                })
            control("history").select_option(value=item["request_id"])
            expect(control("prompt")).not_to_be_editable()
            expect(control("import")).to_have_count(0)
            expect(control("clip", "brioi")).to_have_value(attached)
            check_fields()
            context.close()

        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(snapshot(root), archived, "Refresh and save must leave media and the queue untouched.")
