"""Exercise the real workspace, with the provider boundary closed."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from threading import Barrier
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4
import os

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from backend import db, panel, queue_service
from backend.main import app
from m3 import contract

A = "/api/projects/D01/works/D01-S04"
B = "/api/projects/D02/works/D02-S04"
NEIGHBOUR = "/api/projects/D01/works/D01-S06"
WRONG = "/api/projects/D02/works/D01-S04"
ORIGIN = "http://127.0.0.1"


def payload(**kwargs):
    return {"request_id": str(uuid4()), "attempt": 2, **kwargs}


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "İzole PostgreSQL gerekir.")
class WorkspaceTests(TestCase):
    def setUp(self):
        self.headers = {"X-Session-Id": str(uuid4())}
        self.client = self.enterContext(TestClient(app, base_url=ORIGIN, headers=self.headers))

    def test_history_and_all_rules(self):
        projects = self.client.get("/api/projects").json()
        self.assertEqual([len(p["works"]) for p in projects], [2, 1])
        scenes = [p["works"][0] for p in projects]
        self.assertEqual([s["scene"] for s in scenes], ["S04", "S04"])
        self.assertNotEqual(scenes[0]["work_id"], scenes[1]["work_id"])
        rules = self.client.get("/api/rules").json()
        self.assertEqual(len({r["id"] for r in rules}), 85)
        info = self.client.get(A).json()
        self.assertEqual([a["attempt"] for a in info["applications"]], [2, 1])
        latest = info["applications"][0]
        self.assertEqual(latest["result"], "GEÇER")
        self.assertEqual(latest["edition"], db.EDITION)
        self.assertTrue({r["id"] for r in rules if r["when"] == "*"} <= set(latest["active"]))
        self.assertFalse(info["panel"]["allowed"])

    def test_panel_scenarios_and_no_permission_paths(self):
        for state in panel.MESSAGES:
            data = self.client.get(A, params={"scenario": state}).json()["panel"]
            self.assertEqual(data["state"], state)
            self.assertIs(data["allowed"], False)
        self.assertEqual(self.client.get(A + "?scenario=approved").status_code, 422)
        self.assertFalse(self.client.get(A + "/permission?attempt=2").json()["allowed"])
        self.assertEqual(self.client.get(A + "/permission?attempt=1").status_code, 409)
        with db.connect() as conn:
            scope = db.scope_for(conn, "D01", "D01-S04", 2)
        source = Mock()
        fake = dict(asdict(scope), namespace="film-agency", allowed=True, approved=True)
        for changes, state in [({}, "normal"), ({"episode": "E07"}, "wrong_work"),
                               ({"epoch": "other"}, "stale"), ({"edition": None}, "missing")]:
            source.read.return_value = dict(fake, **changes)
            answer = panel.evaluate(scope, source)
            self.assertEqual(answer["state"], state)
            self.assertFalse(answer["allowed"])

    def test_wrong_project_and_attempt(self):
        for suffix in ("", "/permission?attempt=2", f"/outputs/{uuid4()}?attempt=2"):
            self.assertEqual(self.client.get(WRONG + suffix).status_code, 404)
        for method, path, body in [
            ("PUT", "/draft", payload(version=0, text="a")),
            ("POST", "/questions", payload(text="a")),
            ("POST", "/simulate", payload(model="HappyWan", height=480, mode="standard"))
        ]:
            self.assertEqual(self.client.request(method, WRONG + path, json=body).status_code, 404)
            self.assertEqual(self.client.request(method, A + path, json=dict(body, attempt=1)).status_code, 409)

    def test_scoped_output_projection(self):
        with db.connect() as conn:
            scope = db.scope_for(conn, "D01", "D01-S04", 2, take=str(uuid4()))
            route = contract.choose("Kling 4.5", 480, "text_or_frames")
            trial = queue_service.simulate_route(conn, scope, route, str(uuid4()))["trial_id"]
            queue_service.claim(conn, scope, trial, str(uuid4()))
            ref = str(uuid4())
            queue_service.record_event(conn, scope, trial, "sent", ref)
            queue_service.record_event(conn, scope, trial, "completed", ref, actual="0.15")
            data = dict(sha="a" * 64, trial=trial, quality="not_reviewed", actual_usd="0.15")
            conn.execute("INSERT INTO output_receipts VALUES (%s,%s,%s)", (trial, data["sha"], Jsonb(data)))
        path = f"/outputs/{trial}?attempt=2"
        self.assertEqual(self.client.get(A + path).json(),
                         dict(sha=data["sha"], quality=data["quality"], allowed=False))
        for other in (B, NEIGHBOUR, WRONG):
            self.assertEqual(self.client.get(other + path).status_code, 404)

    def test_replays_and_session_isolation(self):
        request = payload(text="Yolcu nerede?")
        saved = self.client.post(A + "/questions", json=request)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.client.post(A + "/questions", json=request).json(), saved.json())
        self.assertEqual(self.client.post(B + "/questions", json=request).status_code, 409)
        first = payload(text="Yolcu", version=0)
        for _ in range(2):
            self.assertEqual(self.client.put(A + "/draft", json=first).json(), dict(version=1, text="Yolcu"))
        other = {"X-Session-Id": str(uuid4())}
        for data in (self.client.get(B).json(), self.client.get(NEIGHBOUR).json(),
                     self.client.get(A, headers=other).json()):
            self.assertEqual(data["questions"], [])
            self.assertEqual(data["draft"], {"version": 0, "text": ""})
        self.assertEqual(self.client.get(A).json()["questions"], [saved.json()])
        changed = dict(first, text="Değiştirildi")
        self.assertEqual(self.client.put(A + "/draft", json=changed).status_code, 409)

    def test_simultaneous_revisions_and_identical_retries(self):
        def race(changes):
            barrier = Barrier(2, timeout=5)

            def writer(change):
                with TestClient(app, base_url=ORIGIN, headers=self.headers) as client:
                    barrier.wait()
                    return client.put(A + "/draft", json=change).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(writer, changes))

        self.assertEqual(race([payload(text="A", version=0)] * 2), [200, 200])
        self.assertEqual(race([payload(text=t, version=1) for t in ("B", "C")]), [200, 409])
        self.assertEqual(self.client.get(A).json()["draft"]["version"], 2)
        self.assertEqual(self.client.get(NEIGHBOUR).json()["draft"]["version"], 0)

    def test_routes_are_local_and_idempotent(self):
        routes = self.client.get("/api/routes").json()
        self.assertEqual(len(routes), 8)
        with patch("socket.socket.connect", side_effect=AssertionError("Ağ erişimi")) as outbound:
            for route in routes:
                self.assertFalse(route["allowed"])
                args = payload(**{k: route[k] for k in ("model", "mode", "height")})
                reply = self.client.post(A + "/simulate", json=args)
                if route["origin"] != "M3":
                    self.assertEqual(reply.status_code, 409)
                    continue
                self.assertEqual(reply.status_code, 200)
                trial = reply.json()
                self.assertEqual(trial["state"], "dry_run")
                self.assertFalse(trial["allowed"])
                self.assertEqual(self.client.post(A + "/simulate", json=args).json(), trial)
                self.assertEqual(self.client.post(B + "/simulate", json=args).status_code, 409)
            outbound.assert_not_called()
        for action in ("submit", "approve", "produce", "dispatch", "claim", "upload"):
            self.assertIn(self.client.post(A + "/" + action).status_code, (404, 405))

    def test_local_only_and_invalid_inputs(self):
        self.assertEqual(self.client.get(A, headers={"Host": "outside.invalid"}).status_code, 400)
        self.assertEqual(self.client.get(A, headers={"Origin": "http://outside.invalid"}).status_code, 403)
        self.assertEqual(self.client.get(A, headers={"X-Session-Id": "bad"}).status_code, 422)
        for data in (payload(text="   "), payload(text="\0"), payload(text="a" * 1001),
                     payload(text="a", allowed=True), payload(text="a", attempt_number=2)):
            self.assertEqual(self.client.post(A + "/questions", json=data).status_code, 422)
        self.assertIn(self.client.get("/ozel/envanter.json").status_code, (404, 405))
