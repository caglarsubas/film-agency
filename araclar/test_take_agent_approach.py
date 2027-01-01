"""Geometry controls for a visible prop tip expected to approach a second landmark."""
import unittest

import numpy as np

from araclar.agent_approach import ApproachView, measure
from araclar.agent_checks import Region


class ApproachTests(unittest.TestCase):
    def setUp(self):
        self.tip = Region(left=.15, top=.3, right=.3, bottom=.6)
        self.goal = Region(left=.55, top=.3, right=.7, bottom=.6)
        self.spec = ApproachView(kind="approach", tip=self.tip, target=self.goal)
        self.image = np.random.default_rng(56).integers(0, 220, size=(120, 220), dtype=np.int16)

    def test_both_landmarks_shift_with_camera(self):
        frames = [np.roll(self.image, i//2, axis=1) for i in range(16)]
        cue = measure(frames, 111, self.spec)
        self.assertEqual((cue.kind, cue.state), ("approach", "flag"))
        self.assertTrue(all(111 <= f < 127 for f in cue.frames))
        self.assertIn("0.0 px over 16", cue.note)

    def test_approach_or_tracking_loss_never_marked_clean(self):
        for dx in (11, 17, 31):
            frames = np.stack([self.image]*14)
            frames[5:, :, :105] = np.roll(self.image, dx, axis=1)[:, :105]
            self.assertEqual(measure(frames, 0, self.spec).state, "uncertain")
        for frames in (np.stack([self.image]*9), np.zeros((25, 120, 220), dtype=np.int16)):
            self.assertEqual(measure(frames, 0, self.spec).state, "uncertain")

    def test_ambiguous_pattern_and_occlusion_are_not_holds_for_no_motion(self):
        frames = np.stack([self.image]*14)
        frames[5, :, :106] = 0
        self.assertEqual(measure(frames, 0, self.spec).state, "uncertain")
        pattern = np.tile(np.array([[0, 255, 35, 70]], dtype=np.int16), (16, 120, 55))
        self.assertEqual(measure(pattern, 0, self.spec).state, "uncertain")
        with self.assertRaises(ValueError):
            ApproachView(kind="approach", tip=self.tip, target=self.tip)
