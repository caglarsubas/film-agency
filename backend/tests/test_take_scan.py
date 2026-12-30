"""Synthetic take regressions. Does not require local models or footage."""

from unittest import TestCase

from backend.semantic import Sample
from backend.take_review import Signal, TakeReport
from backend.take_scan import Brief, indexes, track


def row(n, *boxes, label="person"):
    return Sample(frame=n, detections=[dict(label=label, score=0.88, box=list(box)) for box in boxes])


A = (0.1, 0.2, 0.3, 0.72)
B = (0.45, 0.1, 0.65, 0.89)
C = (0.7, 0.1, 0.9, 0.9)
CLOSE = (0.03, 0.0, 0.83, 0.95)


class TakeScreen(TestCase):
    def test_dense_includes_ends_and_internal_samples(self):
        self.assertEqual(indexes([0, 2], 4), [0, 1, 2, 3])
        self.assertTrue({0, 15, 30, 39, 40, 44, 45, 49, 79} <= set(indexes([0, 40], 80)))

    def test_ordinary_reveal_and_exit(self):
        rows = [row(0, A), row(4, A), row(9, A, B, C), row(15, A, B, C)]
        self.assertEqual(track(rows, Brief(seated_reveal=True)), [])
        self.assertEqual(track(rows[::-1], Brief()), [])

    def test_sustained_reveal_requires_instruction(self):
        rows = [row(0, CLOSE), row(4, CLOSE), row(9, A, B, C), row(15, A, B, C)]
        self.assertEqual(track(rows, Brief()), [])
        (cue,) = track(rows, Brief(seated_reveal=True))
        self.assertEqual((cue.kind, cue.before, cue.after), ("crowd_reveal", 4, 9))

    def test_floor_requires_stable_uncropped_box(self):
        b = (0.11, 0.21, 0.33, 0.87)
        brief = Brief(floor=dict(left=0.05, right=0.25, limit=0.8))
        rows = [row(0, A), row(4, A), row(9, b), row(15, b)]
        self.assertEqual(track(rows, brief)[0].kind, "floor_crossing")
        rows[-1] = row(15, b, A)
        self.assertFalse(track(rows, brief))
        with self.assertRaises(ValueError):
            Brief(floor=dict(left=0.2, right=0.2, limit=0.8))

    def test_persistent_shrink_only(self):
        rows = [row(0, CLOSE), row(4, CLOSE), row(9, A), row(15, CLOSE)]
        self.assertFalse(track(rows, Brief(track_passage=True)))
        rows[-1] = row(15, A)
        self.assertEqual(track(rows, Brief(track_passage=True))[0].kind, "scale_reset")

    def test_crop_and_occlusion(self):
        rows = [row(i, (0.0, 0.2, 0.7, 0.9), label="boat") for i in (0, 4, 9)] + [row(15, B, label="boat")]
        brief = Brief(whole_vehicle=True)
        self.assertEqual(track(rows, brief)[0].kind, "edge_crop")
        self.assertTrue(track([row(i) for i in range(4)], brief)[0].uncertain)

    def test_no_invalid_evidence(self):
        with self.assertRaises(ValueError):
            Signal(kind="entry", before=2, after=2, value=2)
        with self.assertRaises(ValueError):
            TakeReport(
                version=1,
                take_key="a" * 64,
                detector="b" * 64,
                frames=5,
                samples=2,
                cuts=[],
                baseline=0,
                signals=[Signal(kind="entry", before=2, after=5, value=1)],
            )
        with self.assertRaises(ValueError):
            Brief(detail=dict(reference="c" * 64, x=156, y=0, width=8, height=8, pixels=[1] * 64))
