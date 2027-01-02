"""Local Studio interactions with a synthetic review catalog and no external transport."""
import os
import socket
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import UUID

from backend.tests.test_browser import chromium_executable, server


@skipUnless(os.getenv('FILM_TEST_SOCKET'), "Disposable test server required")
class NativeReviewBrowserTests(TestCase):
    def studio(self):
        from playwright.sync_api import sync_playwright

        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        self.enterContext(server(listener))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        engine = self.enterContext(sync_playwright())
        browser = engine.chromium.launch(executable_path=chromium_executable())
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
        page.set_default_timeout(6000)
        return page, origin

    def test_offline_request_through_studio_and_disposable_database(self):
        from playwright.sync_api import expect
        from backend import local
        from backend.tests.test_desktop import READ, advance, snapshot
        from backend.tests.test_native_review import CATALOG, URL, command

        self.enterContext(local.temporary_cluster())
        self.enterContext(patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="0", PICTAL_DESKTOP_PROPOSALS="0"))
        advance()
        before = snapshot()
        command(**CATALOG)
        page, origin = self.studio()
        posts, rejected = [], []

        def guard(route):
            req = route.request
            if req.url == origin+"/api/pilot/submission" and req.method == "GET":
                return route.fulfill(json=dict(state="unavailable"))
            if req.url in (origin+URL, origin+URL+"/simulate") and req.method == "POST":
                posts.append(req.post_data_json)
                return route.continue_()
            if req.url.startswith(origin+"/") and req.method == "GET" and (
                    "/api/" not in req.url or req.url in (origin+URL, origin+READ)):
                return route.continue_()
            rejected.append(req.method)
            route.abort()

        page.route("**/*", guard)
        page.route_web_socket("**/*", lambda ws: rejected.append("websocket"))
        page.goto(origin+"/#work=demo-D01-S04")
        section = page.locator("[data-chatgpt-review]")
        expect(section).to_contain_text("PILOT480 · v3")
        section.get_by_role("combobox", name="Review model").select_option(CATALOG["models"][0]["slug"])
        section.get_by_role("button", name="Prepare review").click()
        expect(section).to_contain_text("Ready for offline simulation")
        [job] = posts
        self.assertEqual(command(op="inspect", request_id=job["request_id"]), dict(job, status="prepared"))
        section.get_by_role("button", name="Run offline simulation").click()
        expect(section).to_contain_text("Simulated suggestion")
        self.assertEqual(posts[1], dict(request_id=job["request_id"]))
        page.reload()
        expect(section).to_contain_text("Simulated suggestion")
        expect(section).to_contain_text("Keep both shoes")
        expect(section.locator("code")).to_have_count(0)
        self.assertEqual(len(posts), 2)
        self.assertEqual(rejected, [])
        self.assertEqual(snapshot(), before)

    def test_select_prepare_cancel_and_refresh_offline(self):
        from playwright.sync_api import expect

        page, origin = self.studio()
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value:{
            writeText: async text => { if (window.denyCopy) throw Error(); window.copied = text }
        }})""")
        unexpected, posts, sessions = [], [], set()
        page.on("pageerror", lambda e: unexpected.append(str(e)))
        page.route_web_socket("**/*", lambda ws: unexpected.append("websocket"))
        endpoint = origin + "/api/v1/desktop/review"
        scope = dict(context_id="a"*64, revision="v3", proposal_version=0)
        review = dict(**scope, models=[dict(slug=f"fixture-{k}", display_name=f"Fixture {k}") for k in (1, 2)],
                      weekly_limit_pct=10, catalog_checked_at="2026-12-01T12:00:00Z",
                      mode="offline", latest=None)

        def handle(route):
            req = route.request
            if req.url == origin+"/api/pilot/submission":
                return route.fulfill(json=dict(state="unavailable"))
            if req.url == origin+"/api/v1/desktop/context":
                return route.fulfill(json=dict(**scope, synthetic=True, project="D01", work="D01-S04",
                                               shot="PILOT480", allowed=False, proposals_enabled=False, proposals=[]))
            if req.url in (endpoint, endpoint+"/cancel"):
                sessions.add(req.headers.get("x-session-id"))
                if req.method == "GET" and req.url == endpoint:
                    return route.fulfill(json=review)
                if req.method == "POST":
                    body = req.post_data_json
                    posts.append((req.url, body))
                    if req.url == endpoint:
                        review["latest"] = dict(request_id=body["request_id"], model=body["model"], focus=body["focus"],
                                                status="prepared", correction=None, source=None)
                    else:
                        review["latest"].update(status="cancelled")
                    return route.fulfill(json=review)
            if req.url.startswith(origin+"/") and req.method == "GET" and not req.url.startswith(origin+"/api/"):
                return route.continue_()
            unexpected.append(req.method)
            route.abort()

        page.route("**/*", handle)
        page.goto(origin+"/#work=demo-D01-S04")
        section = page.locator("[data-chatgpt-review]")
        expect(section).to_contain_text("10%")
        expect(section).to_contain_text("PILOT480 · v3")
        expect(section).to_contain_text("Live generation locked")
        refresh = section.get_by_role("button", name="Refresh ChatGPT review")
        prepare = section.get_by_role("button", name="Prepare review")
        expect(prepare).to_be_disabled()
        section.get_by_role("combobox", name="Review model").select_option("fixture-2")
        section.get_by_role("combobox", name="Review focus").select_option("motion")
        self.assertEqual(posts, [])
        prepare.click()
        expect(section).to_contain_text("Ready for offline simulation")
        expect(prepare).to_have_count(0)
        request_id = posts[0][1]["request_id"]
        self.assertEqual(UUID(request_id).version, 4)
        self.assertEqual(posts, [(endpoint, dict(context_id=scope["context_id"], revision="v3", base_version=0,
                                               catalog_checked_at=review["catalog_checked_at"],
                                               request_id=request_id, model="fixture-2", focus="motion"))])
        section.get_by_text("Simulate from the Mac terminal").click()
        command = f"node clients/chatgpt-review.mjs --simulate {request_id}"
        expect(section.locator("code")).to_have_text(command)
        section.get_by_role("button", name="Copy simulation command").click()
        expect(section.get_by_role("button", name="Copied")).to_be_visible()
        self.assertEqual(page.evaluate("window.copied"), command)
        page.evaluate("window.denyCopy = true")
        section.get_by_role("button", name="Copied").click()
        expect(section.get_by_role("status")).to_contain_text("Select and copy")
        expect(section.locator("code")).to_have_text(command)
        self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
        review["latest"].update(request_id=request_id+" extra")
        refresh.click()
        expect(section.get_by_role("alert")).to_be_visible()
        expect(section.locator("code")).to_have_count(0)
        expect(section.get_by_role("button")).to_have_count(1)
        review["latest"].update(request_id=request_id)
        refresh.click()
        section.get_by_role("button", name="Cancel review").click()
        expect(section).to_contain_text("Review cancelled")
        self.assertEqual(posts[1], (endpoint+"/cancel", dict(request_id=request_id)))

        review["latest"].update(status="running", source="subscription")
        refresh.click()
        expect(section).to_contain_text("Review in progress")
        expect(section.get_by_role("button")).to_have_count(1)
        review["latest"].update(status="blocked")
        refresh.click()
        blocked = section.locator('[data-review-status="blocked"]')
        expect(blocked).to_contain_text("ChatGPT subscription review blocked")
        expect(blocked).to_contain_text("No suggestion was accepted")
        expect(blocked).to_contain_text("won’t retry automatically")
        expect(blocked).to_contain_text("separate director approval")
        expect(blocked).not_to_contain_text("No model was called")
        expect(blocked.get_by_role("button")).to_have_count(0)
        self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
        review["latest"].update(source="simulation")
        refresh.click()
        expect(blocked).to_contain_text("Offline simulation blocked")
        expect(blocked).to_contain_text("No model was called")
        expect(blocked).not_to_contain_text("subscription review")
        review["latest"].update(status="pending", correction="show_shoes", source="simulation")
        refresh.click()
        expect(section).to_contain_text("Simulated suggestion")
        expect(section).to_contain_text("Keep both shoes")
        self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
        page.set_viewport_size({"width": 1250, "height": 950})
        page.get_by_role("switch", name="Dark mode").click()
        page.get_by_title("Türkçe").click()
        expect(section).to_contain_text("Örnek öneri")
        expect(section).to_contain_text("Her iki ayakkabıyı")
        expect(section).to_contain_text("%10")
        refresh_tr = section.get_by_role("button", name="ChatGPT incelemesini yenile")
        review["latest"].update(source="subscription")
        refresh_tr.click()
        expect(section).to_contain_text("Yönetmen incelemesini bekliyor")
        expect(section).not_to_contain_text("Örnek öneri")
        review["latest"].update(status="blocked", correction=None)
        refresh_tr.click()
        expect(blocked).to_contain_text("ChatGPT aboneliğiyle inceleme durduruldu")
        expect(blocked).to_contain_text("Öneri kabul edilmedi")
        expect(blocked).to_contain_text("otomatik olarak yeniden denemeyecek")
        expect(blocked).to_contain_text("yönetmenin ayrıca onay vermesi gerekir")
        review["latest"].update(source="simulation")
        refresh_tr.click()
        expect(blocked).to_contain_text("Çevrimdışı deneme durduruldu")
        expect(blocked).to_contain_text("Model çağrısı yapılmadı")
        review["latest"].update(source=None)
        refresh_tr.click()
        expect(section.get_by_role("alert")).to_be_visible()
        expect(blocked).to_have_count(0)
        review["latest"].update(status="pending", correction="show_shoes", source="subscription")
        refresh_tr.click()
        expect(section).to_contain_text("Yönetmen incelemesini bekliyor")
        review["latest"].update(source=None)
        refresh_tr.click()
        expect(section.get_by_role("alert")).to_be_visible()
        expect(section.get_by_role("combobox")).to_have_count(0)
        review.update(mode="unavailable", weekly_limit_pct=None, catalog_checked_at=None, models=[], latest=None)
        refresh_tr.click()
        expect(section).to_contain_text("sınır doğrulanamadı")
        expect(section.get_by_role("combobox")).to_have_count(0)
        review.update(revision="v2")
        refresh_tr.click()
        expect(section.get_by_role("alert")).to_be_visible()
        page.goto(origin+"/#work=demo-D01-S06")
        expect(section).to_have_count(0)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(UUID(sessions.pop()).version, 4)
        self.assertEqual(len(posts), 2)
        self.assertEqual(unexpected, [])
