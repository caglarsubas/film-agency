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

    def test_long_travel_tracks_original_templates_in_both_directions(self):
        for tip_shift, goal_shift, expected in [(70, 0, "supported"), (-40, 0, "flag"),
                                                (35, 35, "flag"), (0, -65, "uncertain"),
                                                (18, 0, "uncertain")]:
            with self.subTest(tip=tip_shift, target=goal_shift):
                view = ApproachView(kind="approach", tip=Region(left=.25, top=.3, right=.35, bottom=.6),
                                    target=Region(left=.65, top=.3, right=.75, bottom=.6))
                data = np.full((30, 120, 400), 128, dtype=np.int16)
                for i, frame in enumerate(data):
                    for base, shift, patch in [(100, tip_shift, 5), (260, goal_shift, 60)]:
                        left = base+round(shift*min(1., i/20))
                        frame[36:72, left:left+40] = self.image[36:72, patch:patch+40]
                result = measure(data, 51, view)
                self.assertEqual(result.state, expected)
                self.assertTrue(all(51 <= n <= 80 for n in result.frames))
                if expected != "uncertain":
                    self.assertIn("contact", result.note.lower())

    def test_initially_nearby_landmarks_require_manual_check(self):
        view = ApproachView(kind="approach", tip=self.tip,
                            target=Region(left=.31, top=.3, right=.46, bottom=.6))
        cue = measure(np.stack([self.image]*24), 0, view)
        self.assertEqual((cue.state, cue.frames), ("uncertain", []))
