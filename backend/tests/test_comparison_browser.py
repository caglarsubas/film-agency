"""Compare synthetic takes in Chromium against a disposable local PostgreSQL cluster."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from backend import db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import snapshot


# Unique dimensions let the test verify the video decoded in each column.
TAKES = {
    "higgsfield": ("Seedance 2.5", "blue", 160),
    "brioi": ("HappyWan", "red", 192),
    "loopling": ("Kling 4.5", "green", 224),
}


def make_comparison_library(root, project_id, codec):
    folder = root / "sample"
    folder.mkdir()
    clips = []
    for provider, (model, color, width) in TAKES.items():
        path = folder / f"{provider}.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
            "-i", f"color=c={color}:s={width}x96:r=12", "-frames:v", "72", "-an",
            "-c:v", codec, "-threads", "1", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
        ], check=True, timeout=15)
        source = dict(path=path.relative_to(root).as_posix(), size=path.stat().st_size,
                      sha256=sha256(path.read_bytes()).hexdigest())
        clips.append(dict(id=f"test-{provider}", group="take", provider=provider, model=model, plan="P01", take="T01",
                          title=dict(en=f"{model} take", tr=f"{model} denemesi"),
                          description=dict(en="Color test", tr="Renk testi"), source=source,
                          width=width, height=96, frames=72, fps=12.0))
    work = dict(id="s04", title="Window", revision="v2", stage="rehearsal",
                summary=dict(en="Test scene", tr="Deneme sahnesi"),
                next=dict(en="Compare takes", tr="Çekimleri karşılaştır"), notes=[], clips=clips)
    project = dict(id=project_id, title="North", subtitle="Window", kind="film", works=[work])
    (root / "catalog.json").write_text(json.dumps(dict(version=1, projects=[project])), encoding="utf-8")


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Use backend.local test with a disposable PostgreSQL cluster.")
class ComparisonBrowserTests(TestCase):
    def test_playback_and_versioned_prompts(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-comparison-"))).resolve()
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        project = f"test-{uuid4().hex}"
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
        blocked, errors, writes = [], [], []

        def local_only(route):
            req = route.request
            if req.url == endpoint and req.method == "POST":
                writes.append(req.method)
                return route.continue_()
            if req.url.startswith(origin + "/") and req.method in ("GET", "HEAD"):
                return route.continue_()
            blocked.append((req.method, req.resource_type))
            route.abort()

        context.route("**/*", local_only)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        context.on("page", lambda tab: tab.on("pageerror", lambda error: errors.append(str(error))))
        page = context.new_page()
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        make_comparison_library(root, project, "libx264" if h264 else "libvpx-vp9")
        before = snapshot(root)

        def control(name, provider=None, *, tab=page):
            key = f'="{provider}"' if provider else ""
            return tab.locator(f"[data-compare-{name}{key}]")

        def expect_blank(tab):
            expect(control("prompt", tab=tab)).to_have_value("")
            expect(control("override", "brioi", tab=tab)).to_have_value("")
            expect(control("seed", "loopling", tab=tab)).to_have_value("")
            expect(control("note", "higgsfield", tab=tab)).to_have_value("")
            expect(control("draft", tab=tab)).to_have_count(0)
            expect(control("discard", tab=tab)).to_have_count(0)
            expect(control("save", tab=tab)).to_be_disabled()

        def expect_unsaved():
            expect(control("draft")).to_contain_text("Bu sekmede korundu")
            expect(control("prompt")).to_have_value(first)
            expect(control("override", "brioi")).to_have_value(custom)
            expect(control("seed", "loopling")).to_have_value("0")
            expect(control("note", "higgsfield")).to_have_value(note)
            expect(control("seconds")).to_have_value("6")
            expect(control("aspect")).to_have_value("4:3")
            expect(control("history")).to_be_disabled()
            expect(control("save")).to_be_enabled()
            self.assertEqual(writes, [], "Restoring an unsaved comparison must not submit it.")

        def check_transport(button, state):
            control(button).click()
            # Evaluate one fixed function under the production CSP. Playwright's
            # wait_for_function would compile an expression in the page.
            reached = page.evaluate("""async state => {
                const videos = [...document.querySelectorAll('[data-compare-video]')]
                const slider = document.querySelector('[data-compare-seek]')
                const ready = v => {
                    if (v.error || v.seeking) return false
                    if (state === 'playing') return !v.paused && v.currentTime > 0.12
                    if (!v.paused) return false
                    if (state === 'paused')
                        return v.currentTime > 0.12 && Math.abs(v.currentTime - videos[0].currentTime) < 0.25
                    if (state === 'reset') return v.currentTime < 0.1
                    return slider.valueAsNumber > 1 && Math.abs(v.currentTime - slider.valueAsNumber) < 0.1
                }
                const until = performance.now() + 5000
                while (performance.now() < until) {
                    if (videos.length === 3 && videos.every(ready)) return true
                    await new Promise(requestAnimationFrame)
                }
                return false
            }""", state)
            self.assertTrue(reached, f"Shared control failed to reach {state} for all three videos.")

        def save(version, shared, override):
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "POST") as saved:
                control("save").click()
            self.assertTrue(saved.value.ok)
            result = saved.value.json()
            self.assertIs(result["allowed"], False)
            self.assertEqual((result["version"], result["plan"], result["prompt"]), (version, "P01", shared))
            self.assertEqual((result["seconds"], result["aspect"]), (6, "4:3"))
            variants = {v["provider"]: v for v in result["variants"]}
            self.assertEqual(set(variants), set(TAKES))
            self.assertEqual(variants["loopling"]["seed"], 0)
            self.assertEqual(variants["higgsfield"]["note"], note)
            expect(control("version")).to_have_attribute("data-compare-version", str(version))
            expect(control("prompt")).not_to_be_editable()
            for provider, variant in variants.items():
                self.assertIs(variant["simulated"], True)
                self.assertEqual(variant["clip_id"], f"test-{provider}")
                self.assertEqual(variant["override"] or "", override if provider == "brioi" else "")
                expect(control("estimate", provider)).to_contain_text(f"{variant['estimate']} USD")
            return result["request_id"]

        with patch.dict(os.environ, PICTAL_LIBRARY=str(root)), server(listener):
            page.goto(origin)
            page.get_by_role("link", name="Archived takes", exact=True).click()
            expect(page).to_have_url(origin + "/#archived-takes")
            archive_player = page.locator("[data-screening]")
            for provider, (model, _, width) in TAKES.items():
                page.locator(f'[data-archive-provider="{provider}"]').click()
                expect(archive_player).to_have_js_property("videoWidth", width)
                expect(archive_player).to_have_attribute("aria-label", f"{model} take")
                self.assertIn("?take_key=", archive_player.get_attribute("src"))
            page.get_by_role("searchbox").fill("no match")
            expect(page.locator("[data-library-clip]")).to_have_count(0)
            expect(page.locator("[data-compare-video]")).to_have_count(0)
            page.get_by_role("link", name="Back to Studio").click()
            control("open").click()
            expect(page.locator("html")).to_have_attribute("lang", "en")
            expect(control("plan")).to_have_value("P01")
            expect(control("save")).to_be_disabled()
            control("provider", "loopling").click()
            expect(control("column", "loopling")).to_have_count(0)
            control("provider", "loopling").click()
            control("clip", "brioi").select_option(value="")
            expect(control("video", "brioi")).to_have_count(0)
            control("clip", "brioi").select_option(value="test-brioi")
            # Only the explicitly chosen take survives a shot change, with a warning.
            control("plan").fill("P02")
            expect(control("video")).to_have_count(1)
            expect(control("mismatch", "brioi")).to_contain_text("shot")
            control("plan").fill("P01")
            expect(control("mismatch", "brioi")).to_have_count(0)
            for provider, (_, _, width) in TAKES.items():
                expect(control("provider", provider)).to_have_attribute("aria-pressed", "true")
                video = control("video", provider)
                expect(video).to_be_visible()
                expect(video).to_have_js_property("videoWidth", width)
                expect(video).to_have_js_property("error", None)
            boxes = page.locator("[data-compare-video]").evaluate_all(
                "videos => videos.map(v => v.getBoundingClientRect().toJSON())")
            self.assertEqual(len(boxes), 3)
            self.assertLess(max(b["top"] for b in boxes), min(b["bottom"] for b in boxes))
            boxes.sort(key=lambda b: b["left"])
            self.assertTrue(all(a["right"] <= b["left"] for a, b in zip(boxes, boxes[1:])))

            check_transport("play", "playing")
            check_transport("play", "paused")
            check_transport("seek", "seeked")
            check_transport("reset", "reset")

            first = "A paper boat drifts into frame."
            second = "A paper boat moves left."
            custom = "Keep the camera fixed. Kamera sabit."
            note = "Check the boat's shadow."
            control("prompt").fill(first)
            control("seconds").fill("6")
            control("aspect").select_option(value="4:3")
            control("override", "brioi").fill(custom)
            control("seed", "loopling").fill("0")
            control("note", "higgsfield").fill(note)
            expect(control("draft")).to_contain_text("Kept in this tab")
            en_save = control("save").inner_text()
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(control("save")).not_to_have_text(en_save)
            expect_unsaved()
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "GET") as initial:
                page.reload()
            self.assertEqual(initial.value.json()["items"], [])
            expect_unsaved()
            control("close").click()
            expect(page.locator("video[data-screening]")).to_be_visible()
            control("open").click()
            expect_unsaved()

            # Opening from the editor copies sessionStorage into a new tab.
            # The second editor must still start empty and discard only its own edits.
            with page.expect_popup() as opened:
                page.evaluate("() => { window.open(location.href, '_blank') }")
            peer = opened.value
            control("open", tab=peer).click()
            expect_blank(peer)
            control("prompt", tab=peer).fill("A different draft.")
            peer.once("dialog", lambda dialog: dialog.dismiss())
            control("discard", tab=peer).click()
            expect(control("prompt", tab=peer)).to_have_value("A different draft.")
            peer.once("dialog", lambda dialog: dialog.accept())
            control("discard", tab=peer).click()
            expect_blank(peer)
            peer.close()
            page.reload()
            expect_unsaved()

            v1 = save(1, first, custom)
            page.reload()
            expect_blank(page)
            control("history").select_option(value=v1)
            control("new").click()
            expect(control("save")).to_be_enabled()
            expect(control("prompt")).to_be_editable()
            self.assertEqual(len(writes), 1, "Cloning a comparison must not submit it.")
            expect(control("override", "brioi")).to_have_value(custom)
            control("prompt").fill(second)
            control("override", "brioi").fill("")
            v2 = save(2, second, "")
            self.assertNotEqual(v1, v2)
            control("close").click()
            expect(page.locator("video[data-screening]")).to_be_visible()

            page.set_viewport_size({"width": 390, "height": 844})
            with page.expect_response(lambda r: r.url == endpoint and r.request.method == "GET") as loaded:
                page.reload()
                control("open").click()
            self.assertTrue(loaded.value.ok)
            history = loaded.value.json()
            self.assertIs(history["allowed"], False)
            self.assertEqual({r["request_id"]: r["prompt"] for r in history["items"]}, {v1: first, v2: second})
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect_blank(page)
            for revision, shared, override in ((v1, first, custom), (v2, second, "")):
                control("history").select_option(value=revision)
                expect(control("prompt")).to_have_value(shared)
                expect(control("override", "brioi")).to_have_value(override)
                expect(control("override", "brioi")).not_to_be_editable()
                expect(control("seed", "loopling")).to_have_value("0")
                expect(control("video")).to_have_count(3)
                self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.get_by_role("button", name="EN", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "en")
            expect(control("prompt")).to_have_value(second)
            control("close").click()
            expect(control("video")).to_have_count(0)
            expect(control("open")).to_be_visible()
            context.close()

        self.assertEqual(writes, ["POST", "POST"])
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
        self.assertEqual(snapshot(root), before, "Comparison must not change media, drafts or the job queue.")
