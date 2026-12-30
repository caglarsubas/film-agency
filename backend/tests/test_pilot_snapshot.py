"""Synthetic export and isolated, read-only API checks."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import db, draft_pilot, pilot_record, pilot_snapshot
from backend.main import app
from backend.tests.test_pilot_record import sample


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


class PilotSnapshotTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PICTAL_PILOT_SNAPSHOT="0"))
        self.enterContext(patch.object(db, "data_root", return_value=root))
        self.enterContext(patch.object(db, "connect", side_effect=AssertionError("database")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.prep = root / "pilot" / "record-prep"
        self.prep.mkdir(parents=True)
        self.file = root / "pilot" / "studio-pilot.json"
        evidence = sample(2)
        local, receipt = evidence[:2]
        mapped = pilot_record.verify(*evidence)
        local["t"]["checks"] = {
            rule["id"]: dict(answer=f"Kontrol örneği {index}", ref=f"PILOT480 v2 · {index}", ok=False)
            for index, rule in enumerate(db.RULES)
            if rule["when"] == "*" or rule["when"] in pilot_record.FLAGS}
        del receipt["items"]
        receipt.update(source="Pictal-M1-pilot-v2.json", verdict="GEÇER", stage="AWAITING_HUMAN_REVIEW",
                       total=0, next_offset=None, duplicate=False)
        receipt["counts"].update(unresolved=0, proposed=70, missing_rules=0, inputs=0, plans=0, risks=0, issues=0)
        self.source = dict(pilot=local, mapped=mapped, receipt=receipt)
        for name, data in self.source.items():
            write(self.prep / f"{name}-v2.json", data)

    def unavailable(self):
        self.assertEqual(pilot_snapshot.report(), dict(state="unavailable", allowed=False))

    def test_read_only_endpoint(self):
        client = TestClient(app, base_url="http://127.0.0.1")
        url = "/api/pilot/submission"
        self.assertEqual(client.get(url).status_code, 422)
        client.headers["X-Session-Id"] = str(uuid4())
        self.assertEqual(client.get(url + "?work=other").status_code, 422)
        self.assertEqual(client.request("GET", url, content="{}").status_code, 422)
        self.assertEqual(client.get(url, headers={"origin": "https://example.org"}).status_code, 403)
        self.assertEqual(client.get(url).json(), dict(state="unavailable", allowed=False))
        snapshot = pilot_snapshot.export()
        self.assertNotIn("private", str(snapshot))
        write(self.file, snapshot)
        for path in self.prep.iterdir():
            path.unlink()
        response = client.get(url)
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        rows = data.pop("decisions")
        self.assertEqual(len({r["id"] for r in rows}), 70)
        self.assertTrue(all(set(r) == {"id", "title", "answer", "ref"} for r in rows))
        self.assertEqual(data, dict(state="available", allowed=False, work="demo-D01-S04", plan="PILOT480",
                                    revision="v2", submitted_at=self.source["receipt"]["sent"], verdict="GEÇER",
                                    stage="AWAITING_HUMAN_REVIEW", release_state="no_release",
                                    active=70, excluded=15, issues=0, prompt=draft_pilot.PROMPT))

    def test_wrong_evidence(self):
        for name, change in (
                ("mapped", lambda r: r.update(pilot_id="other")),
                ("mapped", lambda r: r["scope"].update(edition="other")),
                ("mapped", lambda r: r.update(allowed=0)),
                ("receipt", lambda r: r["counts"].update(issues=1)),
                ("receipt", lambda r: r.update(sent="2026-02-31T01:02:03.000Z")),
                ("receipt", lambda r: r.update(stage="RELEASED")),
                ("pilot", lambda r: r["c"]["v"].update(source="other")),
                ("pilot", lambda r: r["c"]["scenes"][0].update(id="other")),
                ("pilot", lambda r: r["t"]["checks"].popitem()),
                ("pilot", lambda r: next(iter(r["t"]["checks"].values())).update(ref="https://example.org")),
                ("pilot", lambda r: r["t"].update(release="private"))):
            with self.subTest(name=name, change=change):
                path = self.prep / f"{name}-v2.json"
                row = deepcopy(self.source[name])
                change(row)
                write(path, row)
                with self.assertRaises(ValueError):
                    pilot_snapshot.export()
                write(path, self.source[name])

    def test_missing_changed_or_unprotected_files(self):
        self.unavailable()
        snapshot = pilot_snapshot.export()
        write(self.file, snapshot)
        self.file.chmod(0o644)
        self.unavailable()
        self.file.chmod(0o600)
        self.file.write_text('{"data":null,' + json.dumps(snapshot)[1:])
        self.unavailable()
        snapshot["data"]["mapping"]["scope"]["scene"] = "other"
        write(self.file, snapshot)
        self.unavailable()
        self.file.write_text("x" * 65537)
        self.unavailable()

    def test_mount_never_falls_back(self):
        write(self.file, pilot_snapshot.export())
        mount = self.file.with_name("mounted.json")
        with (patch.dict(os.environ, PICTAL_PILOT_SNAPSHOT="1"), patch.object(pilot_snapshot, "MOUNT", mount),
              patch.object(db, "data_root", side_effect=AssertionError("fallback"))):
            self.unavailable()
            mount.symlink_to(self.file)
            self.unavailable()
            mount.unlink()
            self.file.rename(mount)
            self.assertEqual(pilot_snapshot.report()["state"], "available")
