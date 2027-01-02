"""Disposable v3 panel, database, accounts and one-operation host. Network disabled."""
from dataclasses import replace
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from araclar import pilot_host, test_take_pilot_release as release
from backend import db, local, pilot_readiness, submission_queue as ledger
from backend.tests.test_provider_checks import balance, model


def uid():
    return str(uuid4())


class HostTests(TestCase):
    def setUp(self):
        self.enterContext(local.temporary_cluster())
        connect = db.connect
        fixture = release.ReleaseTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.enterContext(patch.object(db, "connect", connect))
        self.rows = fixture.released()
        self.blocked = fixture.pending
        self.preflights, self.calls = [], []
        self.denied = Mock(side_effect=AssertionError("unavailable"))
        self.brioi = Mock(return_value="sk-" + "A"*24)
        self.grant = Mock(side_effect=lambda req, q: ledger.Grant(uid(), q.identity, Decimal(0), q.expires))
        self.host = pilot_host.PilotHost(panel_call=self.panel, higgsfield_account="included",
                                         higgsfield_call=self.hf, brioi_key=self.brioi,
                                         loopling_key=self.denied, budget_read=self.denied, director=self.grant,
                                         settlement=self.denied, https=self.denied)

    def tearDown(self):
        self.denied.assert_not_called()

    def panel(self, name, args):
        if name == "film_agency_preflight":
            self.preflights.append(args)
            return dict(args, allowed=True, release=self.rows[0]["release"])
        self.assertIn(name, ("film_agency_status", "film_agency_inbox"))
        return self.rows[int(name == "film_agency_inbox")]

    def hf(self, account, tool, args):
        self.calls.append(tool)
        self.assertEqual(account, "included")
        if tool == "generate_video":
            self.assertEqual(args, {"params": {"ref": "quote:fixture"}})
            return dict(results=[dict(id="test_job", status="queued", type="video", model="seedance_2_5",
                                      params={"prompt": self.request.prompt})])
        return {"models_get": model(), "balance": balance(), "estimate_video_cost": dict(
            quote_ref="quote:fixture", cost=dict(credits=0, credits_exact=0))}[tool]

    def test_no_release_never_reads_a_key_or_changes_the_application(self):
        self.rows = self.blocked
        with self.assertRaises(ValueError):
            self.host.bind()
        for provider in ("brioi", "higgsfield", "loopling"):
            with self.assertRaises(ValueError):
                self.host.prepare(provider, request_id=uid())
        self.brioi.assert_not_called()
        self.grant.assert_not_called()
        self.assertFalse(self.calls or self.preflights or pilot_readiness.observe()["active_v3"])

    def test_scoped_activation_then_one_quote_bound_operation(self):
        self.assertEqual(self.host.bind()["state"], "bound")
        self.assertEqual(self.host.bind()["state"], "unchanged")
        self.request = self.host.prepare("higgsfield", request_id=uid())
        self.assertEqual(self.host.prepare("brioi", request_id=uid()).scope.take, "T02")
        self.assertTrue(self.host.prepare("loopling", request_id=uid()).loopling_mcp)
        self.assertFalse(self.calls or self.preflights)
        with self.assertRaises(ValueError):
            self.host.step(replace(self.request, account="other"))
        self.assertEqual(self.host.step(self.request)["action"], "poll")
        self.assertEqual(self.calls, ["models_get", "balance", "estimate_video_cost",
                                      "models_get", "balance", "generate_video"])
        self.grant.assert_called_once()
        self.assertEqual(len(self.preflights), 1)
        self.assertEqual(self.preflights[0]["fingerprint"], ledger.digest({"params": {"ref": "quote:fixture"}}))
        self.assertFalse(pilot_readiness.observe()["pilot_trials_clear"])

    def test_revocation_after_quote_blocks_preflight_and_submission(self):
        self.host.bind()
        self.request = self.host.prepare("higgsfield", request_id=uid())
        grant = self.grant.side_effect

        def revoke(request, quote):
            self.rows = self.blocked
            return grant(request, quote)

        self.grant.side_effect = revoke
        with self.assertRaises(ValueError):
            self.host.step(self.request)
        self.assertEqual(self.calls, ["models_get", "balance", "estimate_video_cost"])
        self.assertFalse(self.preflights)
        self.assertTrue(pilot_readiness.observe()["pilot_trials_clear"])

    def test_local_activation_reopens_the_commit_and_verifies_an_independent_read(self):
        from contextlib import nullcontext
        from araclar import pilot_activate

        read = Mock(side_effect=self.panel)
        with patch.object(pilot_activate.pilot_socket, "studio", nullcontext):
            result = pilot_activate.activate(read)
        self.assertEqual(result["state"], "bound")
        self.assertTrue(result["epoch_matches"] and result["slots_clear"])
        self.assertFalse(result["allowed"] or result["submissions"])
        self.assertEqual([a.args[0] for a in read.call_args_list],
                         ["film_agency_status", "film_agency_inbox", "film_agency_status"] * 3)
        self.assertFalse(self.preflights or self.calls)
        self.brioi.assert_not_called()

    def test_local_binding_rolls_back_if_release_disappears_during_activation(self):
        from contextlib import nullcontext
        from araclar import pilot_activate

        with patch.object(pilot_activate.pilot_socket, "studio", nullcontext), self.assertRaises(ValueError):
            pilot_activate.activate(Mock(side_effect=[*self.rows, *self.blocked]))
        self.assertFalse(pilot_readiness.observe()["active_v3"])

    def test_read_only_mac_connection_does_not_allocate_jobs_or_invoke_director(self):
        self.host.bind()
        host = pilot_host.PilotHost.mac(panel_call=self.panel, higgsfield_call=self.hf, director=self.denied)
        with db.connect() as conn:
            count = conn.execute("SELECT count(*) FROM queue_jobs").fetchone()
        self.assertEqual(host.inspect("higgsfield")["estimate_usd"], "0")
        with db.connect() as conn:
            self.assertEqual(count, conn.execute("SELECT count(*) FROM queue_jobs").fetchone())
        self.assertEqual(self.calls, ["models_get", "balance", "estimate_video_cost"])
        self.assertFalse(self.preflights)
        request = host.prepare("higgsfield", request_id=uid())
        with self.assertRaises(ValueError):
            host.reconcile(request)
        self.assertNotIn("generate_video", self.calls)

    def test_connection_probe_rejects_moved_release_before_key_lookup(self):
        self.host.bind()
        self.rows = self.blocked
        with self.assertRaises(ValueError):
            self.host.inspect("brioi")
        self.brioi.assert_not_called()
        self.assertFalse(self.calls or self.preflights)
