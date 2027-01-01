"""Synthetic controls for timing visible cues in a close-up, independent of language and audio."""
import unittest
from unittest.mock import patch

import numpy as np

from araclar import agent_timing as timing


def box(x, y, w, h):
    return timing.Region(left=x/800, top=y/450, right=(x+w)/800, bottom=(y+h)/450)


VIEW = timing.TimingView(kind="timing", left=box(315, 135, 40, 24), right=box(445, 135, 40, 24),
                         anchor=box(380, 174, 40, 40), mouth=box(350, 240, 100, 30))


def sequence(*, lift=40, stop=22, blink=False, unilateral=False, drift=False):
    frames = np.full((64, 450, 800), 130, dtype=np.int16)
    detail = np.random.default_rng(351).integers(40, 205, (40, 40), dtype=np.int16)
    for i, frame in enumerate(frames):
        frame[174:214, 380:420] = detail
        height = 3 + (i % 4)*3 if i < stop else 3
        frame[248:248+height, 362:438] = 40
        for x in (315, 445):
            raised = i >= lift and (not blink or i < lift+3) and (not unilateral or x == 315)
            y = 141 if raised else 149
            frame[y:y+3, x+6:x+34] = 30
        if drift:
            frame[:] = np.roll(frame, (i//7, -(i//5)), axis=(0, 1))
    return frames


class TestAgentTiming(unittest.TestCase):
    def test_delayed_sustained_change_and_absolute_citations(self):
        for drift in (False, True):
            frames = sequence(drift=drift)
            with patch.object(timing, "clock", return_value=164), patch.object(timing, "_pixels", return_value=frames):
                out = timing.examine("synthetic", 100, 164, 24., VIEW)
            self.assertEqual((out.kind, out.state), ("timing", "flag"))
            self.assertIn(140, out.frames)
            self.assertTrue(119 <= min(out.frames) <= 122)
            self.assertTrue(all(100 <= f < 164 for f in out.frames))

    def test_same_time_short_delay_and_earlier_shift(self):
        for lift, expected in [(22, "supported"), (29, "uncertain"), (10, "uncertain")]:
            self.assertEqual(timing.measure(sequence(lift=lift), 0, 24., VIEW).state, expected)

    def test_blink_unilateral_motion_and_no_mouth_offset_abstain(self):
        for case in (dict(blink=True), dict(unilateral=True), dict(stop=0), dict(stop=64), dict(lift=90)):
            with self.subTest(case=case):
                out = timing.measure(sequence(**case), 0, 24., VIEW)
                self.assertEqual((out.state, out.frames), ("uncertain", []))

    def test_unstable_reference_hidden_eye_and_short_view(self):
        frames = sequence()
        for sample in (frames[:10], np.full_like(frames, 120)):
            self.assertEqual(timing.measure(sample, 0, 24., VIEW).state, "uncertain")
        frames[24, 174:214, 380:420] = 100
        self.assertEqual(timing.measure(frames, 0, 24., VIEW).state, "uncertain")
        frames = sequence()
        frames[40:, 135:159, 315:355] = 120
        self.assertEqual(timing.measure(frames, 0, 24., VIEW).state, "uncertain")
        frames = sequence()
        frames[24:, 240:270, 350:450] = 120
        self.assertEqual(timing.measure(frames, 0, 24., VIEW).state, "uncertain")

    def test_two_different_eye_onsets_are_ambiguous(self):
        frames = sequence()
        frames[25:40, 135:159, 315:355] = frames[45, 135:159, 315:355]
        self.assertEqual(timing.measure(frames, 0, 24., VIEW).state, "uncertain")

    def test_reject_overlapping_layout(self):
        with self.assertRaises(ValueError):
            timing.TimingView.model_validate({**VIEW.model_dump(), "left": VIEW.right})

    def test_gradual_movement_cites_first_visible_shift_and_confirmation(self):
        frames = sequence(lift=90)
        for i, frame in enumerate(frames):
            shift = min(8, max(0, i-39))
            for x in (315, 445):
                frame[135:159, x:x+40] = np.roll(frame[135:159, x:x+40], -shift, axis=0)
        cue = timing.measure(frames, 180, 24., VIEW)
        self.assertEqual(cue.state, "flag")
        self.assertIn(220, cue.frames)
        self.assertIn(223, cue.frames)
        self.assertIn("sustained from F223", cue.note)

    def test_small_earlier_jitter_cannot_masquerade_as_onset(self):
        frames = sequence(lift=40)
        for x in (315, 445):
            frames[35, 135:159, x:x+40] = np.roll(frames[35, 135:159, x:x+40], -2, axis=0)
        cue = timing.measure(frames, 0, 24., VIEW)
        self.assertIn(40, cue.frames)
        self.assertNotIn(35, cue.frames)
