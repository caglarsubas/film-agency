"""Replay archived pilot results out of order, then verify the actual streams in Studio."""
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from araclar.pilot_results import ingest
from backend import db, draft_pilot
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_pilot_results import prepare


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Use backend.local test with a disposable PostgreSQL cluster.")
class LinkedResultBrowserTests(TestCase):
    def test_automatic_links_and_decoded_takes(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Install backend/requirements-test.txt for Playwright.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Build the frontend first.")
        self.addCleanup(os.umask, os.umask(0o077))
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-linked-"))).resolve()
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(root), PICTAL_PILOT_SNAPSHOT="0", PICTAL_LIBRARY=""))
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        videos = origin + "/api/pilot/videos"
        draft = origin + "/api/routes?view=draft"
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to the installed Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block")
        context.set_default_timeout(10000)
        blocked, errors = [], []

        def local_reads(route):
            request = route.request
            url = request.url
            if request.method in ("GET", "HEAD") and url.startswith(origin + "/"):
                if "/api/" not in url or url in (videos, draft) or url.startswith(videos + "/"):
                    return route.continue_()
            blocked.append((request.method, request.resource_type))
            route.abort()

        context.route("**/*", local_reads)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        first, second, third = prepare(root, "libx264" if h264 else "libvpx-vp9")
        markers = page.locator("[data-result-link]")
        players = page.locator("[data-compare-video]")
        prompt = page.locator("[data-result-prompt]")
        with server(listener):
            # Arrival order must not assign a different provider or take.
            self.assertEqual(ingest(third), "linked")
            page.goto(origin + "/#pilot-videos")
            expect(markers).to_have_count(1)
            expect(page.get_by_text("Awaiting match", exact=True)).to_have_count(2)
            expect(page.get_by_text("Add an existing pilot video", exact=True)).to_have_count(0)
            expect(players).to_have_count(1)
            self.assertEqual(ingest(first), "linked")
            self.assertEqual(ingest(second), "linked")
            self.assertEqual(ingest(third), "verified")
            with page.expect_response(lambda response: response.url == videos) as response:
                page.locator("[data-pilot-refresh]").click()
            report = response.value.json()
            self.assertIs(report["allowed"], False)
            self.assertEqual((report["work"], report["plan"], report["revision"]), ("demo-D01-S04", "PILOT480", "v2"))
            subprocess.run(["node", "clients/linked-roundtrip.mjs"], cwd=db.ROOT,
                           env=dict(PATH=os.environ["PATH"], FILM_TEST_SOCKET=os.environ["FILM_TEST_SOCKET"],
                                    PICTAL_PORT=str(listener.getsockname()[1])),
                           input=json.dumps(report), text=True, check=True, timeout=30)
            expect(markers).to_have_count(3)
            expect(page.get_by_role("heading", name="Matched prompt · demo-D01-S04 · PILOT480 · v2")).to_be_visible()
            expect(prompt).to_be_visible()
            expect(prompt).to_have_text(draft_pilot.PROMPT)
            for row, variant in zip(report["items"], draft_pilot.build_pilot()["variants"], strict=True):
                provider = variant["provider"]
                self.assertEqual(row["media"]["link"]["request_sha256"], variant["request_sha256"])
                slot = page.locator(f'[data-pilot-slot="{provider}"]')
                expect(slot).to_contain_text(variant["model"])
                expect(slot).to_contain_text(f"T{variant['take']:02d}")
                expect(slot.locator(f'[data-result-link="{provider}"]')).to_be_visible()
                player = slot.locator(f'[data-compare-video="{provider}"]')
                expect(player).to_have_attribute("src", f"/api/pilot/videos/{provider}/{row['media']['key']}")

            page.locator("[data-compare-play]").click()
            # Identical dimensions and durations cannot distinguish swapped videos.
            channels = players.evaluate_all("""async vs => {
                const until = performance.now() + 5000
                while (performance.now() < until) {
                    if (vs.every(v => !v.paused && v.currentTime > 0.1 && v.readyState >= 2)) {
                        const ctx = document.createElement('canvas').getContext('2d')
                        return Object.fromEntries(vs.map(v => {
                            ctx.drawImage(v, 0, 0, 1, 1)
                            const rgb = ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)
                            return [v.dataset.compareVideo, rgb.indexOf(Math.max(...rgb))]
                        }))
                    }
                    await new Promise(requestAnimationFrame)
                }
                return {}
            }""")
            self.assertEqual(channels, {"higgsfield": 2, "brioi": 0, "loopling": 1})

            # A manual label cannot inherit the provenance of the other two slots.
            del report["items"][0]["media"]["link"]
            page.route(videos, lambda route: route.fulfill(json=report), times=1)
            page.reload()
            expect(markers).to_have_count(2)
            expect(page.locator('[data-manual-label="higgsfield"]')).to_be_visible()
            expect(page.locator('[data-result-link="higgsfield"]')).to_have_count(0)

            # Keep the same pilot ID and media URLs, but substitute a different prompt.
            changed = dict(draft_pilot.build_pilot(), prompt="A different shot")
            page.route(draft, lambda route: route.fulfill(json=changed), times=1)
            page.reload()
            expect(page.get_by_role("alert")).to_be_visible()
            for locator in (players, markers, prompt):
                expect(locator).to_have_count(0)
            context.close()
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
