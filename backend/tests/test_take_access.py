"""Access boundaries on a synthetic local take and a separate review."""
from hashlib import sha256
import json
import os
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import library
from backend.main import app
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot


def report(key):
    return dict(version=1, take_key=key, detector="a" * 64, frames=12, samples=5, cuts=[], baseline=0,
                signals=[dict(kind="local_jump", before=2, after=4, value=3.0),
                         dict(kind="missing_prop", before=0, after=11, value=0)],
                assessment=dict(status="issue", kind="private topic", frames=[1, 5, 7],
                                feedback="Private direction", source="Private context",
                                observed="Private observation", next="Private follow-up"))


class TakeAccessTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(self.root)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                   headers={"X-Session-Id": str(uuid4())}))
        self.media = self.root / "media/sample.mp4"
        self.media.parent.mkdir()
        self.media.write_bytes(b"example")
        self.digest = sha256(self.media.read_bytes()).hexdigest()
        text = dict(en="Bridge", tr="Köprü")
        source = dict(path="media/sample.mp4", size=7, sha256=self.digest)
        take = dict(id="t", title=text, description=text, group="take", source=source,
                    frames=12, fps=12, width=160, height=96, markers=[])
        work = dict(id="w", title="First", revision="v1", stage="review", summary=text, next=text,
                    notes=[], clips=[take, dict(take, id="cut", group="cut")])
        project = dict(id="p", title="Example", subtitle="Local", kind="film", works=[work, dict(work, id="x")])
        (self.root / "catalog.json").write_text(json.dumps(dict(version=1, projects=[project])))
        self.url = "/api/library/p/w/clips/t/take-review"
        self.key = self.listing()["take_key"]
        self.path = self.root / "reviews" / "takes" / (self.key + ".json")
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps(report(self.key)))

    def listing(self, work="w"):
        result = self.client.get("/api/v1/takes", params=dict(project="p", work=work))
        self.assertFalse(result.json()["allowed"])
        self.assertNotIn("private", result.text.lower())
        self.assertNotIn(self.digest, result.text)
        return result.json()["items"][0]

    def detail(self, **kwargs):
        return self.client.get(self.url, params=dict(take_key=self.key), **kwargs)

    def test_summary_separates_uncertain_evidence_and_omits_notes(self):
        self.assertEqual(self.listing()["semantic"],
                         dict(state="measured", samples=5, cues=1, uncertain=1, assessment="issue"))
        self.assertNotIn("semantic", self.listing("x"))
        detail = self.detail()
        self.assertEqual(detail.headers["cache-control"], "no-store")
        self.assertFalse(detail.json()["allowed"])
        self.assertEqual(detail.json()["semantic"]["assessment"]["feedback"], "Private direction")
        self.assertNotIn(str(self.root), detail.text)
        self.assertNotIn(self.digest, detail.text)
        self.assertNotIn("Private", self.client.get("/api/library").text)

    def test_scope_is_required_and_read_only(self):
        self.assertEqual(self.client.get(self.url).status_code, 422)
        self.assertEqual(self.detail(headers={"X-Session-Id": "invalid"}).status_code, 422)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        for route in (self.url.replace("/w/", "/x/"), self.url.replace("/t/", "/cut/")):
            self.assertEqual(self.client.get(route, params=dict(take_key=self.key)).status_code, 409)
        self.assertEqual(self.client.get(self.url, params=dict(take_key="changed")).status_code, 409)

    def test_unseen_unreadable_and_changed_are_distinct_from_no_cues(self):
        self.path.unlink()
        self.assertNotIn("semantic", self.listing())
        self.assertIsNone(self.detail().json()["semantic"])
        row = dict(report(self.key), assessment=None, signals=[])
        self.path.write_text(json.dumps(row))
        self.assertEqual(self.listing()["semantic"],
                         dict(state="measured", samples=5, cues=0, uncertain=0, assessment=None))
        for wrong in (dict(row, take_key="b" * 64), dict(row, frames=13), dict(row, private="bad")):
            self.path.write_text(json.dumps(wrong))
            self.assertEqual(self.detail().json()["semantic"], dict(state="unavailable"))
        self.path.write_text(json.dumps(row))
        self.media.write_bytes(b"changed")
        self.assertEqual(self.listing()["semantic"], dict(state="unavailable"))
        self.assertEqual(self.detail().json()["semantic"], dict(state="unavailable"))


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Disposable database only")
class TakeReviewBrowserTests(TestCase):
    def test_review_playback_is_pinned_and_scoped(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Install the offline browser test dependencies.")
        browser_api = self.enterContext(sync_playwright())
        try:
            browser = browser_api.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Local Chromium unavailable.")
            raise
        self.addCleanup(browser.close)
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        context = browser.new_context(service_workers="block")
        blocked, errors = [], []

        def local_reads(route):
            req = route.request
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                return route.continue_()
            blocked.append(req.method)
            route.abort()

        context.route("**/*", local_reads)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_library(root, "libx264" if h264 else "libvpx-vp9")
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        data["projects"][0]["works"][0]["clips"][1].update(group="take", markers=[])
        catalog.write_text(json.dumps(data))
        work = library.base_catalog(root)[0].works[0]
        key = library.reference_key("p01", work, work.clips[1])
        path = root / "reviews" / "takes" / (key + ".json")
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(dict(report(key), observations=[
            dict(kind="subjects_visible", before=0, after=5, value=1)
        ])))
        before = snapshot(root)
        url = f"{origin}/api/library/p01/s04/clips/v2?take_key={key}"
        with server(listener):
            page.goto(origin)
            page.locator('[data-library-clip="v2"]').click()
            expect(page.locator("video[data-screening]")).to_have_js_property("src", url)
            panel = page.locator("[data-take-review]")
            expect(panel).to_contain_text("Cues 1")
            expect(panel).to_contain_text("Uncertain 1")
            panel.locator("[data-take-open]").click()
            expect(panel.locator("[data-take-assessment]")).to_contain_text("Private direction")
            expect(panel.locator("[data-take-observations]")).to_contain_text("Expected count visible")
            pair = panel.locator("[data-take-pair]")
            expect(pair.locator("video").first).to_have_js_property("src", url)
            expect(pair.locator('[data-state="ready"]')).to_have_count(2, timeout=12000)
            panel.locator("[data-take-cue]").select_option("4")
            expect(pair.locator('[data-state="ready"]')).to_have_count(2, timeout=12000)
            pair.locator('[data-frame="7"]').click()
            expect(page.locator(".transport")).to_contain_text("Frame 7 / 11")
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(panel).to_contain_text("Bağımsız inceleme")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.locator('[data-library-clip="v1"]').click()
            expect(panel).to_have_count(0)
            context.close()
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
        self.assertEqual(snapshot(root), before)
