"""Taslak önizlemesi yerel kayıt, yetki veya gerçek gönderim oluşturmaz."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import draft_pilot
from backend.main import app
from m3 import contract as m


class DraftEndpointTests(TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                   headers={"X-Session-Id": str(uuid4())}))
        self.path = "/api/routes?view=draft"

    def test_synthetic_preview_is_stable_across_sessions_without_io(self):
        with patch("socket.socket.connect", side_effect=AssertionError("network")), \
                patch("backend.db.connect", side_effect=AssertionError("database")), \
                patch.object(m, "simulate", side_effect=AssertionError("trial")):
            expected = draft_pilot.build_pilot()
            for _ in range(2):
                response = self.client.get(self.path, headers={"X-Session-Id": str(uuid4())})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.json(), expected)
        self.assertEqual(len(expected["variants"]), 3)
        self.assertIs(expected["allowed"], False)
        self.assertIsNone(expected["live_estimate_usd"])

    def test_invalid_session_duplicate_view_and_custom_inputs_refused(self):
        with patch.object(draft_pilot, "build_pilot", side_effect=AssertionError("draft")):
            self.assertEqual(self.client.get(self.path, headers={"X-Session-Id": "bad"}).status_code, 422)
            self.assertEqual(self.client.post(self.path).status_code, 405)
            for extra in ("view=draft", "view=pilot", "prompt=sample", "use_credits=true", "provider=brioi"):
                response = self.client.get(self.path + "&" + extra)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn(extra, response.text)

    def test_policy_or_catalog_drift_returns_no_partial_request(self):
        for change in (dict(network=True), dict(production=True), dict(auto_fallback=True),
                       dict(max_live_spend_usd="1")):
            with patch.dict(m.POLICY, change):
                self.assertEqual(self.client.get(self.path).status_code, 503)
        with patch.object(m, "ROUTES", m.ROUTES[:2]):
            response = self.client.get(self.path)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(set(response.json()), {"detail"})
            self.assertNotIn(draft_pilot.PROMPT, response.text)

    def test_altered_transport_or_credit_mode_returns_no_payload(self):
        original = draft_pilot._higgsfield
        for change in [dict(use_unlim=False), dict(use_credits=True), dict(use_credits=0),
                       dict(medias=["unexpected"]), dict(count=2)]:
            def altered(*args):
                wire = original(*args)
                wire["payload"]["params"].update(change)
                return wire
            with patch.object(draft_pilot, "_higgsfield", side_effect=altered):
                response = self.client.get(self.path)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn(draft_pilot.PROMPT, response.text)
        with patch.object(draft_pilot.draft_wire, "encode",
                          return_value=dict(operation="other", payload={}, transport="rest")):
            self.assertEqual(self.client.get(self.path).status_code, 503)
