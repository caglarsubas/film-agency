"""Synthetic motion controls for a subject and two independent background landmarks."""

import unittest

import numpy as np

from araclar.agent_checks import Region, Stability, _motion, stability


# Each 32 px measurement window has a 12 px margin inside its own texture.
# Match the signed grayscale samples returned by agent_checks._pixels.
TEXTURE = np.random.default_rng(29).integers(10, 240, (56, 168), dtype=np.int16)


def box(i):
    return Region(left=(56*i+12)/168, right=(56*i+44)/168, top=12/56, bottom=44/56)


SPEC = Stability(kind="stability", subject=box(0), anchors=[box(1), box(2)])
SUBJECT = [0, 0, 4, 4, 8, 8, 12, 12, 16, 16, 16]
PAN = [0, 4, 4, 8, 8, 12, 12, 16, 16, 16, 16]


def sequence(subject, first, second=None):
    strips = np.hsplit(TEXTURE, 3)
    offsets = zip(subject, first, first if second is None else second, strict=True)
    return np.stack([
        np.hstack([np.roll(strip, dx, axis=1) for strip, dx in zip(strips, frame, strict=True)])
        for frame in offsets
    ])


class TestAgentMotion(unittest.TestCase):
    def test_motion_resolves_signed_offsets_inside_search_window(self):
        for dx, dy in [(0, 0), (-7, 3), (5, -4), (2, 7)]:
            with self.subTest(dx=dx, dy=dy):
                shifted = np.roll(TEXTURE, (dy, dx), axis=(0, 1))
                self.assertEqual(_motion(TEXTURE, shifted, SPEC.subject), (dx, dy))

    def test_motion_abstains_at_search_boundary_and_without_a_match(self):
        flat = np.full_like(TEXTURE, 128)
        tiny = Region(left=0.1, right=0.2, top=0.2, bottom=0.8)
        self.assertIsNone(_motion(TEXTURE, TEXTURE, tiny))
        self.assertIsNone(_motion(flat, flat, SPEC.subject))
        self.assertIsNone(_motion(TEXTURE, flat, SPEC.subject))
        for dx in (-8, 8):
            self.assertIsNone(_motion(TEXTURE, np.roll(TEXTURE, dx, axis=1), SPEC.subject))

    def test_repeating_texture_cannot_disambiguate_motion(self):
        for period in (6, 7):
            with self.subTest(period=period):
                tile = TEXTURE[:period, :period]
                repeated = np.tile(tile, (10, 28))[:56, :168]
                self.assertIsNone(_motion(repeated, repeated, SPEC.subject))

    def test_stationary_and_whole_view_pans_are_stable(self):
        for positions in ([0]*11, range(0, 22, 2), PAN, [0, 3, 6, 6, 3, 0, -3, -3, -2, -1, 0]):
            with self.subTest(positions=positions):
                result = stability(sequence(positions, positions), SPEC, 23)
                self.assertEqual(result.state, "supported")
                self.assertEqual(result.frames, [23, 23+len(positions)-1])

    def test_recurring_holds_and_catchups_mark_absolute_source_frames(self):
        frames = sequence(SUBJECT, PAN)
        for pairs in range(1, 5):
            with self.subTest(pairs=pairs):
                # Keep all three regions still after the final pair for ten measured steps.
                excerpt = frames.copy()
                excerpt[2*pairs:] = frames[2*pairs]
                result = stability(excerpt, SPEC, 201)
                self.assertEqual(result.state, "flag" if pairs >= 3 else "uncertain")
                self.assertEqual(result.frames, list(range(202, 202+min(6, 2*pairs))))

    def test_short_views_cannot_support_stability_or_a_defect(self):
        for track in (PAN, SUBJECT):
            frames = sequence(track, PAN)
            for count in (1, 10):
                with self.subTest(track=track, count=count):
                    result = stability(frames[:count], SPEC, 12)
                    self.assertEqual((result.state, result.frames), ("uncertain", []))

    def test_opposing_landmarks_cannot_establish_background_motion(self):
        frames = sequence(SUBJECT, PAN, [-x for x in PAN])
        result = stability(frames, SPEC, 8)
        self.assertEqual((result.state, result.frames), ("uncertain", []))

    def test_one_moving_landmark_alone_cannot_establish_a_defect(self):
        still = [0]*len(PAN)
        for a, b in ((still, PAN), (PAN, still)):
            self.assertNotEqual(stability(sequence(SUBJECT, a, b), SPEC, 0).state, "flag")

    def test_flat_or_occluded_windows_withhold_a_conclusion(self):
        for i in range(3):
            for hidden in (slice(None), slice(2, 5)):
                with self.subTest(strip=i, hidden=hidden):
                    frames = sequence(SUBJECT, PAN)
                    frames[hidden, :, 56*i:56*(i+1)] = 128
                    result = stability(frames, SPEC, 41)
                    self.assertEqual((result.state, result.frames), ("uncertain", []))
