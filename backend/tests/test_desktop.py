"""Local fixture only. Every MCP session starts with no messages or stored credentials."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import socket
import subprocess
import time
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import db, local, pilot_scope
from backend.main import app
from backend.tests.test_browser import server

READ = "/api/v1/desktop/context"
SAVE = "/api/v1/desktop/proposals"


def change(view, **options):
    body = dict(request_id=str(uuid4()), context_id=view["context_id"], revision=view["revision"],
                base_version=view["proposal_version"], correction="show_shoes")
    return dict(body, **options)


def headers():
    return {"X-Session-Id": str(uuid4())}


def advance():
    with db.connect() as conn:
        conn.execute("""INSERT INTO applications VALUES
                     ('D01','D01-S04',3,'v3',%s,'private-epoch','GEÇER','Private test note',%s)""",
                     (db.EDITION, sorted(pilot_scope.ACTIVE)))
        conn.execute("UPDATE works SET current_attempt=3 WHERE project_id='D01' AND work_id='D01-S04'")


def snapshot():
    with db.connect() as conn:
        return [conn.execute("SELECT * FROM " + name + " ORDER BY 1,2").fetchall() for name in
                ("applications", "works", "drafts", "mutations", "queue_jobs", "queue_trials")]


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Disposable PostgreSQL required")
class DesktopTests(TestCase):
    def setUp(self):
        self.enterContext(local.temporary_cluster())
        self.enterContext(patch.dict(os.environ, PICTAL_DESKTOP_PROPOSALS="1", PICTAL_DESKTOP_PAUSED="0"))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1", headers=headers()))

    def test_synthetic_projection_never_reads_private_fields_or_grants(self):
        with db.connect() as conn:
            conn.execute("UPDATE applications SET summary='never share me' WHERE project_id='D01'")
        view = self.client.get(READ).json()
        self.assertEqual((view["project"], view["work"], view["shot"], view["revision"]),
                         ("D01", "D01-S04", "PILOT480", "v2"))
        self.assertEqual(view["previous_reviews"], [{"revision": "v1", "result": "revise", "finding": None}])
        self.assertEqual((view["rule_count"], len(view["rules"])), (85, 5))
        self.assertFalse(view["native_inference"] or view["allowed"] or view["paid_fallback"])
        self.assertEqual(view["submissions"], 0)
        self.assertNotIn("never share me", json.dumps(view))
        self.assertEqual(self.client.get(READ + "?project=D02").status_code, 422)
        self.assertEqual(self.client.get(READ, headers={"Origin": "https://example.invalid"}).status_code, 403)
        self.assertEqual(self.client.request("GET", READ, json={"archive": True}).status_code, 422)
        advance()
        result = self.client.get(READ)
        self.assertEqual(result.json()["revision"], "v3")
        for bad in ("private-epoch", "Private test note", "never share me", "release", "http", "demo-D01"):
            self.assertNotIn(bad, result.text)
        with db.connect() as conn:
            conn.execute("UPDATE panel_mapping SET remote_work='other' WHERE work_id='D01-S04'")
        self.assertEqual(self.client.get(READ).status_code, 409)

    def test_deny_writes_when_disabled_paused_or_malformed(self):
        old = snapshot()
        view = self.client.get(READ).json()
        for flag in ("0", "", "yes", "true"):
            with patch.dict(os.environ, PICTAL_DESKTOP_PROPOSALS=flag):
                self.assertFalse(self.client.get(READ).json()["proposals_enabled"])
                self.assertEqual(self.client.post(SAVE, json=change(view)).status_code, 403)
        with patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="1"):
            self.assertEqual(self.client.post(SAVE, json=change(view)).status_code, 403)
            self.assertEqual(self.client.get("/api/rules").status_code, 200)
        for delta in ({"correction": "approve"}, {"prompt": "private"}, {"shot": "other"}, {"provider": "any"},
                      {"base_version": False}, {"request_id": "bad"}, {"owner_approved": True}, {"revision": "v4"}):
            self.assertEqual(self.client.post(SAVE, json=change(view, **delta)).status_code, 422)
        self.assertEqual(self.client.post(SAVE+"?dispatch=1", json=change(view)).status_code, 422)
        self.assertEqual(snapshot(), old)

    def test_concurrent_sessions_serialize_retries_and_conflicting_versions(self):
        before = snapshot()
        view = self.client.get(READ).json()
        request = change(view)
        def send(body):
            return self.client.post(SAVE, json=body, headers=headers())
        with ThreadPoolExecutor(max_workers=4) as pool:
            copies = list(pool.map(send, [request] * 4))
            self.assertTrue(all(r.status_code == 200 and r.json() == copies[0].json() for r in copies))
            self.assertEqual(send(dict(request, correction="hold_line")).status_code, 409)
            current = self.client.get(READ).json()
            self.assertEqual(current["proposal_version"], 1)
            self.assertEqual(send(change(current)).status_code, 409)
            race = list(pool.map(send, [change(current, correction=k) for k in ("right_hand", "lock_wide")]))
            self.assertEqual(sorted(r.status_code for r in race), [200, 409])
        self.assertEqual(send(request).json(), copies[0].json())
        self.assertEqual(snapshot(), before)
        advance()
        self.assertEqual(send(request).status_code, 409)
        revised = self.client.get(READ).json()
        self.assertEqual(send(change(revised, request_id=request["request_id"])).status_code, 409)
        new = change(revised)
        with db.connect() as conn:
            conn.execute("UPDATE applications SET epoch='new-private' WHERE attempt=3")
        self.assertEqual(send(new).status_code, 409)

    def test_mcp_restart_api_restart_revision_and_no_allowance(self):
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        env = dict(os.environ, PICTAL_PORT=str(listener.getsockname()[1]))
        def session(mode="read", data=None):
            with server(listener):
                for _ in range(150):
                    try:
                        with socket.create_connection(listener.getsockname(), timeout=0.1):
                            break
                    except OSError:
                        time.sleep(.02)
                raw = subprocess.run(["node", "clients/desktop-session.mjs", mode], env=env, cwd=db.ROOT,
                                     input=json.dumps(data), capture_output=True, text=True, timeout=20)
                self.assertEqual(raw.returncode, 0, raw.stderr[:400])
                return json.loads(raw.stdout)
        old = snapshot()
        original = session()
        self.assertEqual(original["previous_reviews"][0]["finding"], "missing_gaze_and_exit")
        request = change(original)
        first = session("save", request)
        self.assertEqual(first["status"], "pending")
        self.assertEqual(session("save", request), first)
        recovered = session()
        self.assertEqual(recovered["proposals"], [dict(status="pending", version=1, correction="show_shoes")])
        self.assertEqual(session("paused"), recovered)
        self.assertEqual(snapshot(), old)
        advance()
        current = snapshot()
        self.assertEqual(session("save", request), dict(allowed=False, error="CONFLICT"))
        self.assertEqual(session()["proposals"], [])
        self.assertEqual(snapshot(), current)
        with db.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM desktop_proposals").fetchone()["n"], 1)

    def test_studio_refresh_is_read_only_and_tracks_the_live_revision(self):
        from playwright.sync_api import expect, sync_playwright
        from backend.tests.test_browser import chromium_executable
        listener = self.enterContext(socket.create_server(("127.0.0.1", 0)))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        self.enterContext(server(listener))
        pw = self.enterContext(sync_playwright())
        browser = pw.chromium.launch(executable_path=chromium_executable())
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width": 390, "height": 840}, service_workers="block")
        rejected = []
        def guard(route):
            if route.request.url.startswith(origin + "/") and route.request.method == "GET":
                return route.continue_()
            rejected.append(route.request.method)
            route.abort()
        page.route("**/*", guard)
        page.goto(origin + "/#work=demo-D01-S04")
        view = page.locator("[data-desktop-proposals]")
        expect(view).to_contain_text("No corrections proposed")
        self.assertEqual(self.client.post(SAVE, json=change(self.client.get(READ).json())).status_code, 200)
        view.get_by_role("button").click()
        expect(view).to_contain_text("Keep both shoes")
        self.assertFalse(page.evaluate("document.body.scrollWidth > innerWidth"))
        page.get_by_title("Türkçe").click()
        expect(view).to_contain_text("Her iki ayakkabıyı")
        advance()
        view.get_by_role("button").click()
        expect(view).to_contain_text("PILOT480 · v3")
        expect(view).not_to_contain_text("Her iki ayakkabıyı")
        self.assertEqual(rejected, [])
