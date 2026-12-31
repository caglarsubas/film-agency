"""The pipe transfers only the fresh, scoped view between two local directories."""
from datetime import datetime, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend import provider_access as access, provider_projection as projection
from backend.tests.test_provider_view import access_fixture


class ProviderProjectionTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root), PICTAL_PROVIDER_PROJECTION="0"))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.enterContext(patch("backend.db.connect", side_effect=AssertionError("database")))
        self.target = self.root / "tmpfs"
        self.target.mkdir(mode=0o700)
        self.enterContext(patch.object(access, "PROJECTION_DIR", self.target))
        self.data = access_fixture()
        self.stamp = datetime.fromisoformat(self.data["checked_at"])
        self.enterContext(patch.object(access, "_now", return_value=self.stamp))
        self.source = access._file()
        self.source.parent.mkdir(mode=0o700)
        access._store(self.source, self.data)

    def export(self):
        out = BytesIO()
        self.assertEqual(projection.main(["--export"], BytesIO(), out), 0)
        return out.getvalue()

    def receive(self, raw, expected):
        out = BytesIO()
        self.assertEqual(projection.main([], BytesIO(raw), out), expected)
        self.assertEqual(out.getvalue(), b"")

    def test_limits_are_bound_to_the_matching_rate_and_expire_together(self):
        self.data["cap_blocked"] = ["brioi", "loopling"]
        access._store(self.source, self.data)
        self.assertEqual(access.report()["state"], "unavailable")
        for item in self.data["items"][1:]:
            item.update(reason="account_rate", price_scope="account_rate")
        access._store(self.source, self.data)
        raw = self.export()
        os.environ["PICTAL_PROVIDER_PROJECTION"] = "1"
        for bad in [None, True, [], ["brioi", "brioi"], ["loopling", "brioi"], ["higgsfield"], ["other"]]:
            self.receive(json.dumps(dict(self.data, cap_blocked=bad)).encode(), 2)
        self.receive(raw, 0)
        self.assertEqual(access.report(), self.data)
        with patch.object(access, "_now", return_value=self.stamp + access.LIFETIME):
            self.assertNotIn("cap_blocked", access.report())

    def test_same_report_same_expiry_across_the_pipe(self):
        original = self.source.read_bytes()
        raw = self.export()
        self.assertEqual(json.loads(raw), self.data)
        self.receive(raw, 2)  # Never import on host.
        os.environ["PICTAL_PROVIDER_PROJECTION"] = "1"
        self.assertEqual(access.report()["state"], "unavailable")
        for _ in range(2):
            self.receive(raw, 0)
        self.assertEqual(access.report(), self.data)
        self.assertEqual(access._file().parent, self.target)
        self.assertEqual(access._file().stat().st_mode & 0o777, 0o600)
        with patch.object(access, "_now", return_value=self.stamp + access.LIFETIME):
            self.assertEqual(access.report()["state"], "stale")
            self.receive(raw, 2)
        self.assertEqual(self.source.read_bytes(), original)

    def test_reject_extra_fields_permissions_old_or_future_data(self):
        raw = self.export()
        os.environ["PICTAL_PROVIDER_PROJECTION"] = "1"
        self.receive(raw, 0)
        old = (self.stamp - timedelta(seconds=1)).isoformat()
        future = (self.stamp + timedelta(seconds=1)).isoformat()
        for bad in (b'', b'{"x":1,"x":2}', b' ' * 8193, raw + raw, b'\xff'):
            self.receive(bad, 2)
        for fields in (dict(checked_at=old), dict(checked_at=future), dict(pilot_id="0"*64),
                       dict(secret="private"), dict(allowed=True), dict(network=True), dict(max_live_spend_usd="1")):
            self.receive(json.dumps(dict(self.data, **fields)).encode(), 2)
        self.assertEqual(access.report(), self.data)
        self.target.chmod(0o755)
        self.receive(raw, 2)

    def test_no_partial_or_private_export(self):
        for value in (dict(self.data, extra="private"), dict(self.data, state="unavailable"),
                      dict(self.data, checked_at=(self.stamp-access.LIFETIME).isoformat())):
            access._store(self.source, value)
            out = BytesIO()
            self.assertEqual(projection.main(["--export"], BytesIO(), out), 2)
            self.assertEqual(out.getvalue(), b"")
