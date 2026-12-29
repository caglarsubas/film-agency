"""Read only two saved comparison versions. No media or live provider is needed."""
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from backend import comparisons, db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_comparison_filters import code, make_catalog
from backend.tests.test_comparisons import variant
from backend.tests.test_library_browser import snapshot


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class VersionReviewTests(TestCase):
    def test_review_by_provider_without_changing_the_draft_or_saved_versions(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-review-"))).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        project, scene, revision, plan, take = (code() for _ in range(5))
        make_catalog(root, project, scene, revision)
        before = snapshot(root)
        session = uuid4()

        def record(*variants, seconds=5, aspect="16:9", prompt=None, shot=plan):
            body = comparisons.Plan(request_id=uuid4(), revision=revision, plan=shot, take=take,
                                    prompt=prompt or code(), aspect=aspect, seconds=seconds, variants=list(variants))
            item = comparisons.compare(project, scene, session, body)
            self.assertIs(item["allowed"], False)
            return item

        old = variant("brioi", "HappyWan", "standard", seed=0, override=code(), note=code())
        new = variant("brioi", "Seedance 2.6", "standard", height=720, seed=42, override=code(), note=code())
        removed = variant("higgsfield", "Seedance 2.5", "unlimited")
        added = variant("loopling", "Kling 4.5", "text_or_frames", seed=0)
        first = record(removed, old)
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
        context = browser.new_context(service_workers="block", viewport={"width": 1440, "height": 980})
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
        history = page.locator("select[data-compare-history]")
        prompt = page.locator("[data-compare-prompt]")
        note = page.locator('[data-compare-note="brioi"]')
        base = page.locator("select[data-review-base]")
        review = page.locator("[data-version-review]")
        only = page.locator("[data-review-only]")
        draft_prompt, draft_note = code(), code()

        def row(key):
            return review.locator(f'[data-review-row="{key}"]')

        def values(key, left, right, *, changed=True):
            line = row(key)
            expect(line).to_be_visible()
            expect(line).to_have_attribute("data-changed", "true" if changed else "false")
            unit = "p" if key.endswith(".height") else " s" if key == "shared.seconds" else ""
            for side, value in (("base", left), ("current", right)):
                cell = line.locator(f'[data-review-value="{side}"]')
                expect(cell).to_have_text(f"{value}{unit}")

        def open_version(item):
            history.select_option(value=item["request_id"])
            expect(history).to_have_value(item["request_id"])
            expect(page.locator("[data-compare-version]")).to_have_attribute("data-compare-version", str(item["version"]))
            expect(prompt).to_have_value(item["prompt"])
            expect(prompt).not_to_be_editable()
            expect(base).to_have_value("")
            expect(review).to_be_hidden()
            choices = base.locator("option").evaluate_all("opts => opts.map(o => o.value)")
            self.assertCountEqual(choices, [""] + [v["request_id"] for v in versions if v != item])

        def check_draft():
            expect(base).to_be_hidden()
            expect(review).to_be_hidden()
            expect(prompt).to_be_editable()
            expect(prompt).to_have_value(draft_prompt)
            expect(note).to_have_value(draft_note)

        with server(listener):
            page.goto(origin)
            page.locator("button[data-compare-open]").click()
            history.select_option(value=first["request_id"])
            expect(prompt).to_have_value(first["prompt"])
            expect(base).to_be_hidden()
            expect(review).to_be_hidden()

            # Seed the remaining history directly in the temporary database.
            second = record(new, added, seconds=7)
            reordered = record(added, new, seconds=7, prompt=second["prompt"])
            fourth = record(added, aspect="4:3", shot=code())
            self.assertEqual(first["version"], fourth["version"])
            versions = [first, second, reordered, fourth]
            page.reload()
            prompt.fill(draft_prompt)
            note.fill(draft_note)
            check_draft()
            open_version(second)
            base.select_option(value=first["request_id"])
            expect(review).to_be_visible()
            expect(only).not_to_be_checked()
            providers = review.locator("[data-review-provider]").evaluate_all(
                "nodes => nodes.map(node => node.dataset.reviewProvider)")
            self.assertCountEqual(providers, ["brioi", "higgsfield", "loopling"])
            values("shared.prompt", first["prompt"], second["prompt"])
            left = row("shared.prompt").locator('[data-review-value="base"]').bounding_box()
            right = row("shared.prompt").locator('[data-review-value="current"]').bounding_box()
            self.assertLessEqual(left["x"] + left["width"], right["x"] + 1)
            values("shared.seconds", 5, 7)
            values("shared.aspect", "16:9", "16:9", changed=False)
            for key in ("model", "height", "seed", "note", "override"):
                values(f"brioi.{key}", old[key], new[key])
            values("higgsfield.model", removed["model"], "Not selected")
            values("higgsfield.seed", "Unspecified", "Not selected")
            values("loopling.model", "Not selected", added["model"])
            values("loopling.seed", "Not selected", 0)
            values("loopling.note", "Not selected", "No notes")
            only.check()
            expect(row("shared.aspect")).to_be_hidden()
            expect(review.locator('[data-review-row][data-changed="false"]:visible')).to_have_count(0)
            values("brioi.seed", 0, 42)
            only.uncheck()
            expect(row("shared.aspect")).to_be_visible()

            # Filtering out the reference must retain the visible comparison.
            page.locator("[data-compare-filters]").click()
            page.locator('[data-compare-filter="model"]').select_option(value=new["model"])
            expect(history).to_have_value(second["request_id"])
            expect(base).to_have_value(first["request_id"])
            expect(base.locator("option:checked[hidden][disabled]")).to_have_count(1)
            values("brioi.model", old["model"], new["model"])
            page.locator("[data-compare-filter-reset]").click()
            expect(base.locator("option[hidden]")).to_have_count(0)

            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "tr")
            expect(base).to_have_value(first["request_id"])
            values("higgsfield.model", removed["model"], "Seçilmedi")
            values("loopling.model", "Seçilmedi", added["model"])
            values("brioi.seed", 0, 42)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
            base.select_option(value="")
            expect(review).to_be_hidden()
            expect(prompt).to_have_value(second["prompt"])
            base.select_option(value=first["request_id"])
            expect(review).to_be_visible()

            # Changing the open version clears the reference. Variant order
            # alone must never cause a provider's settings to appear changed.
            open_version(reordered)
            base.select_option(value=second["request_id"])
            values("shared.prompt", second["prompt"], reordered["prompt"], changed=False)
            values("brioi.model", new["model"], new["model"], changed=False)
            values("brioi.note", new["note"], new["note"], changed=False)
            values("loopling.seed", 0, 0, changed=False)
            expect(review.locator('[data-review-provider="higgsfield"]')).to_have_count(0)
            only.check()
            expect(review.locator("[data-review-row]")).to_have_count(0)
            expect(review.get_by_role("status")).to_have_text("Gösterilen alanlarda fark yok.")
            only.uncheck()
            base.select_option(value=fourth["request_id"])
            values("shared.aspect", "4:3", "16:9")
            values("brioi.model", "Seçilmedi", new["model"])
            # Version numbers restart for each shot. Distinct records with
            # the same number must still be independently selectable.
            open_version(first)
            base.select_option(value=fourth["request_id"])
            values("shared.plan", fourth["plan"], first["plan"])
            page.get_by_role("button", name="Karşılaştırmayı kapat", exact=True).click()
            expect(review).to_be_hidden()
            expect(history).to_have_value(first["request_id"])
            history.select_option(value="")
            check_draft()
            open_version(reordered)
            context.close()

        self.assertEqual((blocked, errors), ([], []))
        self.assertEqual(history_requests, [("GET", f"{origin}/api/comparisons/{project}/{scene}")] * 2)
        self.assertCountEqual(comparisons.history(project, scene, session)["items"], versions)
        self.assertEqual(snapshot(root), before)
