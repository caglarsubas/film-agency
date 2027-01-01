"""Offline contracts for evidence, blind replay and the director's decision boundary."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import agent_checks as checks, agent_regression, agent_regions, agent_vision, review_agents
from backend import repair_agents
from backend.agent_evidence import Signal
from backend.tests.test_repair_agents import observation, record


LEFT = dict(left=0., top=0., right=.5, bottom=1.)
RIGHT = dict(LEFT, left=.5, right=1.)
VIEW = dict(kind="eyeline", shared_axis=True, a=dict(LEFT, start=0, end_exclusive=10),
            b=dict(RIGHT, start=10, end_exclusive=20))


def face(x=.1, yaw=0., pitch=0., mouth=.01, iris=.0):
    return dict(x=x, y=.35, w=.2, h=.3, pitch=pitch, yaw=yaw, iris_left=iris, iris_right=iris, mouth=mouth)


class CueTests(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")))

    def test_head_and_paired_pupils_need_a_common_axis(self):
        rows = {i: [face(yaw=.4)] if i < 10 else [face(x=.6, iris=.17)] for i in range(20)}
        spec = checks.Eyeline(**VIEW)
        self.assertEqual(checks.eyeline(rows, spec).state, "flag")
        self.assertEqual(checks.eyeline(rows, checks.Eyeline(**(VIEW | dict(shared_axis=False)))).state, "uncertain")
        for i in range(10, 20):
            rows[i][0]["iris_left"] = -.19
        self.assertEqual(checks.eyeline(rows, spec).state, "uncertain")
        for i in range(10, 20):
            rows[i][0]["iris_right"] = -.16
        self.assertEqual(checks.eyeline(rows, spec).state, "supported")
        for i in range(10, 16):
            rows[i].append(face(x=.6))
        self.assertEqual(checks.eyeline(rows, spec).state, "uncertain")

    def test_look_hold_uses_same_subject_in_order(self):
        with self.assertRaises(ValueError):
            checks.Eyeline(**VIEW, relation="hold")
        spec = checks.Eyeline(**(VIEW | dict(b=dict(LEFT, start=10, end_exclusive=20), relation="hold")))
        rows = {i: [face(yaw=.4 if i < 10 else -.4)] for i in range(20)}
        self.assertEqual(checks.eyeline(rows, spec).state, "flag")
        for i in range(10, 14):
            rows.pop(i)
        self.assertEqual(checks.eyeline(rows, spec).state, "uncertain")

    def test_distinguish_late_lift_low_chin_and_hidden_subject(self):
        spec = checks.Lift(kind="lift", subject=LEFT, deadline=11)
        rows = {i: [face(pitch=-.22 if i < 18 else .04)] for i in range(24)}
        late = checks.lift(rows, spec, 0, 24, [12])
        self.assertEqual(late.state, "flag")
        self.assertIn("later visible rise", late.note)
        self.assertGreater(max(late.frames), spec.deadline)
        low = checks.lift(rows, spec, 0, 12, [])
        self.assertEqual(low.state, "flag")
        self.assertIn("remains low", low.note)
        self.assertEqual(checks.lift(rows, spec, 0, 24, [7]).state, "uncertain")
        self.assertEqual(checks.lift({}, spec, 0, 24, []).state, "uncertain")
        with self.assertRaises(ValueError):
            checks.lift(rows, spec, 0, 11, [])

    def test_lowering_needs_motion_and_never_implies_eye_contact(self):
        down = checks.Lift(kind="lift", subject=LEFT, direction="down", deadline=23)
        rows = {i: [face(pitch=-.2 if i >= 12 else .05)] for i in range(24)}
        self.assertEqual(checks.lift(rows, down, 0, 24, []).state, "supported")
        self.assertEqual(checks.lift(rows, down, 12, 24, []).state, "uncertain")
        rising = {23-i: row for i, row in rows.items()}
        self.assertEqual(checks.lift(rising, down, 0, 24, []).state, "flag")
        self.assertEqual(checks.lift(rising, down.model_copy(update={"direction": "up"}), 0, 24, []).state, "supported")

    def test_reaction_timing_and_amplitude_are_distinct(self):
        spec = checks.Reaction(kind="reaction", lead=LEFT, listener=RIGHT)
        def event(onset, strength):
            rows = {i: [face(mouth=.07 if i >= 19 else .01),
                        face(x=.62, mouth=strength if i >= onset else .01)] for i in range(40)}
            return checks.reaction(rows, spec, 0, 40, 24.)
        early = event(11, .08)
        self.assertEqual(early.state, "flag")
        self.assertIn("early response", early.note)
        self.assertNotIn("excess amplitude", early.note)
        self.assertIn("excess amplitude", event(24, .17).note)
        self.assertEqual(event(24, .08).state, "supported")
        self.assertEqual(checks.reaction({}, spec, 0, 40, 24.).state, "uncertain")
        with self.assertRaises(ValueError):
            checks.Reaction(kind="reaction", lead=LEFT, listener=LEFT)

    def test_focus_uses_events_and_never_repeats_a_sample(self):
        signal = checks.result("stability", "flag", [2, 3, 9, 11], "Check.")
        anchors = checks.focus([signal], [4])
        self.assertEqual(anchors, [4, 2, 3])
        first = dict(samples=agent_vision.sample_indices(0, 20), critics=[])
        self.assertFalse(set(first["samples"]) & set(agent_vision.sample_indices(0, 20, first, anchors)))
        self.assertEqual(checks.focus([checks.unknown("lift", "No data.")]), [])

    def test_reject_unbound_duplicated_or_overlong_views_before_analysis(self):
        spec = checks.Eyeline(**VIEW)
        with patch.object(checks, "clock", return_value=700):
            for items, start, end in [([spec, spec], 0, 24), ([spec], 1, 20), ([spec], 0, 701), ([spec], 0, 601)]:
                with self.assertRaises(ValueError):
                    checks.examine(Path(), start, end, 24., items)

    def test_locked_area_counts_only_aligned_frames(self):
        with patch.object(agent_regions, "preservation", return_value=dict(changed=1, compared=12, first_change=5)):
            signal = agent_regions.compare(None, None, [30, 42, 66, 78])
            self.assertEqual((signal.state, signal.frames), ("flag", [5]))
        window = review_agents.Window(correction_key="a"*64, start=0, end_exclusive=30,
                                      lock=dict(clip="demo", box=[0, 0, 40, 40]))
        for use, shot in [("exclude", "A"), ("timing", "A"), ("reference", "B")]:
            plan = dict(correction=dict(shot="A"), coverage=[dict(shot=shot, use=use, id="demo")])
            with self.assertRaises(ValueError):
                review_agents.locked_region(None, None, plan, None, window)

    def test_fresh_replay_rejects_reused_sources_and_answer_fields(self):
        case = agent_regression.Example(id="sample", brief="Check.", path="/demo.mp4", start=0, end_exclusive=21,
                                        fps=24., sha256="a"*64)
        agent_regression.check_batch([case], ["b"*64])
        for items, blocked in [([case], []), ([case], ["a"*64]), ([case], ["invalid"]),
                               ([case, case.model_copy(update=dict(id="crop"))], ["b"*64])]:
            with self.assertRaises(ValueError):
                agent_regression.check_batch(items, blocked)
        with self.assertRaises(ValueError):
            agent_regression.Example(**case.model_dump(), outcome="defect")
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with patch.object(agent_vision, "local_models", side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    agent_regression.replay([case], root, root, ["a"*64])


class MeasurementHoldTests(TestCase):
    def test_no_new_proposal_or_clear_from_a_hold(self):
        raw = record("a"*64, dict(project="demo", work="main"), "b"*64)
        plan = dict(correction=dict(mode="study", probe="Cue."), state="planned", review_only=False)
        row = raw["works"][0]["cards"][0]
        for state in ("flag", "uncertain"):
            sign = Signal(kind="reaction", state=state, frames=[2], note="Check the cue.")
            for item in row["rounds"]:
                item["signals"] = [sign.model_dump()]
            card = repair_agents.Card(**row)
            self.assertEqual(repair_agents.produce(card, plan, [])[::2], ("inspect", None))
            self.assertNotEqual(repair_agents.finding("consistent", [sign]), "consistent")
            for mode, route in [("decision", "director"), ("preserve", "protect")]:
                self.assertEqual(repair_agents.produce(card, {"correction": dict(mode=mode)}, [])[::2], (route, None))
        self.assertEqual(repair_agents.finding("uncertain", [checks.result("lift", "supported", [2], "OK")]),
                         "uncertain")
        with self.assertRaises(ValueError):
            repair_agents.consensus([])

    def test_signals_bound_to_one_round_and_clock(self):
        item = observation("guide")
        signal = dict(kind="preservation", state="flag", frames=[1, 3], note="Region changed.")
        for bad in [[], [3, 1], [1, 1], [0], [5]]:
            with self.assertRaises(ValueError):
                repair_agents.Round(**item, signals=[dict(signal, frames=bad)])
        with self.assertRaises(ValueError):
            repair_agents.Round(**item, signals=[signal, signal])
        with self.assertRaises(ValueError):
            repair_agents.Round(**observation("alternate"), signals=[signal])
        challenge = observation("challenge")
        card = repair_agents.Card(id="clip", correction_key="a"*64, defer_red=False,
                                  rounds=[dict(item, signals=[deepcopy(signal)]), challenge])
        with self.assertRaises(ValueError):
            card.present(dict(correction=dict(key="a"*64), state="planned", start=1, end_exclusive=5),
                         dict(clip="edit", frames=10))


class ReservationTests(TestCase):
    def ballots(self, a, b):
        groups = [observation(kind, "consistent")["critics"] for kind in ("guide", "challenge")]
        groups[0][0]["observation"] = a
        groups[1][1]["observation"] = b
        return [[repair_agents.Critic(**c) for c in row] for row in groups]

    def test_cross_pass_conflicts_do_not_grant_a_clear_or_create_a_defect(self):
        for a, b in [("The bus moves.", "The bus is stationary."), ("The gate is open.", "Gate closed."),
                     ("Gaze directed left.", "Gaze directed right."), ("Hand grips pole.", "No visible contact."),
                     ("A woman is speaking.", "No visible speech."), ("Hand touches box.", "Touches lid, not boxcar."),
                     ("Hand touches item.", "Reaches top, not item.")]:
            ballots = self.ballots(a, b)
            if "boxcar" in b:
                self.assertEqual(repair_agents.consensus(ballots), "consistent")
                continue
            self.assertEqual(repair_agents.consensus(ballots), "uncertain")
            reason = repair_agents.reservation(ballots)
            self.assertIn("F1", reason)
            self.assertIn("F3", reason)
            self.assertNotIn(a, reason)
            self.assertNotIn(b, reason)

    def test_negated_adverb_is_not_a_contact_target(self):
        votes = self.ballots("Edges matched perfectly.", "Edges are not perfectly aligned.")
        self.assertIsNone(repair_agents.reservation(votes))

    def test_conflicting_issues_also_hold_without_suggesting_a_new_prompt(self):
        card = repair_agents.Card(id="clip", correction_key="a"*64, defer_red=False,
                                  rounds=[observation("guide"), observation("challenge")])
        card.rounds[0].critics[0].observation = "Latch open."
        card.rounds[1].critics[1].observation = "Latch closed."
        plan = dict(correction=dict(mode="study", probe="Keep it open."), state="planned", review_only=False, brief={})
        route, reason, new = repair_agents.produce(card, plan, [])
        self.assertEqual((route, new), ("inspect", None))
        self.assertIn("closure", reason)
        self.assertEqual(repair_agents.visual_verdict(card.rounds), "uncertain")
