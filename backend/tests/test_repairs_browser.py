"""Review synthetic local frames, save feedback and compare a distinct take with production locked."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_library_browser import make_library, snapshot
from backend.tests.test_pilot_videos import make_clip


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Use backend.local test with the isolated database.")
class RepairBrowserTests(TestCase):
    def test_feedback_and_local_candidate(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Install backend/requirements-test.txt for browser tests.")
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("A local Chromium executable is required.")
            raise
        self.addCleanup(browser.close)
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        endpoint = origin + "/api/v1/repair-plans"
        context = browser.new_context(service_workers="block", viewport={"width": 1200, "height": 900})
        context.set_default_timeout(6000)
        posts, blocked, errors = [], [], []

        def local(route):
            req = route.request
            if req.url == endpoint and req.method == "POST":
                posts.append(req.post_data_json)
            elif not (req.url.startswith(origin+"/") and req.method in ("GET", "HEAD")):
                blocked.append(req.method)
                return route.abort()
            return route.continue_()

        context.route("**/*", local)
        context.route_web_socket("**/*", lambda ws: blocked.append("socket"))
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        h264 = page.evaluate("""document.createElement('video').canPlayType('video/mp4; codecs="avc1.42E01E"')""")
        codec = "libx264" if h264 else "libvpx-vp9"
        make_library(root, codec)
        catalog = root / "catalog.json"
        data = json.loads(catalog.read_text())
        production, source = data["projects"]
        production["id"] = project = "sample-" + uuid4().hex
        markers = [dict(frame=i, title=dict(en="Guide", tr="Kılavuz")) for i in (0, 6)]
        scene, other = production["works"]
        guide, reference = scene["clips"]
        for edit in (guide, other["clips"][0], source["works"][0]["clips"][0]):
            edit.update(markers=markers)
        reference.update(group="take", markers=[], provider="brioi", model="Test", plan="A", take="01")
        media = make_clip(root / "p01" / "candidate.mp4", "yellow", codec)
        scene["clips"].append(dict(reference, id="new", take="02", title=dict(en="New take", tr="Yeni deneme"),
                                   source=dict(path=media.relative_to(root).as_posix(), size=media.stat().st_size, sha256=sha256(media.read_bytes()).hexdigest()),
                                   width=854, height=480, frames=60))
        catalog.write_text(json.dumps(data))
        headers = {"X-Session-Id": str(uuid4())}
        with TestClient(app, base_url="http://127.0.0.1") as client:
            target, previous = client.get("/api/library", headers=headers).json()["projects"]
            clips = target["works"][0]["clips"]
            cut = clips[0]
            brief = dict(request_id=str(uuid4()), review_key=cut["review_key"], frame=0, base_version=0,
                         intent="Take the cup.", entry="", exit="", camera="", lighting="", continuity="",
                         take_id=reference["id"], take_key=clips[1]["take_key"])
            url = f"/api/library/{project}/{scene['id']}/clips/{cut['id']}/storyboard"
            self.assertEqual(client.post(url, headers=headers, json=brief).status_code, 200)
        old = previous["works"][0]
        lesson = dict(project=source["id"], work=old["id"], clip=old["clips"][0]["id"],
                      review_key=old["clips"][0]["review_key"], frame=2, id="example", tag="contact",
                      title="The handoff", source="Earlier film", feedback="The grip changed too soon.",
                      fix="Adjust the release.", outcome="Contact held.", rule="Follow the rim.")
        plan = dict(id="transfer", marker=0, start=1, end_exclusive=5, title="Check the cup", focus="Contact",
                    reason="The cup moves.", preserve="Keep both hands.", change="Delay release.",
                    check="Watch the grip.", tags=["contact"], route="edit", take_plan="A", brief_version=1)
        works = [dict(project=project, work=w["id"], clip=w["clips"][0]["id"],
                      review_key=w["clips"][0]["review_key"], plans=[plan]) for w in target["works"]]
        works[0]["plans"].append(dict(plan, id="uncertain", title="Check the brief", start=5, end_exclusive=6,
                                      take_plan=None, route="inspect", review_only=True))
        pack = root / "reviews" / "repair-lessons.json"
        pack.parent.mkdir(mode=0o700)
        pack.write_text(json.dumps(dict(version=1, works=works, lessons=[lesson])))
        pack.chmod(0o600)
        before = snapshot(root)
        with server(listener):
            page.goto(origin)
            page.get_by_role("link", name="Feedback & fixes").click()
            view = page.locator("[data-repair-plan=transfer]")
            expect(view).to_be_visible()
            expect(view.locator("video").first).to_have_js_property("videoWidth", 160)
            expect(view.locator("video").last).to_have_js_property("videoWidth", 192)
            view.locator("[data-lesson=example] summary").click()
            expect(view.get_by_text(lesson["outcome"])).to_be_visible()
            view.locator("[data-repair-action]").select_option("regenerate")
            view.locator("[data-repair-note]").fill("Keep contact longer.")
            submit = view.locator("button[type=submit]")
            frame = view.get_by_role("spinbutton").first
            frame.fill("6")
            expect(submit).to_be_disabled()
            frame.fill("3")
            submit.click()
            expect(view.locator("[data-repair-proposal]")).to_contain_text("Keep contact longer.")
            expect(view.locator("[data-repair-proposal]")).not_to_contain_text(lesson["feedback"])
            self.assertEqual(posts[0]["frame"], 3)
            select = view.locator("[data-repair-candidate]")
            expect(select.locator("option")).to_have_count(2)
            select.select_option("new")
            expect(view.locator("video").last).to_have_js_property("videoWidth", 854)
            view.get_by_role("spinbutton").last.fill("9")
            view.locator("[data-repair-note]").fill("Grip maintained.")
            view.locator("[data-repair-outcome]").select_option("improved")
            expect(submit).to_be_disabled()
            view.get_by_role("checkbox").first.check()
            expect(submit).to_be_disabled()
            view.get_by_role("checkbox").last.check()
            candidate = view.locator("video").last
            expect(submit).to_be_enabled()
            candidate.evaluate("async v => { v.muted = true; await v.play() }")
            expect(submit).to_be_disabled()
            candidate.evaluate("v => v.pause()")
            view.get_by_role("spinbutton").last.fill("9")
            submit.click()
            expect(view.locator("[data-repair-history]")).to_contain_text("Grip maintained.")
            expect(view.locator("[data-repair-proposal]")).to_have_count(0)
            self.assertEqual([(p["kind"], p["base_version"]) for p in posts], [("feedback", 0), ("recheck", 1)])
            self.assertEqual((posts[1]["take_id"], posts[1]["take_frame"]), ("new", 9))
            path = origin + f"/#repairs/{project}/{scene['id']}/"
            page.goto(path + "transfer")
            page.reload()
            expect(view.get_by_role("spinbutton").first).to_have_value("3")
            expect(view.get_by_role("spinbutton").last).to_have_value("9")
            expect(view.locator("video").last).to_have_js_property("videoWidth", 854)
            expect(view.locator("[data-repair-candidate]")).to_have_count(0)
            page.set_viewport_size({"width": 375, "height": 830})
            page.get_by_title("Türkçe").click()
            expect(page.locator("[data-repair-mobile]")).to_be_visible()
            expect(view.locator("[data-repair-history]")).to_contain_text("İyileşti")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.locator("[data-repair-mobile]").select_option("uncertain")
            expect(page.locator("[data-repair-plan=uncertain]")).to_contain_text("güncel çekim tarifini doğrulayın")
            expect(page.locator("[data-repair-action] option[value=regenerate]")).to_have_count(0)
            expect(page.locator("[data-repair-history]")).to_have_count(0)
            expect(page).to_have_url(path + "uncertain")
            page.goto(path + "no-match")
            expect(page.locator("[data-repair-plan]")).to_have_count(0)
            expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            page.get_by_role("link", name="North · "+other["title"]).click()
            expect(view.get_by_role("alert")).to_be_visible()
            expect(view.locator("form")).to_have_count(0)
            expect(view).not_to_contain_text("Grip maintained.")
            page.goto(origin + "/#repairs/missing/work")
            expect(page.locator("[data-repair-plan]")).to_have_count(0)
        self.assertEqual((errors, blocked), ([], []))
        self.assertEqual(snapshot(root), before)
