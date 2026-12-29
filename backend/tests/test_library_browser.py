"""Offline playback of synthetic clips through the real local library and UI."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from backend import db
from backend.tests.test_browser import chromium_executable, server


def make_library(root, codec):
    def text(en, tr):
        return {"en": en, "tr": tr}

    def cut(project, work, key, color, width):
        path = root / project / f"{work}-{key}.mp4"
        path.parent.mkdir(exist_ok=True)
        subprocess.run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
            "-i", f"color=c={color}:s={width}x96:r=12", "-frames:v", "12", "-an",
            "-c:v", codec, "-threads", "1", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
        ], check=True, timeout=15)
        source = dict(path=path.relative_to(root).as_posix(), size=path.stat().st_size,
                      sha256=sha256(path.read_bytes()).hexdigest())
        return dict(id=key, group="cut", title=text(f"Cut {key}", f"Kurgu {key}"),
                    description=text("Test pattern", "Deneme görüntüsü"), source=source,
                    width=width, height=96, frames=12, fps=12.0,
                    markers=[dict(frame=6, title=text("Midpoint", "Orta nokta"))])

    def work(project, scene, clips):
        return dict(id=scene, title=scene.upper(), revision="v2", stage="review",
                    summary=text("Check the cut.", "Kurguyu incele."),
                    next=text("Review the timing.", "Zamanlamayı incele."), notes=[],
                    clips=[cut(project, scene, *c) for c in clips])

    # Deliberately reuse both scene and clip IDs across projects. Each source
    # has a different intrinsic width to identify what Chromium actually loaded.
    projects = [
        dict(id="p01", title="North", subtitle="Test A", kind="film", works=[
            work("p01", "s04", [("v1", "blue", 160), ("v2", "red", 192)]),
            work("p01", "s06", [("v1", "green", 224)]),
        ]),
        dict(id="p02", title="South", subtitle="Test B", kind="series", works=[
            work("p02", "s04", [("v1", "orange", 256)]),
        ]),
    ]
    (root / "catalog.json").write_text(json.dumps(dict(version=1, projects=projects)), encoding="utf-8")


def snapshot(root):
    files = {p.relative_to(root): (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest())
             for p in root.rglob("*") if p.is_file()}
    with db.connect() as conn:
        counts = conn.execute("""SELECT (SELECT count(*) FROM drafts) AS drafts,
            (SELECT count(*) FROM mutations) AS mutations, (SELECT count(*) FROM queue_jobs) AS jobs,
            (SELECT count(*) FROM queue_trials) AS trials""").fetchone()
    return files, counts


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class LibraryBrowserTests(TestCase):
    def test_local_screenings(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-screenings-"))).resolve()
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
        before = snapshot(root)
        player = page.locator("video[data-screening]")

        def play(project, work, clip, width):
            expect(player).to_be_visible()
            expect(player).to_have_js_property("src", f"{origin}/api/library/{project}/{work}/clips/{clip}")
            player.evaluate("async v => { v.muted = true; await v.play(); v.pause() }")
            expect(player).to_have_js_property("videoWidth", width)
            expect(player).to_have_js_property("error", None)

        # Patch only the local process configuration. The catalog, file checks,
        # media responses, PostgreSQL and browser are all real.
        with patch.dict(os.environ, PICTAL_LIBRARY=str(root)), server(listener):
            page.goto(origin)
            play("p01", "s04", "v1", 160)
            page.locator('[data-library-clip="v2"]').click()
            play("p01", "s04", "v2", 192)
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(page.get_by_text("Kurgu v2", exact=True).first).to_be_visible()
            page.get_by_role("switch", name="Koyu tema").click()
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            play("p01", "s04", "v2", 192)
            page.locator('[data-library-work="s06"]').click()
            play("p01", "s06", "v1", 224)
            page.locator('[data-library-project="p02"]').click()
            play("p02", "s04", "v1", 256)
            page.set_viewport_size({"width": 390, "height": 844})
            page.reload()
            play("p02", "s04", "v1", 256)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.get_by_role("button", name="EN", exact=True).click()
            page.locator("[data-library-samples]").click()
            expect(player).to_have_count(0)
            expect(page.locator("#draft")).to_be_visible()
            page.locator("[data-library-back]").click()
            play("p02", "s04", "v1", 256)
            context.close()
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
        self.assertEqual(snapshot(root), before)
