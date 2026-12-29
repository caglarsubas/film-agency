"""Exercise a manual, read-only integrity check with synthetic bytes and no media playback."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from backend import db
from backend.tests.test_browser import chromium_executable, server
from backend.tests.test_comparison_filters import code, make_catalog
from backend.tests.test_library_browser import snapshot


SOURCES = ("catalog", "drafts", "takes")
METRICS = ("verified", "changed", "missing", "unreadable", "invalid_receipts", "untracked")


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run with backend.local test on a disposable database.")
class ArchiveHealthBrowserTests(TestCase):
    def test_manual_checks_run_in_order_and_refresh_without_writing(self):
        try:
            from playwright.sync_api import Error, expect, sync_playwright
        except ImportError:
            self.skipTest("Playwright requires backend/requirements-test.txt.")
        self.assertTrue((db.ROOT / "frontend/dist/index.html").is_file(), "Run npm run build in frontend first.")
        root = Path(self.enterContext(TemporaryDirectory(prefix="pictal-health-"))).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        make_catalog(root, code(), code(), code())
        catalog = json.loads((root / "catalog.json").read_text())
        clip = catalog["projects"][0]["works"][0]["clips"][0]
        private = [root.name, clip["id"], clip["source"]["path"], clip["source"]["sha256"]]
        (root / "incoming").mkdir()
        (root / "receipts").mkdir()

        def draft(changed):
            key, model, text = str(uuid4()), code(), code()
            data = text.encode()
            digest = sha256(data).hexdigest()
            private.extend((key, model, text, digest))
            receipt = dict(id=key, model=model, sha256=digest, bytes=len(data), created=1.0,
                           width=160, height=96, frames=12, fps=12.0)
            (root / "receipts" / f"{key}.json").write_text(json.dumps(receipt))
            path = root / "incoming" / f"{key}.mp4"
            # Arbitrary bytes only. A size-only check cannot spot the changed byte.
            path.write_bytes(b"!" + data[1:] if changed else data)
            return path, data

        draft(False)
        damaged, original = draft(True)
        initial = snapshot(root)
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        endpoint = origin + "/api/archive-health/"
        sequence = [("GET", endpoint + key) for key in SOURCES]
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
        blocked, errors, calls, pending = [], [], [], []

        def local_reads(route):
            request = route.request
            if request.url.startswith(origin + "/") and request.method in ("GET", "HEAD"):
                if request.resource_type == "media":
                    return route.fulfill(status=204)
                if request.url.startswith(endpoint.rstrip("/")):
                    calls.append((request.method, request.url))
                    # Release each request only after observing its checking state.
                    pending.append(route)
                    return
                return route.continue_()
            blocked.append((request.method, request.resource_type))
            route.abort()

        context.route("**/*", local_reads)
        context.route_web_socket("**/*", lambda ws: blocked.append("websocket"))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        menu = page.locator("button[data-archive-open]")
        run = page.locator("button[data-archive-run]")
        sections = {key: page.locator(f'[data-archive-source="{key}"]') for key in SOURCES}

        def aggregated_only(text):
            self.assertFalse(any(token in text for token in private), "Health results exposed a source detail.")

        def check_totals(key, provider=None, **counts):
            section = sections[key]
            for metric in METRICS:
                expect(section.locator(f'[data-archive-metric="{metric}"]')).to_have_text(str(counts.get(metric, 0)))
            groups = section.locator("[data-archive-provider]").evaluate_all(
                "nodes => nodes.map(node => node.dataset.archiveProvider)")
            self.assertEqual(groups, [provider] if provider else [])

        def scan(recovered):
            previous = sequence if recovered else []
            self.assertEqual(calls, previous)
            with page.expect_request(endpoint + "catalog"):
                run.click()
            for index, key in enumerate(SOURCES):
                section = sections[key]
                expect(section).to_have_attribute("data-state", "checking")
                expect(section).to_have_attribute("aria-busy", "true")
                expect(run).to_be_disabled()
                self.assertEqual(calls, previous + sequence[:index + 1])
                self.assertEqual(len(pending), 1)
                with page.expect_response(endpoint + key) as completed:
                    pending.pop().continue_()
                failed = key == "takes" and not recovered
                self.assertEqual(completed.value.status, 503 if failed else 200)
                aggregated_only(completed.value.text())
                if not failed:
                    self.assertIs(completed.value.json()["allowed"], False)
                expect(section).to_have_attribute("data-state", "error" if failed else "done")
                expect(section).to_have_attribute("aria-busy", "false")
                aggregated_only(section.evaluate("node => node.outerHTML"))
            expect(run).to_be_enabled()
            check_totals("catalog", "other", missing=1)
            check_totals("drafts", "higgsfield", verified=2 if recovered else 1, changed=0 if recovered else 1)
            if recovered:
                check_totals("takes")
            else:
                expect(sections["takes"].locator("[data-archive-metric]")).to_have_count(0)
            self.assertEqual(calls, previous + sequence)
            self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))

        with server(listener):
            page.goto(origin)
            expect(menu).to_have_text("Archive health")
            menu.click()
            expect(run).to_have_text("Check local files")
            for section in sections.values():
                expect(section).to_have_attribute("data-state", "idle")
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="TR", exact=True).click()
            expect(menu).to_have_text("Arşiv durumu")
            expect(run).to_have_text("Yerel dosyaları kontrol et")
            scan(False)
            expect(sections["drafts"].get_by_role("status")).to_have_text("Kontrol gerekli")
            self.assertEqual(snapshot(root), initial)

            # Only the fixture owner repairs the bytes and creates the absent directory.
            damaged.write_bytes(original)
            (root / "takes").mkdir()
            repaired = snapshot(root)
            page.get_by_role("button", name="EN", exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang", "en")
            expect(sections["takes"]).to_have_attribute("data-state", "error")
            check_totals("drafts", "higgsfield", verified=1, changed=1)
            scan(True)
            expect(sections["drafts"].get_by_role("status")).to_have_text("All checked files match")
            expect(sections["takes"].get_by_role("status")).to_have_text("No records")
            self.assertEqual(snapshot(root), repaired)

            # Stop while the catalog request is still held in Chromium.
            with page.expect_request(endpoint + "catalog"):
                run.click()
            expect(sections["catalog"]).to_have_attribute("data-state", "checking")
            page.get_by_role("button", name="Stop", exact=True).click()
            expect(sections["catalog"]).to_have_attribute("data-state", "stopped")
            expect(sections["catalog"].get_by_role("status")).to_have_text("Check stopped")
            expect(run).to_be_enabled()
            pending.pop().abort()
            for key in ("drafts", "takes"):
                expect(sections[key]).to_have_attribute("data-state", "idle")
                expect(sections[key].locator("[data-archive-metric]")).to_have_count(0)
            context.close()

        self.assertEqual(calls, sequence * 2 + sequence[:1])
        self.assertEqual((blocked, errors, pending), ([], [], []))
        self.assertEqual(snapshot(root), repaired)
