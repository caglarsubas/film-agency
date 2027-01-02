"""Synthetic T01 traffic only. Never use a workspace, key, provider, or real approval."""
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import draft_archive, pilot_higgsfield
from araclar.submission_transport import Transports
from backend import draft_pilot, provider_access, submission_queue as ledger
from backend.pilot_mapping import PILOT, PLAN
from backend.tests.test_provider_checks import balance, model
from m3.contract import Scope


class PilotHiggsfieldTests(TestCase):
    def setUp(self):
        self.no_network = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.no_database = self.enterContext(patch("backend.db.connect", side_effect=AssertionError("offline")))
        scope = Scope(PILOT.project, PILOT.episode, PILOT.production, PILOT.local_work, 3, "v3", PILOT.edition,
                      "isolated-v3", PILOT.scene, PLAN, "T01", "ai_video")
        self.request = ledger.Request(scope, PILOT.remote_work, str(uuid4()), str(uuid4()), "higgsfield",
                                      "test-account", draft_pilot.PROMPT)
        self.job = "synthetic_job"
        self.handle = "quote:synthetic-handle"
        self.row = dict(id=self.job, type="video", model="seedance_2_5", status="queued",
                        params={"prompt": self.request.prompt}, payment=dict(source="unlimited", credits=0))
        self.estimate = dict(quote_ref=self.handle, cost=dict(credits=0, credits_exact=0.0))
        self.job_row = dict(index=0, job_id=self.job, model=self.row["model"], status="completed",
                            result_url=f"https://{draft_archive.HOST}/jobs/{self.job}.mp4")
        self.data = {"models_get": model(), "balance": balance(), "estimate_video_cost": self.estimate,
                     "generate_video": dict(results=[self.row]), "jobs_wait": dict(jobs=[self.job_row])}
        self.calls = []

    def tearDown(self):
        self.no_network.assert_not_called()
        self.no_database.assert_not_called()

    def client(self, account, tool, args):
        self.assertEqual(account, self.request.account)
        self.calls.append(tool)
        expected = {"models_get": {"model_id": "seedance_2_5"}, "balance": {},
                    "estimate_video_cost": self.request.wire["payload"], "generate_video": {"params": {"ref": self.handle}},
                    "jobs_wait": dict(jobs=[dict(index=0, job_id=self.job)], timeout_seconds=0)}
        self.assertEqual(draft_pilot.request_bytes(args), draft_pilot.request_bytes(expected[tool]))
        reply = self.data[tool]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def bridge(self):
        return pilot_higgsfield.HiggsfieldWire(self.request.account, self.client)

    def test_zero_cost_scope_bound_preflight_and_one_shot_reference(self):
        # Use the envelope shape and the entitlement line from two distinct fields.
        card = model()
        card["parameters"].append(dict(name="optional", required="optional"))
        self.data["models_get"] = dict(structuredContent=card)
        trial = balance()
        line = trial.pop("unlimited_line")
        self.data["balance"] = dict(structuredContent=dict(free_trial=trial), content=[dict(type="text", text=line)])
        self.data["estimate_video_cost"] = dict(structuredContent=self.estimate, isError=False)
        params = draft_pilot.request_bytes(self.request.wire["payload"]["params"])
        self.data["generate_video"]["references_read"] = [
            dict(ref=self.handle, chars=len(params), sha256=sha256(params).hexdigest())]
        bridge = self.bridge()
        offer = bridge.prepare(self.request)
        self.assertNotIn(self.handle, repr(offer))
        self.assertEqual(offer.quote.usd, 0)
        self.assertEqual(offer.quote.dispatch_sha, ledger.digest({"params": {"ref": self.handle}}))
        self.assertNotEqual(offer.quote.dispatch_sha, self.request.fingerprint)
        with self.assertRaises(ValueError):
            replace(offer, handle="changed").payload(self.request)
        with self.assertRaises(ValueError):
            offer.payload(replace(self.request, request_id=str(uuid4())))
        result = bridge.submit(self.request, offer, before_send=lambda: self.calls.append("verified"))
        self.assertEqual(result["results"][0]["id"], self.job)
        with self.assertRaises(ValueError):
            bridge.submit(self.request, offer, before_send=lambda: None)
        transport = Transports(rest_key=None, mcp_call=bridge.call)
        self.assertEqual(transport.poll("higgsfield", self.request.account, self.job), self.data["jobs_wait"])
        with self.assertRaises(ValueError):
            transport.poll("higgsfield", self.request.account, "other")
        self.assertEqual(self.calls, ["models_get", "balance", "estimate_video_cost", "models_get", "balance",
                                     "verified", "generate_video", "jobs_wait"])

    def test_other_applications_payloads_accounts_and_raw_send_are_rejected(self):
        req = self.request
        for change in (dict(scope=replace(req.scope, take="T02")), dict(scope=replace(req.scope, revision="v2")),
                       dict(account="another"), dict(prompt=req.prompt+"!"), dict(provider="loopling"),
                       dict(parent=str(uuid4())), dict(scope=replace(req.scope, epoch=PILOT.epoch))):
            with self.assertRaises(ValueError):
                self.bridge().prepare(replace(req, **change))
        with self.assertRaises(ValueError):
            self.bridge().call(req.account, "generate_video", req.wire["payload"])
        self.assertEqual(self.calls, [])

    def test_insufficient_entitlement_or_inexact_cost_never_dispatches(self):
        for tool, values in {
            "balance": [dict(balance(), unlim_remaining=0), dict(balance(), unlim_available=1),
                        dict(balance(), unlimited_line="Unlimited generations: available for seedance_2_5 (720p, up to 15s)")],
            "models_get": [dict(model(), supports_unlim=False), dict(model(), id="other"),
                           dict(model(), medias=[dict(required=True)])],
            "estimate_video_cost": [dict(self.estimate, adjustments={}), dict(self.estimate, quote_ref=""),
                                    dict(self.estimate, quote_ref="sandbox:bad"), dict(self.estimate, quote_ref="x\n"),
                                    dict(self.estimate, cost=dict(credits=False, credits_exact=0)),
                                    dict(self.estimate, cost=dict(credits=0, credits_exact=0.001)),
                                    dict(self.estimate, cost=dict(credits=1, credits_exact=0)),
                                    dict(isError=True, structuredContent=self.estimate),
                                    dict(structuredContent=dict(self.estimate, error="private"))],
        }.items():
            for value in values:
                with patch.dict(self.data, {tool: value}), self.assertRaises(ValueError):
                    self.bridge().prepare(self.request)
        self.assertNotIn("generate_video", self.calls)

    def test_loss_of_quota_or_final_check_expires_the_one_use_offer(self):
        for changed, gate in ((True, None), (False, True), (False, False), (False, "no")):
            with patch.dict(self.data):
                bridge = self.bridge()
                offer = bridge.prepare(self.request)
                if changed:
                    self.data["balance"] = dict(balance(), unlim_remaining=0)
                before = Mock(return_value=gate)
                with self.assertRaises(ValueError):
                    bridge.submit(self.request, offer, before_send=before)
                self.assertEqual(before.call_count, int(not changed))
                with self.assertRaises(ValueError):
                    bridge.submit(self.request, offer, before_send=lambda: None)
        with patch.object(provider_access, "_now", return_value=provider_access._now()-timedelta(hours=1)):
            with self.assertRaises(ValueError):
                self.bridge().prepare(self.request)
        self.assertNotIn("generate_video", self.calls)

    def test_timeout_and_conflicting_generation_results_cannot_be_retried(self):
        for result in (TimeoutError("private"), dict(results=[self.row], adjustments={"model": {}}),
                       dict(results=[self.row, self.row]), dict(results=[dict(self.row, model="other")]),
                       dict(results=[dict(self.row, params=dict(prompt=self.request.prompt, use_credits=True))]),
                       dict(results=[dict(self.row, params=dict(prompt="changed"))]),
                       dict(results=[dict(self.row, payment=dict(source="credits", credits=0))]),
                       dict(results=[self.row], references_read=[dict(ref="other", chars=0, sha256="bad")])):
            self.calls.clear()
            self.data["generate_video"] = result
            bridge = self.bridge()
            offer = bridge.prepare(self.request)
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "^T01 dispatch uncertain$") as error:
                    bridge.submit(self.request, offer, before_send=lambda: None)
                self.assertIsNone(error.exception.__context__)
            self.assertEqual(self.calls.count("generate_video"), 1)

    def test_poll_rejects_unbound_job_or_media(self):
        for row in (dict(self.job_row, job_id="another"), dict(self.job_row, index=True),
                    dict(self.job_row, result_url="https://example.invalid/video.mp4"),
                    dict(self.job_row, model="another")):
            self.data["jobs_wait"] = dict(jobs=[row])
            with self.assertRaises(ValueError):
                self.bridge().call(self.request.account, "jobs_wait",
                                   dict(jobs=[dict(index=0, job_id=self.job)], timeout_seconds=0))
        self.assertEqual(self.calls, ["jobs_wait"]*4)

    def test_poll_rejects_contradictory_terminal_and_summary_signals(self):
        args = dict(jobs=[dict(index=0, job_id=self.job)], timeout_seconds=0)
        good = dict(total=1, active=0, completed=1, failed=0, errors=0)
        for delta in (dict(all_terminal=False), dict(summary=dict(good, total=2)),
                      dict(summary=dict(good, completed=True)), dict(summary=dict(good, errors=1))):
            self.data["jobs_wait"] = dict(jobs=[self.job_row], **delta)
            with self.assertRaises(ValueError):
                self.bridge().call(self.request.account, "jobs_wait", args)
        self.data["jobs_wait"] = dict(jobs=[self.job_row], all_terminal=True, summary=good)
        self.assertEqual(self.bridge().call(self.request.account, "jobs_wait", args), self.data["jobs_wait"])

    def test_offer_cannot_cross_clients_or_survive_reentrant_submission(self):
        first, other = self.bridge(), self.bridge()
        offer = first.prepare(self.request)
        with self.assertRaises(ValueError):
            other.submit(self.request, offer, before_send=lambda: None)

        def authorize_once():
            with self.assertRaises(ValueError):
                first.submit(self.request, offer, before_send=lambda: None)
            with self.assertRaises(ValueError):
                first.prepare(self.request)

        first.submit(self.request, offer, before_send=authorize_once)
        self.assertEqual(self.calls.count("estimate_video_cost"), 1)
        self.assertEqual(self.calls.count("generate_video"), 1)
