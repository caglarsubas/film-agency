"""Browse synthetic draft groups without assigning clips or writing anything."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from backend import db, inbox
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot


def grouped_drafts(root, codec):
    make_library(root, codec)
    for name in ("incoming", "receipts", "reviews"):
        (root / name).mkdir()
    projects = json.loads((root / "catalog.json").read_text())["projects"]
    clips = [c for p in projects for w in p["works"] for c in w["clips"]]
    ids = []
    for i, clip in enumerate(clips):
        # An empty MP4 free box distinguishes the copy from the catalog by hash.
        data = (root / clip["source"]["path"]).read_bytes() + b"\x00\x00\x00\x08free"
        key = str(uuid4())
        row = dict(id=key, model="Demo", created=100 + i, bytes=len(data), sha256=sha256(data).hexdigest(),
                   **{k: clip[k] for k in ("width", "height", "frames", "fps")})
        (root / "incoming" / f"{key}.mp4").write_bytes(data)
        path = root / "receipts" / f"{key}.json"
        path.write_text(json.dumps(row))
        ids.append(inbox._clip(root, inbox._receipt(path)).id)
    groups = [dict(basis="visual", clips=ids[:2]), dict(basis="single", clips=ids[2:3])]
    (root / "reviews/groups.json").write_text(json.dumps(dict(version=1, groups=groups)))
    return ids


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class ReviewGroupsBrowserTests(TestCase):
    def test_filter_and_step_through_unassigned_drafts(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-groups-"))).resolve()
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

        def reads(route):
            req = route.request
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                return route.continue_()
            blocked.append((req.method, req.resource_type))
            route.abort()

        context.route("**/*", reads)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        a, b, c, d = grouped_drafts(root, "libx264" if h264 else "libvpx-vp9")
        before = snapshot(root)
        group = page.locator("select[data-review-group]")
        rows = page.locator("[data-library-clip]")
        player = page.locator("video[data-screening]")

        def check(value, *expected):
            expect(group).to_have_value(value)
            expect(rows).to_have_count(len(expected))
            self.assertCountEqual(rows.evaluate_all("els => els.map(el => el.dataset.libraryClip)"), expected)
            if len(expected) == 1:
                expect(player).to_have_js_property("src", f"{origin}/api/inbox/clips/{expected[0]}")
                expect(player).to_have_js_property("videoWidth", 224 if value == "2" else 256)

        with server(listener):
            page.goto(origin)
            page.get_by_role("button", name="Draft inbox").click()
            check("all", a, b, c, d)
            group.select_option(value="1")
            check("1", a, b)
            page.locator(f'[data-library-clip="{a}"]').click()
            expect(player).to_have_js_property("videoWidth", 160)
            english = group.text_content()
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(group).not_to_have_text(english)
            check("1", a, b)
            for action, value, clips in (("next", "2", [c]), ("next", "new", [d]),
                                         ("prev", "2", [c]), ("prev", "1", [a, b])):
                page.locator(f"[data-review-{action}]").click()
                check(value, *clips)
                self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            group.select_option(value="all")
            check("all", a, b, c, d)
            page.locator('[data-group-basis="visual"]').click()
            check("1", a, b)
            expect(page.locator("[data-review-next]")).to_be_disabled()
            expect(page.locator("[data-review-prev]")).to_be_disabled()
            expect(rows.locator("video")).to_have_count(2)
            self.assertTrue(rows.locator("video").evaluate_all("vs => vs.every(v => v.paused && v.muted)"))
            page.locator('[data-group-basis="single"]').click()
            check("2", c)
            group.select_option(value="all")
            check("all", a, b, c, d)
            context.close()
        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(snapshot(root), before)
