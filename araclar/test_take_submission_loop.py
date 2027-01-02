"""Exercise the host worker with real PostgreSQL, video and review, fake MCP and HTTPS only."""
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import draft_archive
from araclar.submission_transport import Transports
from araclar.submission_worker import Worker
from araclar.test_take_submission_gate import panel_fixture
from araclar.test_take_submission_review import make_fixture
from backend import db, draft_pilot, local, pilot_queue, submission_queue as ledger
from backend.tests.test_submission_queue import approval


class Exchange:
    """In-memory provider for one exact shape. No socket or account client."""

    def __init__(self, request, video):
        self.request = request
        self.provider = request.provider
        self.model = request.target[3]
        self.job = {"higgsfield": "video_", "brioi": "task_", "loopling": "vgen_"}[self.provider] + request.request_id
        self.video = video
        self.calls = []
        self.replay = None

    def mcp(self, account, tool, args):
        assert self.provider == "higgsfield" and account == self.request.account
        self.calls.append(tool)
        if tool == "generate_video":
            assert draft_pilot.request_bytes(args) == self.request.payload
            return dict(results=[dict(id=self.job, type="video", model=self.model, status="queued")])
        assert tool == "jobs_wait" and args["jobs"] == [dict(index=0, job_id=self.job)]
        url = f"https://{draft_archive.HOST}/jobs/{self.job}.mp4"
        return dict(jobs=[dict(index=0, job_id=self.job, model=self.model, status="completed", result_url=url)])

    def https(self, host, *, timeout):
        conn = Mock()
        conn.getresponse.side_effect = lambda: self.respond(host, *conn.request.call_args.args,
                                                            **conn.request.call_args.kwargs)
        return conn

    def respond(self, host, method, path, *, headers, body=None):
        self.calls.append(method)
        if path.endswith("/content") or ".mp4" in path:
            assert method == "GET" and self.job in path
            assert ("Authorization" in headers) == (self.provider == "brioi")
            mime, data = "video/mp4", self.video.read_bytes()
        else:
            brioi = self.provider == "brioi"
            assert host == ("vip.brioi.com" if brioi else "loopling.ai")
            base = "/v1/videos" if brioi else "/v1/video/generations"
            reply = dict(id=self.job, model=self.model, status="queued")
            if method == "POST":
                self.replay = headers.get("Idempotency-Key")
                assert path == base and body == self.request.payload
            else:
                assert method == "GET" and path == base + "/" + self.job
                if brioi:
                    reply.update(status="completed", metadata=dict(url=f"https://{host}{path}/content"))
                else:
                    url = f"https://media.loopling.ai/{self.job}.mp4?sig=fixture"
                    reply.update(status="succeeded", video=dict(url=url))
            mime, data = "application/json", json.dumps(reply).encode()
        response = Mock(status=200)
        response.getheader.side_effect = {"Content-Type": mime, "Content-Length": str(len(data))}.get
        response.read.side_effect = BytesIO(data).read
        return response


class SubmissionLoop(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch("araclar.loopling_dispatch.pilot_limit", return_value=Decimal("0.20")))
        cls.network = cls.enterClassContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        cls.root = cls.enterClassContext(local.temporary_cluster())
        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            conn.execute("""UPDATE applications SET epoch='isolated-worker-test'
                            WHERE project_id='D01' AND work_id='D01-S04' AND attempt=2""")
            cls.scope = db.scope_for(conn, "D01", "D01-S04", 2, plan="CORRECTION480")

    def run_take(self, request, variant, rejected, expected):
        path = self.root / (request.scope.take + ".mp4")
        sha = make_fixture(path, corrected=bool(request.parent) and expected != "duplicate", variant=variant)
        exchange = Exchange(request, path)
        _, quote, grant = approval(request)
        remote = replace(request.scope, work=request.remote_work)
        panel = Mock(side_effect=panel_fixture(remote))
        decision = Mock(return_value=rejected)
        costs = Mock(return_value=None)
        bindings = dict(panel_call=panel, quote=lambda intent: quote, director=decision, settlement=costs,
                        transports=Transports(rest_key=lambda *_: "fixture", mcp_call=exchange.mcp, https=exchange.https))
        worker = Worker(**bindings)
        with self.assertRaises(ValueError):
            worker.step(request)
        panel.assert_not_called()
        self.assertEqual(exchange.calls, [])
        decision.return_value = grant
        ack = worker.step(request)
        self.assertEqual(ack["state"], "sent")
        self.assertEqual(ack["action"], "poll")
        self.assertEqual(exchange.replay, ack["trial_id"] if request.provider == "loopling" else None)
        self.assertEqual(panel.call_count, 3)
        self.assertEqual(panel.call_args_list[1].args[1]["fingerprint"], request.fingerprint)
        # Cross a process boundary and repeat submit without a second authorization or send.
        worker = Worker(**bindings)
        self.assertEqual(worker.submit(request), ack)
        self.assertEqual(len(exchange.calls), 1)
        pending = worker.step(request)
        self.assertEqual((pending["state"], pending["action"], pending["actual_usd"]),
                         ("completed", "reconcile", None))
        with self.assertRaises(ValueError):
            worker.review(request)
        path.unlink()
        archived = self.root / "projects" / request.scope.project / "media" / sha / "source.mp4"
        self.assertEqual(draft_archive.fingerprint(archived)["sha256"], sha)
        costs.return_value = ledger.Settlement(request.identity, exchange.job, quote.usd)
        result = worker.step(request)
        if expected == "duplicate":
            self.assertEqual(result["action"], "inspect")
            self.assertEqual(result["reason"], "duplicate_media")
            self.assertTrue(result["requires_director"])
            self.assertFalse(result["allowed"])
            self.assertNotIn("review", result)
            with db.connect() as conn:
                self.assertIsNone(conn.execute("SELECT 1 FROM output_receipts WHERE trial_id=%s",
                                               (result["trial_id"],)).fetchone())
                self.assertIsNone(ledger.locked(conn, request)["proposal_sha"])
            return
        self.assertEqual(result["action"], expected)
        self.assertFalse(result["allowed"] or result["auto_retry"])
        report = result["review"]
        self.assertTrue(report["requires_director"] and result["requires_director"])
        self.assertFalse(report["allowed"])
        self.assertEqual(report["sha256"], sha)
        self.assertEqual(report["media"]["frames"], 120)
        self.assertEqual(exchange.calls, ["generate_video", "jobs_wait", "GET"]
                         if request.provider == "higgsfield" else ["POST", "GET", "GET"])
        return worker, grant, result

    def test_identical_media_cannot_count_as_a_second_provider_or_a_fix(self):
        scope = replace(self.scope, plan="REPEAT", take="T20")
        request = ledger.prepare(scope, "brioi", "example", draft_pilot.PROMPT, request_id=str(uuid4()))
        worker, _, _ = self.run_take(request, 5, None, "revise")
        duplicate = ledger.prepare(replace(scope, take="T21"), "loopling", "example",
                                   draft_pilot.PROMPT, request_id=str(uuid4()))
        self.run_take(duplicate, 5, None, "duplicate")
        revised = worker.correction(request, take="T22", request_id=str(uuid4()))
        self.run_take(revised, 5, None, "duplicate")
        self.network.assert_not_called()

    def test_three_routes_first_review_corrected_review_and_stop(self):
        for n, (provider, *_) in enumerate(draft_pilot.TARGETS, 1):
            with self.subTest(provider=provider):
                request = ledger.prepare(replace(self.scope, take=f"T0{n}"), provider, "example",
                                         draft_pilot.PROMPT, request_id=str(uuid4()))
                worker, grant, initial = self.run_take(request, n, None, "revise")
                revised = worker.correction(request, take=f"T0{n+3}", request_id=str(uuid4()))
                self.assertEqual(revised.prompt, initial["review"]["correction"])
                self.assertNotEqual(request.fingerprint, revised.fingerprint)
                self.assertEqual(revised.parent, initial["trial_id"])
                second, _, final = self.run_take(revised, n, grant, "director")
                self.assertIsNone(final["review"]["correction"])
                self.assertNotEqual(initial["review"]["sha256"], final["review"]["sha256"])
                with self.assertRaisesRegex(ValueError, "No corrective proposal"):
                    second.correction(revised, take="T10", request_id=str(uuid4()))
        self.network.assert_not_called()
        with db.connect() as conn:
            rows = conn.execute("""SELECT t.*, r.receipt, s.sha FROM queue_trials t JOIN submission_media s
                    USING(trial_id) JOIN output_receipts r USING(trial_id) JOIN queue_jobs j USING(job_id)
                    WHERE intent_sha IS NOT NULL AND j.plan=%s""", (self.scope.plan,)).fetchall()
            self.assertEqual(len(rows), 6)
            for key in ("preflight_id", "sha", "provider_job", "request_id", "director_request"):
                self.assertEqual(len({row[key] for row in rows}), 6, key)
            self.assertEqual(sum(bool(row["correction_of"]) for row in rows), 3)
            for row in rows:
                self.assertEqual(row["receipt"]["sha"], row["sha"])
                self.assertEqual(row["receipt"]["quality"], "director_required")
                self.assertFalse(row["receipt"]["allowed"])
                self.assertNotIn(draft_pilot.PROMPT, str(row))
                self.assertNotIn("sig=fixture", str(row))
