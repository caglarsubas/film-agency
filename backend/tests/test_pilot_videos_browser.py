"""Exercise the pilot comparison on loopback using only disposable color clips."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from araclar.pilot_video import register
from backend import db, draft_pilot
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
            return report

        with server(listener):
            link = origin + "/#pilot-videos"
            page.goto(link)
            expect(page.locator("[data-pilot-videos]")).to_be_visible()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            expect(page.locator("html")).to_have_attribute("lang", "en")
            expect(page.get_by_role("link", name="Offline rehearsal")).to_have_attribute("href", "#pilot-rehearsal")
            expect(page.get_by_role("link", name="Back to Studio")).to_have_attribute("href", "/")
            expect(page.get_by_role("link", name="Pilot submission")).to_have_attribute("href", "#work=demo-D01-S04")
            for provider, (model, _) in providers.items():
                expect(page.locator(f'[data-pilot-slot="{provider}"]')).to_contain_text(model)
            expect(videos).to_have_count(0)
            for provider, (_, color) in providers.items():
                register(provider, make_clip(root / f"{provider}.mp4", color, codec))
            ready = update("ready", "ready", "ready")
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
            self.assertLess(max(positions) - min(positions), 0.025)
            self.check_transport(page, expect, videos, play)
            self.check_rehearsal(page, expect, origin, root, ready, videos)

            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_title("Türkçe").click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(page.get_by_role("slider", name="Ortak zaman çizgisi")).to_be_enabled()
            expect(page.get_by_role("button", name="Sonraki kare")).to_be_visible()
            expect(page.get_by_role("link", name="Çevrimdışı prova")).to_be_visible()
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

    def check_transport(self, page, expect, videos, play):
        slider = page.get_by_role("slider", name="Shared timeline")

        def paused_at(target):
            page.wait_for_function("""time => {
                const vs = [...document.querySelectorAll('[data-compare-video]')]
                return vs.length === 3 && vs.every(v => v.paused && !v.seeking && Math.abs(v.currentTime-time)<.002)
            }""", arg=target)

        def start():
            play.click()
            page.wait_for_function("""() => [...document.querySelectorAll('[data-compare-video]')]
                .every(v => !v.paused && v.currentTime > .05)""")

        # A live seek pauses every player, even while outstanding play promises settle.
        start()
        videos.nth(2).evaluate("v => { v.currentTime = 3 }")
        page.wait_for_function("""() => {
            const vs = [...document.querySelectorAll('[data-compare-video]')]
            return vs.every(v => !v.seeking && !v.paused && v.currentTime < 2 &&
                Math.abs(v.currentTime-vs[0].currentTime) < .08)
        }""")
        slider.click()
        target = float(slider.input_value())
        self.assertTrue(2 < target < 3)
        paused_at(target)
        slider.press("Home")
        paused_at(0)
        expect(play).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="Next frame").click()
        paused_at(1 / 12)
        slider.press("ArrowRight")
        paused_at(2 / 12)
        slider.press("ArrowLeft")
        paused_at(1 / 12)
        page.get_by_role("button", name="Previous frame").click()
        paused_at(0)
        slider.press("End")
        paused_at(5)
        expect(page.locator("[data-compare-next]")).to_be_disabled()
        start()
        self.assertTrue(all(t < 4 for t in videos.evaluate_all("vs => vs.map(v => v.currentTime)")))
        page.locator("[data-compare-reset]").click()
        paused_at(0)
        expect(page.locator("[data-compare-prev]")).to_be_disabled()

        # Rejected play and mid-play interruption must not leave two decoders running.
        videos.nth(1).evaluate("v => { v.play = () => Promise.reject(new Error('synthetic')) }")
        play.click()
        expect(page.get_by_role("alert")).to_contain_text("Playback failed")
        self.assertTrue(videos.evaluate_all("vs => vs.every(v => v.paused)"))
        videos.nth(1).evaluate("v => delete v.play")
        start()
        videos.nth(2).evaluate("v => v.pause()")
        expect(page.get_by_role("alert")).to_contain_text("Playback interrupted")
        self.assertTrue(videos.evaluate_all("vs => vs.every(v => v.paused)"))
        start()
        page.get_by_role("button", name="Individual", exact=True).click()
        expect(play).to_have_count(0)
        self.assertTrue(videos.evaluate_all("vs => vs.every(v => v.controls && v.paused)"))
        videos.first.evaluate("v => v.play()")
        self.assertTrue(videos.nth(1).evaluate("v => v.paused"))
        page.get_by_role("button", name="Together", exact=True).click()
        paused_at(0)
        self.assertTrue(videos.evaluate_all("vs => vs.every(v => !v.controls)"))

        # Force a local media read failure without making any additional network call.
        src = videos.nth(1).evaluate("v => v.src")
        page.route(src, lambda route: route.fulfill(body=b"unreadable", content_type="video/mp4"))
        videos.nth(1).evaluate("v => v.load()")
        expect(page.locator(".pilot-warning")).to_contain_text("Brioi")
        expect(play).to_be_disabled()
        page.unroute(src)
        page.get_by_role("button", name="Retry").click()
        expect(play).to_be_enabled()
        paused_at(0)

    def check_rehearsal(self, page, expect, origin, root, ready, videos):
        """Mock the rehearsal contract with the same local synthetic video bytes."""
        endpoint = origin + "/api/pilot/rehearsal"
        draft = draft_pilot.build_pilot()
        report = dict(deepcopy(ready), view="rehearsal", synthetic=True, network=False, submissions=0)
        for item, variant in zip(report["items"], draft["variants"], strict=True):
            item["media"]["link"] = dict(source="offline_result", request_sha256=variant["request_sha256"],
                                         prompt_sha256=sha256(draft["prompt"].encode()).hexdigest())
            src = endpoint + "/" + item["provider"] + "/" + item["media"]["key"]
            body = (root / "pilot/videos" / (item["provider"] + ".mp4")).read_bytes()
            page.route(src, lambda route, _request, media=body: route.fulfill(body=media, content_type="video/mp4"))
        draft_url = origin + "/api/routes?view=draft"
        page.route(draft_url, lambda route: route.fulfill(json=draft))
        page.route(endpoint, lambda route: route.fulfill(json=report))
        page.get_by_role("link", name="Offline rehearsal").click()
        expect(page).to_have_url(origin + "/#pilot-rehearsal")
        expect(page.locator("[data-pilot-rehearsal]")).to_contain_text("Synthetic test clips · No provider submissions")
        expect(videos).to_have_count(3)
        expect(page.locator("[data-result-prompt]")).to_have_text(draft["prompt"])
        expect(page.locator("[data-result-link]")).to_have_count(3)
        for i in range(3):
            player = videos.nth(i)
            expect(player).to_have_js_property("videoHeight", 480)
            self.assertTrue(player.evaluate("v => v.src").startswith(endpoint + "/"))
        expect(page.get_by_text("What to check", exact=True)).to_have_count(0)
        page.set_viewport_size({"width": 360, "height": 740})
        page.get_by_title("Türkçe").click()
        expect(page.locator("[data-pilot-rehearsal]")).to_contain_text("Sentetik test klipleri")
        self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
        self.assertTrue(page.locator(".pilot-deck").evaluate("deck => deck.offsetHeight <= innerHeight"))
        page.route(endpoint, lambda route: route.fulfill(status=404, json={"detail": "Unavailable"}), times=1)
        page.reload()
        expect(page.get_by_role("alert")).to_contain_text("Çevrimdışı prova açılamadı")
        expect(videos).to_have_count(0)
        page.get_by_title("English").click()
        expect(page.get_by_role("alert")).to_contain_text("Offline rehearsal unavailable")
        page.get_by_role("button", name="Try again").click()
        expect(videos).to_have_count(3)
        # Flags, manual labels, and a different request digest must all fail closed.
        missing = deepcopy(report)
        del missing["items"][0]["media"]["link"]
        changed = deepcopy(report)
        changed["items"][0]["media"]["link"]["request_sha256"] = "f" * 64
        for invalid in [ready, dict(report, synthetic=False), dict(report, network=True),
                        dict(report, submissions=1), missing, changed]:
            page.route(endpoint, lambda route, _request, value=invalid: route.fulfill(json=value), times=1)
            page.reload()
            expect(page.get_by_role("alert")).to_be_visible()
            expect(videos).to_have_count(0)
            expect(page.locator("[data-result-prompt]")).to_have_count(0)
        regular = origin + "/api/pilot/videos"
        page.route(regular, lambda route: route.fulfill(json=report), times=1)
        with page.expect_response(lambda response: response.url == regular):
            page.get_by_role("link", name="Back to pilot videos").click()
        expect(page).to_have_url(origin + "/#pilot-videos")
        expect(page.locator("[data-pilot-rehearsal]")).to_have_count(0)
        expect(page.get_by_role("alert")).to_be_visible()
        expect(videos).to_have_count(0)
        page.reload()
        expect(videos).to_have_count(3)
        expect(page.locator("[data-pilot-rehearsal]")).to_have_count(0)
