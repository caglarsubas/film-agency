"""Read-only M1 comparisons run against the disposable PostgreSQL cluster only."""
from dataclasses import asdict
import os
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from backend import db, panel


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
