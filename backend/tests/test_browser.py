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
            access_url = origin + "/api/routes?view=access"
            with page.expect_response(lambda r: r.url == access_url):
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
            self.assertEqual(reads, [("GET", pilot_url), ("GET", access_url)])

            from backend.tests.test_provider_view import access_fixture
            access = pilot.locator("[data-provider-access]")
            summary = access.locator("summary")
            page.route(access_url, lambda route: route.fulfill(json=access_fixture()), times=1)
            summary.press("Enter")
            expect(access).to_contain_text("Unlimited covers this pilot")
            expect(access).to_contain_text("Public price for 5 s · 0.1234 USD")
            expect(access).to_contain_text("Covered by API key")
            expect(pilot).not_to_contain_text("Unlimited coverage is unverified.")
            expect(pilot).not_to_contain_text("The model catalog is unverified.")
            expect(pilot).not_to_contain_text("Model access for this account is unverified.")
            expect(pilot).to_contain_text("Brioi, Loopling · An account-specific quote is required.")
            expect(pilot).to_contain_text("Live generation is disabled.")
            language("tr")
            expect(access).to_contain_text("5 sn için genel fiyat · 0,5678 USD")
            expect(pilot).to_contain_text("Harcama izni yok.")
            language("en")
            page.remove_listener("request", record_read)
            self.assertEqual(reads, [("GET", pilot_url), ("GET", access_url), ("GET", access_url)])
            expect(pilot).to_contain_text("Brioi, Loopling · Account pricing is unverified.")

            def rates_fixture():
                report = access_fixture()
                for item in report["items"][1:]:
                    item.update(price_scope="account_rate", reason="account_rate")
                return report

            summary.click()
            page.route(access_url, lambda route: route.fulfill(json=rates_fixture()), times=1)
            summary.click()
            expect(access).to_contain_text("Account rate for 5 s · 0.1234 USD")
            expect(access).to_contain_text("Account rate for 5 s · 0.5678 USD")
            expect(access).not_to_contain_text("Public price for")
            expect(access).to_contain_text("A separate quote is still required.")
            expect(access).to_contain_text("Covered by API key")
            expect(pilot).not_to_contain_text("Account pricing is unverified.")
            expect(pilot).to_contain_text("Available generation capacity needs a fresh check.")
            expect(pilot).to_contain_text("Brioi, Loopling · An account-specific quote is required.")
            expect(pilot).not_to_contain_text("Model access for this account is unverified.")
            expect(pilot).to_contain_text("Spending is not authorized.")
            language("tr")
            expect(access).to_contain_text("5 sn için hesap tarifesi · 0,1234 USD")
            expect(access).to_contain_text("5 sn için hesap tarifesi · 0,5678 USD")
            expect(access).to_contain_text("Ayrıca fiyat teklifi gerekiyor.")
            expect(access).to_contain_text("API anahtarı kapsamında")
            language("en")
            for i, changes in [(1, dict(access="unverified")), (2, dict(access="verified")),
                               (1, dict(reason="public_price")), (2, dict(price_scope="public")),
                               (0, dict(access="authenticated", reason="unlimited_unverified")),
                               (1, dict(price_scope="public", reason="unauthorized")),
                               (1, dict(price_scope="public", reason="unknown")),
                               (2, dict(price_scope="public", reason="not_configured")),
                               (1, dict(unexpected=True))]:
                summary.click()
                bad = rates_fixture()
                bad["items"][i].update(changes)
                page.route(access_url, lambda route: route.fulfill(json=bad), times=1)
                summary.click()
                expect(access.get_by_role("alert")).to_be_visible()
                expect(access).not_to_contain_text("USD")
            summary.click()
            page.route(access_url, lambda route: route.fulfill(json=dict(access_fixture(), pilot_id="a" * 64)), times=1)
            summary.click()
            expect(access.get_by_role("alert")).to_be_visible()
            expect(access).not_to_contain_text("USD")
            expect(pilot).to_contain_text("Higgsfield · Unlimited coverage is unverified.")
            summary.click()
            for caps in [[], "brioi", ["higgsfield"], ["brioi", "brioi"], ["loopling", "brioi"], None]:
                bad = dict(rates_fixture(), cap_blocked=caps)
                page.route(access_url, lambda route: route.fulfill(json=bad), times=1)
                summary.click()
                expect(access.get_by_role("alert")).to_be_visible()
                expect(access).not_to_contain_text("USD")
                summary.click()
            bad = dict(access_fixture(), cap_blocked=["brioi"])
            page.route(access_url, lambda route: route.fulfill(json=bad), times=1)
            summary.click()
            expect(access.get_by_role("alert")).to_be_visible()
            summary.click()
            # Even an inconsistent stale response cannot revive historical claims.
            stale = dict(access_fixture(), state="stale", checked_at="2020-01-01T00:00:00+00:00")
            page.route(access_url, lambda route: route.fulfill(json=stale), times=1)
            summary.click()
            expect(access).to_contain_text("This check has expired.")
            expect(access).not_to_contain_text("USD")
            expect(pilot).to_contain_text("Brioi, Loopling · Pricing is unverified.")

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
            with mobile.expect_response(lambda r: r.url == access_url):
                compact.get_by_text("Canlı üretim neden kapalı?").click()
            expect(compact).to_contain_text("Brioi, Loopling · Tarife doğrulanmadı.")
            compact_access = compact.locator("[data-provider-access]")
            mobile.route(access_url, lambda route: route.fulfill(status=503, json={}), times=1)
            compact_access.locator("summary").click()
            expect(compact_access.get_by_role("alert")).to_be_visible()
            compact_access.locator("summary").click()
            mobile.clock.install()
            limited = dict(rates_fixture(), cap_blocked=["brioi", "loopling"])
            mobile.route(access_url, lambda route: route.fulfill(json=limited), times=1)
            compact_access.locator("summary").click()
            expect(compact_access).to_contain_text("Bu pilot Unlimited kapsamında")
            expect(compact_access).to_contain_text("5 sn için hesap tarifesi · 0,5678 USD")
            expect(compact_access).to_contain_text("Üretim ve harcama kapalı.")
            self.assertFalse(mobile.evaluate("document.body.scrollWidth > innerWidth"))
            expect(compact_access.get_by_text("API anahtarının kalan kotası bu 5 saniyelik")).to_have_count(2)
            expect(compact).to_contain_text("Brioi, Loopling · Bu deneme için API anahtarının kalan kotası yetersiz.")
            # A direct work link must never show the editable rehearsal instead.
            from backend import db, pilot_record

            review = context.new_page()
            review.set_viewport_size({"width": 390, "height": 844})
            link = origin + "/#work=demo-D01-S04"
            endpoint = origin + "/api/pilot/submission"
            decisions = [
                dict(id=r["id"], title=r["title"], answer=f"Örnek karar {i}.", ref=f"PILOT480 v2 · {i}")
                for i, r in enumerate(db.RULES) if r["when"] == "*" or r["when"] in pilot_record.FLAGS]
            snapshot = dict(state="available", allowed=False, work="demo-D01-S04", plan="PILOT480",
                            revision="v2", submitted_at="2026-01-01T01:02:03.000Z", verdict="GEÇER",
                            stage="AWAITING_HUMAN_REVIEW", release_state="no_release", prompt=PROMPT,
                            active=70, excluded=15, issues=0, decisions=decisions)
            review.route(endpoint, lambda route: route.fulfill(json=snapshot))
            worker = dict(revision="v3", state="bound", allowed=False, requires_director=True,
                          takes=[dict(take=f"T0{i}", provider=p, billing=status) for i, (p, status) in
                                 enumerate(zip(("higgsfield", "brioi", "loopling"),
                                               ("no_trial", "reconcile", "settled")), 1)])
            review.route(origin + "/api/pilot/worker", lambda route: route.fulfill(json=worker))
            review.goto(link)
            review.get_by_title("English").click()
            board = review.locator("[data-pilot-worker]")
            for text in ("v3 · Local pilot", "Submission locked", "No submission", "Check charge", "Charge reconciled"):
                expect(board).to_contain_text(text)
            expect(board.get_by_role("button")).to_have_count(0)
            self.assertTrue(board.evaluate("e => e.scrollWidth <= e.clientWidth"))
            rows = review.locator("[data-decision]")
            expect(rows).to_have_count(70)
            expect(review.locator("#draft")).to_have_count(0)
            expect(review.get_by_text("Pre-production Review · Local archive")).to_be_visible()
            expect(review.get_by_text("Review pending when archived")).to_be_visible()
            expect(review.get_by_text("No shooting release for v2")).to_be_visible()
            expect(review.get_by_text("Check the latest revision and decision in Pre-production Review.")).to_be_visible()
            expect(review.get_by_role("heading", name="Proposed decisions · v2")).to_be_visible()
            # Open blockers first on the matched submission and check this read is local only.
            review.on("request", record_read)
            reads.clear()
            reasons = review.locator("[data-provider-blockers]")
            single_limit = dict(rates_fixture(), cap_blocked=["loopling"])
            review.route(access_url, lambda route: route.fulfill(json=single_limit), times=1)
            reasons.locator("summary").click()
            expect(reasons).to_contain_text("An account-specific quote is required.")
            expect(reasons).not_to_contain_text("Model access for this account is unverified.")
            expect(reasons).not_to_contain_text("Unlimited coverage is unverified.")
            expect(reasons).to_contain_text("Loopling · The remaining API key quota is too low for this take.")
            expect(reasons).to_contain_text("The pilot needs a current shooting release.")
            expect(reasons).to_contain_text("Spending is not authorized.")
            self.assertEqual(reads, [("GET", access_url)])
            unavailable = access_fixture()
            unavailable["items"][2]["reason"] = "model_unavailable"
            review.route(access_url, lambda route: route.fulfill(json=unavailable), times=1)
            prices = review.locator("[data-provider-access]")
            prices.locator("summary").click()
            expect(prices).to_contain_text("Public price for 5 s · 0.5678 USD")
            expect(reasons).to_contain_text("Loopling · Model unavailable.")
            expect(prices).not_to_contain_text("Covered by API key")
            expect(reasons).not_to_contain_text("API key quota")
            expect(reasons).to_contain_text("Loopling · Model access for this account is unverified.")
            self.assertEqual(reads, [("GET", access_url), ("GET", access_url)])
            review.remove_listener("request", record_read)
            preparation_url = origin + "/api/routes?view=preparation"
            checklist = review.locator("[data-pilot-checklist]")
            heading = checklist.locator("summary")
            self.assertEqual(pilot.locator("[data-pilot-checklist]").count(), 0)
            expect(heading).to_have_text("Pilot approval checklist")

            from backend import draft_pilot
            draft = draft_pilot.build_pilot()

            def preparation():
                checks = [
                    ("unlimited", "zero_credit_quote", None, None, "not_applicable"),
                    ("model_list", "public_estimate", "0.12001", "0.13", "insufficient"),
                    ("catalog_key", "account_rate", "0.301", "0.31", "unverified"),
                ]
                items = [dict(provider=target["provider"], model=target["model"],
                              request_sha256=target["request_sha256"], access=access, quote=quote, price_usd=usd,
                              required_headroom_usd=headroom, limit=limit)
                         for target, (access, quote, usd, headroom, limit) in zip(draft["variants"], checks, strict=True)]
                return dict(version=1, view="preparation", pilot_id=draft["pilot_id"], work=snapshot["work"],
                            plan=snapshot["plan"], revision=snapshot["revision"], allowed=False, network=False,
                            submissions=0, max_live_spend_usd="0", state="fresh",
                            checked_at=access_fixture()["checked_at"], review="awaiting_human_review",
                            release="unverified", items=items, total_usd="0.42101", headroom_usd="0.44")

            def open_checklist(payload):
                if checklist.get_attribute("open") is not None:
                    heading.click()
                    expect(checklist.locator("button")).to_have_count(0)
                review.route(preparation_url, lambda route: route.fulfill(json=payload), times=1)
                with review.expect_response(lambda r: r.url == preparation_url):
                    heading.press("Enter")

            reads.clear()
            review.on("request", record_read)
            open_checklist(preparation())
            expect(checklist).to_contain_text("The archived v2 record shows a pending review and no shooting release.")
            expect(checklist).to_contain_text("The v2 mapping test allows zero jobs and no spending.")
            expect(checklist).to_contain_text("Local checks expire")
            expect(checklist).to_contain_text("Estimated total 0.42101 USD")
            expect(checklist).to_contain_text("Required quota across keys 0.44 USD")
            expect(checklist).to_contain_text("10.1 · Kling audio is always on.")
            expect(checklist).to_contain_text("Review muted and log any audio.")
            expect(checklist.get_by_role("button", name="Production locked")).to_be_disabled()
            expect(checklist.get_by_role("link", name="Offline rehearsal")).to_have_attribute("href", "#pilot-rehearsal")
            expect(checklist.get_by_role("link", name="Pilot results")).to_have_attribute("href", "#pilot-videos")
            expect(checklist.locator("[data-preparation-provider=brioi]")).to_contain_text("Insufficient key quota")
            expect(checklist.locator("[data-preparation-provider=loopling]")).to_contain_text("Covered by API key")
            checks = checklist.get_by_role("list", name="Required checks by take")
            expect(checks.get_by_role("listitem")).to_have_count(3)
            expect(checks.locator("[data-preparation-provider=brioi]")).to_contain_text(
                "Check that the hard cap matches the pilot limit and the full quota is unused.")
            expect(checklist).to_contain_text("private director sheet for this pilot on this Mac")
            expect(checks.get_by_text("Quota check in private sheet", exact=True)).to_have_count(1)
            expect(checklist).not_to_contain_text("Key quota unverified")
            expect(checklist).to_contain_text("Before each take, check capacity and pricing, obtain final director approval")
            self.assertFalse(review.evaluate("document.body.scrollWidth > innerWidth"))
            self.assertEqual(reads, [("GET", preparation_url)])
            review.remove_listener("request", record_read)
            incomplete = dict(preparation(), total_usd=None, headroom_usd=None)
            incomplete["items"][0]["quote"] = "unverified"
            open_checklist(incomplete)
            expect(checklist).to_contain_text("Unlimited")
            expect(checklist).to_contain_text("Quote pending")
            expect(checklist).not_to_contain_text("Estimated total")
            # Never show totals or quote claims from mismatched settings or rounded-down key limits.
            for change in [dict(allowed=True), dict(pilot_id="a" * 64), dict(headroom_usd="0.43"),
                           dict(headroom_usd="0.440"), dict(checked_at="2020-01-01T00:00:00.123Z"),
                           dict(total_usd="0.42"), dict(release="approved"), dict(live_rate_approved=True),
                           dict(unexpected=True)]:
                open_checklist(dict(preparation(), **change))
                expect(checklist.get_by_role("alert")).to_be_visible()
                expect(checklist).not_to_contain_text("USD")
            for index, change in [(0, dict(access="unverified")), (1, dict(required_headroom_usd="0.12")),
                                  (2, dict(request_sha256="b" * 64)), (2, dict(quote="public_estimate"))]:
                invalid = preparation()
                invalid["items"][index].update(change)
                open_checklist(invalid)
                expect(checklist.get_by_role("alert")).to_be_visible()
                expect(checklist).not_to_contain_text("USD")
                expect(checks).to_have_count(0)
            open_checklist(dict(preparation(), checked_at="2020-01-01T00:00:00+00:00"))
            expect(checklist).to_contain_text("No current provider checks.")
            expect(checklist).to_contain_text("private director sheet for this pilot on this Mac")
            expect(checklist).to_contain_text("obtain final director approval and run preflight")
            # Expiry hides all evidence but keeps the proposed route and required checks for each take.
            for phrase in ("USD", "Insufficient key quota", "Covered by API key", "Zero-credit quote"):
                expect(checklist).not_to_contain_text(phrase)
            for provider, name, instruction in (
                ("higgsfield", "Higgsfield · Seedance 2.5", "Verify Unlimited coverage at zero credits."),
                ("brioi", "Brioi · HappyWan Budget", "No price lock. Verify Budget-only routing with no fallback."),
                ("loopling", "Loopling · Kling 4.5", "Check a fresh MCP quote for one clip"),
            ):
                check = checks.locator(f"[data-preparation-provider={provider}]")
                expect(check).to_contain_text(name)
                expect(check).to_contain_text(instruction)
            expect(checklist.get_by_role("button", name="Production locked")).to_be_disabled()
            heading.click()
            review.get_by_role("searchbox").fill(decisions[-1]["answer"].replace("Ö", "o"))
            expect(rows).to_have_count(1)
            rows.locator("summary").click()
            expect(rows).to_contain_text(decisions[-1]["ref"])
            self.assertFalse(review.evaluate("document.body.scrollWidth > innerWidth"))
            review.reload()
            expect(rows).to_have_count(70)
            review.get_by_title("Türkçe").click()
            expect(review.get_by_text("Çekim Öncesi · Yerel arşiv")).to_be_visible()
            expect(review.get_by_text("Kayıt sırasında inceleme bekleniyordu")).to_be_visible()
            expect(review.get_by_text("v2 için çekim izni yok", exact=True)).to_be_visible()
            expect(review.get_by_text("Güncel sürümü ve kararı Çekim Öncesi panelinden kontrol edin.")).to_be_visible()
            expect(heading).to_have_text("Pilot onay listesi")
            open_checklist(preparation())
            expect(checklist).to_contain_text("Arşivdeki v2 kaydında inceleme beklemede ve çekim izni yok.")
            expect(checklist).to_contain_text("bütçe değişirse yeni inceleme gerekir.")
            expect(checklist).to_contain_text("Tahmini toplam 0,42101 USD")
            expect(checklist.get_by_role("button", name="Üretim kapalı")).to_be_disabled()
            expired = preparation()
            expired.update(state="stale", checked_at="2020-01-01T00:00:00+00:00", total_usd=None, headroom_usd=None)
            for row in expired["items"]:
                row.update(access="unverified", quote="unverified", price_usd=None, required_headroom_usd=None,
                           limit="not_applicable" if row["provider"] == "higgsfield" else "unverified")
            open_checklist(expired)
            expect(checklist).to_contain_text("Güncel sağlayıcı kontrolü yok.")
            expect(checklist).not_to_contain_text("USD")
            tr_checks = checklist.get_by_role("list", name="Çekim bazında gerekli kontroller")
            expect(tr_checks).to_contain_text("Sıfır kredilik Unlimited teklifini doğrulayın.")
            brioi_check = tr_checks.locator("[data-preparation-provider=brioi]")
            expect(brioi_check).to_contain_text("diğer gruplara geçişi kapalı tutun")
            expect(brioi_check).to_contain_text("pilot limitiyle eşleştiğini ve kotanın hiç kullanılmadığını")
            expect(checklist).to_contain_text("Mac’teki özel yönetmen dosyasından")
            expect(checklist).to_contain_text("yönetmenin nihai onayını alın ve ön kontrolü çalıştırın")
            expect(tr_checks).to_contain_text("Tek klip için güncel MCP teklifini")
            self.assertFalse(review.evaluate("document.body.scrollWidth > innerWidth"))
            review.route(endpoint, lambda route: route.fulfill(json=dict(snapshot, prompt="Different shot.")), times=1)
            review.reload()
            expect(review.get_by_role("alert")).to_contain_text("Çevrimdışı pilot doğrulanamadı.")
            expect(review.locator("[data-provider-access]")).to_have_count(0)
            review.goto(origin + "/#work=unknown")
            expect(review.get_by_role("alert")).to_contain_text("Yerel başvuru bulunamadı")
            expect(rows).to_have_count(0)
            review.route(endpoint, lambda route: route.fulfill(json={"state": "unavailable", "allowed": False}))
            review.go_back()
            expect(review.get_by_role("alert")).to_contain_text("yerel kopyası bulunamadı")
            expect(rows).to_have_count(0)
            review.get_by_role("link", name="Stüdyoya dön").click()
            expect(review).to_have_url(origin + "/")
            expect(review.get_by_role("link", name="Pilot başvurusu")).to_have_attribute("href", "#work=demo-D01-S04")
            # Virtual time is shared by this context. Run expiry after the checks on the other tab.
            mobile.clock.fast_forward(16 * 60 * 1000)
            expect(compact_access).to_contain_text("Kontrolün süresi doldu.")
            expect(compact_access).not_to_contain_text("USD")
            expect(compact).not_to_contain_text("kalan kotası")
            expect(compact).to_contain_text("Brioi, Loopling · Tarife doğrulanmadı.")
            self.assertEqual(external, [])
            self.assertEqual(errors, [])
            context.close()


if __name__ == "__main__" and os.getenv("FILM_TEST_SOCKET"):
    import uvicorn

    config = uvicorn.Config("backend.main:app", log_level="warning", access_log=False, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[socket.socket(fileno=int(sys.argv[1]))])
