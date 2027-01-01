"""Frontal door and driver motion controls, synthetic signed grayscale frames only."""
import unittest
from unittest.mock import patch

import numpy as np

from araclar import agent_doors as doors
from araclar.agent_checks import Region


def box(x, y, r, b):
    return Region(left=x/800, top=y/450, right=r/800, bottom=b/450)


VIEW = doors.DoorView(kind="doors", left=box(70, 230, 250, 275), right=box(550, 230, 730, 275),
                      driver_side="left", driver=box(280, 100, 400, 180), anchor=box(340, 230, 460, 300))


def sequence(*, gaps=(0, 0), pull=0, drift=True, delay=False):
    rng = np.random.default_rng(73)
    grille = rng.integers(15, 235, (70, 120), dtype=np.int16)
    driver = rng.integers(15, 235, (140, 180), dtype=np.int16)
    frames = np.full((36, 450, 800), 35, dtype=np.int16)
    for i, frame in enumerate(frames):
        progress = min(1., i/26)
        left, right = (round(140*(1-progress)+gap*progress) for gap in gaps)
        frame[221:298, 250-left:550+right] = 180
        frame[230:300, 340:460] = grille
        amount = min(1., max(0., (i-26)/9)) if delay else progress
        frame[70:210, 250:430] = np.roll(driver, round(pull*amount), axis=1)
        if drift:
            frame[:] = np.roll(frame, (-(i//5), i//2), axis=(0, 1))
    return frames


class TestAgentDoors(unittest.TestCase):
    def test_residual_projection_and_stationary_body_in_a_drifting_view(self):
        for gaps in [(28, 0), (0, 28), (40, 40)]:
            with self.subTest(gaps=gaps):
                frames = sequence(gaps=gaps)
                with patch.object(doors, "clock", return_value=110), patch.object(doors, "_pixels", return_value=frames):
                    results = doors.examine("synthetic", 74, 110, 24., VIEW)
                self.assertEqual([(s.kind, s.state) for s in results], [("door_gap", "flag"), ("pull", "flag")])
                self.assertEqual(results[0].frames[-1], 109)
                for s in results:
                    self.assertTrue(all(74 <= f < 110 for f in s.frames))
                    self.assertLessEqual(len(s.note), 450)

    def test_closing_and_timed_body_shift_are_independent(self):
        for gaps, pull, expected in [((0, 0), 14, ("supported", "supported")),
                                     ((0, 0), 0, ("supported", "flag")),
                                     ((0, 36), 14, ("flag", "supported"))]:
            with self.subTest(gaps=gaps, pull=pull):
                frames = sequence(gaps=gaps, pull=pull)
                self.assertEqual(tuple(s.state for s in doors.measure(frames, 0, 24., VIEW)), expected)

    def test_motion_only_after_closure_cannot_supply_a_pull(self):
        frames = sequence(pull=16, delay=True)
        self.assertEqual(doors.measure(frames, 0, 24., VIEW)[1].state, "flag")

    def test_lost_driver_texture_and_obscured_doors_abstain(self):
        frames = sequence(drift=False)
        frames[:, 70:210, 250:430] = 100
        self.assertEqual(doors.measure(frames, 0, 24., VIEW)[1].state, "uncertain")
        frames[-8:, 230:275, :300] = 100
        frames[-8:, 230:275, 500:] = 100
        self.assertEqual(doors.measure(frames, 0, 24., VIEW)[0].state, "uncertain")

    def test_unobservable_or_stationary_car_does_not_imply_closure(self):
        frames = sequence()
        for sample in (frames[:6], np.full_like(frames, 100), np.repeat(frames[:1], 24, axis=0)):
            self.assertEqual([s.state for s in doors.measure(sample, 0, 24., VIEW)], ["uncertain"]*2)

    def test_invalid_layout_and_clock(self):
        with self.assertRaises(ValueError):
            doors.DoorView.model_validate({**VIEW.model_dump(), "left": VIEW.anchor})
        with patch.object(doors, "clock", return_value=80), self.assertRaises(ValueError):
            doors.examine("synthetic", 50, 81, 24., VIEW)


def details(*, move_hand=False, occlude=False):
    frames = sequence(gaps=(9, 9), drift=False)
    rng = np.random.default_rng(520)
    points = doors.PullPoints(driver_shoulder=box(281, 129, 309, 160), wheel_hand=box(361, 148, 389, 175),
                              passenger_shoulder=box(476, 146, 512, 172))
    windows = doors.WindowPair(left=box(89, 55, 252, 86), right=box(548, 55, 711, 86))
    passenger = rng.integers(5, 240, size=(26, 36), dtype=np.int16)
    for i, frame in enumerate(frames):
        progress = min(i/26, 1.)
        x = 105+round(131*progress)
        frame[55:86] = 190
        frame[55:86, x:x+9] = 30
        frame[55:86, 800-x-9:800-x] = 30
        frame[146:172, 476:512] = passenger
        if move_hand:
            frame[142:180, 350:410] = np.roll(frame[142:180, 350:410], round(progress*10), axis=1)
        if i == 14 and occlude:
            frame[142:180, 350:410] = 0
        frame[:] = np.roll(frame, (-i//5, i//2), axis=(0, 1))
    return frames, VIEW.model_copy(update=dict(points=points, windows=windows))


class DoorEvidenceTests(unittest.TestCase):
    def test_dual_rails_moving_at_the_cut_and_independent_patches(self):
        frames, spec = details()
        gap, pull = doors.measure(frames[:27], 61, 24., spec)
        self.assertEqual((gap.state, pull.state), ("flag", "flag"))
        self.assertIn("left ", gap.note.split("No settled")[0])
        self.assertIn("right ", gap.note.split("No settled")[0])
        self.assertIn("No settled", gap.note)
        self.assertEqual(gap.frames[-1], 87)
        self.assertIn("passenger shoulder", pull.note)
        self.assertIn("wheel hand 0.0 px", pull.note)
        self.assertEqual(doors.measure(frames, 0, 24., spec)[0].state, "uncertain")

    def test_lower_edge_alone_does_not_establish_upper_motion(self):
        frames, spec = details()
        frames[:, 40:87] = 128
        self.assertEqual(doors.measure(frames[:27], 0, 24., spec)[0].state, "uncertain")
        # Reaching the flank on the final frame is insufficient for a held close.
        self.assertEqual(doors.measure(sequence()[:27], 0, 24., VIEW)[0].state, "uncertain")

    def test_covered_or_moving_hand_cannot_confirm_stillness(self):
        for settings in [dict(occlude=True), dict(move_hand=True)]:
            with self.subTest(settings=settings):
                frames, spec = details(**settings)
                self.assertEqual(doors.measure(frames[:27], 0, 24., spec)[1].state, "uncertain")

    def test_overlapping_or_misplaced_references_rejected(self):
        _, spec = details()
        baseline = spec.model_dump()
        for key, field, invalid in [("points", "passenger_shoulder", spec.points.wheel_hand),
                                    ("windows", "right", spec.right), ("windows", "left", spec.windows.right)]:
            bad = {**baseline, key: {**baseline[key], field: invalid}}
            with self.assertRaises(ValueError):
                doors.DoorView.model_validate(bad)
