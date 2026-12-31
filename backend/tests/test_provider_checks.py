from datetime import datetime, timedelta, timezone
from io import BytesIO, StringIO
import json
import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend import draft_pilot, higgsfield_read, provider_access as access, provider_checks as checks
from backend.tests import test_brioi_read as brioi, test_loopling_read as loopling


def model():
    return dict(id="seedance_2_5", output_type="video", supports_unlim=True, aspect_ratios=["16:9"],
                parameters=[dict(name="duration", min=4, max=30), dict(name="mode", default="t2v", options=["t2v"]),
                            dict(name="resolution", options=["480p", "720p"])])


def balance():
    return dict(unlim_available=True, unlim_remaining=None, unlim_expires_at=None,
                unlimited_line="Unlimited generations: available for x, seedance_2_5 (480p, up to 30s), y (1k/2k, pro)")


def feed(*values):
    return BytesIO(b"".join(json.dumps(v).encode() + b"\n" for v in values))


class HiggsfieldReadTests(TestCase):
    def setUp(self):
        self.body = draft_pilot.build_pilot()["variants"][0]["request"]["payload"]["params"]
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def check(self, stream):
        requests = StringIO()
        with patch("socket.socket.connect", side_effect=AssertionError("network")):
            row = higgsfield_read.probe(stream, requests, body=self.body, now=self.now)
        self.assertIs(row["allowed"], False)
        self.assertIsNone(row["price_usd"])
        self.assertNotIn("seedance", str(row))
        observed = [json.loads(line) for line in requests.getvalue().splitlines()]
        expected = [dict(tool="models_get", arguments=dict(model_id="seedance_2_5")),
                    dict(tool="balance", arguments={})]
        self.assertEqual(observed, expected[:len(observed)])
        return row

    def test_exact_account_and_catalog_coverage(self):
        row = self.check(feed(model(), balance()))
        self.assertEqual((row["catalog"], row["reason"], row["access"]),
                         ("listed", "unlimited_covered", "verified"))

    def test_no_unlimited_inference_from_a_generic_flag_or_another_option(self):
        for name in ["seedance_2_6 (480p, up to 30s)", "seedance_2_5 (480p, up to 4s)",
                     "seedance_2_5 (720p, up to 30s)", "seedance_2_5", "seedance_2_5 (480p, up to 30s) trial",
                     "seedance_2_5 (480p, up to 30s), seedance_2_5 (720p, up to 10s)"]:
            bad = dict(balance(), unlimited_line="Unlimited generations: available for " + name)
            self.assertNotEqual(self.check(feed(model(), bad))["access"], "verified")
        for change in (dict(unlim_available=False), dict(unlim_remaining=0), dict(unlim_remaining=True),
                       dict(unlim_expires_at=self.now.isoformat()),
                       dict(unlim_expires_at=(self.now + timedelta(minutes=10)).isoformat()),
                       dict(unlim_expires_at="bad"), dict(unlim_available=1), dict(extra="sentinel")):
            self.assertNotEqual(self.check(feed(model(), dict(balance(), **change)))["access"], "verified")

    def test_no_unlimited_without_exact_text_mode_and_resolution(self):
        for change in (dict(id="other"), dict(supports_unlim=False), dict(output_type="image"),
                       dict(aspect_ratios=["9:16"]), dict(parameters=[])):
            self.assertNotEqual(self.check(feed(dict(model(), **change), balance()))["access"], "verified")
        for patch_value in (dict(max=4), dict(default="edit"), dict(options=["1080p"])):
            card = model()
            i = ["max", "default", "options"].index(next(iter(patch_value)))
            card["parameters"][i].update(patch_value)
            self.assertNotEqual(self.check(feed(card, balance()))["access"], "verified")

    def test_ambiguous_or_unexpected_replies_never_count(self):
        for stream in (feed(model()), feed({"isError":True}), feed(model(), {"error": "private"}),
                       BytesIO(b'{"id":1,"id":2}\n'), BytesIO(b"x"*16400 + b"\n")):
            self.assertNotEqual(self.check(stream)["access"], "verified")


class ProviderSnapshotTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=folder))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.path = access._file()

    def refresh(self, account=False):
        keys = []
        def transport(name, *, key=None):
            keys.append(key)
            def get(path, *, authenticated):
                if authenticated and key is None:
                    raise ValueError("not_configured")
                return {"/v1/models": brioi.account("happywan"), "/v1/me": loopling.account(),
                        "/en/pricing/data.json": brioi.catalog(), "/v1/models/kling-4.5": loopling.card()}[path]
            return get

        with patch.object(checks.provider_http, "reader", side_effect=transport), \
                patch.dict(os.environ, BRIOI_API_KEY="brioi-private", LOOPLING_API_KEY="loopling-private"):
            data = checks.refresh(account=account, replies=feed(model(), balance()), output=StringIO())
        self.assertEqual(keys, ["brioi-private", "loopling-private"] if account else [None, None])
        self.assertIs(data["network"], False)
        self.assertIs(data["allowed"], False)
        return data

    def test_caller_opt_in_local_only_no_secrets(self):
        self.assertEqual(access.report()["state"], "unavailable")
        with patch.object(checks.provider_http, "reader", side_effect=AssertionError("network")):
            self.assertFalse(self.path.exists())
        public = self.refresh()
        self.assertEqual([r["access"] for r in public["items"]], ["verified", "unverified", "unverified"])
        configured = self.refresh(True)
        self.assertEqual([r["access"] for r in configured["items"]], ["verified", "verified", "authenticated"])
        self.assertEqual(configured, access.report())
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        raw = self.path.read_text()
        for text in ("private", "balance", "user_id", "key", "remaining", "unlimited_line",
                     "Authorization", "payload", "prompt", "expires_at"):
            self.assertNotIn(text, raw)

    def test_complete_reads_require_prices_and_availability_as_well_as_auth(self):
        report = self.refresh(True)
        with patch("sys.argv", ["checker"]), patch("sys.stdout", new_callable=StringIO), \
                patch.object(checks.provider_access, "report", return_value=report):
            # Authentication with public prices cannot satisfy the account check.
            self.assertEqual(checks.main(), 2)
            for row in report["items"][1:]:
                row.update(price_scope="account_rate", reason="account_rate")
            self.assertEqual(checks.main(), 0)
            with patch.dict(report, cap_blocked=["loopling"]):
                self.assertEqual(checks.main(), 3)
            for i, change in [(1, dict(price_usd=None)), (2, dict(reason="model_unavailable")),
                              (2, dict(catalog="missing")), (0, dict(reason="unlimited_unverified"))]:
                with patch.dict(report["items"][i], change):
                    self.assertEqual(checks.main(), 2)

    def test_current_pilot_only_and_staleness_removes_prices(self):
        report = self.refresh()
        stamp = datetime.fromisoformat(report["checked_at"])
        with patch.object(access, "_now", return_value=stamp + timedelta(seconds=900)):
            old = access.report()
            self.assertEqual(old["state"], "stale")
            self.assertTrue(all(v["access"] == "unverified" and v["price_usd"] is None for v in old["items"]))
        with patch.object(access, "_now", return_value=stamp - timedelta(seconds=1)):
            self.assertEqual(access.report()["state"], "unavailable")
        with patch.object(draft_pilot, "PROMPT", "Different comparison"):
            self.assertEqual(access.report()["state"], "unavailable")

    def test_contradictory_access_is_never_verified(self):
        for i, change in [(0, dict(access="authenticated", reason="unavailable")),
                          (1, dict(reason="unauthorized")), (2, dict(reason="not_configured"))]:
            clean = self.refresh(True)
            clean["items"][i].update(change)
            self.path.write_text(json.dumps(clean))
            self.assertEqual(access.report()["state"], "unavailable")

    def test_invalid_permissions_and_extra_content_fail_closed(self):
        clean = self.refresh()
        for change in [dict(allowed=True), dict(network=0), dict(version=True), dict(extra="private"),
                       dict(items=[]), dict(items=[dict(v, reason="sensitive") for v in clean["items"]])]:
            self.path.write_text(json.dumps(dict(clean, **change)))
            self.assertEqual(access.report()["state"], "unavailable")
        self.path.write_text(json.dumps(clean))
        self.path.chmod(0o644)
        self.assertEqual(access.report()["state"], "unavailable")
        other = self.path.with_suffix(".copy")
        self.path.rename(other)
        other.chmod(0o600)
        self.path.symlink_to(other)
        self.assertEqual(access.report()["state"], "unavailable")
