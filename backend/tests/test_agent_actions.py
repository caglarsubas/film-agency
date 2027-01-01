"""Action observers use separate samples and never receive the required option."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import agent_actions as actions
from araclar import agent_vision as vision
from backend.tests.test_pilot_videos import make_clip


class LocalActions(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("unexpected network")))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.pins = dict(zip(actions.OBSERVERS, ("a"*64, "b"*64), strict=True))
        self.pin = self.enterContext(patch.object(vision, "local_models", return_value=self.pins))
        self.check = actions.Action(kind="object", question="What is visible in the palm?",
                                    choices=["Palm is empty", "A key", "A cup"], required=0)
        self.calls = []
        self.answers = [2, 2]
        self.chat = self.enterContext(patch.object(vision, "request", side_effect=self.respond))

    def respond(self, path, body):
        self.assertEqual(path, "chat")
        self.calls.append(body["messages"][0]["content"])
        response = dict(observation="Private raw reading", first=0, last=2, choice=self.answers.pop(0))
        return dict(model=body["model"], done=True, done_reason="stop", message=dict(content=json.dumps(response)))

    def run_check(self, check=None):
        with patch.object(vision, "decode", side_effect=lambda p, idx, **kwargs: list(map(str, idx))):
            return actions.examine(self.root/"clip.mp4", 14, 42, [check or self.check], self.root)

    def test_disjoint_samples_and_bounds(self):
        for length in range(8, 601):
            a, b = actions.samples(57, 57+length)
            self.assertEqual(len(a), min(8, length//2))
            self.assertEqual(len(a), len(b))
            self.assertEqual(len(set(a+b)), 2*len(a))
            self.assertTrue(57 <= min(a+b) <= max(a+b) < 57+length)
            self.assertEqual(a, sorted(a))
            self.assertEqual(b, sorted(b))
        for patch_data in [dict(required=3), dict(required=True), dict(choices=["Key", " KEY "]),
                           dict(start=2), dict(end_exclusive=3), dict(kind="approve"), dict(approved=True)]:
            with self.assertRaises(ValueError):
                actions.Action.model_validate(self.check.model_dump() | patch_data)
        for a, b in [(1, 28), (23, 45), (14, 21), (14, 14)]:
            with self.assertRaises(ValueError):
                self.run_check(self.check.model_copy(update=dict(start=a, end_exclusive=b)))
        self.chat.assert_not_called()

    def test_grounding_privacy_and_reversed_order(self):
        self.answers = [3, 1]
        (signal,), records = self.run_check()
        self.assertEqual(signal.state, "flag")
        self.assertIn("A cup", signal.note)
        self.assertNotIn("Private", signal.note)
        self.assertNotIn("required", str(self.calls))
        self.assertIn('"1": "Palm is empty"', self.calls[0])
        self.assertIn('"3": "Palm is empty"', self.calls[1])
        views = records[0]["views"]
        self.assertEqual(signal.frames, sorted(f for view in views for f in view["frames"]))
        digest = actions.archive_evidence(self.root, records, "a"*64)
        self.assertNotEqual(digest, actions.archive_evidence(self.root, records, "b"*64))
        proof = self.root/("action-proof-"+digest+".json")
        self.assertEqual(sha256(proof.read_bytes()).hexdigest(), digest)
        proof.write_text("{}")
        with self.assertRaises(ValueError):
            actions.archive_evidence(self.root, records, "a"*64)
        # Changing the requirement cannot change the original observations.
        (other,), _ = self.run_check(self.check.model_copy(update=dict(required=2)))
        self.assertEqual(other.state, "supported")
        self.assertEqual(self.chat.call_count, 2)
        views[1]["sample"] = views[0]["sample"]
        with self.assertRaises(ValueError):
            actions.adjudicate(self.check, views)

    def test_disagreement_and_occlusion_abstain(self):
        for i, answers in enumerate([[2, 1], [0, 1], [0, 0]]):
            self.answers = answers
            (signal,), _ = self.run_check(self.check.model_copy(update=dict(question=f"Check window {i}")))
            self.assertEqual(signal.state, "uncertain")

    def test_changed_weights_or_cache_stop_the_run(self):
        self.pin.side_effect = [self.pins, {**self.pins, actions.OBSERVERS[1]: "e"*64}]
        with self.assertRaises(ValueError):
            self.run_check()
        self.pin.side_effect = None
        for memo in self.root.glob("action-*.json"):
            memo.write_text(json.dumps(dict(observation="bad index", choice=4, first=0, last=1)))
        with self.assertRaises(ValueError):
            self.run_check()
        self.assertEqual(self.chat.call_count, 2)

    def test_local_crop_and_incomplete_reading(self):
        clip = make_clip(self.root/"test.mp4", "blue")
        box = actions.Region(left=.15, top=.15, right=.85, bottom=.85)
        self.assertEqual(len(vision.decode(clip, [3, 8], region=box, size=640)), 2)
        self.chat.side_effect = None
        self.chat.return_value = dict(model=actions.OBSERVERS[0], done=False)
        with self.assertRaises(ValueError):
            self.run_check()
        self.assertFalse(list(self.root.glob("action-*.json")))
