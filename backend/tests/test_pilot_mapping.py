"""Sabit pilotun salt okunur eşlemesi. Tüm yanıtlar sentetiktir."""
from dataclasses import replace
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend import db, draft_pilot, panel, panel_check, panel_rehearsal, pilot_mapping


def encode(*rows):
    return b"".join(json.dumps(row, ensure_ascii=False).encode() + b"\n" for row in rows)


class PilotMappingTests(TestCase):
    def setUp(self):
        script = panel_rehearsal._script("D01-S04", "matched")
        self.requests = [request for request, _ in script]
        self.status, self.inbox, _ = [reply for _, reply in script]
        self.record = self.inbox["works"][0]

    def run_cli(self, replies, *args):
        with TemporaryDirectory() as folder:
            env = dict(PATH=os.environ["PATH"], FILM_DATA_DIR=folder, FILM_TEST_SOCKET=folder,
                       FILM_SOCKET=folder, PGSERVICE="unused-sentinel", PICTAL_LIBRARY=folder)
            child = subprocess.run([sys.executable, "-B", "-m", "backend.pilot_mapping", *args],
                                   cwd=db.ROOT, env=env, input=replies, capture_output=True, timeout=60)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(child.stderr, b"")
        messages = [json.loads(line) for line in child.stdout.splitlines()]
        final = messages.pop()
        self.assertEqual(messages, self.requests if args in ((), ("--report",)) else [])
        self.assertIs(final["result"]["allowed"], False)
        return child.returncode, final

    def test_cli_compares_only_the_pilot_in_its_own_cluster(self):
        for found, state, code in [(True, "matched", 0), (False, "not_found", 2)]:
            with self.subTest(state=state):
                row = self.status if found else dict(work="demo-D01-S04", project="film-agency",
                                                     status="BLOCKED", reason="NO_RELEASE")
                inbox = self.inbox if found else dict(works=[], next_works=None)
                expected = dict(result=dict(state=state, missing=[], different=[], allowed=False))
                self.assertEqual(self.run_cli(encode(row, inbox, row)), (code, expected))

    def test_report_separates_expected_draft_from_observed_panel(self):
        draft = draft_pilot.build_pilot()
        row = dict(work="demo-D01-S04", project="film-agency", status="BLOCKED", reason="NO_RELEASE")
        code, report = self.run_cli(encode(row, dict(works=[], next_works=None), row), "--report")
        self.assertEqual((code, report["result"]["state"]), (2, "not_found"))
        self.assertEqual(report["pilot_id"], draft["pilot_id"])
        self.assertEqual(report["expected"]["plan"], "PILOT480")
        self.assertEqual(report["expected"]["panel_code"], self.status["work"])
        self.assertEqual([r["request_sha256"] for r in report["expected"]["takes"]],
                         [r["request_sha256"] for r in draft["variants"]])
        self.assertIs(report["allowed"], False)
        self.assertEqual(report["max_live_spend_usd"], "0")
        matched = pilot_mapping._report(self.check_exchange(encode(self.status, self.inbox, self.status)))
        self.assertEqual(matched["result"]["state"], "matched")
        for data in [report, matched]:
            for private in ["release", "epoch", "prompt", self.status["release"], self.status["epoch"]]:
                self.assertNotIn(private, str(data))

    def test_cli_has_no_scope_override(self):
        code, final = self.run_cli(b"", "D01-S06")
        self.assertEqual((code, final["result"]["state"]), (2, "invalid_arguments"))

    def check_exchange(self, data, *, calls=3, binding=pilot_mapping.PILOT):
        output = StringIO()
        with patch.object(panel, "snapshot", return_value=binding):
            result = pilot_mapping._verify(BytesIO(data), output)
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], self.requests[:calls])
        self.assertIs(result["allowed"], False)
        self.assertNotIn(self.status["release"], str(result))
        self.assertNotIn(self.status["epoch"], str(result))
        self.assertNotIn("private-sentinel", str(result))
        return result

    def test_rejects_local_drift_before_requesting_any_panel_data(self):
        for field in ("attempt", "revision", "epoch", "edition", "production", "scene",
                      "active_count", "remote_work", "episode"):
            with self.subTest(field=field):
                binding = replace(pilot_mapping.PILOT, **{field: "other"})
                result = self.check_exchange(b"", calls=0, binding=binding)
                self.assertIn(result["state"], {"invalid_local_scope", "unmapped", "local_rule_mismatch"})

    def test_plan_count_cannot_substitute_for_exact_unique_pilot_plan(self):
        for scene, plan in [("S04", "P02"), ("S04", "PILOT480 "), ("S04", "P01"), ("S06", "PILOT480")]:
            with self.subTest(scene=scene, plan=plan):
                row = dict(self.status, plans=[{"scene": "S04", "plan": "P01"}, dict(scene=scene, plan=plan)])
                result = self.check_exchange(encode(row, self.inbox, row))
                self.assertEqual((result["state"], result["different"]), ("mismatch", ["plans"]))

    def test_all_versions_and_active_decision_are_compared(self):
        for key, value in dict(attempt=1, revision="v1", edition="0" * 64, epoch="other",
                               release="private-sentinel", work="demo-D02-S04", active=67).items():
            with self.subTest(field=key):
                row = dict(self.status, **{key: value})
                result = self.check_exchange(encode(row, self.inbox, row))
                self.assertEqual(result["state"], "mismatch")
                self.assertEqual(result["different"], ["active_release" if key == "release" else key])
        changed = dict(self.status, epoch="newer")
        self.assertEqual(self.check_exchange(encode(self.status, self.inbox, changed))["state"],
                         "changed_during_read")

    def test_rejects_multiple_rows_pagination_and_missing_evidence(self):
        for inbox, state in [(dict(self.inbox, works=[self.record] * 2), "ambiguous"),
                             (dict(self.inbox, next_works=1), "ambiguous"),
                             (dict(works=[self.record]), "invalid_response"),
                             (dict(works=[], next_works=None), "inconsistent")]:
            with self.subTest(state=state):
                self.assertEqual(self.check_exchange(encode(self.status, inbox, self.status))["state"], state)

    def test_malformed_or_unfiltered_input_stops_the_exchange(self):
        for data in (b"", b"{}",
                     b"\xff\n", b"[]\n", b'{"isError":true}\n', b'{"work":"a","work":"b"}\n',
                     b'{"reason":NaN}\n', b'{"work":"' + b"x" * panel_check.MAX_REPLY + b'"}\n',
                     encode(dict(self.status, allowed=True)),
                     encode(dict(self.status, plans=[dict(scene="S04", plan="PILOT480", text="private-sentinel")]))):
            self.assertEqual(self.check_exchange(data, calls=1)["state"], "unavailable")
        for change in (dict(counts=dict(self.record["counts"], extra="private-sentinel")),
                       dict(permission="private-sentinel"), dict(scenes=[{}])):
            inbox = dict(self.inbox, works=[dict(self.record, **change)])
            self.assertEqual(self.check_exchange(encode(self.status, inbox), calls=2)["state"], "unavailable")
