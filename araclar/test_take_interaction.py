"""Synthetic tracks only. Screen motion is not a judgment about acting."""

import json
import unittest

import numpy as np

from backend.interaction_timing import analyze_reach, analyze_release


def sequence(hand, prop, pan=None):
    masks = np.random.default_rng(735).integers(5, 225, (3, 12, 12), dtype=np.uint8)
    frames = np.full((len(hand), 100, 180), 20, np.uint8)
    for i, (a, b) in enumerate(zip(hand, prop, strict=True)):
        dx = 0 if pan is None else pan[i]
        for patch, x, y in zip(masks, [40 + a, 105 + b, 10], [35, 35, 10]):
            frames[i, y : y + 12, x + dx : x + dx + 12] = patch
    return frames


def box(x, y=35):
    return [x / 180, y / 100, (x + 12) / 180, (y + 12) / 100]


def view(first=0, stop=8, left=40):
    return dict(first=first, stop=stop, hand=box(left), prop=box(105))


class TestInteractionTiming(unittest.TestCase):
    def test_translation_reference_and_opposing_hand(self):
        for speed, cue in [
            (3, "co_motion"),
            (0, "separated_motion"),
            (-1, "separated_motion"),
            (2, None),
        ]:
            with self.subTest(speed=speed):
                f = sequence([i * speed for i in range(8)], range(0, 24, 3), range(8))
                f[4] += 15
                r = analyze_reach(f, 24, **view(), background=box(10, 10))
                self.assertEqual(json.loads(json.dumps(r)), r)
                self.assertEqual(r["cue"], cue)
                self.assertEqual(r["prop_px"], [21, 0])
                self.assertEqual(r["hand_px"], [7 * speed, 0])
                self.assertEqual(r["coverage"][0]["tracked_stop"], 8)

    def test_no_prop_travel_or_ambiguous_paths(self):
        f = sequence([0] * 8, [0] * 8, range(8))
        self.assertEqual(
            analyze_reach(f, 24, **view(), background=box(10, 10))["reason"],
            "little_prop_travel",
        )
        # Same endpoint reached separately: do not call this co-motion.
        f = sequence([0, 0, 0, 0, 4, 8, 12, 14], range(0, 16, 2))
        self.assertEqual(analyze_reach(f, 24, **view())["reason"], "ambiguous_motion")

    def test_release_target_is_only_advisory(self):
        f = sequence([0, 0, 0, 0, -3, -6, -9, -12], [0] * 8)
        for target, pace in [
            (None, None),
            (0.2, "above_target"),
            (0.25, "within_target"),
        ]:
            out = analyze_release(f, 24, placed=0, views=[view()], pace_seconds=target)
            self.assertEqual(json.loads(json.dumps(out)), out)
            self.assertEqual(out["status"], "measured")
            self.assertEqual(out["cue"], "release")
            self.assertEqual(out["pacing"], pace)
            self.assertEqual(out["frame"], 5)
            self.assertAlmostEqual(out["seconds"], 5 / 24, places=4)

    def test_cut_reanchor_has_no_cross_cut_displacement(self):
        for motion, frame in [([0] * 6, None), ([0, 0, -3, -6, -9, -12], 8)]:
            f = sequence([0] * 5 + [i - 15 for i in motion], [0] * 11)
            out = analyze_release(f, 24, placed=1, views=[view(1, 5), view(5, 11, 25)])
            self.assertEqual(out.get("frame"), frame)
            self.assertEqual(out["coverage"][1]["first"], 5)
            if frame:
                self.assertAlmostEqual(out["seconds"], (frame - 1) / 24, places=4)
            else:
                self.assertEqual(out["status"], "unverified")

    def test_stationary_hand_camera_motion_and_one_frame_glitch(self):
        moving = list(range(0, 24, 3))
        for hand, prop in [
            ([0] * 8, moving),
            (moving, moving),
            ([0, 0, -6, 0, 0, 0, 0, 0], [0] * 8),
            (moving, [0] * 8),
        ]:
            out = analyze_release(sequence(hand, prop), 24, placed=0, views=[view()])
            self.assertEqual(out["reason"], "no_clear_withdrawal")

    def test_weak_ambiguous_or_lost_track_abstains(self):
        for reason, stop in [("flat", 0), ("stripe", 1), ("missing", 3)]:
            f = sequence([0] * 8, [0] * 8)
            if reason == "flat":
                f[:] = 15
            elif reason == "stripe":
                f[:, :, ::2] = 0
                f[:, :, 1::2] = 220
            else:
                f[3:] = 0
            for out in (
                analyze_reach(f, 24, **view()),
                analyze_release(f, 24, placed=0, views=[view()]),
            ):
                self.assertEqual(out["coverage"][0]["tracked_stop"], stop)
                self.assertIsNone(out["cue"])
                self.assertEqual(out["status"], "unverified")

    def test_insufficient_track_cannot_be_rescued_by_a_later_angle(self):
        f = sequence([0] * 5 + [0, -4, -8, -12, -16], [0] * 10)
        f[2:5] = 0
        out = analyze_release(f, 24, placed=0, views=[view(0, 5), view(5, 10)])
        self.assertEqual(out["reason"], "insufficient_track")

    def test_invalid_ranges_and_boxes(self):
        f = sequence(range(8), range(8))
        for fields in [
            dict(first=-1),
            dict(stop=9),
            dict(hand=box(-1)),
            dict(prop=box(40)),
            dict(hand=[0, 0, 0.01, 0.01]),
            dict(hand=[0, 0.2, np.nan, 0.6]),
        ]:
            with self.assertRaises(ValueError):
                analyze_reach(f, 24, **(view() | fields))
        for views in [
            [],
            [view(1, 8)],
            [view(0, 4), view(5, 8)],
            [view(0, 5), view(4, 8)],
        ]:
            with self.assertRaises(ValueError):
                analyze_release(f, 24, placed=0, views=views)
        for rate in [0, -1, float("inf"), float("nan")]:
            with self.assertRaises(ValueError):
                analyze_release(f, rate, placed=0, views=[view()])
            with self.assertRaises(ValueError):
                analyze_release(f, 24, placed=0, views=[view()], pace_seconds=rate)


class TestReleaseSupport(unittest.TestCase):
    def test_translation_stable(self):
        from backend.interaction_timing import stable_release

        f = sequence([0, 0, 0, 0, -3, -6, -9, -12], [0] * 8)
        out = stable_release(f, 24, placed=0, views=[view()])
        self.assertEqual(out["frame"], 5)
        self.assertGreaterEqual(out["stability"]["supported"], 6)

    def test_early_slide_requires_consensus(self):
        from unittest.mock import patch
        from backend.interaction_timing import analyze_release, stable_release

        f = sequence([0, 0, 0, 0, -3, -6, -9, -12], [0] * 8)
        good = analyze_release(f, 24, placed=0, views=[view()])
        variants = [good] * 5 + [good | {"frame": 2}, good | {"pacing": "above_target"}, ValueError()]
        with patch("backend.interaction_timing.analyze_release", side_effect=[good] + variants):
            out = stable_release(f, 24, placed=0, views=[view()])
        self.assertEqual(out["reason"], "unstable_anchors")
        self.assertNotIn("seconds", out)
        self.assertNotIn("frame", out)
