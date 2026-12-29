"""Real loopback UI and API with the disposable PostgreSQL cluster only."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest

from backend.db import ROOT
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
        def button(name):
            return page.get_by_role("button", name=name)

        def scene(work):
            return page.locator(f'[data-work-id="{work}"]')

        draft = page.locator("#draft")
        with server(listener):
            page.goto(origin)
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
            button("Rota provası").click()
            for model in ("Brioi · HappyWan", "Loopling · Kling 4.5"):
                choice = page.locator("#route option").filter(has_text=model)
                page.locator("#route").select_option(value=choice.get_attribute("value"))
                with page.expect_response(lambda r: r.url.endswith("/simulate")) as sent:
                    button("Provayı çalıştır").click()
                trial = sent.value.json()
                self.assertIs(trial["allowed"], False)
                expect(page.locator(f'[data-trial-id="{trial["trial_id"]}"]')).to_contain_text(model)
            expect(page.locator("#route option:disabled").filter(has_text="Katalog bekleniyor")).to_have_count(2)

            mobile = context.new_page()
            mobile.set_viewport_size({"width": 390, "height": 844})
            mobile.goto(origin)
            expect(mobile.locator("#draft")).to_have_value("")
            mobile.get_by_role("button", name="Sorular").click()
            expect(mobile.get_by_text("Bu başvuruya henüz soru eklenmedi.")).to_be_visible()
            mobile.locator("#work").select_option(label="Kayıp Frekans · E01 · S04 · Yayın odası")
            expect(mobile.locator("h1")).to_have_text("Yayın odası")
            mobile.reload()
            expect(mobile.locator("h1")).to_have_text("Yayın odası")
            self.assertFalse(mobile.evaluate("document.body.scrollWidth > innerWidth"))
            self.assertEqual(external, [])
            self.assertEqual(errors, [])
            context.close()


if __name__ == "__main__" and os.getenv("FILM_TEST_SOCKET"):
    import uvicorn

    config = uvicorn.Config("backend.main:app", log_level="warning", access_log=False, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[socket.socket(fileno=int(sys.argv[1]))])
