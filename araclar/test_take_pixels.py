"""Run explicitly in the local scanner environment with NumPy, no weights required."""

from unittest import TestCase

import numpy as np

from backend.take_motion import texture_cues
from backend.take_scan import Brief, evaluate_take, indexes, localized_jump

KEY = "a" * 64
OTHER = "b" * 64


def scene(length=64):
    return np.zeros((length, 90, 160), dtype=np.uint8)


def raw(starts, frames):
    return dict(
        key=KEY,
        model=OTHER,
        starts=starts,
        frames=frames,
        fps=24,
        views=[dict(frame=n, textured=0, matching=0) for n in starts[1:]],
        samples=[dict(frame=n, detections=[]) for n in indexes(starts, frames)],
    )


class PixelTests(TestCase):
    def test_durable_appearance_against_cuts_and_fades(self):
        a = scene()
        a[20:, 20:40, 10:30] = 240
        (cue,) = localized_jump(a, [0])
        self.assertLess(cue.before, 20)
        self.assertGreaterEqual(cue.after, 20)
        self.assertFalse(localized_jump(a, [0, 20]))
        a[20:] = 255
        self.assertFalse(localized_jump(a, [0]))
        for i, frame in enumerate(a):
            frame[:] = i * 3
        self.assertFalse(localized_jump(a, [0]))

    def test_local_detail_loss_requires_recovery(self):
        a = scene()
        a[:, :, ::2] = 180
        self.assertFalse(texture_cues(a, 0))
        a[27:34, 15:45, 40:80] = 90
        (signal,) = texture_cues(a, 0)
        self.assertIn(signal.after, range(27, 34))
        self.assertFalse(texture_cues(a[:34], 0))
        a[27:34] = 90
        self.assertFalse(texture_cues(a, 0))

    def test_recurring_patch_is_never_its_own_evidence(self):
        a = scene()
        a[:, 0:8, 0:8:2] = 220
        region = dict(reference=OTHER, x=0, y=0, width=8, height=8, pixels=a[0, :8, :8].flatten().tolist())
        source = raw([0], len(a))
        result = evaluate_take(source, a.tobytes(), Brief(detail=region))
        self.assertEqual([s.kind for s in result.signals], ["set_detail"])
        with self.assertRaises(ValueError):
            evaluate_take(source, a.tobytes(), Brief(detail=dict(region, reference=KEY)))
        with self.assertRaises(ValueError):
            evaluate_take(source, a.tobytes()[1:], Brief())
        source["samples"].pop()
        with self.assertRaises(ValueError):
            evaluate_take(source, a.tobytes(), Brief())

    def test_reverse_angle_is_allowed_without_continuous_pullback(self):
        a = scene()
        source = raw([0, 32], len(a))
        for row in source["samples"]:
            boxes = (
                [[0.1, 0.1, 0.9, 0.9]] if row["frame"] < 32 else [[0.1, 0.1, 0.3, 0.8], [0.4, 0.1, 0.6, 0.8]]
            )
            row["detections"] = [dict(label="person", score=0.9, box=box) for box in boxes]
        self.assertFalse(evaluate_take(source, a.tobytes(), Brief()).signals)
        (cue,) = evaluate_take(source, a.tobytes(), Brief(continuous_pullback=True)).signals
        self.assertEqual((cue.kind, cue.before, cue.after), ("interrupted_pullback", 31, 32))
