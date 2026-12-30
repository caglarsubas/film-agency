"""Exercise the pilot comparison on loopback using only disposable color clips."""
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from araclar.pilot_video import register
from backend import db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_pilot_videos import make_clip, make_submission


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run backend.local test with a disposable database.")
class PilotVideoBrowserTests(TestCase):
    def test_direct_link_import_refresh_and_playback(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Build the frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-pilot-"))).resolve()
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(root), PICTAL_PILOT_SNAPSHOT="0", PICTAL_LIBRARY=""))
        submission = make_submission(root)
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        endpoint = origin + "/api/pilot/videos"
        playwright = self.enterContext(sync_playwright())
        try:
            browser = playwright.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to an installed Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block", viewport={"width": 1512, "height": 960})
        context.set_default_timeout(7000)
        blocked, errors = [], []

        def loopback_only(route):
            req = route.request
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                if "/api/" not in req.url or req.url == endpoint or req.url.startswith(endpoint + "/"):
                    return route.continue_()
            blocked.append((req.method, req.resource_type))
            route.abort()

        context.route("**/*", loopback_only)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        codec = "libx264" if h264 else "libvpx-vp9"
        providers = {"higgsfield": ("Seedance 2.5", "blue"), "brioi": ("HappyWan", "red"),
                     "loopling": ("Kling 4.5", "green")}
        videos = page.locator("[data-compare-video]")
        refresh = page.locator("[data-pilot-refresh]")
        play = page.locator("[data-compare-play]")

        def video(provider):
            return page.locator(f'[data-compare-video="{provider}"]')

        def update(*states):
            with page.expect_response(lambda r: r.url == endpoint) as response:
                refresh.click()
            report = response.value.json()
            self.assertIs(report["allowed"], False)
            self.assertEqual(tuple(item["state"] for item in report["items"]), states)

        with server(listener):
            link = origin + "/#pilot-videos"
            page.goto(link)
            expect(page.locator("[data-pilot-videos]")).to_be_visible()
            expect(page.get_by_role("link", name="Back to Studio")).to_have_attribute("href", "/")
            expect(page.get_by_role("link", name="Pilot submission")).to_have_attribute("href", "#work=demo-D01-S04")
            for provider, (model, _) in providers.items():
                expect(page.locator(f'[data-pilot-slot="{provider}"]')).to_contain_text(model)
            expect(videos).to_have_count(0)
            for provider, (_, color) in providers.items():
                register(provider, make_clip(root / f"{provider}.mp4", color, codec))
            update("ready", "ready", "ready")
            expect(videos).to_have_count(3)
            for provider in providers:
                expect(video(provider)).to_have_js_property("videoHeight", 480)
                expect(video(provider)).to_have_js_property("paused", True)
                self.assertTrue(video(provider).evaluate("v => v.src").startswith(f"{endpoint}/{provider}/"))
            boxes = videos.evaluate_all("vs => vs.map(v => v.getBoundingClientRect().toJSON())")
            self.assertLess(max(b["top"] for b in boxes), min(b["bottom"] for b in boxes))
            self.assertTrue(all(a["right"] <= b["left"] for a, b in zip(boxes, boxes[1:])))

            play.click()
            moved = videos.evaluate_all("""async vs => {
                const until = performance.now() + 4000
                while (performance.now() < until) {
                    if (vs.length === 3 && vs.every(v => !v.paused && v.currentTime > 0.15)) return true
                    await new Promise(requestAnimationFrame)
                }
                return false
            }""")
            self.assertTrue(moved)
            # Check decoded pixels to catch mislabeled streams even with identical metadata.
            channels = videos.evaluate_all("""vs => vs.map(v => {
                const canvas = document.createElement('canvas')
                const ctx = canvas.getContext('2d')
                ctx.drawImage(v, 0, 0, 1, 1)
                const rgb = ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)
                return rgb.indexOf(Math.max(...rgb))
            })""")
            self.assertEqual(channels, [2, 0, 1])  # Blue, red, green in provider order.
            play.click()
            for provider in providers:
                expect(video(provider)).to_have_js_property("paused", True)
            positions = videos.evaluate_all("vs => vs.map(v => v.currentTime)")
            self.assertLess(max(positions) - min(positions), 0.25)

            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_title("Türkçe").click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            # A changed file must disappear even if a previous video element was fully buffered.
            old = video("brioi").get_attribute("src")
            slot = root / "pilot/videos/brioi.mp4"
            slot.write_bytes(b"broken")
            update("ready", "invalid", "ready")
            expect(videos).to_have_count(2)
            expect(video("brioi")).to_have_count(0)
            slot.unlink()
            (slot.parent / "manual-pilot-brioi.json").unlink()
            register("brioi", make_clip(root / "replacement.mp4", "yellow", codec))
            update("ready", "ready", "ready")
            expect(video("brioi")).to_have_js_property("videoHeight", 480)
            expect(video("brioi")).not_to_have_attribute("src", old)
            page.reload()
            expect(videos).to_have_count(3)
            expect(page).to_have_url(link)
            submission.unlink()
            update("unavailable", "unavailable", "unavailable")
            expect(videos).to_have_count(0)
            expect(page.locator("[data-pilot-videos]")).to_be_visible()
            self.assertEqual(blocked, [])
            self.assertEqual(errors, [])
            context.close()
