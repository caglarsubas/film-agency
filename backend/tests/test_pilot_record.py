"""Independent application identity checks with synthetic panel messages only."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from backend import db, draft_pilot, pilot_record
from backend.pilot_mapping import PILOT


def sample(attempt=1):
    revision = f"v{attempt}"
    active = {"cast", "wear", "props", "dynamic", "ai", "digital"}
    flags = {r["when"]: r["when"] in active for r in db.RULES if r["when"] != "*"}
    local = dict(format="cekim-1", rules="1.0", confirm=None,
                 c=dict(v=dict(title="Kıyı Hattı", revision=revision, source=draft_pilot.PROMPT), flags=flags,
                        scenes=[dict(id="S04", action="private action")]),
                 t=dict(release=None, plans=[dict(id="PILOT480", scene="S04")]),
                 out=dict(release=None))
    record = dict(title="Kıyı Hattı", source="private session", sent="2026-01-01T01:02:03.000Z",
                  work="demo-D01-S04", attempt=attempt, revision=revision, edition=db.EDITION,
                  scenes=["S04"], plans=1, counts=dict(total=85, active=70, excluded=15),
                  verdict="GEÇMEZ", stage="CORRECTIONS_REQUIRED")
    receipt = dict(deepcopy(record), status="EVALUATED", allowed=False, items=["private review"])
    header = dict(deepcopy(record), status="EVALUATED", allowed=False, chunk="private chunk")
    inbox = dict(status="INBOX", allowed=False, next_works=None, works=[record])
    status = dict(status="BLOCKED", reason="NO_RELEASE", project="film-agency", allowed=False,
                  work="demo-D01-S04", epoch="0", edition=db.EDITION, total=85)
    return [local, receipt, inbox, header, deepcopy(local), deepcopy(inbox), status, deepcopy(status)]


class PilotApplicationTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.enterContext(patch("backend.db.connect", side_effect=AssertionError("database")))

    def check(self, evidence, matched=False):
        result = pilot_record.verify(*evidence)
        self.assertIs(result["allowed"], False)
        self.assertEqual(result["max_live_spend_usd"], "0")
        self.assertEqual(result["pilot_id"], draft_pilot.build_pilot()["pilot_id"])
        self.assertIs(result["application_matched"], matched)
        self.assertEqual(result["state"] == "application_matched", matched)
        self.assertNotIn("private", str(result))
        self.assertNotIn("GEÇ", str(result))
        return result

    def test_document_verdict_is_independent_from_mapping_and_release(self):
        for attempt in (1, 2):
            evidence = sample(attempt)
            if attempt == 2:
                for i in (1, 2, 3, 5):
                    row = evidence[i]["works"][0] if i in (2, 5) else evidence[i]
                    row.update(verdict="GEÇER", stage="DOCUMENT_REVIEWED")
            result = self.check(evidence, True)
            self.assertEqual(result["release_state"], "no_release")
            self.assertEqual(result["counts"], dict(total=85, active=70, excluded=15))
            self.assertEqual(result["scope"]["attempt"], attempt)
            self.assertEqual(result["scope"]["plan"], "PILOT480")
            self.assertEqual(PILOT.active_count, 68)

    def test_independent_copy_must_match_in_full_and_be_unsigned(self):
        evidence = sample()
        evidence[4]["c"]["scenes"][0]["action"] = "different"
        self.assertEqual(self.check(evidence)["state"], "draft_mismatch")
        for mutate in (lambda d: d.update(confirm="private signature"),
                       lambda d: d["t"].update(release={}),
                       lambda d: d["out"].update(release=True),
                       lambda d: d["t"]["plans"][0].update(id="other"),
                       lambda d: d["c"]["v"].update(title="other"),
                       lambda d: d["c"]["v"].update(source="different"),
                       lambda d: d["c"]["flags"].update(audio=True, props=False),
                       lambda d: d["c"]["flags"].update(props=1)):
            evidence = sample()
            for i in (0, 4):
                mutate(evidence[i])
            self.check(evidence)
        self.check(sample(3))

    def test_any_difference_in_application_or_second_inbox_blocks_match(self):
        for change in (dict(sent="private"), dict(work="other"), dict(source="changed"),
                       dict(scenes=["S06"]), dict(edition="wrong"), dict(revision="v2"),
                       dict(attempt=True), dict(plans=True), dict(stage="other"), dict(verdict="other"),
                       dict(counts=dict(total=85, active=68, excluded=17)), dict(active_release="private")):
            for i in (1, 2, 3, 5):
                evidence = sample()
                row = evidence[i]["works"][0] if i in (2, 5) else evidence[i]
                row.update(change)
                self.check(evidence)

    def test_reject_incomplete_or_ambiguous_evidence(self):
        for index in range(8):
            evidence = sample()
            evidence[index] = {}
            self.check(evidence)
        for i in (2, 5):
            for fields in (dict(next_works=1), dict(works=[]), dict(works=[{}, {}]), dict(allowed=True)):
                evidence = sample()
                evidence[i].update(fields)
                self.check(evidence)

    def test_no_release_requires_both_status_reads(self):
        for i in (6, 7):
            for fields in (dict(status="AVAILABLE_FOR_CHECK"), dict(reason="other"), dict(epoch=0),
                           dict(allowed=True), dict(work="other"), dict(project="other"), dict(edition="other"),
                           dict(total=84), dict(release="private")):
                evidence = sample()
                evidence[i].update(fields)
                self.assertEqual(self.check(evidence)["release_state"], "unverified")
