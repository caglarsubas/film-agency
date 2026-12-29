"""Check shot boundaries in Chromium using only short synthetic local fixtures."""
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from backend import db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot


SLOTS = ("before", "first", "last", "after")
BOUNDARIES = {
    0: (None, 0, 3, 4),
    4: (3, 4, 4, 5),
    5: (4, 5, 8, 9),
    9: (8, 9, 11, None),
}


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class BoundaryReviewTests(TestCase):
    def test_paused_frames_follow_shot_selection_and_reset_on_clip_change(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-boundaries-"))).resolve()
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

        def local_reads(route):
            req = route.request
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                return route.continue_()
            blocked.append((req.method, req.resource_type))
            route.abort()

        context.route("**/*", local_reads)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_library(root, "libx264" if h264 else "libvpx-vp9")
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        first, second = data["projects"][0]["works"][0]["clips"]
        first["markers"] = [dict(frame=i, title=dict(en=f"Shot {i}", tr=f"Plan {i}")) for i in BOUNDARIES]
        second["markers"] = []
        catalog.write_text(json.dumps(data))
        before = snapshot(root)
        player = page.locator("video[data-screening]")
        markers = page.locator("#markers")
        toggle = page.locator("button[data-boundary-open]")
        review = page.locator("[data-boundary-review]")
        previous = page.locator("button[data-boundary-prev]")
        following = page.locator("button[data-boundary-next]")
        slots = {name: review.locator(f'button[data-boundary-slot="{name}"]') for name in SLOTS}

        def paused_at(video, frame):
            expect(video).to_have_js_property("paused", True)
            expect(video).to_have_js_property("seeking", False)
            expect(video).to_have_js_property("videoWidth", first["width"])
            expect(video).to_have_js_property("error", None)
            # Check the decoded player's position independently of the UI labels.
            actual = video.evaluate("(v, fps) => Math.floor(v.currentTime * fps + 0.0001)", first["fps"])
            self.assertEqual(actual, frame)

        def check_shot(start):
            expect(review).to_be_visible()
            expect(toggle).to_have_attribute("aria-expanded", "true")
            expect(markers).to_have_value(str(start))
            expect(previous).to_have_js_property("disabled", start == 0)
            expect(following).to_have_js_property("disabled", start == 9)
            for key, frame in zip(SLOTS, BOUNDARIES[start], strict=True):
                slot = slots[key]
                video = slot.locator("video")
                if frame is None:
                    expect(slot).to_have_attribute("data-state", "absent")
                    expect(slot).to_be_disabled()
                    self.assertIsNone(slot.get_attribute("data-frame"))
                    expect(video).to_have_count(0)
                    continue
                expect(slot).to_have_attribute("data-frame", str(frame))
                expect(slot).to_have_attribute("data-state", "ready")
                expect(video).to_be_visible()
                expect(video).to_have_js_property("muted", True)
                expect(video).to_have_js_property("autoplay", False)
                self.assertEqual(video.evaluate("v => v.played.length"), 0)
                paused_at(video, frame)

        with server(listener):
            page.goto(origin)
            expect(page.locator("html")).to_have_attribute("lang", "en")
            expect(markers).to_be_enabled()
            expect(review).to_have_count(0)
            expect(toggle).to_have_text("Review cut boundaries")
            # Leave time to open the panel while this one-second clip is playing.
            player.evaluate("async v => { v.muted = true; v.playbackRate = 0.25; await v.play() }")
            expect(player).to_have_js_property("paused", False)
            toggle.click()
            expect(toggle).to_have_text("Close review")
            expect(player).to_have_js_property("paused", True)
            expect(player).to_have_js_property("ended", False)
            markers.select_option(value="0")
            check_shot(0)
            expect(slots["after"]).to_contain_text("Shot 4")
            slots["first"].click()
            paused_at(player, 0)
            following.click()
            check_shot(4)  # A one-frame shot shares its first and last frame.
            following.click()
            check_shot(5)
            following.click()
            check_shot(9)
            slots["last"].click()
            paused_at(player, 11)
            previous.click()
            check_shot(5)

            # Do not wait for preview decoding between consecutive shot changes.
            for frame in (9, 4, 0, 5, 4, 9, 0, 5):
                markers.select_option(value=str(frame))
            check_shot(5)
            for key, frame in zip(SLOTS, BOUNDARIES[5], strict=True):
                slots[key].click()
                paused_at(player, frame)
                # Preview navigation stays on the selected shot even when the
                # main player is showing a frame outside its bounds.
                expect(markers).to_have_value("5")
                expect(slots["first"]).to_have_attribute("data-frame", "5")
                expect(slots["last"]).to_have_attribute("data-frame", "8")

            markers.select_option(value="4")
            check_shot(4)
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(toggle).to_have_text("İncelemeyi kapat")
            expect(markers.locator("option:checked")).to_contain_text("Plan 4")
            check_shot(4)
            for key, title in zip(SLOTS, ("Plan 0", "Plan 4", "Plan 4", "Plan 5"), strict=True):
                expect(slots[key]).to_contain_text(title)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            toggle.click()
            expect(review).to_have_count(0)
            expect(toggle).to_have_attribute("aria-expanded", "false")
            expect(toggle).to_have_text("Kesme noktalarını incele")
            toggle.click()
            check_shot(4)
            page.locator('[data-library-clip="v2"]').click()
            expect(player).to_have_js_property("videoWidth", second["width"])
            expect(review).to_have_count(0)
            expect(toggle).to_have_count(0)
            expect(markers).to_have_count(0)
            page.locator('[data-library-clip="v1"]').click()
            expect(toggle).to_be_visible()
            expect(review).to_have_count(0)

            # The unlabelled opening is not a previous shot. A browser that
            # cannot report presentation times must label seeks as estimates.
            page.locator('[data-library-work="s06"]').click()
            expect(player).to_have_js_property("videoWidth", 224)
            expect(toggle).to_be_enabled()
            page.evaluate("""() => Object.defineProperty(HTMLVideoElement.prototype,
                'requestVideoFrameCallback', {value: undefined, configurable: true})""")
            toggle.click()
            expect(markers).to_have_value("6")
            expect(previous).to_be_disabled()
            expect(following).to_be_disabled()
            for key in ("before", "after"):
                expect(slots[key]).to_have_attribute("data-state", "absent")
            for key, frame in (("first", 6), ("last", 11)):
                expect(slots[key]).to_have_attribute("data-frame", str(frame))
                expect(slots[key]).to_have_attribute("data-state", "unchecked")
                expect(slots[key]).to_contain_text("Tahmini konum")
            context.close()

        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(snapshot(root), before)
