"""Offline payload construction and provider result handling."""
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from backend import draft_pilot as d
from m3 import contract as m


class PilotRequestTests(TestCase):
    def test_same_text_distinct_requests_no_io(self):
        with patch("socket.socket.connect", side_effect=AssertionError("network")), \
                patch("backend.db.connect", side_effect=AssertionError("database")):
            a = d.build_pilot()
            b = d.build_pilot()
        self.assertEqual(a, b)
        self.assertFalse(a["allowed"] or a["network"] or a["auto_fallback"] or a["auto_retry"])
        self.assertEqual(a["max_live_spend_usd"], "0")
        self.assertIsNone(a["live_estimate_usd"])
        self.assertEqual(a.pop("pilot_id"), sha256(d.request_bytes(a)).hexdigest())
        self.assertEqual([v["take"] for v in a["variants"]], [1, 2, 3])
        self.assertEqual(len({v["request_sha256"] for v in a["variants"]}), 3)
        for v in a["variants"]:
            r = v["request"]
            self.assertEqual(v["request_sha256"], sha256(d.request_bytes(r)).hexdigest())
            self.assertEqual(v["payload_sha256"], sha256(d.request_bytes(r["payload"])).hexdigest())
            self.assertIsNone(v["live_estimate_usd"])
            self.assertFalse(v["allowed"])
            self.assertEqual(v["quote_version"], "fixture-text-v1")
            self.assertEqual(v["reference_kind"], "text")
            p = r["payload"]
            if v["provider"] == "higgsfield":
                self.assertEqual((r["transport"], r["operation"]), ("mcp", "generate_video"))
                p = p["params"]
                self.assertIs(p["use_unlim"], True)
                self.assertIs(p["use_credits"], False)
                self.assertIs(p["continue_usage_limit"], False)
                self.assertEqual(p["count"], 1)
                self.assertEqual(v["estimate"], "0")
            else:
                self.assertEqual(v["estimate"], "0.05")
            self.assertNotIn("medias", p)
            self.assertEqual((p["prompt"], p["aspect_ratio"], p["resolution"], p["duration"]),
                             (a["prompt"], "16:9", "480p", 5))

    def test_configuration_drift_blocks_the_whole_pilot(self):
        for key in ["network", "auto_top_up", "auto_fallback", "production"]:
            with patch.dict(m.POLICY, {key: True}), self.assertRaises(ValueError):
                d.build_pilot()
        for key, value in [("provider", "other"), ("pricing", "seconds"), ("model_id", "latest"),
                           ("origin", "conversation_candidate"), ("height", 480.0)]:
            with patch.dict(m.ROUTES[0], {key: value}), self.assertRaises(ValueError):
                d.build_pilot()
        with patch.object(m, "ROUTES", m.ROUTES[:2]), self.assertRaises(ValueError):
            d.build_pilot()

    def test_higgsfield_no_job_choice_or_conflict_never_retries(self):
        job = dict(id="fixture-1", type="video", model="seedance_2_5", status="queued")
        for response in [None, {}, dict(unlim_choice={"remaining": 0}), dict(results=[job, job]),
                         dict(results=[dict(job, model="latest")]), dict(results=[dict(job, type="image")]),
                         dict(results=[dict(job, status="completed")]), dict(results=[dict(job, id=[])]),
                         dict(results=[job], adjustments={"duration": 4}), dict(results=[job], error="conflict"),
                         dict(results=[job], next_step={"tool": "retry"})]:
            event = d.decode("higgsfield", response)
            self.assertTrue(event["ambiguous"])
            self.assertFalse(event["auto_retry"])
            self.assertEqual(event["status"], "uncertain")

    def test_response_projection_and_fixed_identity(self):
        for provider, row, state in [
            ("higgsfield", dict(results=[dict(id="fixture-1", type="video", model="seedance_2_5",
                                             status="completed", results=dict(rawUrl="https://example.invalid/v"))]),
             "completed"),
            ("brioi", dict(id="task_sample", status="queued"), "sent"),
            ("loopling", dict(id="vgen_sample", status="running"), "running"),
        ]:
            event = d.decode(provider, row)
            self.assertEqual(set(event), {"provider_job", "status", "ambiguous", "auto_retry"})
            self.assertEqual(event["status"], state)
            self.assertFalse(event["auto_retry"] or event["ambiguous"])

    def test_fixture_adapters_follow_queue_identity_and_recovery(self):
        from dataclasses import replace
        for trial in self._trials():
            p = trial.provider
            self.assertEqual(d.preview(trial)["headers"],
                             {"Idempotency-Key": trial.trial_id} if p == "loopling" else {})
            with self.assertRaises(ValueError):
                d.preview(replace(trial, account_alias="different"))
            with self.assertRaises(ValueError):
                d.preview(replace(trial, fingerprint="0" * 64))
            unknown = d.observe(trial, {})
            self.assertEqual(m.recovery(unknown, unknown), "RECONCILE_JOB_AND_COST")
            with self.assertRaises(ValueError):
                d.preview(unknown)
            def reply(job):
                if p == "higgsfield":
                    return dict(results=[dict(id=job, status="queued", type="video", model="seedance_2_5")])
                return dict(id=("task_" if p == "brioi" else "vgen_") + job, status="queued")
            sent = d.observe(trial, reply("a"))
            self.assertEqual(m.recovery(sent, sent), "READ_STATUS_ONLY")
            with self.assertRaises(ValueError):
                d.preview(sent)
            with self.assertRaises(ValueError):
                d.observe(sent, reply("b"))
            lost = d.observe(sent, {})
            self.assertEqual(lost.provider_job, sent.provider_job)
            self.assertEqual(d.observe(lost, {}), lost)

    def _trials(self):
        from backend import db
        for v in d.build_pilot()["variants"]:
            p = v["provider"]
            scope = m.Scope("D01", "E01", "Kıyı Hattı", "D01-S04", 2, "v2", db.EDITION,
                            "demo-D01-S04-2", "S04", "PILOT480", f"T{v['take']:02d}", "ai_video")
            yield m.simulate(m.draft(scope), m.choose(v["model"], 480, v["mode"]), f"mock.{p}.video",
                             f"fixture-{p}", d.request_bytes(v["request"]))

    def test_known_jobs_poll_once_without_submission_parameters(self):
        for trial, job, operation in zip(self._trials(), ["example", "task_2", "vgen_3"],
                                        ["jobs_wait", "GET /v1/videos/task_2", "GET /v1/video/generations/vgen_3"],
                                        strict=True):
            sent = m.status_update(trial, job, "sent")
            lookup = d.preview_status(sent)
            self.assertEqual(lookup["operation"], operation)
            self.assertIs(lookup["network"], False)
            self.assertIs(lookup["allowed"], False)
            self.assertNotIn("Idempotency-Key", str(lookup))
            self.assertNotIn("prompt", str(lookup))
            if trial.provider == "higgsfield":
                self.assertEqual(lookup["payload"], dict(jobs=[dict(index=0, job_id=job)], timeout_seconds=0))
                running = dict(jobs=[dict(index=0, job_id=job, status="in_progress")])
                finished = dict(jobs=[dict(index=0, job_id=job, status="completed",
                                           result_url="https://example.invalid/draft")])
            elif trial.provider == "brioi":
                running = dict(id=job, status="in_progress")
                finished = dict(id=job, status="completed", metadata=dict(url="https://example.invalid/draft"))
            else:
                running = dict(id=job, status="running")
                finished = dict(id=job, status="succeeded", video=dict(url="https://example.invalid/draft"))
            active = d.observe(sent, running)
            self.assertEqual(active.state, "running")
            self.assertEqual(d.observe(active, running), active)
            lost = d.observe(active, {})
            self.assertEqual(lost.state, "uncertain")
            self.assertEqual(d.preview_status(lost), lookup)
            complete = d.observe(lost, finished)
            self.assertEqual(complete.state, "completed")
            self.assertEqual(m.recovery(complete, complete), "VERIFY_LOCAL_RECEIPT")
            self.assertEqual(d.observe(complete, finished), complete)
            for preview in (d.preview_status, d.preview):
                with self.assertRaises(ValueError):
                    preview(complete)

    def test_no_lookup_without_safe_provider_identity(self):
        for trial in self._trials():
            for item in [trial, d.observe(trial, {}), m.status_update(trial, "../other", "sent")]:
                with self.assertRaises(ValueError):
                    d.preview_status(item)
        higgs = next(self._trials())
        poll = dict(jobs=[dict(index=0, job_id="foreign", status="in_progress")])
        with self.assertRaises(ValueError):
            d.observe(higgs, poll)
        with self.assertRaises(ValueError):
            d.observe(m.status_update(higgs, "known", "sent"), poll)
        for p, job in [("loopling", "task_1"), ("brioi", "vgen_1")]:
            with self.assertRaises(ValueError):
                d.draft_wire.status_request(p, job)
