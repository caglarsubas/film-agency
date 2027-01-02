"""Approval snapshots from synthetic responses in a disposable home, with DB and network blocked."""
from contextlib import redirect_stdout
from datetime import timedelta
from io import BytesIO, StringIO
import json
import os
from unittest import TestCase
from unittest.mock import patch

from araclar import loopling_mcp, pilot_quota, pilot_released_brief as brief, test_take_pilot_release as fixtures
from backend import draft_pilot, provider_access
from backend.pilot_mapping import PILOT


class ReleasedBriefTests(TestCase):
    def setUp(self):
        self.bridge = self.enterContext(patch.object(brief.pilot_socket, "studio"))
        self.ready = dict(revision="v3", schema="verified", active_v3=True, epoch_matches=True,
                          jobs_consistent=True, pilot_trials_clear=True, provider_slots_clear=True,
                          allowed=False, requires_director=True)
        self.observe = self.enterContext(patch.object(brief.pilot_readiness, "observe", return_value=self.ready))
        self.panel = fixtures.ReleaseTests()
        self.addCleanup(self.panel.doCleanups)
        self.panel.setUp()
        self.folder = self.panel.mapping.parent
        f = self.f = self.panel.fixture.fixture
        f.refresh(price="0.57")
        f.observe_limits()
        f.budget()
        for name in ("brioi", "loopling"):
            pilot_quota.collect(name, reader=f._native_read)

    def cli(self, rows, code=0, *, args=None):
        data = b"".join(draft_pilot.request_bytes(row) + b"\n" for row in rows)
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(brief.main(BytesIO(data), ["--stdio"] if args is None else args), code)
        self.assertNotIn("private-", output.getvalue())
        *calls, result = [json.loads(s) for s in output.getvalue().splitlines()]
        status = dict(tool="film_agency_status", arguments=dict(work=PILOT.remote_work))
        inbox = dict(tool="film_agency_inbox", arguments=dict(work=PILOT.remote_work, view="works"))
        self.assertEqual(calls, [status, inbox, status][:len(calls)])
        self.assertIs(result["allowed"], False)
        self.assertIs(result["requires_director"], True)
        self.assertEqual((result["submissions"], result["max_live_spend_usd"]), (0, "0"))
        if code:
            self.assertEqual(result["state"], "unverified")
            self.assertFalse(list(self.folder.glob("*.released.*")))
        else:
            self.assertEqual(len(calls), 3)
        return result

    def test_fresh_director_copy_contains_three_distinct_decisions_and_no_authority(self):
        before = {p: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        rows = self.panel.released()
        for status in (rows[0], rows[2]):
            status["message"] = "private-untrusted-message"
        result = self.cli(rows)
        self.bridge.assert_called_once_with()
        self.observe.assert_called_once_with(expected_epoch=rows[-1]["epoch"])
        self.assertEqual(self.cli(rows), result)
        self.assertEqual(result["expires_at"], (self.f.now + provider_access.LIFETIME).isoformat())
        self.assertEqual(result["release"], "release_observed")
        paths = [self.folder / (result["brief_sha256"] + ".released." + ext) for ext in ("json", "html")]
        self.assertEqual(set(self.folder.glob("*.released.*")), set(paths))
        for path in paths:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for token in ("private-", "epoch", "quote_ref", "api_key", "account", "AWAITING_HUMAN_REVIEW",
                          "no_release", "billing_key", "balance", "challenge", "<script", "https://"):
                self.assertNotIn(token, path.read_text())
        packet = json.loads(paths[0].read_bytes())
        self.assertEqual(packet, brief.build(rows[-1]))
        self.assertIs(packet["studio_verified"], True)
        self.assertEqual((packet["revision"], packet["panel_stage"]), ("v3", "APPROVED"))
        self.assertEqual((packet["estimate_usd"], packet["combined_cap_usd"]), ("0.6934", "0.70"))
        self.assertEqual([t["transport"] for t in packet["takes"]], ["mcp", "rest", "mcp"])
        self.assertEqual([t["pricing"] for t in packet["takes"]], ["unlimited", "variable_budget", "mcp_quote"])
        self.assertFalse(packet["takes"][1]["price_locked"])
        self.assertEqual([t["cap_usd"] for t in packet["takes"]], ["0", "0.13", "0.57"])
        for take in packet["takes"]:
            self.assertTrue(take["fresh_grant_required"] and take["requires_director"])
            self.assertEqual((take["count"], take["decision"], take["allowed"]), (1, "pending", False))
        html = paths[1].read_text()
        self.assertIn(draft_pilot.PROMPT, html)
        self.assertIn("Studio matches the release", html)
        self.assertIn("settled usage records for the exact task ID", html)
        self.assertIn("default-src 'none'", html)
        self.assertEqual(html.count("Authorize one take or hold"), 3)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_studio_scope_conflicts_and_occupied_slots_block_publication(self):
        for field, value in dict(revision="v2", schema="mismatch", active_v3=False, epoch_matches=None,
                                 jobs_consistent=False, pilot_trials_clear=False, provider_slots_clear=1,
                                 allowed=True, requires_director=False).items():
            with self.subTest(field=field):
                self.observe.return_value = dict(self.ready, **{field: value})
                self.cli(self.panel.released(), 2)

    def test_missing_studio_evidence_or_bridge_error_never_discloses_details(self):
        self.observe.return_value = {}
        self.cli(self.panel.released(), 2)
        self.observe.side_effect = RuntimeError("private-database-detail")
        self.cli(self.panel.released(), 2)
        self.bridge.side_effect = OSError("private-bridge-detail")
        self.cli(self.panel.released(), 2)

    def test_mismatched_or_absent_panel_release_fails_closed(self):
        self.cli(self.panel.pending, 2)
        rows = self.panel.released()
        rows[2].update(epoch="private-other")
        self.cli(rows, 2)
        with self.assertRaises(ValueError):
            brief.build(dict(rows[0], allowed=True))
        self.panel.mapping.write_text("{}")
        self.cli(self.panel.released(), 2)

    def test_explicit_host_protocol_only(self):
        self.cli([], 2, args=[])
        with patch.dict(os.environ, PICTAL_PROVIDER_PROJECTION="1"):
            self.cli(self.panel.released(), 2)

    def test_incomplete_or_unmatched_quota_never_becomes_a_decision(self):
        for path in (pilot_quota._file("brioi"), pilot_quota._file("loopling"), self.f.limits,
                     loopling_mcp._file(dedicated=True)):
            with self.subTest(path=path.name):
                saved = path.read_bytes()
                path.write_text("{}")
                self.cli(self.panel.released(), 2)
                path.write_bytes(saved)

    def test_changed_or_expired_packet_never_published(self):
        packet = brief.build(self.panel.released()[0])
        with self.assertRaises(ValueError):
            brief.publish(dict(packet, allowed=True))
        self.f.clock.return_value += provider_access.LIFETIME
        with self.assertRaises(ValueError):
            brief.publish(packet)
        self.cli(self.panel.released(), 2)

    def test_first_expiration_wins_even_if_all_keys_are_fresh(self):
        def short_offer(provider, payload):
            return self.f._native_read(provider, payload).replace(
                (self.f.now + timedelta(minutes=20)).isoformat().encode(),
                (self.f.now + timedelta(minutes=2)).isoformat().encode())

        pilot_quota.collect("loopling", reader=short_offer)
        packet = brief.build(self.panel.released()[0])
        self.f.clock.return_value += timedelta(minutes=2)
        self.assertEqual(packet["expires_at"], self.f.clock.return_value.isoformat())
        self.cli(self.panel.released(), 2)

    def test_incomplete_quota_only_allows_a_non_executable_planning_copy(self):
        from unittest.mock import Mock
        from araclar import pilot_hold
        with self.assertRaises(ValueError):
            pilot_hold.build(Mock(side_effect=self.panel.released()))
        pilot_quota._file("brioi").unlink()
        data = pilot_hold.build(Mock(side_effect=self.panel.released()))
        self.assertFalse(data["allowed"] or data["submissions"] or data["takes"][1]["verified"])
        file = self.folder / pilot_hold.publish(data)
        self.assertTrue(file.name.endswith(".hold.html"))
        html = file.read_text()
        self.assertIn("Verification pending", html)
        self.assertIn("cannot authorize", html)
        self.assertNotIn("private-", html)
        self.assertNotIn("<script", html)
        with self.assertRaises(ValueError):
            pilot_hold.build(Mock(side_effect=self.panel.pending))

    def test_playground_quote_is_labeled_separately_from_pilot_key(self):
        from unittest.mock import Mock
        from araclar import pilot_hold

        pilot_quota._file("loopling").unlink()
        path = loopling_mcp._file(dedicated=True)
        copy = json.loads(path.read_text())
        path.unlink()
        copy["offer"].update(billing_key="playground", price_usd="0.41")
        provider_access._store(loopling_mcp._file(), copy)
        packet = pilot_hold.build(Mock(side_effect=self.panel.released()))
        self.assertFalse(packet["takes"][2]["verified"])
        self.assertEqual(packet["takes"][2]["rate"], "0.57")
        self.assertIn("Playground MCP quote was $0.41", pilot_hold.render(packet))
        self.assertIn("cannot be used with the pilot key", pilot_hold.render(packet))
