"""Offline conformance of local routing and the unmodified reference engine."""
from dataclasses import asdict, replace
import json
import os
import subprocess
from unittest import TestCase, skipUnless
from unittest.mock import Mock

from psycopg.errors import UniqueViolation

from backend import db, panel


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "İzole PostgreSQL gerekir.")
class MappingTests(TestCase):
    def setUp(self):
        self.conn = self.enterContext(db.connect())
        self.enterContext(self.conn.transaction(force_rollback=True))
        self.a = db.scope_for(self.conn, "D01", "D01-S04", 2)

    def test_mapping_requires_exact_local_scope(self):
        source = Mock(wraps=panel.FixturePanel("normal"))
        for field, invalid in (("episode", "E02"), ("project", "D02"), ("work", "D01-S06"),
                               ("scene", "S06"), ("attempt", 1), ("epoch", "obsolete")):
            reply = panel.status(self.conn, replace(self.a, **{field: invalid}), source)
            self.assertEqual(reply["state"], "missing")
        self.conn.execute("DELETE FROM panel_mapping WHERE project_id='D01' AND work_id='D01-S04'")
        self.assertEqual(panel.status(self.conn, self.a, source)["state"], "missing")
        source.read.assert_not_called()

    def test_distinct_remote_codes_and_no_foreign_decision(self):
        source = Mock()
        source.read.return_value = dict(asdict(self.a), namespace="film-agency", allowed=True)
        self.assertEqual(panel.status(self.conn, self.a, source)["state"], "wrong_work")
        remote = source.read.call_args.args[0].work
        self.assertNotEqual(remote, self.a.work)
        source.read.return_value.update(work=remote)
        self.assertFalse(panel.status(self.conn, self.a, source)["allowed"])
        other = db.scope_for(self.conn, "D02", "D02-S04", 2)
        self.assertEqual(panel.status(self.conn, other, source)["state"], "wrong_work")
        self.assertNotEqual(source.read.call_args.args[0].work, remote)
        with self.assertRaises(UniqueViolation), self.conn.transaction():
            self.conn.execute("UPDATE panel_mapping SET remote_work=%s WHERE project_id='D02'", (remote,))

    def test_active_rules_and_permission_against_reference(self):
        script = """
const catalog = require('./kurallar/kabul.json')
const rules = require('./kurallar/kurallar.js')(catalog)
const fixture = require('./kurallar/test.js')
const flags = [['cast','wear','dynamic','audio','ai','digital'],
               ['cast','props','wear','dynamic','audio','ai','digital'],
               ['cast','props','voice','audio','ai','digital']]
const active = flags.map(items => {
    const d = rules.empty()
    for (const key of Object.keys(catalog.flags)) d.c.flags[key] = items.includes(key)
    return rules.rules(d).map(r => r.id)
})
process.stdout.write(JSON.stringify({active, sample: fixture(true)}))
"""
        probe = subprocess.run(["node", "-e", script], text=True, capture_output=True, cwd=db.ROOT,
                               check=True, timeout=15)
        reference = json.loads(probe.stdout)
        rows = self.conn.execute("""SELECT active FROM applications WHERE attempt=2
                                    ORDER BY project_id,work_id""")
        self.assertEqual([row["active"] for row in rows], reference["active"])
        result = subprocess.run(["node", "kurallar/kontrol.js", "cekim", "-"], text=True,
                                input=json.dumps(reference["sample"]), capture_output=True,
                                cwd=db.ROOT, timeout=15)
        self.assertEqual(result.returncode, 2)
        response = json.loads(result.stdout)
        self.assertTrue(response["locallyReady"])
        self.assertFalse(response["allowed"])
        self.assertFalse(panel.status(self.conn, self.a, panel.FixturePanel("normal"))["allowed"])
