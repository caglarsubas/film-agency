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

from backend import draft_pilot, repair_corrections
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
        for name in ("pink", "purple"):
            file = make_clip(root / "p01" / f"{name}.mp4", name, codec)
            scene["clips"].append(dict(guide, id=name, width=854, height=480, frames=60,
                                       source=dict(path=file.relative_to(root).as_posix(), size=file.stat().st_size,
                                                   sha256=sha256(file.read_bytes()).hexdigest())))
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
        edition = dict(revision=target["works"][0]["revision"], attempt=2, source_digest="a"*64,
                       fps=24, frames=8, shots=[dict(code="P01", start=0, end_exclusive=8, action="Take the cup.")],
                       bindings=[dict(id="transfer", codes=["P01"]), dict(id="uncertain", codes=["P01"])])
        works[0]["edition"] = edition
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
            expect(view).to_contain_text("Guide frames 1–4 · 12 fps")
            expect(view.locator("[data-repair-brief]")).to_contain_text("8 frames · 24 fps")
            expect(view.locator("[data-repair-brief]")).to_contain_text("P01 · Script frames 0–7")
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
            self.assertRegex(posts[0]["brief_key"], r"^[a-f0-9]{64}$")
            self.assertEqual(posts[1]["brief_key"], posts[0]["brief_key"])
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

            # Replace the synthetic script between reviews. The same guide and
            # compared take remain playable, but their earlier verdict is history.
            self.assertEqual(snapshot(root), before)
            edition.update(source_digest="b"*64, attempt=3)
            edition["bindings"][1]["assessment"] = dict(
                result="aligned", expected="Release at the rim.", observed="The fingers separate.",
                next_step="Keep this cut.", points=[4, 5])
            pack.write_text(json.dumps(dict(version=1, works=works, lessons=[lesson])))
            with TestClient(app, base_url="http://127.0.0.1") as client:
                response = client.get("/api/v1/repair-plans", headers=headers,
                                      params=dict(project=project, work=scene["id"])).json()
            current = response["plans"][1]
            items = [dict(id=c["id"], title=c["id"], source="cut", source_key=c["review_key"], shot="P01",
                          guide_frame=5, start=10, cue=cue, end_exclusive=14, use="exclude",
                          finding="The cup is absent.", next_step="Find a wider view.")
                     for c, cue in zip(clips[-2:], (11, 12), strict=True)]
            record = dict(id=current["id"], key=current["key"], brief_key=current["brief"]["key"], items=items)
            evidence = dict(project=project, work=scene["id"], review_key=cut["review_key"], plans=[record])
            sidecar = pack.with_name("repair-coverage.json")
            sidecar.write_text(json.dumps(dict(version=1, works=[evidence])))
            sidecar.chmod(0o600)
            before = snapshot(root)
            page.reload()
            held = page.locator("[data-repair-plan=uncertain]")
            expect(held.locator("[data-repair-status]")).to_have_text("Senaryoyla uyumlu")
            expect(held.locator("[data-repair-brief]")).to_contain_text("Güncel senaryo")
            expect(held.locator("[data-assessment=aligned]")).to_contain_text("Kılavuzda görülen")
            expect(held.locator("[data-repair-action] option[value=regenerate]")).to_have_count(0)
            panel = held.locator("[data-repair-coverage]")
            toggle = panel.locator("[data-coverage-toggle]")
            expect(panel.locator("video")).to_have_count(0)
            toggle.click()
            expect(panel.locator("[data-coverage-use=exclude]")).to_contain_text("Kurguya alma")
            expect(panel.locator("video").first).to_have_js_property("videoWidth", 160)
            expect(panel.locator("video").last).to_have_js_property("videoWidth", 854)
            expect(panel.get_by_role("spinbutton").last).to_have_value("11")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.get_by_title("English").click()
            expect(panel).to_contain_text("Matches script duration")
            expect(panel).to_contain_text("Exclude from edit")
            panel.locator("[data-coverage-select]").select_option("purple")
            expect(panel.locator("video").last).to_have_js_property("videoWidth", 854)
            expect(panel.get_by_role("spinbutton").last).to_have_value("12")
            panel.get_by_role("button", name="End · F13").click()
            expect(panel.get_by_role("spinbutton").last).to_have_value("13")
            panel.get_by_role("spinbutton").first.fill("1")
            toggle.click()
            expect(panel.locator("video")).to_have_count(0)
            expect(held.get_by_role("spinbutton").first).to_have_value("5")
            self.assertEqual(len(posts), 2)
            expect(held.locator("[data-repair-status]")).to_have_text("Matches script")
            for key in ("expected", "observed", "next_step"):
                expect(held.get_by_text(edition["bindings"][1]["assessment"][key], exact=True)).to_be_visible()
            expect(held.get_by_text(plan["change"], exact=True)).to_be_hidden()
            held.locator("[data-prior-guide] summary").click()
            expect(held.get_by_text(plan["reason"], exact=True)).to_be_visible()
            expect(held.get_by_text(plan["change"], exact=True)).to_be_visible()
            held.locator("[data-repair-note]").fill("Timing confirmed in this guide.")
            expect(held.get_by_role("spinbutton").last).to_have_value("4")
            held.get_by_role("button", name="Compare frame 5").click()
            expect(held.get_by_role("spinbutton").last).to_have_value("5")
            page.wait_for_function(
                "fps => Math.floor(document.querySelector('[data-guide-context] video').currentTime * fps) === 5",
                arg=guide["fps"])
            held.get_by_role("button", name="F4 · Context").click()
            expect(held.get_by_role("spinbutton").first).to_have_value("4")
            expect(held.locator("button[type=submit]")).to_be_disabled()
            held.get_by_role("button", name="F5", exact=True).click()
            expect(held.get_by_role("spinbutton").first).to_have_value("5")
            held.locator("button[type=submit]").click()
            expect(held.locator("[data-repair-history]")).to_contain_text("Timing confirmed in this guide.")
            self.assertEqual((posts[-1]["route"], posts[-1]["frame"]), ("inspect", 5))
            self.assertNotEqual(posts[-1]["brief_key"], posts[0]["brief_key"])
            expect(held).not_to_contain_text("No compatible candidate")
            expect(held).not_to_contain_text("Awaiting comparison")
            page.set_viewport_size({"width": 1200, "height": 900})
            expect(page.locator("[data-repair-select=uncertain]")).to_contain_text("Matches script")
            page.locator("[data-repair-select=transfer]").click()
            expect(view.locator("[data-repair-status]")).to_have_text("To review")
            expect(view.locator("[data-repair-history]")).to_contain_text("Before the current brief")
            expect(view.get_by_text("Earlier comparison", exact=False)).to_be_visible()
            expect(view.get_by_role("spinbutton").first).to_have_value("3")
            expect(view.get_by_role("spinbutton").last).to_have_value("9")
            expect(view.locator("video").last).to_have_js_property("videoWidth", 854)
            expect(view.locator("[data-repair-proposal]")).to_have_count(0)
            # A cross-card source remains inspection-only. The study must not touch the feedback form.
            self.assertEqual(snapshot(root), before)
            with TestClient(app, base_url="http://127.0.0.1") as client:
                report = client.get("/api/v1/repair-plans", headers=headers,
                                    params=dict(project=project, work=scene["id"])).json()
            frames = [dict(card="transfer", clip=cut["id"], frame=2, purpose="keep", note="Keep grip."),
                      dict(card="uncertain", clip="pink", frame=12, purpose="avoid", note="Missing cup."),
                      dict(card="transfer", clip=cut["id"], frame=4, purpose="context", note="Check exit.")]
            key = repair_corrections.context_key(report, "transfer",
                                                 [repair_corrections.Reference(**f) for f in frames])
            checks = [dict(kind=k, observation="Cup moved.", test="Check "+k) for k in repair_corrections.OWNERS]
            direction = dict(card="transfer", context_key=key, shot="P01", mode="study",
                             prompt="Retain a single cup.", probe="Lift the cup once for five seconds.",
                             rationale="Study the grip before editing.", references=frames, checks=checks)
            group = dict(project=project, work=scene["id"], review_key=cut["review_key"], directions=[direction])
            local = pack.with_name("repair-corrections.json")
            local.write_text(json.dumps(dict(version=1, works=[group])))
            local.chmod(0o600)
            before = snapshot(root)
            page.reload()
            panel = view.locator("[data-correction]")
            toggle = panel.locator("[data-correction-toggle]")
            expect(panel.locator("video")).to_have_count(0)
            toggle.click()
            expect(panel.locator("[data-correction-prompt]")).to_have_text(direction["prompt"])
            expect(panel.locator("[data-correction-check]")).to_have_count(4)
            expect(panel.locator("[data-check-owner]")).to_have_count(4)
            expect(panel.locator("[data-check-observation]").first).to_contain_text("Cup moved.")
            expect(panel.locator("[data-check-test]").first).to_contain_text("Check action")
            expect(panel.locator("[data-correction-variant]")).to_have_count(3)
            expect(panel.locator("[data-correction-probe]")).to_have_text(direction["probe"])
            expect(panel.locator("video").first).to_have_js_property("videoWidth", 160)
            expect(panel.locator("video").last).to_have_js_property("videoWidth", 854)
            expect(panel.get_by_role("spinbutton").last).to_have_value("12")
            panel.locator("[data-correction-ref]").select_option("2")
            expect(panel.locator("video").last).to_have_js_property("videoWidth", 160)
            expect(panel.get_by_role("spinbutton").last).to_have_value("4")
            page.set_viewport_size({"width": 375, "height": 830})
            page.get_by_title("Türkçe").click()
            expect(panel.locator("[data-correction-variant]")).to_have_count(3)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.get_by_title("English").click()
            page.set_viewport_size({"width": 1200, "height": 900})
            toggle.click()
            expect(panel.locator("video")).to_have_count(0)
            expect(view.get_by_role("spinbutton").first).to_have_value("3")
            expect(view.get_by_role("spinbutton").last).to_have_value("9")
            self.assertEqual(len(posts), 3)
            # Synthetic reviews only. Changing pass, sampling a frame and viewing a
            # proposed prompt must never prefill a judgement or alter its cursors.
            with TestClient(app, base_url="http://127.0.0.1") as client:
                url = f"/api/v1/repair-plans?project={project}&work={scene['id']}"
                board = client.get(url, headers=headers).json()
            card = board["plans"][0]
            revision = "Keep the grip until the cup reaches the second hand."
            critics = [
                dict(role="direction", model="qwen3-vl:8b-instruct", verdict="issue", frame=1,
                     observation="Early release.", fix="Check action"),
                dict(role="continuity", model="gemma3:4b", verdict="uncertain", frame=4,
                     observation="Hand out of frame.", fix="Check continuity"),
            ]
            stability = dict(kind="stability", state="supported", frames=[1, 2, 3, 4], note="No visible jump.")
            preservation = dict(kind="preservation", state="supported", frames=[2], note="Cup stays in frame.")
            first = dict(kind="guide", clip=cut["id"], start=1, end_exclusive=5, samples=[1, 4],
                         signals=[stability, preservation],
                         sound="No audio track.", light="Red cue at F3.", red_cue=3,
                         critics=critics, editing="Duration fits.", qc="Frames decoded.")
            second = dict(first, kind="challenge", samples=[2, 3], critics=[
                dict(critics[0], frame=2, verdict="uncertain"), dict(critics[1], frame=3)])
            card["brief"]["assessment"] = dict(result="different", points=[2], expected="Hold.",
                                                observed="Released.", next_step="Recheck timing.")
            alternate = dict(board["plans"][1]["coverage"][1], guide_frame=2, use="timing")
            card["coverage"] = [alternate]
            third = dict(first, kind="alternate", clip=alternate["id"], start=10, end_exclusive=14,
                         light="Stable color.", red_cue=None,
                         signals=[dict(kind="eyeline", state="flag", frames=[11], note="Looks away."),
                                  dict(kind="reaction", state="uncertain", frames=[], note="Face obscured.")],
                         samples=[10, 13], critics=[dict(critics[0], frame=10), dict(critics[1], frame=13)])
            review = dict(key="a"*64, correction_key=card["correction"]["key"], route="revise",
                          reason="Inspect the release.", requires_director=True, allowed=False,
                          rounds=[first, second, third], revision=revision,
                          variants=repair_corrections._variants(revision, draft_pilot.build_pilot()["variants"]))
            card["agent_review"] = review

            def load_board():
                page.route(origin + url, lambda route: route.fulfill(json=board), times=1)
                page.reload()

            load_board()
            agent = view.locator("[data-agent-review=revise]")
            expect(agent.locator("video")).to_have_count(0)
            agent.locator("[data-agent-toggle]").click()
            expect(agent).to_contain_text("Final approval stays with you")
            expect(agent.locator("[data-agent-critic]")).to_have_count(2)
            expect(agent.locator("[data-agent-critic=continuity]")).to_contain_text("Check continuity")
            expect(agent.locator("[data-agent-disagree]")).to_be_visible()
            expect(agent.locator("[data-agent-check=sound]")).to_contain_text("Voice & sound")
            expect(agent.locator("[data-agent-check=light]")).to_contain_text("Red cue at F3.")
            expect(agent.locator("[data-agent-variant]")).to_have_count(3)
            expect(agent.locator("[data-agent-revision]")).to_have_text(revision)
            expect(agent.locator("video")).to_have_js_property("videoWidth", 160)
            expect(agent).to_contain_text("Cropping and occlusion can distort measurements.")
            expect(agent.locator("[data-agent-signal=stability]")).to_contain_text("Supported by measurements")
            expect(agent.locator("[data-agent-signal=preservation]")).to_contain_text("Cup stays in frame.")
            expect(agent.get_by_role("button", name="Measurement")).to_have_count(1)
            agent.get_by_role("button", name="Measurement · F2").click()
            expect(agent.get_by_role("spinbutton")).to_have_value("2")
            agent.get_by_role("button", name="Sample 2 · F4").click()
            expect(agent.get_by_role("spinbutton")).to_have_value("4")
            agent.get_by_role("button", name="Red cue · F3").click()
            expect(agent.get_by_role("spinbutton")).to_have_value("3")
            agent.locator("[data-agent-round]").select_option("challenge")
            expect(agent.get_by_role("spinbutton")).to_have_value("2")
            expect(agent.locator("[data-agent-changed]")).to_be_visible()
            expect(agent.locator("[data-agent-disagree]")).to_have_count(0)
            expect(agent.get_by_role("button", name="Measurement")).to_have_count(2)
            agent.get_by_role("button", name="Measurement · F1").click()
            expect(agent.get_by_role("spinbutton")).to_have_value("1")
            agent.locator("[data-agent-round]").select_option("alternate")
            expect(agent.locator("[data-agent-signal=eyeline]")).to_contain_text("Needs review")
            expect(agent.locator("[data-agent-signal=reaction]")).to_contain_text("No reliable frame")
            expect(agent.locator("[data-agent-signal=stability]")).to_have_count(0)
            expect(agent.locator("[data-agent-evidence]")).to_contain_text("Timing only")
            expect(agent.get_by_role("button", name="Red cue · F3")).to_have_count(0)
            expect(agent.locator("video")).to_have_js_property("videoWidth", 854)
            expect(agent.get_by_role("spinbutton")).to_have_value("10")
            agent.get_by_role("button", name="Sample 2 · F13").click()
            expect(agent.get_by_role("spinbutton")).to_have_value("13")
            page.set_viewport_size({"width": 375, "height": 830})
            page.get_by_title("Türkçe").click()
            expect(agent).to_contain_text("Son onay sizde")
            expect(agent.locator("[data-agent-check=light]")).to_contain_text("Işık ve renk")
            expect(agent).to_contain_text("Kare ölçümleri")
            expect(agent.locator("[data-agent-signal=eyeline]")).to_contain_text("Bakış yönü · İnceleme gerekli")
            expect(agent.locator("[data-agent-signal=reaction]")).to_contain_text("Güvenilir kare yok")
            agent.get_by_role("button", name="Ölçüm · F11").click()
            expect(agent.get_by_role("spinbutton")).to_have_value("11")
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            page.get_by_title("English").click()
            page.set_viewport_size({"width": 1200, "height": 900})
            agent.locator("[data-agent-toggle]").click()
            expect(agent.locator("video")).to_have_count(0)
            expect(view.get_by_role("spinbutton").first).to_have_value("3")
            expect(view.get_by_role("spinbutton").last).to_have_value("9")
            expect(view.locator("[data-repair-note]")).to_have_value("")
            self.assertEqual(len(posts), 3)
            # The same measured cue in both guide passes can support a proposal
            # even if the visual critics abstain. The cue must be in range.
            critics[0]["verdict"] = "uncertain"
            load_board()
            expect(agent).to_be_visible()
            first["signals"] = second["signals"] = [dict(stability, kind="contact", note="Both hands touch the cup.")]
            load_board()
            agent.locator("[data-agent-toggle]").click()
            expect(agent).to_contain_text("Action evidence")
            expect(agent.locator("[data-agent-signal=contact]")).to_contain_text("Contact · Both views agree")
            agent.locator("[data-agent-toggle]").click()
            # The same cue cannot overrule a measurement hold or mismatched evidence.
            for signals in ([dict(stability, kind="object", state="flag")],
                            [dict(stability, state="flag")], [dict(stability, state="uncertain", frames=[])],
                            [dict(stability, frames=[5])], [dict(stability, frames=[2, 1])], [stability, stability]):
                first["signals"] = second["signals"] = signals
                load_board()
                expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            first["signals"], second["signals"] = [stability], [preservation]
            load_board()
            expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            del first["signals"], second["signals"], third["signals"]
            load_board()
            agent.locator("[data-agent-toggle]").click()
            expect(agent.locator("[data-agent-signal]")).to_have_count(0)
            second["red_cue"] = 4
            load_board()
            expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            first["red_cue"] = second["red_cue"] = 5
            load_board()
            expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            first["red_cue"] = second["red_cue"] = 3
            review["revision"] = "Unexpected substitution."
            load_board()
            agent.locator("[data-agent-toggle]").click()
            expect(agent.get_by_role("alert")).to_be_visible()
            expect(agent.locator("[data-agent-revision]")).to_have_count(0)
            review.update(allowed=True, revision=revision)
            load_board()
            expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            expect(view).to_have_count(0)
            review["allowed"] = False
            alternate["use"] = "exclude"
            load_board()
            expect(page.locator("[data-repairs] [role=alert]")).to_be_visible()
            expect(view).to_have_count(0)
            del card["agent_review"]
            board["agents_unavailable"] = True
            load_board()
            expect(view.locator("[data-agents-unavailable]")).to_be_visible()
            expect(view.locator("[data-correction]")).to_be_visible()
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
