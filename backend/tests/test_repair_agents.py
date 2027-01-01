"""Synthetic offline reviews using disposable sources. Never contact a local or hosted model."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import agent_regression, agent_tracks, agent_vision, review_agents
from backend import repair_agents
from backend.tests.test_pilot_videos import make_clip


def observation(kind, verdict="issue", clip="edit"):
    samples = [1, 4] if kind != "challenge" else [2, 3]
    return dict(kind=kind, start=1, end_exclusive=5, clip=clip, samples=samples, peak=2, delta=8.,
                before=2., after=6., sound="Listen at the cut.", light="Check the lamp.", cadence=None, red_cue=None,
                critics=[dict(role=role, model=model, frame=frame, verdict=verdict,
                              observation="Private observation.", fix="Untrusted rewrite.")
                         for (role, model), frame in zip(repair_agents.MODELS.items(), samples, strict=True)])


def record(key, scope, review_key, name="transfer"):
    card = dict(id=name, correction_key=key, defer_red=False, rounds=[observation("guide"), observation("challenge")])
    return dict(version=1, weights={m: str(i)*64 for i, m in enumerate(repair_agents.MODELS.values())},
                works=[dict(**scope, review_key=review_key, cards=[card])])


class OfflineAgents(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("unexpected network")))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.plan = dict(id="transfer", state="planned", start=2, end_exclusive=5,
                         correction=dict(key="a"*64, mode="study", probe="Lift the cup.", shot="T",
                                         checks=[dict(owner=owner, test="Check "+owner) for owner in repair_agents.MODELS]),
                         review_only=False, lesson_ids=["hand"],
                         brief=dict(fps=24., shots=[dict(code="T", start=0, end_exclusive=48)]))
        self.edit = dict(project="demo", work="main", clip="edit", review_key="b"*64, frames=20, fps=20.)
        self.raw = record("a"*64, dict(project="demo", work="main"), "b"*64)
        self.card = self.raw["works"][0]["cards"][0]

    def present(self):
        report = dict(works=[self.edit], plans=[deepcopy(self.plan)])
        repair_agents.attach(report, repair_agents.Pack.model_validate(self.raw), {"hand": "release"})
        return report["plans"][0]["agent_review"]

    def test_action_evidence_is_private_and_cannot_override_a_hold(self):
        for row in self.card["rounds"]:
            row["signals"] = [dict(kind="reach", state="flag", frames=[1, 4], note="Inspect the contact point.")]
        with self.assertRaises(ValueError):
            self.present()
        self.card["action_key"] = "e"*64
        for mode, route in [("study", "inspect"), ("preserve", "protect"), ("decision", "director")]:
            self.plan["correction"]["mode"] = mode
            view = self.present()
            self.assertEqual((view["route"], view["variants"], view["revision"]), (route, [], None))
            self.assertFalse(view["allowed"])
            self.assertTrue(view["requires_director"])
            self.assertNotIn("action_key", view)
        self.card["rounds"][1]["signals"][0]["state"] = "supported"
        with self.assertRaises(ValueError):
            self.present()

    def test_measured_tracks_and_timebase(self):
        path = make_clip(self.root/"color.mp4", "red")
        tracks = agent_tracks.timeline(path, 60, 12)
        metrics = agent_tracks.measure(tracks, 0, 60)
        self.assertEqual(metrics["red_cue"], 0)
        self.assertIn("No audio", metrics["sound"])
        self.assertIsNone(metrics["before"])
        self.assertIsNone(metrics["after"])
        self.assertIsNone(metrics["cadence"])
        for frames, fps in [(59, 12), (60, 24)]:
            with self.assertRaises(ValueError):
                agent_tracks.timeline(path, frames, fps)
        self.assertEqual(len(agent_vision.decode(path, [2, 5])), 2)

    def test_preserved_region_is_measured_on_all_frames(self):
        def video(name):
            path = make_clip(self.root/(name+".mp4"), name)
            return agent_regression.Source(path=str(path), start=12, end_exclusive=22, fps=12.,
                                           sha256=sha256(path.read_bytes()).hexdigest())

        blue, green = video("blue"), video("green")
        box = (0, 0, 220, 300)
        self.assertEqual(agent_regression.preservation(blue, green, box),
                         dict(compared=10, changed=10, first_change=12, allowed=False, requires_director=True))
        with self.assertRaises(ValueError):
            agent_regression.preservation(blue, blue, box)
        with self.assertRaises(ValueError):
            agent_regression.preservation(blue, green, (850, 0, 50, 100))
        with self.assertRaises(ValueError):
            agent_regression.Example.model_validate(blue.model_dump() | dict(id="id", brief="Look", expected="issue"))
        Path(blue.path).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            blue.verified()

    def test_visibility_limit_downgrades_an_inconsistent_ballot(self):
        first = self.card["rounds"][0]["critics"][0]
        first.update(verdict="consistent", observation="Primary hand is obscured.")
        self.assertEqual(self.present()["rounds"][0]["critics"][0]["verdict"], "uncertain")
        self.assertEqual(first["verdict"], "consistent")

    def test_uncertain_critic_blocks_a_false_clear(self):
        for row in self.card["rounds"]:
            row["critics"][0]["verdict"] = "consistent"
            row["critics"][1]["verdict"] = "uncertain"
        self.assertEqual(repair_agents.visual_verdict(repair_agents.Card(**self.card).rounds), "uncertain")
        self.assertEqual(self.present()["route"], "inspect")

    def test_challenge_uses_neighbours_without_reusing_an_anchor(self):
        guide = {"samples": [11, 21, 31, 41, 51], "critics": []}
        frames = agent_vision.sample_indices(11, 52, guide, [31, 47])
        self.assertTrue({30, 32, 47} <= set(frames))
        self.assertFalse(set(guide["samples"]) & set(frames))
        with self.assertRaises(ValueError):
            agent_vision.sample_indices(11, 52, guide, [52])

    def test_localized_stutter_disregards_other_regions(self):
        regions = [[8.]*16 for _ in range(20)]
        for f in (2, 6, 10, 14):
            regions[f][12] = 0.
        self.assertEqual(agent_tracks.cadence(regions, 0, 20, 12), 2)
        self.assertIsNone(agent_tracks.cadence(regions, 0, 20, 0))
        self.assertIsNone(agent_tracks.cadence(regions, 0, 16))
        regions[6][12] = 8.
        self.assertIsNone(agent_tracks.cadence(regions, 0, 20))

    def test_sound_cues_never_infer_speech(self):
        levels = [(-70., 8)]*5 + [(-8., 32767)]*6
        text = agent_tracks.sound_notes(levels, 5, 11)
        self.assertIn("F5", text)
        self.assertIn("+62.0 dB", text)
        self.assertIn("near-full-scale", text)
        self.assertIn("No frame", agent_tracks.sound_notes(levels, 0, 5))
        self.assertIn("incomplete", agent_tracks.sound_notes([None]*10, 0, 5))

    def test_uncertainty_preserve_disagreement_and_hold(self):
        self.card["rounds"][1]["critics"][0]["verdict"] = "consistent"
        self.assertEqual(self.present()["route"], "inspect")
        self.card["rounds"][1] = observation("challenge", "uncertain")
        self.assertEqual(self.present()["route"], "inspect")
        self.card["rounds"][1] = observation("challenge")
        self.plan["review_only"] = True
        for mode, route in (("study", "inspect"), ("decision", "director"), ("preserve", "protect")):
            self.plan["correction"]["mode"] = mode
            result = self.present()
            self.assertEqual(result["route"], route)
            self.assertIsNone(result["revision"])
            self.assertEqual(result["variants"], [])

    def test_only_explicit_color_constraint_can_prompt_rewrite(self):
        for item in self.card["rounds"]:
            item["red_cue"] = 3
            for critic in item["critics"]:
                critic["verdict"] = "uncertain"
        self.assertEqual(self.present()["route"], "inspect")
        self.card["defer_red"] = True
        with self.assertRaises(ValueError):
            self.present()
        self.plan["brief"]["assessment"] = dict(expected="No red light yet.")
        result = self.present()
        self.assertEqual(result["route"], "revise")
        self.assertIn("free of red", result["revision"])
        self.assertEqual(len(result["variants"]), 3)

    def test_archive_alternate_is_never_promoted(self):
        self.card["rounds"].append(observation("alternate", "consistent", "other"))
        item = dict(id="other", start=1, end_exclusive=5, frames=30, fps=30., shot="T", use="reference", fit="short")
        self.plan["coverage"] = [item]
        self.assertEqual(self.present()["route"], "inspect")
        self.assertEqual(review_agents.alternate(self.plan), item)
        for change in (dict(use="exclude"), dict(start=0), dict(shot="other")):
            self.plan["coverage"] = [item | change]
            with self.assertRaises(ValueError):
                self.present()

    def test_draft_scope_and_agent_evidence(self):
        data = self.present()
        self.assertEqual(data["route"], "revise")
        self.assertFalse(data["allowed"])
        self.assertTrue(data["requires_director"])
        self.assertIn("shared contact", data["revision"])
        self.assertNotIn("Untrusted", str(data))
        self.assertEqual(data["rounds"][0]["critics"][1]["fix"], "Check continuity")
        self.assertNotIn("Private", data["revision"])
        self.assertEqual(len(data["variants"]), 3)
        for patch_ in (dict(clip="other"), dict(samples=[1, 3]), dict(peak=10), dict(allowed=True),
                       dict(red_cue=5), dict(sound=""), dict(light=""), dict(critics=[])):
            self.card["rounds"][1] = observation("challenge") | patch_
            with self.assertRaises(ValueError):
                self.present()

    def test_bounded_and_disjoint(self):
        for end in range(5, 71):
            samples = agent_vision.sample_indices(1, end)
            second = agent_vision.sample_indices(1, end, {"samples": samples,
                                                       "critics": [{"verdict": "issue", "frame": samples[-1]}]})
            self.assertTrue(set(samples).isdisjoint(second))
            self.assertGreaterEqual(len(second), 2)
            self.assertLessEqual(len(second), 5)

    def test_vision_cache_and_bad_replies(self):
        model = repair_agents.MODELS["direction"]
        args = "direction", "Test", [1, 2], ["AA==", "AA=="], False, {model: "a"*64}, self.root
        valid = dict(model=model, done=True, done_reason="stop",
                     message={"content": '{"index":1,"verdict":"issue","observation":"Rim","fix":"Hold"}'})
        with patch.object(agent_vision, "request") as api:
            for reply in [valid | dict(done=False), valid | dict(model="other"),
                          valid | dict(message={"content": "bad"}),
                          valid | dict(message={"content": valid["message"]["content"].replace(":1", ":2")})]:
                api.return_value = reply
                with self.assertRaises(ValueError):
                    agent_vision.critique(*args)
            api.return_value = valid
            self.assertEqual(agent_vision.critique(*args)["frame"], 2)
            self.assertEqual(agent_vision.critique(*args)["frame"], 2)
            self.assertEqual(api.call_count, 5)

    def test_no_cloud_fallback(self):
        tags = {"models": [dict(name=m, digest="a"*64, details={"format": "gguf"})
                           for m in repair_agents.MODELS.values()]}
        with patch.object(agent_vision, "request", side_effect=[tags, {"remote_host": "host", "capabilities": ["vision"]}]):
            with self.assertRaises(ValueError):
                agent_vision.local_models()

    def test_idempotent_rollback_scope(self):
        selection = {("demo", "main")}
        pack = repair_agents.Pack.model_validate(self.raw)
        self.assertTrue(review_agents.publish(self.root, pack, selection))
        self.assertFalse(review_agents.publish(self.root, pack, selection))
        self.assertEqual(len(list(self.root.iterdir())), 1)
        other = pack.model_copy(deep=True)
        other.works[0].work = "another"
        self.assertTrue(review_agents.publish(self.root, other, {("demo", "another")}))
        dest = self.root/"repair-agents.json"
        self.assertEqual(len(repair_agents.Pack.model_validate_json(dest.read_bytes()).works), 2)
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(list(self.root.iterdir())), 2)
