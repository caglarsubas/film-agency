"""Synthetic Studio archive, exercising discovery, exclusion, persistence and delayed scoring."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np

from araclar import agent_watch as watch, agent_watch_service
from araclar.test_take_agent_timing import VIEW, sequence


def key(text):
    return sha256(text.encode()).hexdigest()


class WatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.state = self.root/"validation-watch"
        self.index = self.root/"collected/view/collection.json"
        for path in ["drafts/receipts", "drafts/media", "collected/receipts", "collected/view",
                     "validation-watch", "validation-watch/scopes", "validation-watch/labels"]:
            (self.root/path).mkdir(mode=0o700, parents=True, exist_ok=True)
        self.items = []
        self.publish()
        self.samples = {}
        self.rng = np.random.default_rng(42)
        self.old = self.sample()
        path = self.state/"previous.npz"
        np.savez(path, features=self.old, ends=np.array([64], np.int64))
        self.policy = dict(banks={"previous": watch.cases.digest(path)}, sources=[key("known")],
                           jobs=[key("job")], prompts=[key("prompt")], templates=[])
        self.pin = self.save()
        watch.scan(self.root, self.pin, initialize=True)
        self.features = self.enterContext(patch.object(watch.agent_novelty, "signature",
                                         side_effect=lambda p: self.samples[watch.cases.digest(p)]))
        self.enterContext(patch.object(watch.agent_checks, "clock", return_value=64))
        self.enterContext(patch.object(watch.cases.agent_faces, "faces", return_value={}))
        self.enterContext(patch.object(watch.agent_checks, "_pixels", return_value=sequence()))

    def save(self):
        path = self.state/"policy.json"
        path.write_text(json.dumps(self.policy))
        return watch.cases.digest(path)

    def sample(self):
        return self.rng.integers(30, 200, (64, 576)).astype(np.float32)

    def publish(self):
        data = dict(version=1, checked_at=1, providers=[dict(provider=p, status="complete", seen=1, failed=0)
                    for p in watch.collected.PROVIDERS], items=self.items)
        self.index.write_text(json.dumps(data))

    def add(self, name, provider="brioi", *, prompt=None, publish=True, scoped=True):
        h = key(name)
        source = dict(path="collected/"+h+".mp4", sha256=h, size=len(name))
        record = dict(provider=provider, job_key=key("job"+name), model="synthetic", created=2,
                      prompt_sha256=key(prompt or "prompt"+name), width=800, height=450, frames=64, fps=24.,
                      source=source)
        receipt = self.root/"collected/receipts"/(record["job_key"]+".json")
        receipt.write_text(json.dumps(record))
        (self.index.parent/(h+".mp4")).write_text(name)
        record.update(shots=[dict(project="sample", work="main", revision="r1", plan="A", take="one")],
                      suggestions=[], conflict=False)
        self.items.append(record)
        self.samples[h] = self.sample()
        if scoped:
            self.assign(h)
        if publish:
            self.publish()
        return h

    def assign(self, h):
        data = dict(sha256=h, project="sample", plan="A", work="main", view=VIEW.model_dump())
        (self.state/"scopes"/(h+".json")).write_text(json.dumps(data))

    def label(self, h, **changes):
        data = dict(sha256=h, job_key=self.items[0]["job_key"], kind="timing", expected="delayed",
                    independent=True, closure=22, rise=40)
        data.update(changes)
        (self.state/"labels"/(h+".json")).write_text(json.dumps(data))

    def scan(self):
        status = watch.scan(self.root, self.pin)
        self.assertFalse(status["allowed"])
        self.assertTrue(status["requires_director"])
        self.assertEqual(status["submissions"], 0)
        return status

    def test_all_providers_and_later_scores_are_idempotent(self):
        for provider in watch.collected.PROVIDERS:
            self.add(provider, provider)
        first = self.scan()
        self.assertEqual(len(first["trials"]), 3)
        self.assertEqual(first["scored"], 0)
        self.assertEqual(self.scan()["trials"], first["trials"])
        self.label(key("higgsfield"))
        second = self.scan()
        self.assertEqual(second["scored"], 1)
        by_key = {r["sha256"]: r for r in second["trials"]}
        trial = by_key[key("higgsfield")]
        self.assertEqual(trial["score"]["timing"], "exact")
        self.assertEqual(trial["score"]["outcome"], "match")
        self.assertFalse(trial["allowed"])
        self.assertTrue(trial["requires_director"])
        self.label(key("higgsfield"), closure=21)
        self.assertEqual(self.scan()["scored"], 0)
        self.assertEqual(self.features.call_count, 3)

    def test_prior_reuse_siblings_and_new_reversals_never_enter_trials(self):
        self.add("one")
        self.scan()
        self.samples[self.add("old")] = self.old[::-1]
        self.samples[self.add("reused")] = self.samples[key("one")][::-1]
        self.add("repeat", prompt="promptone")
        self.add("oldprompt", prompt="prompt")
        self.assertEqual(self.scan()["reasons"], {"overlap": 2, "related": 2})
        self.assertEqual(len(self.scan()["trials"]), 1)
        self.assertEqual(self.features.call_count, 3)

    def test_pending_receipt_requires_stable_assignment_and_source(self):
        h = self.add("take", scoped=False, publish=False)
        self.assertEqual(self.scan()["queue"][h], "awaiting_index")
        self.publish()
        self.assertEqual(self.scan()["queue"][h], "awaiting_scope")
        self.assign(h)
        path = self.index.parent/(h+".mp4")
        path.write_text("copy")
        self.assertEqual(self.scan()["queue"][h], "verification_failed")
        path.write_text("take")
        self.assertEqual(len(self.scan()["trials"]), 1)

    def test_daily_receipt_not_indexed_is_pending(self):
        name = str(uuid4())
        h = key("daily")
        row = dict(id=name, sha256=h, bytes=42, frames=64, fps=24., width=800, height=450,
                   created=1., model="synthetic")
        (self.root/"drafts/receipts"/(name+".json")).write_text(json.dumps(row))
        self.assertEqual(self.scan()["queue"], {h: "awaiting_index"})
        self.features.assert_not_called()

    def test_reassignment_blocks_even_a_matching_label(self):
        h = self.add("clip")
        self.scan()
        self.label(h)
        self.items[0]["shots"][0]["revision"] = "r2"
        self.publish()
        self.assertEqual(self.scan()["trials"][0]["status"], "assignment_review")

    def test_inconclusive_and_unbound_labels_do_not_count(self):
        h = self.add("hold")
        self.label(h, job_key=key("wrong"))
        self.assertEqual(self.scan()["trials"][0]["status"], "label_review")
        self.label(h, expected="unclear", closure=None, rise=None)
        result = self.scan()
        self.assertEqual(result["scored"], 0)
        self.assertEqual(result["trials"][0]["status"], "inconclusive")

    def test_edit_and_multiple_assignment_guards(self):
        h = self.add("ambiguous")
        row = self.items[0]
        row["shots"].append(dict(row["shots"][0], take="two"))
        self.publish()
        self.assertEqual(self.scan()["queue"][h], "awaiting_match")
        row["shots"].pop()
        row["disputed"] = True
        self.publish()
        self.assertEqual(self.scan()["queue"][h], "awaiting_match")
        self.features.assert_not_called()

    def test_missing_bank_and_changed_pending_prediction_fail_closed(self):
        self.add("pending")
        self.scan()
        with sqlite3.connect(self.state/"ledger.sqlite") as db:
            db.execute("UPDATE trials SET prediction='{}'")
        db.close()
        with self.assertRaises(ValueError):
            self.scan()
        (self.state/"ledger.sqlite").unlink()
        with self.assertRaises(ValueError):
            self.scan()
        (self.state/"previous.npz").unlink()
        with self.assertRaises(ValueError):
            watch.scan(self.root, self.pin, initialize=True)

    def test_refuse_changed_manifest_and_reinitialization(self):
        with self.assertRaises(ValueError):
            watch.scan(self.root, self.pin, initialize=True)
        self.policy["jobs"] = []
        self.save()
        with self.assertRaises(ValueError):
            self.scan()

    def test_automatic_template_transfer_requires_matching_work_and_opening(self):
        h = self.add("target", scoped=False)
        reference = self.add("known", scoped=False)
        policy = watch.Policy.model_validate(self.policy)
        rule = watch.cases.Rule(project="sample", work="other", plan="A", sha256=reference, view=VIEW)
        policy.templates.append(rule)
        with patch.object(watch.Policy, "model_validate_json", return_value=policy):
            self.assertEqual(self.scan()["queue"][h], "awaiting_scope")
            rule.work = "main"
            with patch.object(watch.cases, "align", return_value=None):
                self.assertEqual(self.scan()["queue"][h], "layout_review")
            self.assertEqual(len(self.scan()["trials"]), 1)

    def test_evidence_is_committed_before_any_label_is_read(self):
        h = self.add("timing")
        self.label(h)
        read = watch._read

        def check(path, *args):
            if path.parent == self.state/"labels":
                db = sqlite3.connect(self.state/"ledger.sqlite")
                try:
                    text, seal = db.execute("SELECT prediction, seal FROM trials").fetchone()
                    self.assertEqual(key(text), seal)
                finally:
                    db.close()
            return read(path, *args)

        with patch.object(watch, "_read", side_effect=check):
            self.assertEqual(self.scan()["scored"], 1)

    def test_pending_duplicate_is_a_conflict(self):
        h = self.add("one")
        entry = self.items[0]
        receipt = self.root/"collected/receipts"/(entry["job_key"]+".json")
        data = json.loads(receipt.read_bytes())
        data["job_key"] = key("other")
        (receipt.parent/(data["job_key"]+".json")).write_text(json.dumps(data))
        self.assertEqual(self.scan()["queue"][h], "conflict")
        self.features.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "Native macOS file notifications")
    def test_successive_notifications_and_periodic_recheck(self):
        events = agent_watch_service.agent_watch_events
        calls = []

        def fire(cmd, check):
            calls.append(cmd)
            if len(calls) <= 2:
                (self.state/"labels"/str(len(calls))).touch()
            elif len(calls) == 4:
                raise StopIteration

        with (patch.object(events.subprocess, "run", side_effect=fire), patch.object(events, "INTERVAL", .2),
              patch.object(events.time, "sleep") as debounce, self.assertRaises(StopIteration)):
            events.listen(self.root, self.pin)
        self.assertEqual(debounce.call_count, 2)
        self.assertEqual(calls, [events.command(self.root, self.pin)]*4)

    def test_service_is_local_and_event_driven(self):
        config = agent_watch_service.definition(self.root, self.state, Path("/bin/python"), self.pin)
        self.assertTrue(config["RunAtLoad"])
        events = agent_watch_service.agent_watch_events
        self.assertTrue(config["KeepAlive"])
        self.assertEqual(events.INTERVAL, 900)
        self.assertIn("validation-watch/labels", events.FOLDERS)
        self.assertIn("collected/view", events.FOLDERS)
        self.assertIn("araclar.agent_watch_events", config["ProgramArguments"])
        self.assertIn("araclar.agent_watch", events.command(self.root, self.pin))
        self.assertNotIn("--initialize", config["ProgramArguments"])
        self.assertNotIn("http", json.dumps(config))
