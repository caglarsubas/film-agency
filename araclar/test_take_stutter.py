"""Synthetic view, masking and motion controls for local stutter detection."""

import json
import unittest

import numpy as np

from backend.motion_stutter import analyze_stutter


def pan(positions, *, box=None):
    """Move an entire textured view or a single region against still scenery."""
    rng = np.random.default_rng(71)
    base = rng.integers(15, 232, (90, 160), dtype=np.uint8)
    frames = np.repeat(base[None], len(positions), axis=0)
    x, y, right, bottom = box or (0, 0, 160, 90)
    for frame, distance in zip(frames, positions):
        frame[y:bottom, x:right] = np.roll(base, distance, axis=1)[y:bottom, x:right]
    return frames


class TestStutter(unittest.TestCase):
    def test_find_local_hold_without_a_manual_region(self):
        source = pan([0, 1, 2, 3, 3, 5, 6, 7], box=(50, 25, 100, 66))
        out = analyze_stutter(source, 24, [0])
        self.assertEqual(json.loads(json.dumps(out)), out)
        self.assertEqual(out["status"], "issue")
        self.assertEqual(len(out["events"]), 1)
        cue = out["events"][0]
        self.assertEqual((cue["before"], cue["hold"], cue["after"]), (3, 4, 5))
        x, y, right, bottom = cue["roi"]
        self.assertTrue(0 < x < 75 < right < 160 and 0 < y < 45 < bottom < 90)
        self.assertGreaterEqual(cue["support"], 2)
        self.assertLess(cue["hold_px"], 0.1)
        self.assertAlmostEqual(cue["jump_px"], 2, delta=0.2)
        elsewhere = analyze_stutter(source, 24, [0], roi=(0, 0, 40, 40))
        self.assertEqual(elsewhere["status"], "clear")

    def test_smooth_pan_stop_pause_and_direction_change_are_not_catchups(self):
        for sequence in (
            [0, 1, 2, 3, 4, 5, 6],
            [0, 1, 2, 2, 2, 2, 2],
            [0, 1, 2, 2, 3, 4, 5],
            [0, 1, 2, 2, 2, 4, 5],
            [0, 1, 2, 2, 0, -1, -2],
        ):
            with self.subTest(sequence=sequence):
                result = analyze_stutter(pan(sequence), 25, [0])
                self.assertEqual(result["events"], [])
                self.assertEqual(result["status"], "clear")

    def test_a_cut_cannot_supply_motion_across_the_hold(self):
        frames = pan([0, 1, 2, 3, 4, 4, 6, 7, 8, 9, 10])
        self.assertEqual(analyze_stutter(frames, 24, [0, 6])["events"], [])
        result = analyze_stutter(frames, 24, [0, 3], roi=(10, 15, 37, 50))
        self.assertEqual([e["hold"] for e in result["events"]], [5])
        self.assertEqual(result["coverage"]["eligible"], 4)
        self.assertEqual(result["coverage"]["checked"], 4)

    def test_long_view_reports_once_at_a_chunk_boundary(self):
        positions = list(range(140))
        positions[130] = 129
        out = analyze_stutter(pan(positions), 30, [0], roi=(24, 24, 52, 52))
        self.assertEqual([e["hold"] for e in out["events"]], [130])
        self.assertEqual(out["coverage"]["checked"], 136)

    def test_two_independent_regions_on_a_smooth_camera_move(self):
        background = pan(range(8))
        held = pan([0, -1, -2, -3, -3, -5, -6, -7])
        background[:, 10:55, :44] = held[:, 10:55, :44]
        background[:, 30:84, 109:] = held[:, 30:84, 109:]
        out = analyze_stutter(background, 23.976, [0])
        self.assertEqual([e["hold"] for e in out["events"]], [4, 4])
        left, right = out["events"]
        self.assertLess(left["roi"][2], right["roi"][0])

    def test_noise_and_single_frame_exposure_change_do_not_create_a_stall(self):
        frames = pan(range(11))
        frames[5] += 15
        self.assertEqual(analyze_stutter(frames, 24, [0])["events"], [])
        noise = np.random.default_rng(80).integers(-2, 3, frames.shape)
        held = pan([0, 1, 2, 3, 4, 4, 6, 7, 8, 9, 10])
        source = (held + noise // 2).astype(np.uint8)
        self.assertEqual(
            [e["hold"] for e in analyze_stutter(source, 24, [0])["events"]], [5]
        )

    def test_insufficient_evidence_stays_unverified(self):
        for frames, area in (
            (np.zeros((12, 90, 160), np.uint8), None),
            (pan(range(4)), None),
            (pan(range(6)), (10, 20, 13, 28)),
        ):
            result = analyze_stutter(frames, 24, [0], roi=area)
            self.assertEqual(result["status"], "unverified")
            self.assertEqual(result["coverage"]["checked"], 0)

    def test_reject_invalid_geometry_timeline_and_type(self):
        frames = pan(range(12))
        for inputs in (
            (frames, 0, [0]),
            (frames, float("nan"), [0]),
            (frames, 24, []),
            (frames, 24, [1]),
            (frames, 24, [0, 2, 2]),
            (frames, 24, [0, 12]),
            (frames.astype(float), 24, [0]),
            (frames[:, :-1], 24, [0]),
        ):
            with self.assertRaises(ValueError):
                analyze_stutter(*inputs)
        for roi in [(-1, 0, 30, 30), (10, 10, 10, 90), (20, 20, 80, 95)]:
            with self.assertRaises(ValueError):
                analyze_stutter(frames, 24, [0], roi=roi)
