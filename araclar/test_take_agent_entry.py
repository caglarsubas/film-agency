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


def rail_case(*, mode="cross", push=False, boarded=False, left=False):
    frames = sequence(boarded=boarded)
    rgb = np.repeat(frames.astype(np.uint8)[..., None], 3, axis=3)
    sample = (174, 102, 68)
    rgb[:, 155:167, 395:407] = sample
    positions = [18, 15, 13, 9, 5, 2, -2, -6, -9, -13, -15]
    rows = np.arange(130, 204)
    cols = np.rint(np.linspace(493, 535, len(rows))).astype(int)
    rail = (rows[:, None], cols[:, None]+np.arange(-2, 3))
    for i, frame in enumerate(rgb):
        frame[rail] = 222
        if 5 <= i < 5+len(positions):
            dx = positions[i-5]
            half = 32 if mode == "wide" else 7
            patch = (rows[:27, None], cols[:27, None]+dx+np.arange(-half, half+1))
            frame[patch] = 70 if mode == "shadow" else sample
            if mode == "behind":
                frame[rail] = 222
            if mode == "lost":
                frame[164:208, 480:560] = 55
        if push:
            y, x = np.ogrid[:450, :800]
            scale = 1+i/150
            frame[:] = frame[np.rint((y-225)/scale+225).astype(int), np.rint((x-400)/scale+400).astype(int)]
    if left:
        rgb = rgb[:, :, ::-1]
    spec = entry.EntryView(**{**view(left).model_dump(),
                              "pillar": box(265 if left else 493, 130, 307 if left else 535, 204),
                              "arm_sample": box(393 if left else 395, 155, 405 if left else 407, 167)})
    x, y, r, b = entry._color_box(spec)
    return rgb.mean(axis=3, dtype=np.int16), rgb[:, y:b, x:r], spec


class TestEntry(unittest.TestCase):
    def test_inward_band_needs_a_visible_interruption_and_recovery(self):
        for left in (False, True):
            for push in (False, True):
                with self.subTest(left=left, push=push):
                    frames, colors, spec = rail_case(left=left, push=push)
                    out = entry.measure(frames, 100, 24., spec, colors)
                    self.assertIn("arm sample", out.note)
                    self.assertEqual(len(out.frames), 6)
                    self.assertLessEqual(len(out.note), 450)
                    self.assertTrue(all(100 <= n < 130 for n in out.frames))

    def test_occlusion_or_visible_rail_does_not_supply_a_crossing(self):
        for mode in ("shadow", "wide", "behind", "lost"):
            with self.subTest(mode=mode):
                frames, colors, spec = rail_case(mode=mode)
                out = entry.measure(frames, 100, 24., spec, colors)
                self.assertEqual(out.state, "flag")  # The original door-order cue still stands.
                self.assertIn("Pillar crossing unverified", out.note)

    def test_timely_boarding_not_overridden_by_coincident_band(self):
        frames, colors, spec = rail_case(boarded=True)
        self.assertEqual(entry.measure(frames, 0, 24., spec, colors).state, "uncertain")

    def test_outward_travel_no_recovery_and_late_overlap_are_excluded(self):
        frames, colors, spec = rail_case()
        for index in (np.r_[0:5, 15:4:-1, 16:30], np.r_[0:12, [11]*18], np.r_[[0]*15, 0:15]):
            # Only change the upper rail. The car motion and door timing stay identical.
            sample = frames.copy()
            sample[:, 130:204] = frames[index, 130:204]
            out = entry.measure(sample, 0, 24., spec, colors[index])
            self.assertIn("Pillar crossing unverified", out.note)

    def test_unpaired_reference_rejected(self):
        with self.assertRaises(ValueError):
            entry.EntryView.model_validate({**view().model_dump(), "pillar": box(493, 130, 535, 204)})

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
