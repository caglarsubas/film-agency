"""Local browser playback of linked, suggested and conflicting provider clips."""
from hashlib import sha256
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from backend import collected, db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot
from backend.tests.test_pilot_videos import make_clip


def collection(root, codec):
    folder = root / "collected"
    folder.mkdir()
    north = collected.Shot(project="p01", work="s04", revision="v2", plan="P03", take="T02")
    south = collected.Shot(project="p02", work="s04", revision="v2", plan="P04", take="T01")
    scans, entries = [], []
    for i, (provider, color, model, shots, suggestions) in enumerate([
        ("higgsfield", "blue", "Seedance 2.5", [north], []),
        ("brioi", "red", "HappyWan", [], [south]),
        ("loopling", "green", "Kling 4.5", [north, south], []),
    ]):
        path = make_clip(folder / f"{provider}.mp4", color, codec)
        digest = sha256(path.read_bytes()).hexdigest()
        target = path.rename(folder / f"{digest}.mp4")
        scans.append(collected.Scan(provider=provider, status="known_only" if i == 1 else "complete",
                                    seen=1, failed=0))
        entries.append(collected.Entry(
            provider=provider, model=model, job_key=collected.job_key(provider, "synthetic-job"),
            prompt_sha256=sha256(f"fixture-{i}".encode()).hexdigest(), created=1780000000+i,
            source=dict(path=target.relative_to(root).as_posix(), size=target.stat().st_size, sha256=digest),
            width=854, height=480, frames=60, fps=12.0, shots=shots, suggestions=suggestions, conflict=False,
        ))
    report = collected.Index(version=1, checked_at=1780000010, providers=scans, items=entries)
    (folder / "collection.json").write_text(report.model_dump_json())
    return entries


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Use backend.local test with a disposable PostgreSQL cluster.")
class CollectedBrowserTests(TestCase):
    def test_local_review_and_actual_video_per_provider(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Install backend/requirements-test.txt for Playwright.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Build the frontend first.")
        self.addCleanup(os.umask, os.umask(0o077))
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-collected-"))).resolve()
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to the installed Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block")
        context.set_default_timeout(8000)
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
        codec = "libx264" if h264 else "libvpx-vp9"
        make_library(root, codec)
        results = page.locator("[data-collection-result]")
        detail = page.locator("[data-collection-detail]")
        player = detail.locator("video")
        candidates = detail.locator("[data-collection-candidates]")

        with patch.dict(os.environ, PICTAL_LIBRARY=str(root)), server(listener):
            page.goto(origin)
            page.get_by_role("link", name="Collected videos").click()
            expect(page.locator("[data-collected]")).to_contain_text("No collection report yet")
            expect(player).to_have_count(0)
            entries = collection(root, codec)
            before = snapshot(root)
            with page.expect_response(lambda response: response.url == origin + "/api/collected") as reply:
                page.get_by_role("button", name="Refresh local report").click()
            self.assertIs(reply.value.json()["allowed"], False)
            for item in entries:
                for private in (item.job_key, item.prompt_sha256, item.source.sha256, item.source.path):
                    self.assertNotIn(private, reply.value.text())
            expect(results).to_have_count(3)
            expect(page.locator('[data-collection-provider="brioi"]')).to_contain_text("Known jobs only")
            page.locator('[data-collection-filter="review"]').click()
            expect(results).to_have_count(2)
            expect(page.locator('[data-collection-result="linked"]')).to_have_count(0)
            page.locator('[data-collection-filter="linked"]').click()
            expect(results).to_have_count(1)
            expect(detail).to_contain_text("North · S04 · P03 · T02")
            page.locator('[data-collection-filter="all"]').click()

            for entry, expected_channel, reason in zip(entries, (2, 0, 1),
                                                       ("exact_job", "prompt_only", "conflict"), strict=True):
                page.locator(f'[data-collection-provider="{entry.provider}"]').click()
                expect(results).to_have_count(1)
                expect(detail.locator("h2")).to_have_text(f"{entry.provider.capitalize()} · {entry.model}")
                expect(detail.locator("[data-collection-reason]")).to_have_attribute("data-collection-reason", reason)
                if reason == "prompt_only":
                    expect(candidates).to_contain_text("South · P04")
                    expect(candidates).not_to_contain_text("North")
                elif reason == "conflict":
                    expect(candidates.locator("li")).to_have_count(2)
                    expect(candidates).to_contain_text("North · S04 · P03")
                    expect(candidates).to_contain_text("South · P04")
                else:
                    expect(candidates).to_have_count(0)
                expect(player).to_have_attribute("src", f"/api/collected/clips/{entry.id}")
                expect(player).to_have_js_property("paused", True)
                # All three files have the same dimensions and timing. Inspect the decoded frame too.
                channel = player.evaluate("""async v => {
                    v.muted = true
                    await v.play()
                    const until = performance.now() + 5000
                    while (v.currentTime < 0.1 || v.readyState < 2) {
                        if (performance.now() >= until) return -1
                        await new Promise(requestAnimationFrame)
                    }
                    v.pause()
                    const ctx = document.createElement('canvas').getContext('2d')
                    ctx.drawImage(v, 0, 0, 1, 1)
                    const rgb = ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)
                    return rgb.indexOf(Math.max(...rgb))
                }""")
                self.assertEqual(channel, expected_channel)

            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("h1")).to_have_text("Toplanan videolar")
            expect(detail).to_contain_text("Eşleşmeler çelişiyor")
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.locator('[data-collection-filter="linked"]').click()
            expect(page.locator("[data-collected]")).to_contain_text("Bu filtrelere uygun video yok.")
            expect(player).to_have_count(0)
            context.close()
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
        self.assertEqual(snapshot(root), before)
