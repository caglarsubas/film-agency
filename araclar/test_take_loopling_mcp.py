"""Offline Loopling quotes use a synthetic rate and never start a clip."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from unittest import TestCase
from unittest.mock import patch

from araclar import loopling_mcp
from backend import draft_pilot


class LooplingQuoteTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("client")))
        self.now = datetime(2027, 2, 3, 12, 0, tzinfo=timezone.utc)
        self.pilot = draft_pilot.build_pilot()
        self.model = dict(model="kling-4.5", name="Kling 4.5", seconds=dict(min=3, max=45),
                          audio="always", aspect_ratios=["16:9"],
                          rates=[dict(resolution="480p", usd_per_second="$0.0400")])
        self.offer = dict(price_cents=20, price="$0.20", quote="private-opaque-token",
                          quote_ends_at=self.expiry(29), enough=True, funded=True,
                          priced_as=dict(model="kling-4.5", duration=5, resolution="480p",
                                         aspect_ratio="16:9", generate_audio=True),
                          clip_balance_cents=999999, clip_balance="private balance",
                          next="private instruction to start a clip")
        self.calls = []

    def expiry(self, minutes):
        return (self.now + timedelta(minutes=minutes)).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def read(self, name, args):
        self.calls.append((name, deepcopy(args)))
        if name == "clip_models":
            return dict(models=[deepcopy(self.model)])
        self.assertEqual(name, "clip_quote")
        return deepcopy(self.offer)

    def test_exact_payload_and_non_executable_summary(self):
        original = deepcopy(self.pilot)
        result = loopling_mcp.quote(self.read, self.pilot, self.now)
        variant = original["variants"][2]
        self.assertEqual(self.calls, [("clip_models", {}), ("clip_quote", variant["request"]["payload"])])
        self.assertEqual(self.pilot, original)
        self.assertEqual(result["request_sha256"], variant["request_sha256"])
        self.assertEqual(result["price_usd"], "0.20")
        self.assertIs(result["rest_compatible"], False)
        self.assertIs(result["allowed"], False)
        for secret in ("private", "999999", "clip_balance", original["prompt"]):
            self.assertNotIn(secret, json.dumps(result))

    def test_scope_changes_stop_before_any_provider_read(self):
        for change in (dict(pilot_id="a"*64), dict(allowed=True), dict(seconds=6)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                loopling_mcp.quote(self.read, dict(self.pilot, **change), self.now)
        changed = deepcopy(self.pilot)
        changed["variants"][2]["request"]["payload"]["prompt"] = "different"
        with self.assertRaises(ValueError):
            loopling_mcp.quote(self.read, changed, self.now)
        self.assertEqual(self.calls, [])

    def test_unsupported_catalog_stops_before_quote(self):
        for change in (dict(model="other"), dict(seconds=dict(min=6, max=45)), dict(seconds=dict(min=1, max=4)),
                       dict(aspect_ratios=["9:16"]), dict(audio="on_or_off"), dict(rates=[]),
                       dict(rates=self.model["rates"] * 2)):
            self.calls.clear()
            with self.subTest(change=change), patch.dict(self.model, change), self.assertRaises(ValueError):
                loopling_mcp.quote(self.read, self.pilot, self.now)
            self.assertEqual(self.calls, [("clip_models", {})])

    def test_rate_and_quote_must_agree_to_the_cent(self):
        for change in (dict(price_cents=21, price="$0.21"), dict(price="$0.19"), dict(price_cents=19),
                       dict(price_cents=True), dict(price_cents=20.0), dict(at_most=True)):
            with self.subTest(change=change), patch.dict(self.offer, change), self.assertRaises(ValueError):
                loopling_mcp.quote(self.read, self.pilot, self.now)

    def test_fractional_cents_round_up_once_for_whole_clip(self):
        self.model["rates"][0]["usd_per_second"] = "$0.0401"
        self.offer.update(price_cents=21, price="$0.21")
        result = loopling_mcp.quote(self.read, self.pilot, self.now)
        self.assertEqual(result["price_usd"], "0.21")
        self.offer.update(price_cents=20, price="$0.20")
        with self.assertRaises(ValueError):
            loopling_mcp.quote(self.read, self.pilot, self.now)

    def test_changed_settings_and_unrequested_references_rejected(self):
        for change in (dict(model="other"), dict(duration=6), dict(duration=5.0), dict(resolution="1080p"),
                       dict(aspect_ratio="9:16"), dict(generate_audio=False), dict(generate_audio=1),
                       dict(reference_image_urls=["https://example.invalid/private"])):
            with self.subTest(change=change), patch.dict(self.offer["priced_as"], change), self.assertRaises(ValueError):
                loopling_mcp.quote(self.read, self.pilot, self.now)

    def test_expired_or_out_of_window_quote_rejected(self):
        for expiry in (self.expiry(-1), self.expiry(0), self.expiry(60), "invalid"):
            with self.subTest(expiry=expiry), patch.dict(self.offer, quote_ends_at=expiry), self.assertRaises(ValueError):
                loopling_mcp.quote(self.read, self.pilot, self.now)

    def test_missing_quote_or_insufficient_funds_never_triggers_another_call(self):
        for change in (dict(quote=""), dict(quote=None), dict(enough=False), dict(enough=1)):
            self.calls.clear()
            with self.subTest(change=change), patch.dict(self.offer, change), self.assertRaises(ValueError):
                loopling_mcp.quote(self.read, self.pilot, self.now)
            self.assertEqual([name for name, _ in self.calls], ["clip_models", "clip_quote"])
