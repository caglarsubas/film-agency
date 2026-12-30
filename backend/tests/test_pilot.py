"""Offline route evidence needs no workspace, accounts or running PostgreSQL."""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import providers
from backend.main import app
from m3 import contract as m


class PilotReadiness(TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1",
                                                   headers={"X-Session-Id": str(uuid4())}))

    def test_five_requested_combinations_are_not_permissions(self):
        with patch("socket.socket.connect", side_effect=AssertionError("network")), \
                patch("backend.db.connect", side_effect=AssertionError("queue")), \
                patch.object(m, "simulate", side_effect=AssertionError("trial")):
            response = self.client.get("/api/routes?view=pilot")
            self.assertEqual(response.status_code, 200)
            report = response.json()
            self.assertEqual(report, providers.pilot_readiness())
        self.assertEqual((report["view"], report["version"]), ("pilot", 1))
        self.assertIs(report["network"], False)
        self.assertIs(report["allowed"], False)
        self.assertIs(report["aligned_references_verified"], False)
        self.assertEqual(report["max_live_spend_usd"], "0")
        self.assertTrue({"pilot_panel_binding_required", "live_transport_disabled", "production_variant_approval_required",
                         "generation_not_authorized", "live_status_and_preflight_required"}
                        <= set(report["blockers"]))
        self.assertEqual(len(report["items"]), 5)
        rows = {(r["provider"], r["model"]): r for r in report["items"]}
        for row in rows.values():
            self.assertIs(row["allowed"], False)
            self.assertEqual(row["height"], 480)
            self.assertIn("account_entitlement_unverified", row["blockers"])
            self.assertIn("catalog_unverified", row["blockers"])
            self.assertIn("unlimited_unverified" if row["provider"] == "higgsfield"
                          else "spend_not_authorized", row["blockers"])
        for key, expected in (
            (("higgsfield", "Seedance 2.5"), ("unlimited", None, "text")),
            (("brioi", "Kling 4.5"), ("multi_reference", "kling-4.5-preview", "images")),
            (("brioi", "HappyWan"), ("standard", "happywan", "video")),
            (("loopling", "Kling 4.5"), ("text_or_frames", "kling-4.5", "frames")),
        ):
            row = rows[key]
            self.assertEqual((row["mode"], row["model_id"], row["reference_kind"]), expected)
            self.assertEqual((row["status"], row["reference_source"]), ("offline_fixture", "mock"))
        missing = rows["loopling", "HappyWan"]
        self.assertEqual((missing["status"], missing["reason"]), ("unavailable", "no_local_route"))
        for field in ("model_id", "mode", "reference_kind", "reference_source"):
            self.assertIsNone(missing[field])

    def test_only_exact_local_m3_fixtures_qualify(self):
        happy = next(r for r in m.ROUTES if r["model"] == "HappyWan")
        for routes, reason in (
            ([dict(happy, provider="loopling")], "no_local_route"),
            ([dict(happy, mode="other")], "no_local_route"),
            ([dict(happy, height=720)], "no_local_route"),
            ([dict(happy, origin="conversation_candidate")], "unsupported_fixture"),
            ([happy, happy], "ambiguous_local_route"),
            ([happy, dict(happy, provider="loopling")], "unsupported_fixture"),
        ):
            with self.subTest(routes=routes), patch.object(m, "ROUTES", routes):
                report = providers.pilot_readiness()
                brioi = next(r for r in report["items"] if (r["provider"], r["model"]) == ("brioi", "HappyWan"))
                self.assertEqual((brioi["status"], brioi["reason"]), ("unavailable", reason))
                self.assertIsNone(brioi["reference_kind"])
                self.assertIs(brioi["allowed"], False)

    def test_original_catalog_and_closed_policy(self):
        self.assertEqual(self.client.get("/api/routes").json(),
                         [m.choose(r["model"], r["height"], r["mode"]) for r in m.ROUTES])
        self.assertEqual(self.client.get("/api/routes?view=live").status_code, 422)
        self.assertEqual(self.client.get("/api/routes?view=pilot", headers={"X-Session-Id": "bad"}).status_code, 422)
        self.assertEqual(self.client.post("/api/routes?view=pilot").status_code, 405)
        for change in (dict(network=True), dict(production=True), dict(max_live_spend_usd="1")):
            with self.subTest(change=change), patch.dict(m.POLICY, change):
                self.assertEqual(self.client.get("/api/routes?view=pilot").status_code, 503)
