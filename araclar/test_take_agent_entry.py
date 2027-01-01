"""Synthetic controls for a door sweep relative to a tracked entrant, without real media."""
import unittest

import numpy as np

from araclar import agent_entry as entry


def box(x, y, r, b):
    return entry.Region(left=x/800, top=y/450, right=r/800, bottom=b/450)


def view(left=False):
    return entry.EntryView(kind="boarding", side="left" if left else "right",
                           anchors=[box(218, 226, 282, 284), box(518, 226, 582, 284)],
                           door=box(50, 235, 200, 280) if left else box(600, 235, 750, 280),
                           crown=box(168, 56, 208, 88) if left else box(592, 56, 632, 88),
                           roof_y=115/450)


def sequence(*, boarded=False, push=False, open_door=False):
    random = np.random.default_rng(64)
    marks = random.integers(10, 230, (2, 58, 64), dtype=np.int16)
    hair = random.integers(12, 135, (32, 40), dtype=np.int16)
    frames = np.full((30, 450, 800), 55, dtype=np.int16)
    for i, frame in enumerate(frames):
        opening = 120 if open_door else max(0, 120-6*i)
        frame[214:300, 200:600+opening] = 175
        frame[226:284, 218:282] = marks[0]
        frame[226:284, 518:582] = marks[1]
        y = 56+min(100, i*6 if boarded else max(0, i-23)*6)
        frame[y:y+32, 592-i:632-i] = hair
        if push:
            row, col = np.ogrid[:450, :800]
            scale = 1+i/150
            frame[:] = frame[np.rint((row-225)/scale+225).astype(int), np.rint((col-400)/scale+400).astype(int)]
    return frames


class TestEntry(unittest.TestCase):
    def test_outside_as_projection_closes_on_either_side(self):
        for left in (True, False):
            for push in (True, False):
                with self.subTest(left=left, push=push):
                    frames = sequence(push=push)
                    out = entry.measure(frames[:, :, ::-1] if left else frames, 101, 24., view(left))
                    self.assertEqual((out.kind, out.state), ("boarding", "flag"))
                    self.assertTrue(101 == out.frames[0] < 120 <= out.frames[-1] < 131)
                    self.assertLessEqual(len(out.note), 450)

    def test_head_below_roof_before_closure_and_persistent_opening(self):
        for frames in (sequence(boarded=True), sequence(boarded=True, push=True), sequence(open_door=True)):
            self.assertEqual(entry.measure(frames, 0, 24., view()).state, "uncertain")

    def test_short_flat_cropped_or_lost_tracks_abstain(self):
        frames = sequence()
        for sample in (frames[:6], np.full_like(frames, 20), frames[:, :300]):
            self.assertEqual(entry.measure(sample, 0, 24., view()).state, "uncertain")
        for tile in (np.s_[:170, 500:700], np.s_[200:300, 180:290], np.s_[230:285, 585:790]):
            corrupt = frames.copy()
            corrupt[8][tile] = 0
            self.assertEqual(entry.measure(corrupt, 0, 24., view()).state, "uncertain")

    def test_distinct_landmarks_required(self):
        spec = view().model_dump()
        spec["anchors"][0] = spec["anchors"][1]
        with self.assertRaises(ValueError):
            entry.EntryView.model_validate(spec)
