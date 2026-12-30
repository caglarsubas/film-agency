"""Synthetic controls for recurrence with and without independent motion evidence."""

import json
import unittest

import numpy as np

from backend.motion_cadence import analyze_cadence
from backend.motion_stutter import analyze_stutter


def pan(steps):
    """Continuous textured field sampled at known subpixel displacements."""
    y, x = np.mgrid[:90, :160]
    x = x[None] - np.cumsum([0, *steps])[:, None, None]
    return np.rint(
        120
        + 46 * np.sin(x * 0.32 + y * 0.08)
        + 52 * np.cos(y * 0.31 - x * 0.09)
        + 12 * np.sin((x + y) * 0.6)
    ).astype(np.uint8)


ANCHORS = [1, 1, 0, 2, 1, 0, 2, 1]
SUBPIXEL = [0.25, 0.25, 0, 0.5, 0.25, 0, 0.5, 0.25]


def scan(steps, starts=(0,)):
    frames = pan(steps)
    result = analyze_stutter(frames, 24, starts)
    return analyze_cadence(frames, 24, starts, result)


class TestCadence(unittest.TestCase):
    def test_distinct_supported_repeats_without_reissuing_originals(self):
        frames = pan(ANCHORS + SUBPIXEL)
        original = analyze_stutter(frames, 24, [0])
        frozen = json.dumps(original)
        self.assertEqual({e["hold"] for e in original["events"]}, {3, 6})
        out = analyze_cadence(frames, 24, [0], original)
        self.assertEqual(json.dumps(original), frozen)
        self.assertEqual(json.loads(json.dumps(out)), out)
        self.assertEqual(
            [(e["before"], e["hold"], e["after"]) for e in out],
            [(10, 11, 12), (13, 14, 15)],
        )
        self.assertEqual([e["peer"] for e in out], [14, 11])
        for e in out:
            self.assertEqual(e["anchors"], [3, 6])
            self.assertEqual(e["reason"], "stronger_change")
            self.assertEqual(e["progression"][1], 0)
            self.assertGreater(min(e["alignment"]), 0)

    def test_spacing_is_measured_and_can_vary_across_cuts(self):
        other = [1, 1, 0, 2, 1, 1, 0, 2, 1] + [
            0.25,
            0.25,
            0,
            0.5,
            0.25,
            0.25,
            0,
            0.5,
            0.25,
        ]
        left = pan(ANCHORS + SUBPIXEL)
        frames = np.concatenate((left, pan(other)))
        starts = [0, len(left)]
        stutter = analyze_stutter(frames, 24, starts)
        out = analyze_cadence(frames, 24, starts, stutter)
        self.assertEqual(
            [e["hold"] for e in out], [11, 14, len(left) + 12, len(left) + 16]
        )
        self.assertEqual([abs(e["hold"] - e["peer"]) for e in out], [3, 3, 4, 4])

    def test_repeat_during_fast_motion_may_resume_at_the_original_rate(self):
        out = scan(ANCHORS + [2, 2, 0, 2, 2, 0, 2, 2])
        self.assertEqual(
            [(e["hold"], e["reason"]) for e in out],
            [(11, "fast_motion"), (14, "fast_motion")],
        )

    def test_never_fill_an_unobserved_position_from_cadence(self):
        for suffix in (
            [1] * 12,
            [0] * 12,
            [1, 1, 0, 1, 1, 0, 1, 1],
            [0.25, 0.25, 0, 0.25, 0.25, 0, 0.25, 0.25],
            [0.5, 0.5, 0, -0.5, -0.5, 0, 0.5, 0.5],
            [0.25, 0.25, 0, 0.5, 0.25, 0.25, 0.25, 0.25],
            [1] * 60 + SUBPIXEL,
        ):
            with self.subTest(suffix=suffix):
                self.assertEqual(scan(ANCHORS + suffix), [])

    def test_independent_views_and_cut_inside_a_cue(self):
        for cut in [5, 9, 12]:
            self.assertEqual(scan(ANCHORS + SUBPIXEL, [0, cut]), [])
        self.assertEqual(scan(SUBPIXEL), [])

    def test_uniform_exposure_changes_are_not_motion(self):
        frames = pan(ANCHORS + [0] * 8)
        frames[9:] += np.array([4, 8, 8, 18, 22, 22, 32, 36], dtype=np.uint8)[
            :, None, None
        ]
        result = analyze_stutter(frames, 24, [0])
        self.assertEqual(analyze_cadence(frames, 24, [0], result), [])

    def test_duplicate_or_weak_local_hits_are_not_a_second_anchor(self):
        frames = pan(ANCHORS + SUBPIXEL)
        result = analyze_stutter(frames, 24, [0])
        a, b = result["events"]
        for other in (a, dict(b, support=1), dict(b, jump_px=0.2)):
            self.assertEqual(
                analyze_cadence(frames, 24, [0], dict(result, events=[a, other])), []
            )

    def test_invalid_inputs(self):
        frames = pan(SUBPIXEL)
        original = analyze_stutter(frames, 24, [0])
        for gray, fps, starts in (
            (frames, 0, [0]),
            (frames, float("nan"), [0]),
            (frames, 24, []),
            (frames, 24, [0, 0]),
            (frames, 24, [0, len(frames)]),
            (frames[1:], 24, [0]),
            (frames[:, 1:], 24, [0]),
            (frames.astype(float), 24, [0]),
        ):
            with self.assertRaises(ValueError):
                analyze_cadence(gray, fps, starts, original)
