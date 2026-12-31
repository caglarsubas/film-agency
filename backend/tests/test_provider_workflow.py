"""Exercise one synthetic shot through three inert adapters and Studio playback."""
from dataclasses import replace
from hashlib import sha256
import os
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from araclar import pilot_results
from araclar.draft_archive import Failure
from backend import db, draft_pilot, local, pilot_queue, result_links
from backend.main import app
from backend.tests.test_pilot_results import deliveries
from backend.tests.test_pilot_videos import make_clip, make_submission


class ProviderWorkflowTests(TestCase):
    videos = "/api/pilot/videos"
    routes = {
        "higgsfield": ("mcp", "generate_video", "jobs_wait", "seedance_2_5", "blue"),
        "brioi": ("rest", "POST /v1/videos", "GET /v1/videos/{}", "happywan", "red"),
        "loopling": ("rest", "POST /v1/video/generations", "GET /v1/video/generations/{}", "kling-4.5", "green"),
    }

    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = self.enterContext(local.temporary_cluster())
        self.enterContext(patch.dict(os.environ, PICTAL_PILOT_SNAPSHOT="0"))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No external transport")))
        make_submission(self.root)
        self.folder = self.root / "pilot" / "videos"
        self.archive = self.root / "projects" / "D01" / "media"
        self.client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Session-Id": str(uuid4())})

    def get(self, endpoint):
        response = self.client.get(endpoint)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(str(self.root), response.text)
        return response.json()

    def states(self, *expected):
        items = self.get(self.videos)["items"]
        self.assertEqual([r["state"] for r in items], list(expected))

    def exchange(self, row, variant, trial, prompt):
        provider = row["provider"]
        kind, send, poll, model, color = self.routes[provider]
        source = make_clip(self.root / (color + ".mp4"), color)
        request, completion, archive = deliveries(row, variant, source)
        transport = Mock(side_effect=[request["response"], completion["response"]])
        envelope = draft_pilot.preview(trial)
        body = dict(prompt=prompt, duration=5, resolution="480p", aspect_ratio="16:9", model=model)
        headers = {"Idempotency-Key": trial.replay_key} if provider == "loopling" else {}
        if provider == "higgsfield":
            body = dict(params=dict(body, use_unlim=True, use_credits=False, continue_usage_limit=False, count=1))
        self.assertEqual(envelope, dict(transport=kind, operation=send, headers=headers, payload=body,
                                        payload_sha256=result_links.digest(body), allowed=False, network=False))
        self.assertEqual(trial.fingerprint, result_links.digest(variant["request"]))
        ack = transport(envelope)
        sent = draft_pilot.observe(trial, ack)
        job = archive["provider_job"]
        self.assertEqual((sent.state, sent.provider_job), ("sent", job))
        self.assertEqual(pilot_results.ingest(dict(request, response=ack)), "pending")

        lookup = draft_pilot.preview_status(sent)
        payload = dict(jobs=[dict(index=0, job_id=job)], timeout_seconds=0) if kind == "mcp" else None
        self.assertEqual(lookup, dict(transport=kind, operation=poll.format(job), payload=payload,
                                      allowed=False, network=False))
        response = transport(lookup)
        finished = draft_pilot.observe(sent, response)
        self.assertEqual((finished.state, finished.provider_job), ("completed", job))
        with self.assertRaises(ValueError):
            draft_pilot.preview(finished)
        self.assertEqual(transport.call_count, 2)
        return dict(completion, response=response), archive, source

    def check_playback(self, item, row, variant, submission, archive, other):
        provider = row["provider"]
        path = self.archive / archive["sha256"] / "source.mp4"
        clip = path.read_bytes()
        self.assertEqual(sha256(clip).hexdigest(), archive["sha256"])
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        external = result_links.job_key(provider, archive["account_alias"], archive["provider_job"])
        binding = result_links.request(self.folder, submission, variant)
        self.assertEqual(binding, result_links.binding(submission, variant, row["job_id"], row["trial_id"], external))
        self.assertEqual(result_links.evidence(self.folder, submission, variant),
                         dict(binding=result_links.digest(binding), output_ref=archive["output_ref"],
                              bytes=len(clip), sha256=archive["sha256"]))
        self.assertEqual((item["provider"], item["model"], item["take"]), (provider, row["model"], row["take"]))
        media = item["media"]
        self.assertEqual((media["width"], media["height"], media["fps"], media["frames"]), (854, 480, 12, 60))
        self.assertEqual(media["link"], dict(source="offline_result", request_sha256=row["request_sha256"],
                                             prompt_sha256=sha256(submission["prompt"].encode()).hexdigest()))
        url = f"{self.videos}/{provider}/{media['key']}"
        self.assertEqual(self.client.get(url).content, clip)
        part = self.client.get(url, headers={"Range": "bytes=40-80"})
        self.assertEqual((part.status_code, part.content), (206, clip[40:81]))
        self.assertEqual(part.headers["content-range"], f"bytes 40-80/{len(clip)}")
        self.assertEqual(self.client.get(f"{self.videos}/{other}/{media['key']}").status_code, 404)

    def test_one_shot_three_adapters_out_of_order_and_replay(self):
        pilot = self.get("/api/routes?view=draft")
        submission = self.get("/api/pilot/submission")
        self.assertEqual(pilot["prompt"], submission["prompt"])
        self.assertEqual((pilot["allowed"], pilot["network"], pilot["max_live_spend_usd"]), (False, False, "0"))
        self.states("empty", "empty", "empty")
        with db.connect() as conn:
            comparison = pilot_queue.rehearse_pilot(conn, pilot)
            rows = comparison["trials"]
            trials = [pilot_queue.recorded_trial(conn, r["trial_id"]) for r in rows]
        self.assertEqual([r["provider"] for r in rows], list(self.routes))
        self.assertEqual(len({replace(t.job.scope, take="GROUP") for t in trials}), 1)
        self.assertEqual(len({t.job.scope.take for t in trials}), 3)
        events = [self.exchange(row, variant, trial, pilot["prompt"])
                  for row, variant, trial in zip(rows, pilot["variants"], trials, strict=True)]
        self.states("pending", "pending", "pending")

        # Reject both swapped bytes and an unrelated completion before publishing anything.
        first, second, last = events
        with self.assertRaisesRegex(Failure, "^mismatch$"):
            pilot_results.accept_file(first[0], first[1], second[2])
        with self.assertRaisesRegex(Failure, "^output$"):
            pilot_results.accept_file(first[0], second[1], second[2])
        self.assertFalse(list(self.archive.glob("*/source.mp4")))
        self.states("pending", "pending", "pending")

        # Arrival order must not dictate the take or allow one clip to fill two slots.
        self.assertEqual(pilot_results.accept_file(*last), "linked")
        self.states("pending", "pending", "ready")
        duplicate = dict(first[1], sha256=last[1]["sha256"], bytes=last[1]["bytes"])
        with self.assertRaisesRegex(Failure, "^duplicate$"):
            pilot_results.accept_file(first[0], duplicate, last[2])
        self.states("pending", "pending", "ready")
        for delivery in (first, second):
            self.assertEqual(pilot_results.accept_file(*delivery), "linked")
        self.states("ready", "ready", "ready")
        gallery = self.get(self.videos)

        # A second valid MP4 for a completed job cannot replace the accepted output.
        replacement = make_clip(self.root / "white.mp4", "white")
        changed = dict(first[1], sha256=sha256(replacement.read_bytes()).hexdigest(), bytes=replacement.stat().st_size)
        with self.assertRaisesRegex(Failure, "^conflict$"):
            pilot_results.accept_file(first[0], changed, replacement)
        for delivery in events:
            self.assertEqual(pilot_results.accept_file(*delivery), "verified")
            delivery[2].unlink()
        self.assertEqual(len(list(self.archive.glob("*/source.mp4"))), 3)
        self.assertEqual(self.get(self.videos), gallery)
        self.assertEqual((gallery["pilot_id"], gallery["plan"], gallery["revision"], gallery["work"]),
                         (pilot["pilot_id"], comparison["plan"], "v2", "demo-D01-S04"))
        for i, item in enumerate(gallery["items"]):
            archive = events[i][1]
            for private in (archive["provider_job"], archive["sha256"], "private-value", "https://"):
                self.assertNotIn(private, str(gallery))
            self.check_playback(item, rows[i], pilot["variants"][i], submission, archive, rows[i - 1]["provider"])

        with db.connect() as conn:
            self.assertEqual(pilot_queue.rehearse_pilot(conn, pilot), comparison)
            counts = conn.execute("""SELECT count(*) AS n FROM queue_trials WHERE state='dry_run'
                AND actual_usd IS NULL AND provider_job IS NULL AND preflight_id IS NULL""").fetchone()
            self.assertEqual(counts["n"], 3)
            self.assertIsNone(conn.execute("SELECT 1 FROM output_receipts").fetchone())
