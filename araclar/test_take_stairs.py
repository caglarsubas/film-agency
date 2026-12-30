"""Synthetic tests for offline staircase evidence."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.take_stairs import risers


def bands(rows=(12, 17, 23, 30, 39, 50, 63), frames=5, width=32):
    gray = np.full((frames, 90, 160), 32, dtype=np.int16)
    gray[:, list(rows), 64 : 64 + width] = 94
    return gray


class RisersTest(unittest.TestCase):
    def test_sustained_ridges_with_small_motion(self):
        gray = bands(frames=7)
        gray[[0, 1, 6]] = 32
        gray[4] = np.roll(gray[4], 1, axis=0)
        result = risers(gray, [0, 2])
        self.assertEqual(result, (2, 5, 7))
        self.assertTrue(all(type(n) is int for n in result))

    def test_five_edges_and_three_frames_suffice(self):
        self.assertEqual(risers(bands((25, 31, 38, 47, 58), 3), [0]), (0, 2, 5))
        self.assertIsNone(risers(bands((25, 31, 38, 47)), [0]))

    def test_no_accumulation_across_cuts_or_interruptions(self):
        self.assertIsNone(risers(bands(frames=4), [0, 2]))
        gray = bands()
        gray[2] = 32
        self.assertIsNone(risers(gray, [0]))
        gray = bands()
        gray[1::2] = np.roll(gray[1::2], 3, axis=1)
        self.assertIsNone(risers(gray, [0]))

    def test_uniform_irregular_and_converging_lines(self):
        for rows in ((), range(6, 85, 7), (5, 14, 19, 33, 41, 47, 59, 64), (7, 20, 31, 40, 47, 53, 58)):
            with self.subTest(rows=rows):
                self.assertIsNone(risers(bands(rows), [0]))

    def test_narrow_column_and_broad_stripes(self):
        self.assertIsNone(risers(bands(width=8), [0]))
        gray = bands()
        wide = np.maximum.reduce([np.roll(gray, i, axis=1) for i in range(5)])
        self.assertIsNone(risers(wide, [0]))

    def test_accidental_run_in_a_cluttered_field(self):
        rows = (5, 8, 11, 17, 24, 32, 42, 54, 57, 74, 77)
        self.assertIsNone(risers(bands(rows), [0]))

    def test_low_contrast_and_noise(self):
        self.assertIsNone(risers(np.minimum(bands(), 36), [0]))
        rng = np.random.default_rng(321)
        noise = rng.integers(0, 256, (15, 90, 160), dtype=np.int16)
        self.assertIsNone(risers(noise, [0]))


if __name__ == "__main__":
    unittest.main()
