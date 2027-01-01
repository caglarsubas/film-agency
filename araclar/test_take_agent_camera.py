"""Locked-view controls with deterministic synthetic images only."""
import unittest

import numpy as np

from araclar.agent_camera import locked_view


def texture(seed=31):
    data = np.random.default_rng(seed).integers(5, 245, (450, 800), dtype=np.int16)
    return (data + np.roll(data, 1, 0) + np.roll(data, 1, 1)) // 3


def zoom(base, scale):
    y, x = np.ogrid[:450, :800]
    iy = np.rint((y-225)/scale+225).astype(int)
    ix = np.rint((x-400)/scale+400).astype(int)
    return base[iy, ix]


class TestLockedView(unittest.TestCase):
    def test_control_with_moving_foreground(self):
        frames = np.repeat(texture()[None], 21, axis=0)
        self.assertEqual(locked_view(frames, 17).state, "supported")
        actor = texture(17)[100:350, :350]
        for i, frame in enumerate(frames):
            x = 100+i*7
            frame[100:350, x:x+350] = actor
        self.assertEqual(locked_view(frames, 17).state, "supported")

    def test_pan_and_zoom_pin_original_frames(self):
        base = texture()
        for kind, frames in (
            ("translation", [np.roll(base, 2*i, axis=1) for i in range(21)]),
            ("expansion", [zoom(base, 1+i*.002) for i in range(21)]),
            ("contraction", [zoom(base, 1+i*.002) for i in reversed(range(21))]),
        ):
            with self.subTest(kind=kind):
                out = locked_view(np.stack(frames), 130)
                self.assertEqual((out.kind, out.state), ("stability", "flag"))
                self.assertIn(kind, out.note)
                self.assertTrue(130 <= min(out.frames) < max(out.frames) < 151)

    def test_cut_flat_and_short_views_withhold_conclusions(self):
        frames = np.repeat(texture()[None], 21, axis=0)
        frames[10:] = texture(77)
        for sample in (frames, np.full_like(frames, 100), frames[:5]):
            out = locked_view(sample, 30)
            self.assertEqual((out.state, out.frames), ("uncertain", []))
