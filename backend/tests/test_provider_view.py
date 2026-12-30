"""Erişim görünümü yalnızca yalıtılmış yerel raporu okur."""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import draft_pilot, provider_access
from backend.main import app


def access_fixture():
    rows = dict(higgsfield=dict(provider_access.empty("unlimited_covered"), catalog="listed",
                                access="verified"),
                brioi=dict(provider_access.empty("public_price"), catalog="listed", access="verified",
                           price_scope="public", price_usd="0.1234"),
                loopling=dict(provider_access.empty("account_only"), catalog="listed", access="authenticated",
                              price_scope="public", price_usd="0.5678"))
    return provider_access._view(draft_pilot.build_pilot(), state="fresh",
                                 stamp=provider_access._now().isoformat(), rows=rows)


class ProviderViewTests(TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                  headers={"X-Session-Id": str(uuid4())}))
        self.route = "/api/routes?view=access"
        self.file = Path(self.enterContext(TemporaryDirectory())) / "test.json"
        self.enterContext(patch.object(provider_access, "_file", return_value=self.file))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.enterContext(patch("backend.db.connect", side_effect=AssertionError("database")))
        self.enterContext(patch.object(provider_access, "save", side_effect=AssertionError("save")))

    def test_local_read_preserves_snapshot_and_original_draft(self):
        expected = access_fixture()
        content = json.dumps(expected).encode()
        self.file.touch(mode=0o600)
        self.file.write_bytes(content)
        response = self.client.get(self.route)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), expected)
        self.assertEqual(self.file.read_bytes(), content)
        with patch.object(provider_access, "report", side_effect=AssertionError("access")):
            self.assertEqual(self.client.get("/api/routes?view=draft").json(), draft_pilot.build_pilot())
            self.assertEqual(self.client.get("/api/routes?view=pilot").status_code, 200)
            self.assertEqual(self.client.get("/api/routes").status_code, 200)

    def test_unknown_stale_or_extra_fields_never_show_access_or_prices(self):
        unknown = provider_access._view(draft_pilot.build_pilot())
        self.assertEqual(self.client.get(self.route).json(), unknown)
        self.assertFalse(self.file.exists())
        self.file.touch(mode=0o600)
        stamp = (provider_access._now() - timedelta(minutes=16)).isoformat()
        for fields, expected in [(dict(checked_at=stamp), dict(unknown, state="stale", checked_at=stamp)),
                                 (dict(extra="private-sentinel"), unknown), (dict(allowed=True), unknown)]:
            self.file.write_text(json.dumps(dict(access_fixture(), **fields)))
            self.assertEqual(self.client.get(self.route).json(), expected)

    def test_only_explicit_read_with_session_and_no_extra_input(self):
        with patch.object(provider_access, "report", side_effect=AssertionError("unexpected read")):
            self.assertEqual(self.client.post(self.route).status_code, 405)
            self.assertEqual(self.client.request("GET", self.route, json={"refresh": True}).status_code, 422)
            self.assertEqual(self.client.get(self.route, headers={"X-Session-Id": "invalid"}).status_code, 422)
            self.assertEqual(self.client.get(self.route, headers={"Origin": "https://example.invalid"}).status_code, 403)
            for extra in ("view=draft", "view=pilot", "view=access", "refresh=true", "provider=brioi"):
                self.assertEqual(self.client.get(self.route + "&" + extra).status_code, 422)
            self.assertEqual(self.client.get("/api/routes?view=pilot&view=access").status_code, 422)
