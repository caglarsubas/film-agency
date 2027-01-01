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


def bordered_eyes(*, clipped=False, unilateral=False):
    """Bright surround, compact moving centers and a darker stationary top margin."""
    frames = sequence()
    for n, frame in enumerate(frames):
        shift = min(7, max(0, n-36))
        for x in (315, 445):
            patch = frame[135:159, x:x+40]
            patch[:] = 190
            patch[:3] = 86
            row = 15-(0 if unilateral and x == 445 else shift)
            col = 0 if clipped else 17+n//30
            patch[row-3:row+4, col:col+7] = 28
            patch[row-1, col+2] = 230
    return frames


class TestAgentTiming(unittest.TestCase):
    def test_border_does_not_mask_a_resolved_interior_track(self):
        frames = bordered_eyes()
        with patch.object(timing, "_timing", wraps=timing._timing) as track:
            cue, local = timing.measurement(frames, 200, 24., VIEW)
            track.assert_called_once()
        self.assertEqual(local, (22, 37, 40, 6))
        self.assertEqual(cue.state, "flag")
        self.assertIn("near F222", cue.note)
        self.assertIn("began rising near F237", cue.note)
        self.assertIn(240, cue.frames)

    def test_border_fallback_requires_two_complete_unambiguous_tracks(self):
        for case in (dict(clipped=True), dict(unilateral=True)):
            self.assertIsNone(timing._timing(bordered_eyes(**case), 24., VIEW))
        frames = bordered_eyes()
        # A competing mark far from the central point makes the location ambiguous.
        frames[:, 140:148, 318:324] = 25
        self.assertIsNone(timing._timing(frames, 24., VIEW))

    def test_visible_aperture_held_wide_is_not_a_reliable_end(self):
        frames = sequence()
        frames[22:, 247:262, 362:438] = 40
        cue, local = timing.measurement(frames, 100, 24., VIEW)
        self.assertIsNone(local)
        self.assertEqual((cue.state, cue.frames), ("uncertain", []))

    def test_endpoint_is_a_visible_transition_not_a_fixed_lag_correction(self):
        # The four-frame cycle aliases one of the lags. At stop 21 it has
        # already returned to rest on frame 20, so no later change is visible.
        for stop, expected in [(21, 20), (22, 22), (24, 24)]:
            frames = sequence(stop=stop, drift=True)
            for fps in (12, 23.976, 24, 30, 48, 60):
                with self.subTest(stop=stop, fps=fps):
                    offset, onset, lift, _ = timing._timing(frames, fps, VIEW)
                    self.assertEqual((offset, onset, lift), (expected, 40, 40))

    def test_thin_last_edge_with_noise_exposure_and_a_short_pause(self):
        # One final pixel row changes over only half the lip width. This
        # produces little mean change but a clear transition into stillness.
        rng = np.random.default_rng(71)
        for contrast in (18, 55, 112):
            with self.subTest(contrast=contrast):
                mouth = np.full((64, 32, 96), 155, np.int16)
                anchor = np.full((64, 26, 36), 130, np.int16)
                for i, patch in enumerate(mouth):
                    h = (3, 24, 24, 3)[i % 4] if i < 28 else max(4, 18-2*(i-28))
                    patch[2:2+h, 8:88] -= contrast
                    if i < 38:
                        patch[2+h, 24:72] -= contrast
                    exposure = 6*(i % 3)
                    patch += exposure+rng.integers(-1, 2, patch.shape, dtype=np.int16)
                    anchor[i] += exposure+rng.integers(-1, 2, anchor[i].shape, dtype=np.int16)
                self.assertEqual(timing._mouth_endpoint(mouth, anchor, 24, 6), 38)

    def test_full_quiet_hold_required_after_last_change(self):
        frames = sequence(stop=22)
        _, _, mouth, anchor = (np.stack(group) for group in zip(*timing._aligned(frames, VIEW), strict=True))
        self.assertIsNone(timing._mouth_endpoint(mouth[:28], anchor[:28], 24, 6))
        self.assertEqual(timing._mouth_endpoint(mouth[:29], anchor[:29], 24, 6), 22)
        # A small transient compression spot cannot move the timestamp.
        mouth[25, 2:4, 1:3] += 85
        self.assertEqual(timing._mouth_endpoint(mouth, anchor, 24, 6), 22)

    def test_delayed_sustained_change_and_absolute_citations(self):
        for drift in (False, True):
            frames = sequence(drift=drift)
            with patch.object(timing, "clock", return_value=164), patch.object(timing, "_pixels", return_value=frames):
                out = timing.examine("synthetic", 100, 164, 24., VIEW)
            self.assertEqual((out.kind, out.state), ("timing", "flag"))
            self.assertIn(140, out.frames)
            self.assertEqual(min(out.frames), 121)
            self.assertIn("mouth-region movement near F122", out.note)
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
