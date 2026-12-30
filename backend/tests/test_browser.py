"""Real loopback UI and API with the disposable PostgreSQL cluster only."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest

from backend.db import ROOT
from backend.draft_pilot import PROMPT
from backend.panel import MESSAGES


def chromium_executable():
    """Use the bundled engine when present, otherwise an existing local shell."""
    override = os.environ.get("FILM_CHROMIUM")
    if override:
        return override
    cache = Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache")
    engines = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH", cache / "ms-playwright"))
    shells = engines.glob("chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell")
    return next((str(p) for p in sorted(shells, reverse=True) if os.access(p, os.X_OK)), None)


@contextmanager
def server(listener):
    # A single inherited loopback listener keeps the same origin across two
    # independent app processes. No fixed port or existing service is touched.
    fd = listener.fileno()
    with subprocess.Popen([sys.executable, "-B", "-m", "backend.tests.test_browser", str(fd)],
                          cwd=ROOT, pass_fds=(fd,)) as proc:
        try:
            yield
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()


@unittest.skipUnless(os.getenv("FILM_TEST_SOCKET"), "backend.local test ile ayrı test kümesi gerekli.")
class BrowserTests(unittest.TestCase):
    def test_workspace(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright için backend/requirements-test.txt bağımlılıkları gerekli.")
        self.assertTrue((ROOT / "frontend/dist/index.html").is_file(), "Önce frontend altında npm run build çalıştırın.")
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        playwright = self.enterContext(sync_playwright())
        try:
            browser = playwright.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Yerel Chromium bulunamadı. FILM_CHROMIUM ile çalıştırılabilir dosyayı belirtin.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block")
        context.set_default_timeout(7000)
        external, errors = [], []

        def local_only(route):
            if route.request.url.startswith(origin + "/"):
                return route.continue_()
            external.append(route.request.resource_type)
            route.abort()

        context.route("**/*", local_only)
        context.route_web_socket("**/*", lambda ws: external.append("websocket"))
        context.on("page", lambda p: p.on("pageerror", lambda err: errors.append(str(err))))
        page = context.new_page()

        def language(code):
            page.get_by_role("button", name=code.upper(), exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", code)

        def button(name):
            return page.get_by_role("button", name=name)

        def scene(work):
            return page.locator(f'[data-work-id="{work}"]')

        def first_paint(theme, background):
            # The correct palette must be in place before React is available.
            early = context.new_page()
            early.route(origin + "/assets/*.js", lambda route: route.abort())
            early.goto(origin)
            expect(early.locator("#root")).to_be_empty()
            expect(early.locator("html")).to_have_attribute("data-theme", theme)
            expect(early.locator("html")).to_have_css("background-color", background)
            early.close()

        draft = page.locator("#draft")
        with server(listener):
            first_paint("dark", "rgb(20, 22, 24)")
            page.goto(origin)
            switch = page.get_by_role("switch", name="Dark mode")
            expect(switch).to_be_checked()
            expect(page.locator("body")).to_have_css("color", "rgb(251, 248, 247)")
            expect(page).to_have_title("Pictal · Studio")
            expect(page.locator("html")).to_have_attribute("lang", "en")
            expect(page.locator("h1")).to_have_text("Waiting at the pier")
            expect(page.get_by_text("Pass", exact=True).first).to_be_visible()
            expect(page.get_by_text("Locked", exact=True)).to_be_visible()
            if (ROOT / "frontend/dist/brand").is_dir():
                logo = page.get_by_role("img", name="Pictal")
                expect(logo).to_be_visible()
                expect(logo).to_have_attribute("src", "/brand/pictal-horizontal-paper.svg")
                self.assertGreaterEqual(logo.bounding_box()["width"], 104)
                self.assertTrue(logo.evaluate("img => img.naturalWidth > 0"))
                page.evaluate("document.fonts.ready")
                self.assertTrue(page.evaluate("document.fonts.check('16px Inter')"))
                self.assertTrue(page.evaluate("""document.fonts.check("56px 'Instrument Serif'")"""))
            draft.fill("Keep this line · Bekleyiş")
            switch.press("Space")
            expect(switch).not_to_be_checked()
            expect(page.locator("body")).to_have_css("color", "rgb(20, 22, 24)")
            first_paint("light", "rgb(251, 248, 247)")
            if (ROOT / "frontend/dist/brand").is_dir():
                expect(logo).to_have_attribute("src", "/brand/pictal-horizontal-ink.svg")
            language("tr")
            expect(draft).to_have_value("Keep this line · Bekleyiş")
            page.reload()
            expect(page).to_have_title("Pictal · Stüdyo")
            switch_tr = page.get_by_role("switch", name="Koyu tema")
            expect(switch_tr).not_to_be_checked()
            switch_tr.click()
            expect(switch_tr).to_be_checked()
            self.assertEqual(page.evaluate("localStorage.getItem('pictal.theme')"), "dark")
            expect(draft).to_have_value("Keep this line · Bekleyiş")
            expect(page.locator("h1")).to_have_text("İskelede bekleyiş")
            expect(page.get_by_text("GEÇER").first).to_be_visible()
            for scenario, message in MESSAGES.items():
                page.locator("#scenario").select_option(scenario)
                expect(page.get_by_text(message, exact=True)).to_be_visible()
                expect(page.get_by_text("Kapalı", exact=True)).to_be_visible()
            button("1. deneme").click()
            expect(draft).to_be_hidden()
            button("Güncel başvuruya dön").click()
            draft.fill("Kamera iskelenin solunda.")
            button("Taslağı kaydet").click()
            expect(page.get_by_text("Taslak kaydedildi")).to_be_visible()
            button("Sorular").click()
            page.locator("#question").fill("Kamera sabit mi?")
            button("Soruyu kaydet").click()
            expect(page.get_by_text("Kamera sabit mi?", exact=True)).to_be_visible()
            for work in ("D01-S06", "D02-S04"):
                scene(work).click()
                expect(draft).to_have_value("")
                draft.fill(work)
                button("Sorular").click()
                expect(page.get_by_text("Kamera sabit mi?", exact=True)).to_have_count(0)
            scene("D01-S06").click()
            expect(draft).to_have_value("D01-S06")
            scene("D01-S04").click()
            expect(draft).to_have_value("Kamera iskelenin solunda.")

        with server(listener):
            page.reload()
            expect(draft).to_have_value("Kamera iskelenin solunda.")
            button("Sorular").click()
            expect(page.get_by_text("Kamera sabit mi?", exact=True)).to_be_visible()
            button("Kurallar").click()
            expect(page.locator("[data-rule-id]")).to_have_count(85)
            language("en")
            rules = page.locator("[data-rule-id]")
            expected = json.loads((ROOT / "frontend/src/rules.en.json").read_text(encoding="utf-8"))
            self.assertEqual(len(expected), 85)
            expect(rules).to_have_count(85)
            rendered = rules.evaluate_all("""rows => rows.map(r => [
                r.dataset.ruleId, r.querySelector("summary > span:nth-child(2)").firstChild.textContent,
                ...Array.from(r.querySelectorAll("dd"), x => x.textContent)
            ])""")
            columns = ("id", "title", "question", "method", "proof", "accept", "verify")
            self.assertEqual(rendered, [[r[k] for k in columns] for r in expected])
            page.locator("#search").fill(expected[0]["title"])
            expect(rules.first).to_contain_text(expected[0]["title"])
            button("Questions").click()
            expect(page.get_by_text("Kamera sabit mi?", exact=True)).to_be_visible()
            button("Route test").click()
            pilot = page.locator("[data-pilot-preview]")
            pilot_url = origin + "/api/routes?view=draft"
            reads = []

            def record_read(req):
                if req.url.startswith(origin + "/api/"):
                    reads.append((req.method, req.url))

            page.on("request", record_read)
            pilot.locator(":scope > summary").press("Enter")
            expect(pilot.locator("blockquote")).to_have_text(PROMPT)
            expect(pilot).to_contain_text("independent of the selected project")
            expect(pilot).to_contain_text("5 s · 16:9 · 480p")
            takes = pilot.locator("ol li")
            expect(takes).to_have_count(3)
            for i, (model, alias) in enumerate((("Higgsfield · Seedance 2.5", "seedance_2_5"),
                                                ("Brioi · HappyWan", "happywan"),
                                                ("Loopling · Kling 4.5", "kling-4.5"))):
                expect(takes.nth(i)).to_contain_text(f"T0{i + 1}")
                expect(takes.nth(i)).to_contain_text(model)
                expect(takes.nth(i)).to_contain_text(alias)
            pilot.get_by_text("Why live generation is blocked").click()
            expect(pilot).to_contain_text("Higgsfield · Unlimited coverage is unverified.")
            expect(pilot).to_contain_text("Brioi, Loopling · Pricing is unverified.")
            expect(pilot).not_to_contain_text("USD")
            expect(pilot.locator("form, button, input, textarea, a")).to_have_count(0)
            language("tr")
            expect(pilot).to_contain_text("Seçili yapımdan bağımsız")
            expect(pilot.locator("blockquote")).to_have_text(PROMPT)
            expect(pilot).to_contain_text("5 sn · 16:9 · 480p")
            expect(pilot).to_contain_text("Harcama izni yok.")
            expect(pilot).to_contain_text("Güncel karar ve işleme özel ön kontrol gerekiyor.")
            language("en")
            page.remove_listener("request", record_read)
            self.assertEqual(reads, [("GET", pilot_url)])

            for model in ("Brioi · HappyWan", "Loopling · Kling 4.5"):
                choice = page.locator("#route option").filter(has_text=model)
                page.locator("#route").select_option(value=choice.get_attribute("value"))
                with page.expect_response(lambda r: r.url.endswith("/simulate")) as sent:
                    button("Run test").click()
                trial = sent.value.json()
                self.assertIs(trial["allowed"], False)
                expect(page.locator(f'[data-trial-id="{trial["trial_id"]}"]')).to_contain_text(model)
            expect(page.locator("#route option:disabled").filter(has_text="Catalog pending")).to_have_count(2)

            mobile = context.new_page()
            mobile.set_viewport_size({"width": 390, "height": 844})
            mobile.goto(origin)
            mobile_switch = mobile.get_by_role("switch", name="Dark mode")
            expect(mobile_switch).to_be_checked()
            mobile_switch.click()
            expect(switch).not_to_be_checked()
            mobile_switch.click()
            expect(switch).to_be_checked()
            expect(mobile.locator("#draft")).to_have_value("")
            mobile.get_by_role("button", name="Questions").click()
            expect(mobile.get_by_text("No questions yet for this submission.")).to_be_visible()
            mobile.locator("#work").select_option(label="Lost frequency · E01 · S04")
            expect(mobile.locator("h1")).to_have_text("The radio booth")
            mobile.reload()
            expect(mobile.locator("h1")).to_have_text("The radio booth")
            # The same synthetic pier prompt is independent of the selected scene.
            # A draft outage leaves the single-route form usable.
            mobile.set_viewport_size({"width": 320, "height": 820})
            mobile_switch.click()
            mobile.get_by_role("button", name="TR", exact=True).click()
            mobile.get_by_role("button", name="Rota provası").click()
            mobile.route(pilot_url, lambda route: route.fulfill(status=503, json={}), times=1)
            compact = mobile.locator("[data-pilot-preview]")
            compact.locator(":scope > summary").click()
            expect(compact.get_by_role("alert")).to_be_visible()
            expect(mobile.locator("#route")).to_be_enabled()
            compact.get_by_role("button", name="Yeniden dene").click()
            expect(compact.locator("blockquote")).to_have_text(PROMPT)
            compact.get_by_text("Canlı üretim neden kapalı?").click()
            expect(compact).to_contain_text("Brioi, Loopling · Tarife doğrulanmadı.")
            self.assertFalse(mobile.evaluate("document.body.scrollWidth > innerWidth"))
            self.assertEqual(external, [])
            self.assertEqual(errors, [])
            context.close()


if __name__ == "__main__" and os.getenv("FILM_TEST_SOCKET"):
    import uvicorn

    config = uvicorn.Config("backend.main:app", log_level="warning", access_log=False, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[socket.socket(fileno=int(sys.argv[1]))])
