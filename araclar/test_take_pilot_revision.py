"""Temporary synthetic v3 copies. No account, panel or real approval data."""
import json
import subprocess
from unittest import TestCase

from araclar import pilot_approval, pilot_decision, pilot_revision, test_take_pilot_decision as fixtures
from backend import db, draft_pilot, pilot_snapshot


class RevisionTests(TestCase):
    def setUp(self):
        # Use the same isolated, approved synthetic proposal as the director sheet tests.
        fixture = fixtures.DecisionTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.approve_amendment(fixture.amendment())
        self.amendment = fixture.amendment_path
        self.source = fixture.folder / "pilot-v2.json"
        # Fill the synthetic receipt fixture's minimal scene with the reference engine's fields.
        script = """
const K = require('./kurallar/kurallar.js')(require('./kurallar/kabul.json'))
const sample = JSON.parse(require('node:fs').readFileSync(0, 'utf8'))
const d = K.empty()
d.c.flags = sample.c.flags
for (const [k,v] of Object.entries(d.c.flags)) if (!v) d.c.reasons[k]='Scope exclusion '+k
for (const field of K.fields(d)) d.c.v[field.id]='Synthetic detail '+field.id
Object.assign(d.c.v, sample.c.v)
const record = k => Object.fromEntries(K.cols(d,k).map(([key])=>[key,'Synthetic detail '+key]))
for (const k of K.entityList(d)) d.c[k]=[{...record(k),id:k}]
Object.assign(d.c.scenes[0],sample.c.scenes[0],{place:'places',people:'cast',things:'props'})
d.t.plans=[{...record('plans'),...sample.t.plans[0],previous:'başlangıç',ref:'Plan v2 · c.v.source'}]
d.t.checks=sample.t.checks
process.stdout.write(JSON.stringify(d))
"""
        self.original = subprocess.run(["node", "-e", script], cwd=db.ROOT, input=self.source.read_bytes(),
                                       capture_output=True, timeout=15, check=True).stdout
        self.source.write_bytes(self.original)

    def test_offline_revision_preserves_content_and_resets_reviews(self):
        source, _, _ = pilot_decision._documents()
        draft = pilot_revision.build()
        self.assertEqual(draft["c"]["v"]["source"], draft_pilot.PROMPT)
        self.assertEqual(draft["c"]["scenes"], source["c"]["scenes"])
        self.assertIn("0.70 USD", draft["c"]["v"]["schedule"])
        self.assertIn("0.13 USD", draft["t"]["checks"]["13.2"]["answer"])
        self.assertIn("0.57 USD", draft["t"]["checks"]["13.2"]["answer"])
        self.assertIn("Kling", draft["c"]["outputs"][0]["audio"])
        self.assertEqual(draft["t"]["plans"][0]["ref"], "Plan v3 · c.v.source")
        for key, row in draft["t"]["checks"].items():
            self.assertEqual(row["ref"], source["t"]["checks"][key]["ref"].replace(" v2", " v3"))
            self.assertIs(row["ok"], False)
        self.assertEqual(draft["c"]["queries"], [])
        self.assertIsNone(draft["confirm"])
        self.assertIsNone(draft["t"]["release"])
        self.assertIsNone(draft["out"]["release"])
        report = pilot_revision.prepare()
        self.assertEqual((report["active"], report["excluded"], report["questions"]), (70, 15, 0))
        self.assertEqual(report["local_check"], "BLOCKED")
        self.assertTrue(report["requires_director"])
        self.assertFalse(report["allowed"] or report["submitted"])
        self.assertEqual(report["max_live_spend_usd"], "0")
        self.assertFalse(list(pilot_approval._folder().glob("*.v3.json")))
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_write_is_private_create_only_and_preserves_v2(self):
        result = pilot_revision.prepare(write=True)
        self.assertEqual(result, pilot_revision.prepare(write=True))
        path = pilot_approval._folder() / (result["draft_sha256"] + ".v3.json")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(pilot_snapshot._read(path), pilot_revision.build())
        reading = path.with_suffix(".html")
        self.assertEqual(reading.stat().st_mode & 0o777, 0o600)
        html = reading.read_text()
        self.assertIn(result["draft_sha256"], html)
        self.assertIn("All 70 answers require human review", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("<form", html)
        self.assertIn("13.2 ·", html)
        path.write_text("{}")
        with self.assertRaises(ValueError):
            pilot_revision.prepare(write=True)
        self.assertEqual(path.read_text(), "{}")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_missing_or_mismatched_budget_and_changed_prompt_are_rejected(self):
        changed = json.loads(self.original)
        changed["c"]["v"]["source"] += " altered"
        self.source.write_text(json.dumps(changed))
        with self.assertRaises(ValueError):
            pilot_revision.build()
        self.source.write_bytes(self.original)
        receipt = pilot_snapshot._read(self.amendment)
        self.amendment.write_text(json.dumps(dict(receipt, combined_cap_usd="1.00")))
        with self.assertRaises(ValueError):
            pilot_revision.build()
        self.amendment.unlink()
        with self.assertRaises(ValueError):
            pilot_revision.build()
