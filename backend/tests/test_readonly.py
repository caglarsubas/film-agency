"""Read-only M1 comparisons run against the disposable PostgreSQL cluster only."""
from dataclasses import asdict, replace
from io import BytesIO, StringIO
import json
import os
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from backend import db, panel, panel_check


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "İzole PostgreSQL gerekir.")
class ReadOnlyTests(TestCase):
    def test_uses_read_only_transactions_and_releases_connection(self):
        lookup = panel.binding
        connections = []

        def observe(conn, project, work):
            connections.append(conn)
            setting = conn.execute("SHOW transaction_read_only").fetchone()
            self.assertEqual(setting["transaction_read_only"], "on")
            return lookup(conn, project, work)

        with patch.object(panel, "binding", side_effect=observe):
            first = panel.snapshot("D01", "D01-S04")
            self.assertTrue(connections[0].closed)
            self.assertEqual(first, panel.snapshot("D01", "D01-S04"))
            self.assertTrue(connections[1].closed)
        self.assertEqual(first.edition, db.EDITION)
        self.assertEqual(first.episode, "E01")
        self.assertNotIn(first.epoch, repr(first))

    def test_requires_exact_project_and_work(self):
        self.assertIsNone(panel.snapshot("D02", "D01-S04"))
        self.assertIsNone(panel.snapshot("D01", "S04"))
        first = panel.snapshot("D01", "D01-S04")
        other = panel.snapshot("D02", "D02-S04")
        self.assertEqual(first.scene, other.scene)
        self.assertNotEqual(first.remote_work, other.remote_work)
        self.assertNotEqual(first, panel.snapshot("D01", "D01-S06"))

    def test_status_is_compatible_with_read_only_and_rejects_coercion(self):
        with db.connect() as conn:
            scope = db.scope_for(conn, "D01", "D01-S04", 2)
        with db.connect() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            answer = panel.status(conn, scope, panel.FixturePanel("normal"))
            self.assertEqual(answer["state"], "normal")
            self.assertFalse(answer["allowed"])
        source = Mock()
        for invalid in (2.0, True, "2", None):
            source.read.return_value = dict(asdict(scope), namespace="film-agency", attempt=invalid)
            answer = panel.evaluate(scope, source)
            self.assertEqual(answer["state"], "missing")
            self.assertFalse(answer["allowed"])


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "İzole PostgreSQL gerekir.")
class IndependentStatusTests(TestCase):
    def setUp(self):
        self.args = ("D01", "E01", "D01-S04", "demo-D01-S04")
        self.row = dict(work="demo-D01-S04", attempt=2, revision="v2", edition=db.EDITION,
                        epoch="demo-D01-S04-2", project="film-agency", production="Kıyı Hattı",
                        plans=[dict(scene="S04", plan="P01")], total=85, active=68, excluded=17,
                        release="synthetic",
                        status="AVAILABLE_FOR_CHECK", allowed=True, detail="private-sentinel")
        self.record = dict(work="demo-D01-S04", attempt=2, revision="v2", edition=db.EDITION,
                           scenes=["S04"], plans=1, active_release="synthetic",
                           counts=dict(total=85, active=68, excluded=17))
        self.inbox = dict(works=[self.record], next_works=None)

    def compare(self, row, inbox=None):
        reader = Mock(return_value=row)
        works = Mock(return_value=self.inbox if inbox is None else inbox)
        result = panel.verify_mapping(*self.args, reader, works)
        self.assertEqual([c.args for c in reader.call_args_list], [("demo-D01-S04",)] * 2)
        works.assert_called_once_with("demo-D01-S04")
        self.assertIs(result["allowed"], False)
        self.assertNotIn("private-sentinel", str(result))
        self.assertNotIn(self.row["epoch"], str(result))
        return result

    def test_exact_match_does_not_grant_permission(self):
        self.assertEqual(self.compare(self.row)["state"], "matched")

    def test_each_required_field_is_independent(self):
        for key in ("work", "attempt", "edition", "revision", "epoch"):
            with self.subTest(field=key):
                answer = self.compare({k: v for k, v in self.row.items() if k != key})
                self.assertEqual(answer["state"], "incomplete")
                self.assertEqual(answer["missing"], [key])
        for key, value in dict(work="OTHER", attempt=2.0, revision="v1", epoch="other",
                               edition="0" * 64, project="D01", production="OTHER", scene="S06").items():
            with self.subTest(field=key):
                answer = self.compare(dict(self.row, **{key: value}))
                self.assertEqual(answer["state"], "mismatch")
                self.assertEqual(answer["different"], [key])

    def test_rule_counts_must_match_in_three_places(self):
        absent = dict(self.inbox, works=[dict(self.record, counts=None)])
        self.assertEqual(self.compare(self.row, absent)["missing"], ["counts"])
        for field in ("active", "excluded", "total"):
            for value in (0, str(self.row[field]), False):
                counts = dict(self.record["counts"], **{field: value})
                inbox = dict(self.inbox, works=[dict(self.record, counts=counts)])
                self.assertEqual(self.compare(self.row, inbox)["different"], [field])
                self.assertEqual(self.compare(dict(self.row, **counts))["different"], [field])

    def test_only_explicit_target_may_be_read(self):
        reader = Mock()
        for index, key in enumerate(("D02", "E02", "D01-S06", "demo-D01-S06")):
            args = list(self.args)
            args[index] = key
            self.assertEqual(panel.verify_mapping(*args, reader, reader)["state"], "unmapped")
        reader.assert_not_called()

    def test_absent_failure_and_unreleased_are_distinct(self):
        empty = dict(works=[], next_works=None)
        blocked = dict(project="film-agency", work=self.args[-1], status="BLOCKED", reason="NO_RELEASE")
        self.assertEqual(self.compare(blocked, empty)["state"], "not_found")
        self.assertEqual(self.compare(dict(blocked, work="wrong"), empty)["state"], "mismatch")
        self.assertEqual(self.compare(self.row, empty)["state"], "inconsistent")
        self.assertEqual(self.compare({}, empty)["state"], "invalid_response")
        self.assertEqual(self.compare(dict(self.row, isError=True))["state"], "invalid_response")
        self.assertEqual(self.compare([self.row, self.row])["state"], "invalid_response")
        self.assertEqual(self.compare(dict(self.row, reason="NO_RELEASE"))["state"], "no_release")
        for failure in (TimeoutError(), ConnectionError()):
            reader = Mock(side_effect=failure)
            self.assertEqual(panel.verify_mapping(*self.args, reader, Mock())["state"], "unavailable")
            reader.assert_called_once()

    def test_decision_changed_during_read(self):
        first = panel.snapshot(self.args[0], self.args[2])
        for key in ("epoch", "remote_work", "revision", "scene"):
            new = replace(first, **{key: "changed"})
            with patch.object(panel, "snapshot", side_effect=[first, new]):
                self.assertEqual(self.compare(self.row)["state"], "changed_during_read")

    def test_scoped_list_cannot_be_ambiguous_or_belong_to_another_work(self):
        for ambiguous in (dict(self.inbox, next_works=1), dict(self.inbox, works=[self.record] * 2)):
            self.assertEqual(self.compare(self.row, ambiguous)["state"], "ambiguous")
        for field, wrong in dict(work="OTHER", revision="v1", attempt=1, active_release="old",
                                 scenes=["S06"], plans=2, edition="other").items():
            inbox = dict(self.inbox, works=[dict(self.record, **{field: wrong})])
            self.assertEqual(self.compare(self.row, inbox)["different"], [field])

    def test_plan_scope_and_remote_version_must_stay_stable(self):
        for plans in ([dict(scene="S06", plan="P01")], self.row["plans"] * 2):
            self.assertEqual(self.compare(dict(self.row, plans=plans))["different"], ["plans"])
        reader = Mock(side_effect=[self.row, dict(self.row, epoch="newer")])
        result = panel.verify_mapping(*self.args, reader, Mock(return_value=self.inbox))
        self.assertEqual(result["state"], "changed_during_read")

    def run_bridge(self, replies, work="D01-S04"):
        stream = StringIO()
        code = panel_check.check(work, BytesIO(replies), stream)
        raw = stream.getvalue()
        self.assertNotIn("private-sentinel", raw)
        self.assertNotIn(self.row["epoch"], raw)
        messages = [json.loads(line) for line in raw.splitlines()]
        result = messages.pop()["result"]
        self.assertFalse(result["allowed"])
        return code, messages, result["state"]

    def test_bridge_limits_requests_to_fixed_demo_scope_and_returns_no_data(self):
        for work in panel_check.DEMOS:
            binding = panel.snapshot(panel_check.DEMOS[work], work)
            remote = "demo-" + work
            counts = dict(total=85, active=binding.active_count, excluded=85 - binding.active_count)
            row = dict(self.row, work=remote, production=binding.production, epoch=binding.epoch,
                       plans=[dict(scene=binding.scene, plan="P01")], **counts)
            record = dict(self.record, work=remote, scenes=[binding.scene], counts=counts)
            replies = [row, dict(self.inbox, works=[record]), row]
            code, messages, state = self.run_bridge(b"".join(json.dumps(v).encode() + b"\n" for v in replies), work)
            status = {"tool": "film_agency_status", "arguments": {"work": remote}}
            inbox = {"tool": "film_agency_inbox", "arguments": {"work": remote, "view": "works"}}
            self.assertEqual(messages, [status, inbox, status])
            self.assertEqual((code, state), (0, "matched"))
        with self.assertRaises(KeyError):
            self.run_bridge(b"", "OTHER")

    def test_bridge_rejects_unavailable_or_invalid_inputs(self):
        for raw in (b"", b"{", b"!private-sentinel\n", b"[]\n", b'{"isError":true}\n',
                    b'{"large":"' + b"a" * 262144 + b'"}\n'):
            code, messages, state = self.run_bridge(raw)
            self.assertEqual((code, len(messages), state), (2, 1, "unavailable"))
        blocked = b'{"work":"demo-D01-S04","project":"film-agency","status":"BLOCKED"}\n'
        code, messages, state = self.run_bridge(blocked + b'{"works":[],"next_works":null}\n' + blocked)
        self.assertEqual((code, len(messages), state), (2, 3, "not_found"))
