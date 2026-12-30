"""Synthetic fixed-camera array checks in the local NumPy test suite."""

from unittest import TestCase

import numpy as np

from backend.prop_continuity import inspect_grid
from backend.take_scan import Brief, evaluate_take, indexes


def table():
    frames = np.zeros((32, 90, 160), dtype=np.uint8)
    for y in (14, 31):
        for x in (20, 50, 80):
            frames[:, y : y + 10, x : x + 16] = 215
    return frames


def check(frames, starts=(0,), expected=(3, 3)):
    sample = dict(
        key="a" * 64,
        model="b" * 64,
        starts=list(starts),
        frames=len(frames),
        fps=24,
        views=[dict(frame=n, textured=0, matching=0) for n in starts[1:]],
        samples=[dict(frame=n, detections=[]) for n in indexes(list(starts), len(frames))],
    )
    report = evaluate_take(sample, frames.tobytes(), Brief(pickup_rows=list(expected)))
    return {cue.kind for cue in report.signals if cue.kind.startswith("grid_")}


class GridTests(TestCase):
    def test_correct_action_after_transient_occlusion(self):
        frames = table()
        frames[8:17, 31:41, 20:36] = 0
        frames[15:, 31:41, 80:96] = 0
        self.assertEqual(check(frames), set())
        result = inspect_grid(np.repeat(frames[..., None], 3, axis=3), expected_rows=[3, 3])
        self.assertEqual(result.vacancies, (15,))
        self.assertEqual(result.closing, (3, 2))

    def test_one_pickup_can_still_have_wrong_inventory_or_layout(self):
        frames = table()
        frames[15:, 31:41, 80:96] = 0
        self.assertEqual(check(frames, expected=(3, 2)), {"grid_inventory", "grid_layout", "grid_position"})
        self.assertEqual(check(frames, expected=(2, 4)), {"grid_layout", "grid_position"})

    def test_extra_row_cannot_replace_the_scripted_slot(self):
        frames = table()
        frames[:19, 48:58, 80:96] = 215
        self.assertEqual(check(frames), {"grid_inventory", "grid_layout", "grid_position"})
        frames[:, 48:58, 80:96] = 215
        frames[19:, 31:41, 80:96] = 0
        self.assertEqual(check(frames), {"grid_inventory", "grid_layout"})

    def test_separate_vacancies_and_position(self):
        frames = table()
        frames[13:, 31:41, 20:36] = 0
        self.assertEqual(check(frames), {"grid_position"})
        frames[21:, 31:41, 80:96] = 0
        self.assertEqual(check(frames), {"grid_position", "grid_quantity"})
        self.assertEqual(inspect_grid(frames, expected_rows=[3, 3]).vacancies, (13, 21))

    def test_no_pickup(self):
        self.assertEqual(check(table()), {"grid_quantity"})

    def test_unsupported_views_do_not_assert_count(self):
        frames = table()
        self.assertEqual(check(frames, starts=(0, 16)), {"grid_unverified"})
        for sample in (np.roll(frames, -20, axis=2), np.zeros_like(frames)):
            self.assertEqual(check(sample), {"grid_unverified"})
        frames[-1, 31:41, 80:96] = 0
        self.assertEqual(check(frames), {"grid_unverified"})
        frames = table()
        frames[16:] = np.roll(frames[16:], 12, axis=2)
        self.assertEqual(check(frames), {"grid_unverified"})

    def test_bad_brief_or_image(self):
        for rows in ([], [0], [True], [-1, 1]):
            with self.assertRaises(ValueError):
                Brief(pickup_rows=rows)
        with self.assertRaises(ValueError):
            inspect_grid(table().astype(float), expected_rows=[3, 3])
