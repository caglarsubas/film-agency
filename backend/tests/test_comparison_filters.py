"""Read-only comparison history filtering in Chromium with synthetic local records."""
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from backend import comparisons, db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_comparisons import variant
from backend.tests.test_library_browser import snapshot


def code():
    return "test-" + uuid4().hex[:10]


def make_catalog(root, project, scene, revision):
    # The catalog requires one clip. This metadata has no backing video, and
    # none of the saved variants reference the placeholder.
    text = dict(en=code(), tr=code())
    clip = dict(id=code(), group="cut", title=text, description=text,
                width=160, height=96, frames=12, fps=12.0,
                source=dict(path=f"sample/{code()}.mp4", size=1, sha256="0" * 64))
    work = dict(id=scene, title=code(), revision=revision, stage="rehearsal",
                summary=text, next=text, notes=[], clips=[clip])
    item = dict(id=project, title=code(), subtitle=code(), kind="film", works=[work])
    (root / "catalog.json").write_text(json.dumps(dict(version=1, projects=[item])))


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class ComparisonFilterTests(TestCase):
    def test_exact_history_filters_preserve_version_and_unsaved_draft(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-filters-"))).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        project, scene, revision = code(), code(), code()
        make_catalog(root, project, scene, revision)
        session = uuid4()

        def record(plan, take, *variants):
            body = comparisons.Plan(request_id=uuid4(), revision=revision, plan=plan, take=take,
                                    prompt=code(), aspect="16:9", seconds=5, variants=list(variants))
            item = comparisons.compare(project, scene, session, body)
            self.assertIs(item["allowed"], False)
            return item

        # The longer codes and Flash name expose accidental prefix matching.
        plan, take = code(), code()
        standard = variant("brioi", "Seedance 2.6", "standard", height=720)
        first = record(plan, take, variant("higgsfield", "Seedance 2.5", "unlimited"), standard)
        flash = record(plan, take, variant("loopling", "Seedance 2.6 Flash", "standard"))
        other_take = record(plan, take + "0", variant("brioi", "HappyWan", "standard"))
        other_plan = record(plan + "0", take, standard)
        all_items = [first, flash, other_take, other_plan]
        before = snapshot(root)
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        pw = self.enterContext(sync_playwright())
        try:
            browser = pw.chromium.launch(executable_path=chromium_executable())
        except Error as exc:
            if "doesn't exist" in str(exc) or "not found" in str(exc):
                self.skipTest("Set FILM_CHROMIUM to an installed Chromium executable.")
            raise
        self.addCleanup(browser.close)
        context = browser.new_context(service_workers="block")
        context.set_default_timeout(7000)
        blocked, errors, history_requests = [], [], []

        def local_reads(route):
            request = route.request
            if request.url.startswith(origin + "/api/comparisons/"):
                history_requests.append((request.method, request.url))
            if request.url.startswith(origin + "/") and request.method in ("GET", "HEAD"):
                if request.resource_type == "media":
                    return route.fulfill(status=204)
                return route.continue_()
            blocked.append((request.method, request.resource_type))
            route.abort()

        context.route("**/*", local_reads)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))

        def control(name, value=None):
            key = f'="{value}"' if value else ""
            return page.locator(f"[data-compare-{name}{key}]")

        history = control("history")
        filters = {key: control("filter", key) for key in ("plan", "take", "model")}
        draft = {key: code() for key in ("plan", "take", "prompt")}
        override, note = code(), code()

        def check_history(matches, selected=None):
            expect(control("count")).to_have_text(f"{len(matches)} / 4")
            expect(history).to_have_value(selected["request_id"] if selected else "")
            expected = [["", False, False]] + [[v["request_id"], False, False] for v in matches]
            if selected and selected not in matches:
                expect(control("outside")).to_be_visible()
                expected.append([selected["request_id"], True, True])
            else:
                expect(control("outside")).to_be_hidden()
            if matches:
                expect(control("empty")).to_be_hidden()
            else:
                expect(control("empty")).to_be_visible()
            options = history.locator("option").evaluate_all(
                "opts => opts.map(o => [o.value, o.disabled, o.hidden])")
            self.assertCountEqual(options, expected)
            for key in draft:
                expect(control(key)).to_have_value((selected or draft)[key])
            if selected:
                expect(control("prompt")).not_to_be_editable()
                expect(control("version")).to_have_attribute("data-compare-version", str(selected["version"]))
            else:
                expect(control("prompt")).to_be_editable()
                expect(control("override", "brioi")).to_have_value(override)
                expect(control("note", "loopling")).to_have_value(note)

        with server(listener):
            page.goto(origin)
            control("open").click()
            for key, value in draft.items():
                control(key).fill(value)
            control("override", "brioi").fill(override)
            control("note", "loopling").fill(note)
            expect(control("filters")).to_contain_text("Filter versions")
            control("filters").click()
            expect(control("filter-reset")).to_have_text("Clear filters")
            expect(control("filter-reset")).to_be_disabled()
            check_history(all_items)
            self.assertCountEqual(filters["model"].locator("option").evaluate_all("opts => opts.map(o => o.value)"),
                                  ["", "Seedance 2.5", "Seedance 2.6", "Seedance 2.6 Flash", "HappyWan"])
            # The exact model occurs as the second variant in the first version.
            filters["model"].select_option(value=standard["model"])
            check_history([first, other_plan])
            filters["plan"].select_option(value=plan)
            check_history([first])
            filters["model"].select_option(value="")
            check_history([first, flash, other_take])
            filters["take"].select_option(value=take)
            check_history([first, flash])
            history.select_option(value=flash["request_id"])
            check_history([first, flash], flash)
            filters["model"].select_option(value=standard["model"])
            check_history([first], flash)
            filters["take"].select_option(value=take + "0")
            check_history([], flash)

            en = {key: control(key).inner_text() for key in ("empty", "outside")}
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(control("filters")).to_contain_text("Sürümleri filtrele")
            expect(control("filter-reset")).to_have_text("Filtreleri temizle")
            check_history([], flash)
            for key, original in en.items():
                expect(control(key)).not_to_have_text(original)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            history.select_option(value="")
            check_history([])
            control("filter-reset").click()
            for selector in filters.values():
                expect(selector).to_have_value("")
            check_history(all_items)
            filters["take"].select_option(value=take + "0")
            check_history([other_take])
            control("filters").click()
            expect(filters["take"]).to_be_hidden()
            check_history([other_take])
            control("filters").click()
            expect(filters["take"]).to_have_value(take + "0")
            check_history([other_take])
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            context.close()

        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(history_requests, [("GET", f"{origin}/api/comparisons/{project}/{scene}")])
        self.assertCountEqual(comparisons.history(project, scene, session)["items"], all_items)
        self.assertEqual(snapshot(root), before)
