"""Synthetic review state only. No network, account, audio, image or video service."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
import json
import os
import subprocess
import sys
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import db, local, native_review
from backend.main import app
from backend.tests.test_desktop import READ, SAVE, advance, change, headers, snapshot


URL = "/api/v1/desktop/review"
CATALOG = dict(op="sync", catalog_checked_at="2026-01-02T10:20:30.123Z", weekly_limit_pct=10,
               models=[dict(slug="test-a", display_name="Fixture A"), dict(slug="test-b", display_name="Fixture B")])


def run(raw, args=()):
    out = StringIO()
    code = native_review.main(args, BytesIO(raw), out)
    return code, json.loads(out.getvalue())


def invoke(body):
    return run(json.dumps(body).encode())


def command(**data):
    status, reply = invoke(data)
    if status:
        raise AssertionError("Failed local command")
    return reply


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Isolated PostgreSQL required")
class NativeReviewTests(TestCase):
    def setUp(self):
        self.enterContext(local.temporary_cluster())
        self.enterContext(patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="0", PICTAL_DESKTOP_PROPOSALS="0"))
        self.http = self.enterContext(TestClient(app, base_url="http://127.0.0.1", headers=headers()))

    def request(self):
        ctx = self.http.get(READ).json()
        return dict(context_id=ctx["context_id"], revision=ctx["revision"], base_version=ctx["proposal_version"],
                    catalog_checked_at=CATALOG["catalog_checked_at"], request_id=str(uuid4()),
                    model="test-a", focus="motion")

    def reject(self, **data):
        self.assertEqual(invoke(data), (1, {"ok": False}))

    def test_catalog_and_strict_stdin_with_no_leak(self):
        view = self.http.get(URL).json()
        self.assertIsNone(view["catalog_checked_at"])
        self.assertIsNone(view["weekly_limit_pct"])
        self.assertEqual(view["models"], [])
        self.assertEqual(view["mode"], "unavailable")
        self.assertIsNone(view["latest"])
        self.assertEqual(self.http.post(URL, json=self.request()).status_code, 409)
        for delta in ({"op": "approve"}, {"weekly_limit_pct": True}, {"weekly_limit_pct": 10.0},
                      {"weekly_limit_pct": 100}, {"models": []}, {"models": CATALOG["models"] * 2},
                      {"models": [dict(slug="bad/text", display_name="No")]},
                      {"models": [dict(slug="test", display_name="No\ntext")]},
                      {"models": [dict(slug="test", display_name="Demo", extra="hidden")]},
                      {"catalog_checked_at": "9999-01-01T00:00:00Z"}, {"catalog_checked_at": "invalid"},
                      {"token": "sensitive"}, {"plan": "private"}):
            self.reject(**dict(CATALOG, **delta))
        raw = json.dumps(CATALOG).encode()
        for data, args in ((raw, ["--extra"]), (raw * 2, []), (raw + b" "*65536, []),
                           (b'{"op":"other",' + raw[1:], []), (b'\xff', [])):
            self.assertEqual(run(data, args), (1, {"ok": False}))
        self.assertEqual(command(**CATALOG), {"ok": True})
        self.assertEqual(command(**CATALOG), {"ok": True})
        self.reject(**dict(CATALOG, models=CATALOG["models"][::-1]))
        self.reject(**dict(CATALOG, catalog_checked_at="2025-01-01T00:00:00Z"))
        view = self.http.get(URL).json()
        self.assertEqual(view["mode"], "offline")
        self.assertEqual(view["models"], CATALOG["models"])
        self.assertEqual(view["weekly_limit_pct"], 10)
        self.assertEqual(view["catalog_checked_at"], CATALOG["catalog_checked_at"])

    def test_no_worker_http_no_arbitrary_inputs_or_dispatch(self):
        command(**CATALOG)
        old = snapshot()
        job = self.request()
        self.assertEqual(self.http.get(URL + "?project=other").status_code, 422)
        self.assertEqual(self.http.request("GET", URL, json=job).status_code, 422)
        self.assertEqual(self.http.post(URL, json=job, headers={"Origin": "https://example.invalid"}).status_code, 403)
        with TestClient(app, base_url="http://localhost") as anon:
            self.assertEqual(anon.get(URL).status_code, 422)
            self.assertEqual(anon.post(URL, json=job).status_code, 422)
        for path in ("/sync", "/claim", "/finish", "/inspect"):
            self.assertIn(self.http.post(URL + path, json=job).status_code, (404, 405))
        for delta in ({"model": "not-listed"}, {"focus": "anything"}, {"base_version": True},
                      {"base_version": 1}, {"revision": "v3"}, {"catalog_checked_at": "2026-01-02T10:20:30Z"}, {"context_id": "1"*64}, {"request_id": "invalid"},
                      {"prompt": "private"}, {"allowed": True}, {"source": "subscription"},
                      {"native_inference": True}, {"provider": "video"}, {"correction": "hold_line"}):
            self.assertIn(self.http.post(URL, json=dict(job, **delta)).status_code, (409, 422))
        self.assertEqual(self.http.post(URL+"?claim=1", json=job).status_code, 422)
        self.assertIsNone(self.http.get(URL).json()["latest"])
        self.assertEqual(snapshot(), old)

    def test_v3_route_and_mac_roundtrip_without_approval_or_public_lease(self):
        advance()
        before = snapshot()
        context = self.http.get(READ).json()

        def worker(**data):
            completed = subprocess.run([sys.executable, "-B", "-m", "backend.native_review"], input=json.dumps(data),
                                       cwd=db.ROOT, text=True, capture_output=True, timeout=15, check=True)
            self.assertFalse(completed.stderr)
            return json.loads(completed.stdout)

        self.assertEqual(worker(**CATALOG), {"ok": True})
        job = self.request()
        self.assertEqual(job["revision"], "v3")
        rid = job["request_id"]
        prepared = self.http.post(URL, json=job).json()["latest"]
        self.assertEqual(prepared, dict(request_id=rid, model="test-a", focus="motion", status="prepared",
                                        source=None, correction=None))
        inspected = worker(op="inspect", request_id=rid)
        self.assertEqual(inspected, dict(job, catalog_checked_at=CATALOG["catalog_checked_at"], status="prepared"))
        claim = worker(op="claim", request_id=rid, source="simulation")
        lease = claim.pop("lease")
        self.assertEqual(claim.pop("sample"), "ferry_direction")
        self.assertEqual(claim, dict(inspected, status="running"))
        self.assertNotIn(lease, self.http.get(URL).text)
        self.assertNotIn("lease", self.http.get(URL).text)
        self.assertNotIn("lease", command(op="inspect", request_id=rid))
        done = dict(op="finish", request_id=rid, lease=lease, correction="ferry_direction")
        self.reject(**dict(done, lease=str(uuid4())))
        self.reject(**dict(done, correction="approve"))
        self.reject(**dict(done, source="subscription"))
        self.assertEqual(worker(**done), dict(ok=True, status="pending"))
        self.assertEqual(command(**done), dict(ok=True, status="pending"))
        self.reject(**dict(done, correction=None))
        self.reject(**dict(done, correction="lock_wide"))
        self.reject(op="claim", request_id=rid, source="simulation")
        self.assertEqual(self.http.post(URL+"/cancel", json={"request_id": rid}).status_code, 409)
        db.initialize()
        final = self.http.get(URL).json()
        self.assertEqual(final["latest"], dict(prepared, source="simulation", correction="ferry_direction",
                                               status="pending"))
        self.assertEqual(self.http.get(READ).json(), context)
        self.assertEqual(snapshot(), before)

    def test_concurrency_idempotence_cancel_and_stop_after_claim(self):
        command(**CATALOG)
        job = self.request()
        rid = job["request_id"]
        cancel = {"request_id": rid}
        with ThreadPoolExecutor(max_workers=4) as threads:
            copies = list(threads.map(lambda b: self.http.post(URL, json=b, headers=headers()), [job]*4))
            self.assertTrue(all(r.status_code == 200 and r.json() == copies[0].json() for r in copies))
            for changes in ({"request_id": str(uuid4())}, {"focus": "framing"}, {"model": "test-b"}):
                self.assertEqual(self.http.post(URL, json=dict(job, **changes)).status_code, 409)
            self.assertEqual(self.http.post(URL+"/cancel", json=cancel).json()["latest"]["status"], "cancelled")
            self.assertEqual(self.http.post(URL+"/cancel", json=cancel).status_code, 200)
            self.reject(op="claim", request_id=rid, source="subscription")
            self.assertEqual(self.http.post(URL, json=job).json()["latest"]["status"], "cancelled")
            job = self.request()
            rid = job["request_id"]
            self.assertEqual(self.http.post(URL, json=job).status_code, 200)
            claim = dict(op="claim", request_id=rid, source="subscription")
            results = list(threads.map(invoke, [claim]*4))
            self.assertEqual(sorted(code for code,_ in results), [0, 1, 1, 1])
            lease, = [reply["lease"] for code,reply in results if not code]
            self.assertEqual(self.http.post(URL+"/cancel", json={"request_id": rid}).status_code, 409)
            self.assertEqual(command(op="finish", request_id=rid, lease=lease, correction=None),
                             dict(ok=True, status="blocked"))
            self.reject(**claim)
            self.assertEqual(self.http.get(URL).json()["latest"]["status"], "blocked")
        with db.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM native_reviews").fetchone()["n"], 2)

    def test_stale_context_proposal_version_and_catalog_fail_closed(self):
        command(**CATALOG)
        for reason in ("revision", "proposal", "catalog"):
            job = self.request()
            rid = job["request_id"]
            self.assertEqual(self.http.post(URL, json=job).status_code, 200)
            claim = command(op="claim", request_id=rid, source="simulation")
            if reason == "revision":
                advance()
            elif reason == "proposal":
                ctx = self.http.get(READ).json()
                with patch.dict(os.environ, PICTAL_DESKTOP_PROPOSALS="1"):
                    self.assertEqual(self.http.post(SAVE, json=change(ctx)).status_code, 200)
            else:
                command(**dict(CATALOG, catalog_checked_at="2026-01-02T11:22:33.123Z"))
            self.assertIsNone(self.http.get(URL).json()["latest"])
            self.assertEqual(self.http.post(URL, json=job).status_code, 409)
            self.reject(op="inspect", request_id=rid)
            self.reject(op="claim", request_id=rid, source="simulation")
            self.reject(op="finish", request_id=rid, lease=claim["lease"], correction="lock_wide")

    def test_simulation_is_fixed_local_and_cannot_claim_twice(self):
        command(**CATALOG)
        before = snapshot()
        for focus, expected in (("framing", "show_shoes"), ("continuity", "right_hand"), ("motion", "ferry_direction")):
            job = dict(self.request(), focus=focus)
            self.assertEqual(self.http.post(URL, json=job).status_code, 200)
            item = dict(request_id=job["request_id"])
            path = URL + "/simulate"
            for extra in (dict(source="subscription"), dict(correction="hold_line"), dict(model="test-a")):
                self.assertEqual(self.http.post(path, json=dict(item, **extra)).status_code, 422)
            with patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="1"):
                self.assertEqual(self.http.post(path, json=item).status_code, 409)
            with ThreadPoolExecutor(max_workers=2) as workers:
                replies = list(workers.map(lambda _: self.http.post(path, json=item), range(2)))
            self.assertEqual(sorted(r.status_code for r in replies), [200, 409])
            reply = next(r for r in replies if r.status_code == 200)
            self.assertNotIn("lease", reply.text)
            self.assertEqual(reply.json()["latest"], dict(**item, model="test-a", focus=focus,
                             status="pending", source="simulation", correction=expected))
            self.reject(op="claim", source="subscription", **item)
        self.assertEqual(snapshot(), before)

    def test_pause_is_a_stop_not_a_retry_signal(self):
        command(**CATALOG)
        job = self.request()
        rid = job["request_id"]
        with patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="1"):
            self.assertEqual(self.http.get(URL).json()["mode"], "unavailable")
            self.assertEqual(self.http.post(URL, json=job).status_code, 409)
        self.assertEqual(self.http.post(URL, json=job).status_code, 200)
        with patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="1"):
            self.reject(op="claim", request_id=rid, source="subscription")
        lease = command(op="claim", request_id=rid, source="simulation")["lease"]
        with patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="1"):
            self.reject(op="finish", request_id=rid, lease=lease, correction="lock_wide")
            command(op="finish", request_id=rid, lease=lease, correction=None)
        self.assertEqual(self.http.get(URL).json()["latest"]["status"], "blocked")
