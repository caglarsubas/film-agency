"""Offline tests. No real Keychain, provider or app."""
from decimal import Decimal
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend import mac_account as mac, provider_access, provider_checks as checks
from backend.tests import test_brioi_read as brioi, test_loopling_read as loopling
from backend.tests.test_provider_checks import balance, feed, model


class MacCheckTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        app = root / "Test.app"
        self.exe = app / "Contents/MacOS/Pictal Access"
        self.exe.parent.mkdir(parents=True, mode=0o700)
        app.chmod(0o700)
        self.exe.touch(mode=0o700)
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(root)))
        self.enterContext(patch.object(mac, "APP", app))
        self.enterContext(patch.object(mac.sys, "platform", "darwin"))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.run = self.enterContext(patch.object(mac.subprocess, "run"))

    def test_reject_unknown_path_and_unsafe_helper(self):
        call = mac.reader("brioi")
        for path in ("/v1/me", "/v1/videos", "/v1/models?x=1", "/api/pricing"):
            with self.assertRaisesRegex(ValueError, "unsupported_read"):
                call(path, authenticated=True)
        self.exe.chmod(0o777)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            call("/v1/models", authenticated=True)
        self.run.assert_not_called()

    def test_native_roundtrip_is_limited_to_binary64_multiplier(self):
        get = mac.reader("loopling")
        for input_value, expected in (("0.77000000000000002", "0.77"), ("0.770000000001", "0.770000000001"),
                                      ("0.78", "0.78")):
            self.run.return_value = subprocess.CompletedProcess([], 0,
                ('{"volume_tier":{"multiplier":' + input_value + '}}').encode())
            self.assertEqual(get("/v1/me", authenticated=True)["volume_tier"]["multiplier"], Decimal(expected))
        self.assertEqual(self.run.call_args.args[0], [self.exe, "--read", "loopling"])
        self.assertEqual(self.run.call_args.kwargs["env"], {"PATH": "/usr/bin:/bin"})

    def test_no_secret_or_raw_error_on_failure(self):
        for code, msg, error in [(2, b"private", "not_configured"), (0, b"x"*1025, "unavailable"),
                                 (0, b'{"error":"unauthorized"}', "unauthorized"),
                                 (0, b'{"error":"private"}', "invalid_response")]:
            self.run.return_value = subprocess.CompletedProcess([], code, msg)
            with self.assertRaisesRegex(ValueError, "^" + error + "$"):
                mac.reader("brioi")("/v1/models", authenticated=True)

    def test_authenticated_rates_require_tier_and_explicit_group(self):
        def get(path, *, authenticated):
            self.assertEqual(authenticated, path in ("/v1/models", "/v1/me"))
            return {"/v1/models": brioi.account("happywan"), "/v1/me": dict(loopling.account(),
                    volume_tier={"tier": "standard", "multiplier": Decimal("0.77")}),
                    "/api/pricing": brioi.tariff(), "/en/pricing/data.json": brioi.catalog(perSecondUsd={"480p": 0.02205}),
                    "/v1/models/kling-4.5": loopling.tiered_card()}[path]

        with patch.object(mac, "reader", return_value=get):
            for confirmed in (True, False):
                report = checks.refresh(keychain=True, budget_confirmed=confirmed,
                                        replies=feed(model(), balance()), output=StringIO())
                self.assertEqual(report["state"], "fresh")
                self.assertEqual([x["price_scope"] for x in report["items"]],
                                 ["unknown", "account_rate" if confirmed else "public", "account_rate"])
                self.assertEqual(report, provider_access.report())
                self.assertFalse(report["allowed"])
                for i in (1, 2):
                    invalid = json.loads(json.dumps(report))
                    invalid["items"][i].update(access="unverified", price_scope="account_rate", reason="account_rate")
                    provider_access._file().write_text(json.dumps(invalid))
                    self.assertEqual(provider_access.report()["state"], "unavailable")
        with self.assertRaises(ValueError):
            checks.refresh(keychain=True, account=True)
        with self.assertRaises(ValueError):
            checks.refresh(budget_confirmed=True)
