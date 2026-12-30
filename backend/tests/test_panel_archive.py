"""No private data, network or authorization involved in synchronized mapping."""
from copy import deepcopy
from dataclasses import replace
import json
from unittest import TestCase
from unittest.mock import Mock

from backend import panel_archive as archive, panel_rehearsal as fixture


class ArchiveSyncTests(TestCase):
    def setUp(self):
        self.links = []
        self.responses = {}
        for work in fixture.FIXTURES:
            status, inbox, _ = [item for _, item in fixture._script(work, "matched")]
            self.responses[status["work"]] = (status, inbox)
            self.links.append(archive.ArchiveLink(
                work[:3], "E01", work, status["work"], status["production"], status["scene"],
                status["attempt"], status["revision"], status["edition"], status["active"], len(status["plans"]), ("P01",)))
        self.pin = self.sync()[1]

    def sync(self, pin=None, *, links=None, status=None):
        return archive.synchronize(links or (lambda: self.links),
                                   status or (lambda c: self.responses[c][0]),
                                   lambda c: self.responses[c][1], baseline=pin)

    def test_two_distinct_rounds_and_no_private_values_in_pin(self):
        result, pin = self.sync()
        self.assertEqual(result, dict(state="observed", allowed=False, matched=0, plans=0))
        self.assertNotIn("demo-", json.dumps(pin))
        self.assertNotIn("synthetic-", json.dumps(pin))
        seen = []
        result, verified = self.sync(pin, status=lambda c: seen.append(c) or self.responses[c][0])
        self.assertEqual(result, dict(state="archive_matched", allowed=False, matched=3, plans=4))
        self.assertEqual(pin, verified)
        self.assertEqual(seen, [x.remote_work for x in self.links for _ in range(2)])

    def test_different_epoch_release_or_plan_identity_invalidates_prior_observation(self):
        original = deepcopy(self.responses)
        for change in ("epoch", "release", "plans"):
            with self.subTest(change=change):
                self.responses = deepcopy(original)
                status, inbox = self.responses[self.links[0].remote_work]
                if change == "plans":
                    status["plans"][0]["plan"] = "P99"
                else:
                    status[change] = "new"
                    if change == "release":
                        inbox["works"][0]["active_release"] = "new"
                result, pin = self.sync(self.pin)
                self.assertEqual(result["state"], "plan_mismatch" if change == "plans" else "decision_changed")
                self.assertEqual(result["matched"], 0)
                self.assertIsNone(pin)
                self.assertIs(result["allowed"], False)

    def test_invalid_or_ambiguous_local_scope_skips_all_remote_reads(self):
        reader = Mock(side_effect=AssertionError)
        for patch in [dict(remote_work=self.links[1].remote_work), dict(episode=""),
                      dict(project="other"), dict(recorded_plans=()), dict(edition="outdated"),
                      dict(active_count=True), dict(attempt=True), dict(plan_count=0)]:
            rows = [replace(self.links[0], **patch), *self.links[1:]]
            result, pin = self.sync(self.pin, links=lambda: rows, status=reader)
            self.assertIn(result["state"], {"invalid_local_scope", "ambiguous_scope", "scope_changed"})
            self.assertIsNone(pin)
        reader.assert_not_called()

    def test_never_reuses_a_pin_on_unavailable_or_partial_responses(self):
        def offline(_):
            raise TimeoutError
        self.assertEqual(self.sync(self.pin, status=offline)[0]["state"], "unavailable")
        code = self.links[0].remote_work
        status, inbox = self.responses[code]
        for epoch in [None, "0", 1]:
            self.assertEqual(self.sync(self.pin, status=lambda _: dict(status, epoch=epoch))[0]["state"],
                             "missing_epoch")
        inbox["next_works"] = 1
        self.assertEqual(self.sync(self.pin)[0]["state"], "ambiguous")
        self.assertIsNone(self.sync()[1])

    def test_detects_mid_read_local_and_remote_changes(self):
        moving = Mock(side_effect=[self.links, self.links[:-1]])
        self.assertEqual(self.sync(self.pin, links=moving)[0]["state"], "changed_during_read")
        status = self.responses[self.links[0].remote_work][0]
        reader = Mock(side_effect=[status, dict(status, epoch="changed")])
        self.assertEqual(self.sync(self.pin, status=reader)[0]["state"], "changed_during_read")

    def test_work_identity_and_counts_come_from_independent_sources(self):
        first = self.links[0]
        for patch in [dict(production="elsewhere"), dict(revision="another"), dict(active_count=1),
                      dict(attempt=99), dict(scene="other"), dict(plan_count=3)]:
            result, pin = self.sync(links=lambda: [replace(first, **patch)])
            self.assertIn(result["state"], {"mismatch", "plan_mismatch"})
            self.assertIsNone(pin)
