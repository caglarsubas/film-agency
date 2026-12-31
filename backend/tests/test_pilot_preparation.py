"""Synthetic review and pricing checks. No live credentials, requests or writes to the queue."""
from datetime import datetime, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import draft_pilot, pilot_preparation, pilot_quotes, pilot_snapshot, provider_access as access
from backend.main import app
from backend.tests.test_provider_view import access_fixture


class PreparationTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root), PICTAL_PROVIDER_PROJECTION="0",
                                     PICTAL_PILOT_SNAPSHOT="0"))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.enterContext(patch("backend.db.connect", side_effect=AssertionError("database")))
        self.data = access_fixture()
        self.time = datetime.fromisoformat(self.data["checked_at"])
        self.clock = self.enterContext(patch.object(access, "_now", return_value=self.time))
        for item in self.data["items"][1:]:
            item.update(reason="account_rate", price_scope="account_rate")
        self.data["cap_blocked"] = ["brioi", "loopling"]
        self.source = access._file()
        self.source.parent.mkdir(mode=0o700)
        access._store(self.source, self.data)
        h, b, _ = draft_pilot.build_pilot()["variants"]
        self.scope = json.loads(self.command("--scope"))
        self.h = dict(request_sha256=h["request_sha256"], model=h["model_id"], quote_ref_present=True,
                      cost=dict(credits=0, credits_exact=0), changes=[], error=False)
        self.b = dict(request_sha256=b["request_sha256"], model=b["model_id"], billing="per_second",
                      tier="480p", seconds=5, count=1, reference_count=0, unitUsd="0.02468", estimatedUsd="0.1234")
        self.checks = dict(self.scope, higgsfield=self.h, brioi=self.b)

    def command(self, arg, value=b"", code=0):
        data = value if type(value) is bytes else json.dumps(value).encode()
        target = BytesIO()
        self.assertEqual(pilot_quotes.main([arg], BytesIO(data), target), code)
        if code or arg in ("--import", "--record"):
            self.assertEqual(target.getvalue(), b"")
        return target.getvalue()

    def test_independent_rates_and_one_ceiling_per_key(self):
        initial = pilot_preparation.report()
        self.assertEqual([r["access"] for r in initial["items"]], ["unlimited", "model_list", "catalog_key"])
        self.assertEqual([r["quote"] for r in initial["items"]], ["unverified", "account_rate", "account_rate"])
        self.assertIsNone(initial["total_usd"])
        self.command("--record", self.checks)
        report = pilot_preparation.report()
        self.assertEqual([r["quote"] for r in report["items"]], ["zero_credit_quote", "public_estimate", "account_rate"])
        self.assertEqual([r["required_headroom_usd"] for r in report["items"]], [None, "0.13", "0.57"])
        self.assertEqual([r["limit"] for r in report["items"]], ["not_applicable", "insufficient", "insufficient"])
        self.assertEqual((report["total_usd"], report["headroom_usd"]), ("0.6912", "0.70"))
        self.assertEqual(report["review"], "unverified")
        self.assertEqual(report["release"], "unverified")
        self.assertEqual((report["submissions"], report["max_live_spend_usd"]), (0, "0"))
        self.assertFalse(report["allowed"] or report["network"])
        self.assertNotIn("quote_ref", json.dumps(report))
        self.assertEqual(pilot_quotes._file().stat().st_mode & 0o777, 0o600)
        self.command("--record", dict(self.scope, higgsfield=self.h))
        self.assertEqual(pilot_preparation.report()["items"][1]["quote"], "account_rate")

    def test_tampered_estimates_and_scope_never_create_evidence(self):
        for bad in (dict(quote_ref="private"), dict(access_sha256="0"*64), dict(checked_at=None),
                    dict(pilot_id="unknown"), dict(loopling={}), dict(allowed=True)):
            self.command("--record", dict(self.checks, **bad), 2)
        for bad in (dict(cost=dict(credits=0, credits_exact=1)), dict(cost=dict(credits=False, credits_exact=0)),
                    dict(changes=["changed"]), dict(error=True), dict(quote_ref_present=1), dict(model="other"),
                    dict(request_sha256=self.b["request_sha256"])):
            self.command("--record", dict(self.checks, higgsfield=dict(self.h, **bad)), 2)
        for bad in (dict(count=True), dict(seconds=6), dict(reference_count=1), dict(unitUsd="0.01"),
                    dict(estimatedUsd="0.1234001"), dict(tier="720p"), dict(model="other"), dict(request_sha256="x")):
            self.command("--record", dict(self.checks, brioi=dict(self.b, **bad)), 2)
        for bad in (b'{"x":1,"x":2}', b' '*8193, b'\xff', self.scope, None, []):
            self.command("--record", bad, 2)
        self.assertFalse(pilot_quotes._file().exists())

    def test_stale_future_or_changed_snapshot_drops_estimates(self):
        self.command("--record", self.checks)
        access._store(self.source, dict(self.data, cap_blocked=["brioi"]))
        self.assertIsNone(pilot_preparation.report()["total_usd"])
        self.command("--export", code=2)
        for when, state in ((self.time + access.LIFETIME, "stale"), (self.time - timedelta(seconds=1), "unavailable")):
            self.clock.return_value = when
            report = pilot_preparation.report()
            self.assertEqual(report["state"], state)
            self.assertIsNone(report["total_usd"])
            self.assertIsNone(report["headroom_usd"])
            for r in report["items"]:
                self.assertIsNone(r["price_usd"])
                self.assertIsNone(r["required_headroom_usd"])
                self.assertEqual(r["access"], "unverified")
                self.assertEqual(r["quote"], "unverified")
            self.command("--record", self.checks, 2)

    def test_partial_or_unavailable_catalog_cannot_fund_a_take(self):
        data = access_fixture()
        data["checked_at"] = self.data["checked_at"]
        for reason in ("account_only", "model_unavailable", "pilot_unsupported", "invalid_response"):
            data["items"][2]["reason"] = reason
            access._store(self.source, data)
            report = pilot_preparation.report()
            self.assertEqual(report["items"][2]["access"], "catalog_key" if reason == "account_only" else "unverified")
            for r in report["items"][1:]:
                self.assertIsNone(r["price_usd"])
                self.assertEqual(r["limit"], "unverified")
            self.command("--record", dict(pilot_quotes.scope(data), brioi=self.b), 2)
        data["items"][0].update(access="unverified", reason="unlimited_unverified")
        access._store(self.source, data)
        self.command("--record", dict(pilot_quotes.scope(data), higgsfield=self.h), 2)

    def test_only_private_local_projection_with_matching_access(self):
        self.command("--import", self.checks, 2)
        self.command("--record", self.checks)
        raw = self.command("--export")
        pilot_quotes._file().chmod(0o644)
        self.command("--export", code=2)
        self.assertIsNone(pilot_preparation.report()["total_usd"])
        target = self.root / "tmpfs"
        target.mkdir(mode=0o700)
        self.enterContext(patch.object(access, "PROJECTION_DIR", target))
        os.environ["PICTAL_PROVIDER_PROJECTION"] = "1"
        self.command("--import", raw, 2)
        access._store(target / "access.json", self.data)
        self.command("--record", raw, 2)
        self.command("--import", raw)
        self.assertEqual(pilot_preparation.report()["headroom_usd"], "0.70")
        target.chmod(0o755)
        self.assertIsNone(pilot_preparation.report()["headroom_usd"])
        self.command("--import", raw, 2)

    def test_read_only_api_review_is_independent_of_pricing_and_release(self):
        self.source.unlink()
        submission = pilot_snapshot._project(pilot_snapshot.pattern_fixture())
        client = self.enterContext(TestClient(app, base_url="http://127.0.0.1", headers={"X-Session-Id": str(uuid4())}))
        url = "/api/routes?view=preparation"
        with patch.object(pilot_snapshot, "report", return_value=submission):
            resp = client.get(url)
            self.assertEqual(resp.headers["cache-control"], "no-store")
            report = resp.json()
            self.assertEqual(report["review"], "awaiting_human_review")
            self.assertEqual(report["state"], "unavailable")
            self.assertFalse(report["allowed"])
            self.assertEqual(report["release"], "unverified")
            submission["revision"] = "v1"
            self.assertEqual(client.get(url).json()["review"], "unverified")
        with patch.object(pilot_preparation, "report", side_effect=AssertionError("unexpected read")):
            self.assertEqual(client.post(url).status_code, 405)
            self.assertEqual(client.request("GET", url, json={}).status_code, 422)
            self.assertEqual(client.get(url, headers={"Origin": "https://example.invalid"}).status_code, 403)
            for extra in ("view=draft", "view=pilot", "view=access", "view=preparation", "refresh=true"):
                self.assertEqual(client.get(url + "&" + extra).status_code, 422)
