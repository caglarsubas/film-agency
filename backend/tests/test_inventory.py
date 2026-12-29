from dataclasses import replace
from hashlib import sha256
import os
from unittest import TestCase

from backend import db, inventory as inv


class TestInventory(TestCase):
    def setUp(self):
        self.assertTrue(os.environ.get('FILM_TEST_SOCKET'), 'İzole test veritabanı gerekli.')
        self.conn = self.enterContext(db.connect())
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.entry = inv.Entry('fixture', 'v1', 'S04.txt', 3, sha256(b'abc').hexdigest())
        self.link = inv.Match('D01', 'fixture', 'v1', 'D01-S04', 2, b'abc')

    def test_demo_same_names_distinct_identities_no_name_assignment(self):
        self.assertEqual(inv.demo(self.conn), dict(total=3, inserted=3, matched=1, pending=2))
        self.assertEqual(inv.demo(self.conn), dict(total=3, inserted=0, matched=1, pending=2))
        rows = self.conn.execute("""SELECT name,work_id FROM inventory_preview
            WHERE project_id='D01' AND source_id LIKE 'demo-%' ORDER BY source_id""").fetchall()
        self.assertEqual([(r['name'], r['work_id']) for r in rows],
                         [('S04.txt', 'D01-S06'), ('S04.txt', None), ('S06.txt', None)])

    def test_resolve_pending_without_downgrade_or_reassignment(self):
        pending = replace(self.entry, sha=None)
        self.assertEqual(inv.rehearse(self.conn, 'D01', [pending, pending])['pending'], 1)
        self.assertEqual(inv.rehearse(self.conn, 'D01', [self.entry], [self.link]),
                         dict(total=1, inserted=0, matched=1, pending=0))
        self.assertEqual(inv.rehearse(self.conn, 'D01', [pending])['matched'], 1)
        with self.assertRaises(ValueError):
            inv.rehearse(self.conn, 'D01', [self.entry], [replace(self.link, work_id='D01-S06')])

    def test_project_scope_and_distinct_versions(self):
        self.assertEqual(inv.rehearse(self.conn, 'D01', [self.entry], [self.link])['matched'], 1)
        self.assertEqual(inv.rehearse(self.conn, 'D02', [self.entry])['pending'], 1)
        second = replace(self.entry, version='v2', sha=sha256(b'def').hexdigest())
        self.assertEqual(inv.rehearse(self.conn, 'D01', [self.entry, second]),
                         dict(total=2, inserted=1, matched=1, pending=1))

    def test_mismatches_refused(self):
        for change in (dict(project_id='D02'), dict(work_id='D02-S04'), dict(attempt=1),
                       dict(raw=b'ab'), dict(raw=b'def'), dict(version='v2'), dict(source_id='missing')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                inv.rehearse(self.conn, 'D01', [self.entry], [replace(self.link, **change)])
        for change in (dict(sha=None), dict(sha='bad'), dict(size_bytes=2), dict(size_bytes=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                inv.rehearse(self.conn, 'D01', [replace(self.entry, **change)], [self.link])
        self.assertEqual(inv.rehearse(self.conn, 'D01', [self.entry])['inserted'], 1)

    def test_changed_identity_rolls_back_whole_batch(self):
        inv.rehearse(self.conn, 'D01', [self.entry])
        new = replace(self.entry, source_id='a-first')
        changed = replace(self.entry, sha=sha256(b'xyz').hexdigest())
        for rows in ([self.entry, changed], [new, changed]):
            with self.assertRaises(ValueError):
                inv.rehearse(self.conn, 'D01', rows)
        self.assertEqual(inv.rehearse(self.conn, 'D01', [new])['inserted'], 1)
