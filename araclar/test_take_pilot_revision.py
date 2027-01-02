"""Temporary synthetic v3 copies. No account, panel or real approval data."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import timedelta
from io import BytesIO, StringIO
import json
import subprocess
from unittest import TestCase
from unittest.mock import patch as mock_patch

from araclar import pilot_approval, pilot_decision, pilot_quota, pilot_review, pilot_revision
from araclar import test_take_pilot_decision as fixtures
from backend import db, draft_pilot, pilot_snapshot


class RevisionTests(TestCase):
    def setUp(self):
        # Use the same isolated, approved synthetic proposal as the director sheet tests.
        self.fixture = fixture = fixtures.DecisionTests()
        self.addCleanup(fixture.doCleanups)
        sample = pilot_snapshot.pattern_fixture()
        for row in sample["checks"].values():
            row["ref"] = "PILOT480 v2 · c.v.source"
        with mock_patch.object(pilot_snapshot, "pattern_fixture", return_value=sample):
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

    def submitted(self):
        fixture = self.fixture
        result = pilot_revision.prepare(write=True)
        self.draft = pilot_approval._folder() / (result["draft_sha256"] + ".v3.json")
        self.receipt = self.draft.with_suffix(".receipt.json")
        data = deepcopy(fixture.data)
        data["draft"] = pilot_revision.build()
        receipt = data["review"].copy()
        receipt.pop("items")
        receipt.update(attempt=3, revision="v3", source="Pictal-M1-pilot-v3.json",
                       sent=fixture.now.isoformat(timespec="milliseconds").replace("+00:00", "Z"))
        pilot_revision._publish(self.receipt, draft_pilot.request_bytes(receipt))
        data["review"] = dict(receipt, items=[])
        for key in ("inbox", "second_inbox"):
            data[key]["works"] = [deepcopy(receipt)]
        return data

    def test_review_replaces_every_proposal_without_elevating_authority(self):
        data = self.submitted()
        archive = self.fixture.reviewed.read_bytes()
        for policy_only in (True, False):
            packet = pilot_review.build(data, review_only=policy_only)
            self.assertEqual(packet["review"]["revision"], "v3")
            self.assertEqual(packet["panel_v3"]["attempt"], 3)
            self.assertEqual(packet["release"], "no_release")
            self.assertIs(packet["allowed"], False)
            self.assertTrue(packet["requires_director"])
            self.assertEqual((packet["submissions"], packet["max_live_spend_usd"]), (0, "0"))
            self.assertEqual({r["id"]: dict(answer=r["answer"], ref=r["ref"], ok=False)
                              for r in packet["review"]["decisions"]}, data["draft"]["t"]["checks"])
            pilot_review.publish(packet)
            pilot_review.publish(packet)
            output = self.draft.with_name(packet["brief_sha256"] + ".html")
            for path in (output, self.draft.with_suffix(".mapping.json")):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            html = output.read_text()
            self.assertIn("v3 submitted · Document passed", html)
            self.assertIn("Open archived v2 in Studio", html)
            self.assertNotIn("has not been submitted", html)
            self.assertNotIn("<script", html)
        self.assertEqual(self.fixture.reviewed.read_bytes(), archive)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_changed_response_or_expired_observation_holds_all_reports(self):
        data = self.submitted()
        for key, patch in (("before", dict(allowed=True)), ("after", dict(active_release="other")),
                           ("after", dict(epoch="1")), ("review", dict(items=["unresolved"])),
                           ("review", dict(total=False)), ("review", dict(next_offset=5)),
                           ("review", dict(attempt=2)), ("review", dict(stage="RELEASED")),
                           ("inbox", dict(next_works=3)), ("draft", dict(confirm=True))):
            with self.subTest(key=key, patch=patch), self.assertRaises(ValueError):
                pilot_review.build(dict(data, **{key: dict(data[key], **patch)}), review_only=True)
        for key in ("inbox", "second_inbox"):
            changed = deepcopy(data)
            changed[key]["works"][0]["counts"]["proposed"] = 69
            with self.assertRaises(ValueError):
                pilot_review.build(changed, review_only=True)
        for delta in (-1, 1):
            timestamp = (self.fixture.now + timedelta(seconds=delta)).isoformat()
            with self.assertRaises(ValueError):
                pilot_review.build(dict(data, checked_at=timestamp), review_only=True)
        self.fixture.clock.return_value += timedelta(hours=1)
        with self.assertRaises(ValueError):
            pilot_review.build(data, review_only=True)

    def test_receipt_requires_exact_approved_draft_and_unique_submission(self):
        data = self.submitted()
        receipt = json.loads(self.receipt.read_bytes())
        for patch in (dict(duplicate=True), dict(revision="v2"), dict(sent="bad"),
                      dict(allowed=0), dict(source="other"), dict(attempt=4)):
            self.receipt.write_text(json.dumps(dict(receipt, **patch)))
            with self.assertRaises(ValueError):
                pilot_review.build(data, review_only=True)
        self.receipt.write_text(json.dumps(receipt))
        data["draft"]["t"]["checks"]["13.2"]["answer"] += " changed"
        self.draft.write_text(json.dumps(data["draft"]))
        with self.assertRaises(ValueError):
            pilot_review.build(data, review_only=True)

    def test_only_read_tools_and_matching_attempt_on_each_page(self):
        data = self.submitted()
        text = json.dumps(data["draft"], ensure_ascii=False)
        first, last = text[:2500], text[2500:]
        offset = len(first.encode("utf-16-le")) // 2
        rows = [data["before"], data["inbox"], data["review"],
                dict(data["review"], chunk=first, next_offset=offset),
                dict(data["review"], chunk=last, next_offset=None), data["second_inbox"], data["after"]]

        def read():
            stream = BytesIO(b"".join(draft_pilot.request_bytes(row) + b"\n" for row in rows))
            return pilot_decision.observe(stream, version=3)

        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(read(), data)
        calls = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([r["tool"] for r in calls], ["film_agency_" + name for name in
                         ("status", "inbox", "review", "review", "review", "inbox", "status")])
        self.assertEqual([c["arguments"]["attempt"] for c in calls[2:5]], [3, 3, 3])
        for patch in (dict(attempt=2), dict(allowed=True), dict(release="other"), dict(next_offset=2)):
            rows[4] = dict(data["review"], chunk=last, next_offset=None)
            rows[4].update(patch)
            with redirect_stdout(StringIO()), self.assertRaises(ValueError):
                read()

    def test_submission_cannot_predate_amendment_even_if_panel_matches(self):
        data = self.submitted()
        early = (self.fixture.now - timedelta(seconds=1)).isoformat()
        for row in [data["review"], data["inbox"]["works"][0], data["second_inbox"]["works"][0]]:
            row["sent"] = early
        self.receipt.write_text(json.dumps(data["inbox"]["works"][0]))
        with self.assertRaisesRegex(ValueError, "No scope match"):
            pilot_review.build(data, review_only=True)

    def test_checklist_distinguishes_key_evidence_from_worker_and_director(self):
        data = self.submitted()
        f = self.fixture
        f.refresh(price="0.57")
        f.observe_limits()
        f.budget()
        for provider in ("brioi", "loopling"):
            pilot_quota.collect(provider, reader=f._native_read)
        for review_only in (False, True):
            packet = pilot_review.build(data, review_only=review_only)
            pilot_review.publish(packet)
            path = self.draft.with_name(packet["brief_sha256"] + ".review.json")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            sidecar = pilot_snapshot._read(path)
            self.assertEqual(sidecar.pop("brief_sha256"), packet["brief_sha256"])
            self.assertEqual(sidecar, packet["checklist"])
            self.assertEqual([r["provider_check"] for r in sidecar["takes"]], [not review_only] * 3)
            self.assertEqual([r["transport"] for r in sidecar["takes"]], ["mcp", "rest", "mcp"])
            self.assertEqual([r["cap_usd"] for r in sidecar["takes"]], ["0", "0.13", "0.57"])
            self.assertTrue(all(r["requires_director"] and not r["allowed"] for r in sidecar["takes"]))
            self.assertTrue(sidecar["budget_revision_matches"])
            self.assertFalse(sidecar["allowed"])
            self.assertEqual((sidecar["budget_worker_revision"], sidecar["revision"]), ("v3", "v3"))
            for secret in ("quote_ref", "prompt", "balance", "account", "challenge", "api_key"):
                self.assertNotIn(secret, path.read_text())
            self.assertIn("The worker targets v3 for all three takes", path.with_suffix("").with_suffix(".html").read_text())
        pilot_quota._file("loopling").write_text("{}")
        row = pilot_review.build(data)["checklist"]
        self.assertEqual([t["provider_check"] for t in row["takes"]], [True, True, False])

    def test_mutated_sheet_cannot_publish_another_plan_or_decision(self):
        packet = pilot_review.build(self.submitted(), review_only=True)
        packet["checklist"]["allowed"] = True
        with self.assertRaises(ValueError):
            pilot_review.publish(packet)
        packet["review_proposal"]["requests"][2]["transport"] = "rest"
        with self.assertRaises(ValueError):
            pilot_review._checklist(packet)
        self.assertFalse(list(self.draft.parent.glob("*.review.json")))

    def test_worker_rechecks_archived_v3_scope_across_all_three_routes(self):
        from dataclasses import replace
        from backend import submission_queue as ledger
        from backend.pilot_mapping import PILOT, PLAN
        from m3.contract import Scope

        packet = pilot_review.build(self.submitted(), review_only=True)
        scope = Scope(PILOT.project, PILOT.episode, PILOT.production, PILOT.local_work, 3, "v3", db.EDITION,
                      "offline-test", PILOT.scene, PLAN, "T01", "ai_video")
        takes = [ledger.Request(replace(scope, take=take), PILOT.remote_work, "fixture", "fixture",
                 name, alias, draft_pilot.PROMPT, loopling_mcp=name == "loopling",
                 budget_key_sha="1"*64 if name == "brioi" else None) for take, name, alias in (
                     ("T01", "higgsfield", "included"), ("T02", "brioi", "brioi-budget-pilot"),
                     ("T03", "loopling", "loopling-pilot"))]
        with self.assertRaisesRegex(ValueError, "^Unverified worker submission$"):
            pilot_review.verify_worker_scope(takes[0])
        pilot_review.publish(packet)
        for request in takes:
            self.assertIsNone(pilot_review.verify_worker_scope(request))
            for patch in (dict(attempt=2, revision="v2"), dict(epoch="0"), dict(epoch=PILOT.epoch),
                          dict(plan="other"), dict(take="T04")):
                with self.assertRaises(ValueError):
                    pilot_review.verify_worker_scope(replace(request, scope=replace(request.scope, **patch)))
            with self.assertRaises(ValueError):
                pilot_review.verify_worker_scope(replace(request, prompt="other"))
            with self.assertRaises(ValueError):
                replace(request, scope=replace(request.scope, plan="renamed")).wire
        for other in (replace(takes[1], account="regular", budget_key_sha=None),
                      replace(takes[2], account="regular", loopling_mcp=False)):
            with self.assertRaises(ValueError):
                pilot_review.verify_worker_scope(other)
        self.draft.with_suffix(".mapping.json").write_text(json.dumps(dict(packet["panel_v3"], allowed=True)))
        with self.assertRaises(ValueError):
            pilot_review.verify_worker_scope(takes[1])

    def test_reading_copy_covers_proposals_sources_and_exclusions_separately(self):
        from araclar import pilot_brief

        data = self.submitted()
        packet = pilot_review.build(data, review_only=True)
        guide = packet["guide"]
        previous = json.loads(self.original)["t"]["checks"]
        checks = data["draft"]["t"]["checks"]
        changed = {k: v["answer"] for k, v in previous.items() if v["answer"] != checks[k]["answer"]}
        self.assertEqual(guide["changes"], changed)
        self.assertEqual(set(guide["sources"]), set(checks))
        self.assertTrue(all(fields == [("c.v.source", draft_pilot.PROMPT)] for fields in guide["sources"].values()))
        excluded = {r["id"] for r in guide["exclusions"]}
        self.assertEqual(len(excluded), 15)
        self.assertFalse(set(checks) & excluded)
        self.assertEqual(set(checks) | excluded, {r["id"] for r in db.RULES})
        self.assertNotIn("sources", packet["checklist"])
        self.assertNotIn("guide", packet["checklist"])
        page = pilot_brief.render(packet)
        for text in ("Proje beyanı ve planlar", "Kararları ve kaynakları incele (70)",
                     "Kapsam dışı gerekçeleri (15)", "70 maddeyi onayla ve oturumlara aç", "14.1", "15.4"):
            self.assertIn(text, page)
        for element in ("<button", "<form", "<script", "<input", "<iframe"):
            self.assertNotIn(element, page)
        self.assertEqual(page.count("View source fields ("), 70)
        self.assertEqual(json.loads(self.draft.read_bytes()), data["draft"])

    def test_guide_rejects_missing_references_and_escapes_text(self):
        from araclar import pilot_brief, pilot_guide

        data = self.submitted()
        packet = pilot_review.build(data, review_only=True)
        v2, v3, _, draft, _ = pilot_review._submitted()
        for ref in ("PILOT480 v2 · c.v.source", "PILOT480 v3 · t.release", "PILOT480 v3 · c.v.unknown",
                    "PILOT480 v3 · c.cast.1.face", "PILOT480 v3 · ../escape"):
            altered = deepcopy(v3)
            altered["decisions"][0]["ref"] = ref
            with self.subTest(ref=ref), self.assertRaises((ValueError, KeyError)):
                pilot_guide.collect(v2, altered, draft)
        draft["c"]["reasons"]["voice"] = " "
        with self.assertRaises(ValueError):
            pilot_guide.collect(v2, v3, draft)
        attack = "<script>untrusted()</script>"
        packet["guide"]["exclusions"][0]["reason"] = attack
        packet["guide"]["plan"]["camera"] = attack
        packet["guide"]["sources"]["1.1"] = [("c.v.source", attack)]
        html = pilot_brief.render(packet)
        self.assertEqual(html.count("&lt;script&gt;untrusted()&lt;/script&gt;"), 3)
        self.assertNotIn(attack, html)
