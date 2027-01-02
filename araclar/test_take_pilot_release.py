"""Disposable local evidence and synthetic panel replies only."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import timedelta
from io import BytesIO, StringIO
import json
from unittest import TestCase

from araclar import pilot_release, pilot_review, test_take_pilot_revision as fixtures
from backend import draft_pilot
from backend.pilot_mapping import PILOT, PLAN


class ReleaseTests(TestCase):
    def setUp(self):
        fixture = self.fixture = fixtures.RevisionTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        data = fixture.submitted()
        pilot_review.publish(pilot_review.build(data, review_only=True))
        self.mapping = fixture.draft.with_suffix(".mapping.json")
        self.rules = data["draft"]["rules"]
        self.pending = [dict(data["before"], ruleVersion=self.rules), data["inbox"],
                        dict(data["after"], ruleVersion=self.rules)]
        self.pending[1]["works"][0]["link"] = "private-link"

    def released(self):
        _, inbox, _ = deepcopy(self.pending)
        status = dict(project="film-agency", work=PILOT.remote_work, production=PILOT.production,
                      attempt=3, revision="v3", edition=PILOT.edition, epoch="private-epoch",
                      ruleVersion=self.rules,
                      status="AVAILABLE_FOR_CHECK", decision="APPROVED", allowed=False, total=85,
                      active=70, excluded=15, plans=[dict(scene=PILOT.scene, plan=PLAN)], release="private-release")
        inbox["works"][0].update(stage="APPROVED", active_release=status["release"])
        return [status, inbox, deepcopy(status)]

    def run_read(self, rows, expected="unverified", *, args=None):
        stream = BytesIO(rows if type(rows) is bytes else b"".join(
            draft_pilot.request_bytes(row) + b"\n" for row in rows))
        result = StringIO()
        with redirect_stdout(result):
            exit_code = pilot_release.main(stream, ["--stdio"] if args is None else args)
        self.assertEqual(exit_code, 2 if expected == "unverified" else 0)
        self.assertNotIn("private-", result.getvalue())
        *calls, summary = [json.loads(line) for line in result.getvalue().splitlines()]
        self.assertEqual(summary, dict(version=1, revision="v3", attempt=3, release=expected,
                                       checked_at=self.fixture.fixture.now.isoformat(), allowed=False,
                                       requires_director=True, submissions=0, max_live_spend_usd="0"))
        status = dict(tool="film_agency_status", arguments=dict(work=PILOT.remote_work))
        inbox = dict(tool="film_agency_inbox", arguments=dict(work=PILOT.remote_work, view="works"))
        self.assertEqual(calls, [status, inbox, status][:len(calls)])
        return calls

    def test_only_fresh_current_release_can_reach_binding(self):
        from unittest.mock import Mock
        from backend import pilot_binding

        for rows in (self.pending, self.released()):
            callback = Mock(side_effect=rows)
            if rows[-1].get("decision") == "APPROVED":
                result = pilot_release.current_release(callback)
                self.assertEqual(result, rows[-1])
                self.assertIsNot(result, rows[-1])
                self.assertEqual(pilot_binding._evidence(lambda: result)[0], result["epoch"])
            else:
                with self.assertRaisesRegex(ValueError, "Current pilot release"):
                    pilot_binding.bind(lambda: pilot_release.current_release(callback))
            self.assertEqual([v.args[0] for v in callback.call_args_list],
                             ["film_agency_status", "film_agency_inbox", "film_agency_status"])

    def test_only_scoped_reads_and_no_stored_authority(self):
        files = {p.name: p.read_bytes() for p in self.mapping.parent.iterdir() if p.is_file()}
        self.assertEqual(len(self.run_read(self.pending, "no_release")), 3)
        self.assertEqual(len(self.run_read(self.released(), "release_observed")), 3)
        self.assertEqual(files, {p.name: p.read_bytes() for p in self.mapping.parent.iterdir() if p.is_file()})

    def test_conflicting_or_incomplete_no_release_is_unverified(self):
        for delta in (dict(reason="unknown"), dict(allowed=True), dict(epoch="private-epoch"),
                      dict(revision="v2"), dict(attempt=2), dict(active=68), dict(production="another"),
                      dict(decision="APPROVED"), dict(error="private-error"), dict(release="private-release")):
            before, inbox, after = self.pending
            self.run_read([dict(before, **delta), inbox, dict(after, **delta)])
        for delta in (dict(revision="v2"), dict(active_release="private-release"), dict(stage="APPROVED")):
            rows = deepcopy(self.pending)
            rows[1]["works"][0].update(delta)
            self.run_read(rows)

    def test_release_requires_consistent_positive_evidence(self):
        for delta in (dict(epoch="0"), dict(epoch=PILOT.epoch), dict(epoch=True), dict(active=68),
                      dict(excluded=15.0), dict(decision=None), dict(reason="NO_RELEASE"),
                      dict(plans=[dict(scene=PILOT.scene, plan="other")]), dict(isError=True)):
            before, inbox, after = self.released()
            self.run_read([dict(before, **delta), inbox, dict(after, **delta)])
        for delta in (dict(stage="AWAITING_HUMAN_REVIEW"), dict(sent="other"), dict(source="other"),
                      dict(active_release="other"), dict(active_release=None), dict(attempt=3.0),
                      dict(epoch="another"), dict(decision="REVOKED")):
            rows = self.released()
            rows[1]["works"][0].update(delta)
            self.run_read(rows)
        for delta in (dict(epoch="other"), dict(release="changed"), dict(decision="REVOKED"),
                      dict(ruleVersion="changed")):
            rows = self.released()
            rows[2].update(delta)
            self.run_read(rows)

    def test_both_status_reads_must_use_the_submitted_rules(self):
        for rows in (deepcopy(self.pending), self.released()):
            for index in (0, 2):
                rows[index].pop("ruleVersion")
            self.run_read(rows)
            for index in (0, 2):
                rows[index]["ruleVersion"] = "other"
            self.run_read(rows)

    def test_ambiguous_results_and_duplicate_keys_are_rejected(self):
        for delta in (dict(works=[]), dict(next_works=2), dict(allowed=True), dict(isError=True)):
            rows = self.released()
            rows[1].update(delta)
            self.run_read(rows)
        self.run_read(b'{"allowed":false,"allowed":false}\n')
        self.run_read(b'{"extra":' + b"1"*131072 + b'}\n')
        self.run_read(b"")
        self.assertFalse(self.run_read(self.pending, args=[]))

    def test_changed_local_mapping_or_stale_exchange_cannot_count(self):
        stream = BytesIO(b"".join(draft_pilot.request_bytes(row) + b"\n" for row in self.released()))
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "Stale check"):
            pilot_release.observe(stream, (self.fixture.fixture.now - timedelta(hours=1)).isoformat())
        self.mapping.write_text("{}")
        self.assertFalse(self.run_read(self.released()))

    def single(self):
        before, inbox, after = self.released()
        record = inbox["works"][0]
        stamp = record["sent"]
        for row in (before, after):
            del row["decision"]
            row.update(updated=stamp, release=stamp, deliverable=False)
        record.update(active_release=stamp, approval=dict(
            mode="single", work=PILOT.remote_work, attempt=3, hash="a"*64, edition=PILOT.edition,
            at=stamp, declaredAt=stamp, count=70, excluded=15))
        return before, inbox, after

    def test_decision_comes_from_the_bound_inbox_event(self):
        from unittest.mock import Mock
        from backend import pilot_binding

        self.run_read(self.single(), "release_observed")
        status = pilot_release.current_release(Mock(side_effect=self.single()))
        self.assertEqual(status["decision"], "APPROVED")
        self.assertFalse(status["allowed"])
        self.assertEqual(pilot_binding._evidence(lambda: status)[0], status["epoch"])

    def test_missing_moved_or_conflicting_inbox_approval(self):
        for delta in (dict(mode="batch"), dict(count=69), dict(excluded=14), dict(work="other"),
                      dict(hash=None), dict(edition="changed"), dict(attempt=3.0), dict(at="other"),
                      dict(declaredAt="other"), dict(revoked=True)):
            rows = self.single()
            rows[1]["works"][0]["approval"].update(delta)
            self.run_read(rows)
        rows = self.single()
        del rows[1]["works"][0]["approval"]
        self.run_read(rows)
        for delta in (dict(updated="changed"), dict(deliverable=True), dict(decision=None)):
            rows = self.single()
            rows[2].update(delta)
            self.run_read(rows)
