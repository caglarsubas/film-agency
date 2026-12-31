"""Check saved shot previews through the loopback UI and disposable database."""
from copy import deepcopy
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
from backend.tests.test_comparison_browser import TAKES, make_comparison_library
from backend.tests.test_library_browser import snapshot


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Use backend.local test with a disposable database.")
class ComparisonDraftBrowserTests(TestCase):
    def test_explicit_text_previews_across_library_and_storyboard(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Install backend/requirements-test.txt for Playwright.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Build the frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-text-"))).resolve()
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        project = f"test-{uuid4().hex}"
        endpoint = f"{origin}/api/comparisons/{project}/s04"
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to a local Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block")
        context.set_default_timeout(7000)
        blocked, errors, previews, writes = [], [], [], []

        def local(route):
            request = route.request
            if request.method == "POST" and request.url == endpoint:
                writes.append(request.method)
                return route.continue_()
            if (request.method in ("GET", "HEAD") and request.url.startswith(origin + "/")
                    and "/api/pilot/" not in request.url):
                if request.url.endswith("/draft"):
                    previews.append(request.url)
                return route.continue_()
            blocked.append((request.method, request.resource_type))
            route.abort()

        context.route("**/*", local)
        context.route_web_socket("**/*", lambda _: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_comparison_library(root, project, "libx264" if h264 else "libvpx-vp9")
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        clips = data["projects"][0]["works"][0]["clips"]
        guide = {k: v for k, v in clips[0].items() if k not in ("model", "plan", "take", "provider")}
        guide.update(id="guide", group="cut", markers=[
            dict(frame=0, title=dict(en="Start", tr="Başlangıç")),
            dict(frame=36, title=dict(en="Midpoint", tr="Orta nokta")),
        ])
        clips.insert(0, guide)
        catalog.write_text(json.dumps(data))
        before = snapshot(root)

        def control(name, provider=None):
            key = f'="{provider}"' if provider else ""
            return page.locator(f"[data-compare-{name}{key}]")

        def save():
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "POST") as reply:
                control("save").click()
            self.assertTrue(reply.value.ok)
            expect(control("preview")).to_be_enabled()
            return reply.value.json()["request_id"]

        def preview(request_id):
            url = f"{endpoint}/{request_id}/draft"
            with page.expect_response(lambda r: r.url == url) as reply:
                control("preview").click()
            self.assertTrue(reply.value.ok)
            expect(control("request")).to_have_count(3)
            return reply.value.json()

        shared = "A blue boat crosses the frame."
        override = "  Kamera sabit. Kâğıt yelken.  "
        note = "A private note about framing."
        with patch.dict(os.environ, PICTAL_LIBRARY=str(root)), server(listener):
            page.goto(origin)
            route_url = origin + "/api/routes"
            with page.expect_response(lambda r: r.url == route_url) as available:
                control("open").click()
            routes = available.value.json()
            preset = control("preset")
            expect(preset).to_be_enabled()
            control("prompt").fill(shared)
            control("override", "brioi").fill(override)
            control("note", "loopling").fill(note)
            control("seconds").fill("8")
            control("aspect").select_option(value="9:16")
            control("route", "brioi").select_option(index=1)
            control("seed", "loopling").fill("0")
            control("provider", "loopling").click()
            expect(preset).to_be_disabled()
            expect(control("preset-note")).to_contain_text("Loopling")
            control("provider", "loopling").click()
            expect(control("seed", "loopling")).to_have_value("0")
            control("seed", "loopling").fill("")
            control("provider", "loopling").click()
            preset.click()
            expect(control("seconds")).to_have_value("5")
            expect(control("aspect")).to_have_value("16:9")
            expect(control("prompt")).to_have_value(shared)
            expect(control("override", "brioi")).to_have_value(override)
            expect(control("note", "loopling")).to_have_value(note)
            expect(control("preview")).to_have_count(0)
            for provider, (model, _, _) in TAKES.items():
                expect(control("provider", provider)).to_have_attribute("aria-pressed", "true")
                expect(control("clip", provider)).to_have_value("test-" + provider)
                self.assertEqual(json.loads(control("route", provider).input_value())[:2], [model, 480])
            self.assertEqual(writes, [])
            first = save()
            self.assertEqual(previews, [])
            storage = page.evaluate("JSON.stringify([localStorage,sessionStorage])")
            result = preview(first)
            self.assertEqual(previews, [f"{endpoint}/{first}/draft"])
            self.assertEqual(storage, page.evaluate("JSON.stringify([localStorage,sessionStorage])"))
            page.set_viewport_size({"width": 390, "height": 844})
            for row in result["variants"]:
                provider = row["provider"]
                details = control("request", provider)
                details.locator("summary").click()
                expect(details).to_contain_text(row["operation"])
                expect(details).to_contain_text(row["request_sha256"])
                text = control("effective", provider).text_content()
                self.assertEqual(text, override if provider == "brioi" else shared)
                self.assertEqual(json.loads(control("payload", provider).text_content()), row["payload"])
                self.assertNotIn(note, details.inner_text())
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            control("new").click()
            expect(control("request")).to_have_count(0)
            control("prompt").fill("A second version.")
            second = save()
            preview(second)
            control("history").select_option(value=first)
            expect(control("request")).to_have_count(0)
            self.assertEqual(len(previews), 2)

            changed = deepcopy(result)
            changed["variants"][0]["payload"]["params"]["use_credits"] = True
            wrong_hash = deepcopy(result)
            wrong_hash["variants"][1]["request_sha256"] = "0" * 64
            for bad in [changed, wrong_hash, dict(result, network=True), dict(result, request_id=second),
                        dict(result, comparison_version=2), dict(result, variants=result["variants"][::-1])]:
                page.route(previews[0], lambda route, _request, value=bad: route.fulfill(json=value), times=1)
                with page.expect_response(lambda r: r.url == previews[0]):
                    control("preview").click()
                expect(page.locator("[data-comparison] [role=alert]")).to_be_visible()
                expect(control("request")).to_have_count(0)
            preview(first)
            control("close").click()

            # The storyboard's reference remains attached to its own shot draft.
            page.get_by_title("Türkçe").click()
            page.locator("[data-storyboard-open]").click()
            page.locator("[data-board-take]").select_option("test-higgsfield")
            page.locator("[data-board-compare]").click()
            expect(preset).to_contain_text("Üç sağlayıcılı")
            control("prompt").fill("İskelede bekle.")
            control("seconds").fill("9")
            preset.click()
            expect(control("plan")).to_have_value("P01")
            expect(control("take")).to_have_value("T01")
            expect(control("clip", "higgsfield")).to_have_value("test-higgsfield")
            expect(control("prompt")).to_have_value("İskelede bekle.")
            third = save()
            expect(control("preview")).to_contain_text("İstek önizlemelerini kontrol et")
            preview(third)
            # A different model from the same provider cannot stand in for a missing route.
            control("close").click()
            page.locator("[data-storyboard-close]").click()
            reduced = [r for r in routes if r["model"] != "HappyWan"]
            page.route(route_url, lambda route: route.fulfill(json=reduced), times=1)
            control("open").click()
            expect(preset).to_be_disabled()
            expect(control("preset-note")).to_contain_text("Gerekli rotalardan biri kullanılamıyor")
            control("history").select_option(value=first)
            expect(control("preview")).to_have_count(0)
            self.assertEqual(writes, ["POST"] * 3)
            self.assertEqual(snapshot(root), before)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
        context.close()
