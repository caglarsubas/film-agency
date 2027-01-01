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
