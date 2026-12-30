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


def review_projection(report):
    """Exercise extended result states without adding private evidence to a fixture."""
    north, candidate, south = report["items"]
    a = dict(project="p01", work="s04", plan="P03")
    b = dict(project="p02", work="s04", plan="P04")
    # Include tempting references from a different work, a different project,
    # shared lineage and an alternate. None can stand in for a confirmed job.
    candidate.update(reason="visual_candidate", candidates=[
        a, b, dict(a, work="s06"), dict(a, project="p02"), dict(a, plan="P05"), dict(a, plan="P06"),
    ])
    south.update(**b, candidates=[], reason="catalog", status="linked")
    for reason, plans in (("shared", ["P05", "P07"]), ("alternate", ["P06"]), ("edit_source", ["P08", "P09"])):
        report["items"].append(dict(north, id="test-" + reason, reason=reason, plans=plans,
                                    take=None, plan=plans[0] if len(plans) == 1 else None, playable=False))
    for reason in ("rehearsal", "voice_test"):
        report["items"].append(dict(north, id="test-" + reason, reason=reason, archive_plans=["A02"],
                                    clip=None, plan=None, take=None, work=None, playable=False))
    report["items"].append(dict(north, id="test-archive", reason="archive_record", archive_scope="Demo-V2",
                                archive_plans=["A02"], project=None, clip=None, plan=None, take=None, work=None))
    for reason in ("project_only", "other_project"):
        report["items"].append(dict(candidate, id="test-" + reason, reason=reason, candidates=[],
                                    project="p01" if reason == "project_only" else None, work=None, playable=False))
    for item in report["items"]:
        if item["reason"] == "project_only":
            item["match_note"] = "action_mismatch"
    return report


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Use backend.local test with a disposable PostgreSQL cluster.")
class CollectedBrowserTests(TestCase):
    def check_comparisons(self, page, origin, report):
        from playwright.sync_api import expect

        # Only the expanded list response is simulated. Both players use the
        # actual local media endpoint and the same read-only network guard.
        projected = review_projection(report)
        north, candidate, south = projected["items"][:3]
        page.route(origin + "/api/collected", lambda r: r.fulfill(json=projected) if r.request.method == "GET"
                   else r.fallback())
        page.set_viewport_size({"width": 1360, "height": 900})
        page.goto(origin + "/#collected/shared")
        page.reload()
        detail = page.locator("[data-collection-detail]")
        select = page.locator("[data-collection-match]")
        expect(select).to_have_value("shared")
        expect(detail).to_contain_text("North · S04 · P05, P07")
        expect(detail).to_contain_text("earlier version")
        expect(page.locator('[data-collection-filter="linked"]')).to_have_attribute("aria-pressed", "true")
        select.select_option("alternate")
        expect(page).to_have_url(origin + "/#collected/alternates")
        expect(detail).to_contain_text("North · S04 · P06")
        expect(detail).to_contain_text("separate decision")
        for option, slug in (("rehearsal", "rehearsals"), ("voice_test", "voice-tests")):
            select.select_option(option)
            expect(page).to_have_url(origin + "/#collected/" + slug)
            expect(detail).to_contain_text("Original plan A02")
        select.select_option("archive_record")
        expect(page).to_have_url(origin + "/#collected/archive-records")
        expect(detail).to_contain_text("Demo-V2 · Original plan A02")
        select.select_option("edit_source")
        expect(detail).to_contain_text("North · S04 · P08, P09")
        expect(detail).to_contain_text("Documented edit source")
        page.locator('[data-collection-filter="all"]').click()
        select.select_option("notes")
        expect(page).to_have_url(origin + "/#collected/notes")
        expect(detail).to_contain_text("separate test")
        select.select_option("visual_candidate")
        expect(page).to_have_url(origin + "/#collected/candidates")
        page.reload()
        expect(select).to_have_value("visual_candidate")
        expect(page.locator('[data-collection-filter="review"]')).to_have_attribute("aria-pressed", "true")
        page.locator('[data-collection-provider="brioi"]').click()
        buttons = page.locator("[data-collection-candidates] button")
        expect(buttons).to_have_count(2)
        videos = detail.locator("video")
        expect(videos).to_have_count(1)
        expect(videos.first).to_have_attribute("src", "/api/collected/clips/" + candidate["id"])
        reference = detail.locator("[data-collection-reference] video")
        for i, target in enumerate((north, south)):
            buttons.nth(i).click()
            expect(videos).to_have_count(2)
            expect(reference).to_have_attribute("src", "/api/collected/clips/" + target["id"])
            expect(reference).to_have_js_property("paused", True)
            reference.evaluate("async v => { v.muted = true; await v.play(); v.pause() }")
            expect(reference).to_have_js_property("error", None)
            self.assertGreater(reference.bounding_box()["x"], videos.first.bounding_box()["x"])
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="TR", exact=True).click()
        expect(detail).to_contain_text("Referans · South · P04")
        expect(buttons.nth(1)).to_have_text("Karşılaştırmayı kapat")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        buttons.nth(1).click()
        expect(videos).to_have_count(1)
        select.select_option("project_only")
        expect(detail).to_contain_text("North")
        expect(detail).to_contain_text("Yapım biliniyor")
        expect(detail).to_contain_text("aksesuar sayısı")
        select.select_option("other_project")
        expect(detail).to_contain_text("Katalog dışı")
        select.select_option("conflict")
        expect(page).to_have_url(origin + "/#collected/conflicts")
        expect(page.locator("[data-collected]")).to_contain_text("Bu filtrelere uygun video yok.")

    def check_continuity(self, page, origin, report):
        from playwright.sync_api import expect

        # Keep a real playable clip for frame navigation. Only the list of cues is synthetic.
        cue = dict(scope="source", check="inventory", frames=[0, 17, 59], fps=12, length=60,
                   inventory=dict(expected=6, opening=4, closing=3))
        north = dict(report["items"][0], match_note="count_mismatch", continuity=cue)
        items = [north]
        for scope, check, extra in (
            ("proposed", "duration", {"target_frames": 72}),
            ("edit", "cut_pose", {"guide_frames": [192, 193]}),
            ("review", "eyeline", {}),
            ("limited", "reflection", {}),
        ):
            items.append(dict(north, id="test-" + scope, playable=False, match_note="layer",
                              continuity=dict(scope=scope, check=check, frames=[3, 5], fps=12, length=60, **extra)))
        page.route(origin + "/api/collected", lambda r: r.fulfill(json=dict(report, items=items))
                   if r.request.method == "GET" else r.fallback())
        page.get_by_role("button", name="EN", exact=True).click()
        page.goto(origin + "/#collected/issues")
        page.reload()
        select = page.locator("[data-collection-match]")
        detail = page.locator("[data-collection-detail]")
        results = page.locator("[data-collection-result]")
        expect(select).to_have_value("issues")
        expect(results).to_have_count(3)
        expect(detail).to_contain_text("Issue in source take")
        expect(detail).to_contain_text("Expected 6 → 5")
        expect(detail).to_contain_text("Observed 4 → 3")
        frames = detail.locator("[data-source-frame]")
        expect(frames).to_have_text(["0", "17", "59"])
        video = detail.locator("video")
        expect(video).to_have_attribute("src", "/api/collected/clips/" + north["id"])
        video.evaluate("async v => { v.muted = true; await v.play() }")
        for n in (17, 59, 0):
            button = detail.locator(f'[data-source-frame="{n}"]')
            expect(button).to_be_enabled()
            button.click()
            expect(video).to_have_js_property("paused", True)
            expected = (n + 0.5) / cue["fps"]
            page.wait_for_function("""t => {
                const v = document.querySelector('[data-collection-detail] video')
                return !v.seeking && Math.abs(v.currentTime - t) < 0.001
            }""", arg=expected)
        results.nth(1).click()
        expect(detail).to_contain_text("Issue in proposed cut")
        expect(detail).to_contain_text("12 frames short")
        expect(frames.first).to_be_disabled()
        results.nth(2).click()
        expect(detail).to_contain_text("Issue in earlier edit")
        expect(detail.locator("[data-guide-frames]")).to_contain_text("192, 193")
        expect(frames).to_have_text(["3", "5"])
        select.select_option("uncertain")
        expect(page).to_have_url(origin + "/#collected/uncertain")
        expect(results).to_have_count(1)
        expect(detail).to_contain_text("Needs director review")
        page.get_by_role("button", name="TR", exact=True).click()
        expect(detail).to_contain_text("Bakış yönü")
        select.select_option("notes")
        expect(results).to_have_count(5)
        results.last.click()
        expect(detail).to_contain_text("Sınırlı kanıt")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def check_director(self, page, origin):
        from base64 import b64decode
        from playwright.sync_api import expect

        endpoint = "/api/collected/director"
        stills = endpoint + "/" + "ab" * 12 + "/"
        result = "result-" + "cd" * 12

        def moment(index, frame, en, tr):
            guide = index % 2 == 1
            return dict(id=result, label=dict(en=en, tr=tr), frame=frame, fps=24,
                        kind="guide" if guide else "source", edit="demo-v2" if guide else None,
                        url=stills + str(index))

        case = dict(
            number=7, id=result, project="p01", basis="production",
            title=dict(en="Window reflection", tr="Camdaki yansıma"),
            history=dict(en="Keep the lamp in view.", tr="Lamba kadrajda kalsın."),
            observation=dict(en="The lamp moves.", tr="Lamba yer değiştiriyor."),
            recommendation=dict(en="Check the reverse angle.", tr="Karşı açıyı kontrol et."),
            pairs=[
                dict(title=dict(en="Arrival", tr="Varış"),
                     left=moment(0, 17, "First look", "İlk bakış"),
                     right=moment(1, 185, "Opening cut", "İlk kesme")),
                dict(title=dict(en="Departure", tr="Ayrılış"),
                     left=moment(2, 42, "Last look", "Son bakış"),
                     right=moment(3, 209, "Closing cut", "Son kesme")),
            ],
        )
        board = dict(allowed=False, cases=[case], unavailable=0)
        # The browser encodes a tiny JPEG in memory. No library stills are needed.
        jpg = b64decode(page.evaluate("""() => {
            const canvas = document.createElement('canvas')
            canvas.width = canvas.height = 2
            return canvas.toDataURL('image/jpeg').split(',')[1]
        }"""))
        page.route(origin + endpoint, lambda r: r.fulfill(json=board) if r.request.method == "GET" else r.fallback())
        page.route(origin + stills + "*", lambda r: r.fulfill(body=jpg, content_type="image/jpeg")
                   if r.request.method == "GET" else r.fallback())
        card = page.locator('[data-director-card="7"]')

        def check_pair(index, language):
            images = card.locator("img")
            expect(images).to_have_count(2)
            for i, side in enumerate(("left", "right")):
                photo = case["pairs"][index][side]
                image = images.nth(i)
                expect(image).to_have_attribute("src", photo["url"])
                image.scroll_into_view_if_needed()
                expect(image).to_be_visible()
                expect(image).to_have_js_property("naturalWidth", 2)
                expect(card).to_contain_text(photo["label"][language])
                expect(card).to_contain_text(str(photo["frame"]))

        page.goto(origin + "/#collected/director")
        for field in ("title", "history", "observation", "recommendation"):
            expect(card).to_contain_text(case[field]["tr"])
        check_pair(0, "tr")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.get_by_role("button", name="EN", exact=True).click()
        expect(card).to_contain_text(case["title"]["en"])
        expect(page.locator("[data-decision-summary]")).to_contain_text("0 / 1")
        case["decision"] = dict(status="accepted", recorded_at=123, number=7)
        page.goto(origin + "/#collected/director/7")
        page.reload()
        for field in ("title", "history", "observation", "recommendation"):
            expect(card).to_contain_text(case[field]["en"])
        expect(page.locator("[data-decision-summary]")).to_contain_text("1 / 1")
        expect(card.locator("[data-accepted]")).to_contain_text("Accepted")
        check_pair(0, "en")
        for index in (1, 0):
            card.locator(f'[data-director-pair="{index}"]').click()
            check_pair(index, "en")
        page.get_by_role("button", name="TR", exact=True).click()
        expect(card).to_contain_text(case["title"]["tr"])
        expect(card.locator("[data-accepted]")).to_contain_text("Kabul edildi")
        board["cases"] = []
        page.goto(origin + "/#collected/director")
        page.reload()
        expect(page.locator("[data-director-empty]")).to_be_visible()
        expect(page.locator("[data-director-card]")).to_have_count(0)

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
            page.get_by_role("button", name="EN", exact=True).click()
            # Keep the body before navigation discards the original response.
            from copy import deepcopy
            report = reply.value.json()
            self.check_comparisons(page, origin, deepcopy(report))
            self.check_continuity(page, origin, report)
            self.check_director(page, origin)
            context.close()
        self.assertEqual(blocked, [])
        self.assertEqual(errors, [])
        self.assertEqual(snapshot(root), before)
