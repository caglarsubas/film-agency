"""Synthetic clips only. Run with the offline scanner's NumPy interpreter."""

from unittest import TestCase, mock

import numpy as np

from backend.take_overlap import Overlap, ReferenceBank


def expand(pooled):
    grid = pooled.reshape(-1, 18, 32).astype(np.uint8)
    return grid.repeat(5, axis=1).repeat(5, axis=2)


class OverlapTests(TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(123)
        self.clip = self.rng.integers(60, 176, size=(12, 576)).astype(float)
        self.bank = ReferenceBank({"a": self.clip})

    def test_one_brightened_mirror_after_flat_frames(self):
        self.clip[:2] = 35
        raw = expand(self.clip)
        bank = ReferenceBank({"flat": raw[:2], "b": raw})
        candidate = raw[[0, 9], :, ::-1] + 45
        self.assertEqual(bank.match(candidate), Overlap("b", True, "frame", 1, 9))

    def test_raw_uses_cell_means_and_correlation_handles_contrast(self):
        raw = self.rng.integers(0, 256, size=(1, 90, 160), dtype=np.uint8)
        means = raw.reshape(18, 5, 32, 5).mean(axis=(1, 3)).reshape(1, -1)
        self.assertEqual(ReferenceBank({"a": raw}).match(means / 1.5), Overlap("a", False, "frame", 0, 0))

    def test_reference_is_a_snapshot_and_matching_does_not_mutate_input(self):
        candidate = self.clip[1:2].copy()
        original = candidate.copy()
        self.clip[:] = 0
        self.assertEqual(self.bank.match(candidate), Overlap("a", False, "frame", 0, 1))
        np.testing.assert_array_equal(candidate, original)

    def test_reverse_retimed_matches_across_batches(self):
        candidate = self.clip[[11, 6, 5, 2]] + self.rng.choice([-5, 5], (4, 576))
        with (
            mock.patch("backend.take_overlap._QUERY_BATCH", 2),
            mock.patch("backend.take_overlap._REFERENCE_BATCH", 4),
        ):
            self.assertEqual(self.bank.match(candidate), Overlap("a", False, "sequence", 0, 11))
            self.assertIsNone(self.bank.match(candidate[:3]))
            mirrored = expand(candidate)[:, :, ::-1]
            self.assertEqual(self.bank.match(mirrored), Overlap("a", True, "sequence", 0, 11))

    def test_rms_and_correlation_are_independent_for_sequences(self):
        noise = self.rng.choice([-5, 5], (4, 576))
        low_contrast = self.clip[:4] / 2
        self.assertEqual(ReferenceBank({"a": low_contrast}).match(low_contrast + noise).reason, "sequence")
        self.assertEqual(self.bank.match(self.clip[:4] * 0.6 + noise * 0.5).reason, "sequence")

    def test_distinct_candidate_and_reference_indices_required(self):
        candidate = self.clip[:1] + self.rng.choice([-5, 5], (8, 576))
        self.assertIsNone(self.bank.match(candidate))
        self.assertIsNone(ReferenceBank({"a": candidate}).match(self.clip[:1]))

    def test_separate_sources_and_orientations_cannot_pool_weak_hits(self):
        candidate = self.clip[:4] + self.rng.choice([-5, 5], (4, 576))
        split = ReferenceBank({"a": self.clip[:2], "b": self.clip[2:]})
        self.assertIsNone(split.match(candidate))
        mixed = expand(candidate)
        mixed[2:] = mixed[2:, :, ::-1]
        self.assertIsNone(self.bank.match(mixed))

    def test_flat_or_low_detail_on_either_side_is_excluded(self):
        frames = np.tile([120.0, 136.0], (8, 288))
        self.assertIsNone(ReferenceBank({"a": frames}).match(frames * 1.5))
        self.assertIsNone(ReferenceBank({"a": frames * 1.5}).match(frames))
        self.assertIsNone(self.bank.match(np.zeros_like(frames)))

    def test_strict_rms_thresholds_after_brightness_normalization(self):
        clip = np.tile([112.0, 112.0, 144.0, 144.0], (4, 144))
        noise = np.tile([-1.0, 1.0], (4, 288))
        bank = ReferenceBank({"a": clip})
        self.assertIsNone(bank.match((clip + 2.5 * noise)[:1]))
        self.assertEqual(bank.match((clip + 2.4 * noise)[:1]).reason, "frame")
        self.assertIsNone(bank.match(clip + 7 * noise))
        self.assertEqual(bank.match(clip + 6.9 * noise).reason, "sequence")

    def test_earliest_strong_pair_across_reference_batches(self):
        with mock.patch("backend.take_overlap._REFERENCE_BATCH", 4):
            self.assertEqual(self.bank.match(self.clip[::-1]), Overlap("a", False, "frame", 0, 11))

    def test_unrelated_clips_with_a_shared_crop(self):
        candidate = self.rng.integers(60, 176, size=self.clip.shape).astype(float)
        candidate[:, :144] = self.clip[:, :144]
        self.assertIsNone(self.bank.match(candidate))

    def test_bad_arrays_rejected_on_both_paths(self):
        invalid = [
            None,
            [],
            np.zeros((0, 576)),
            np.zeros((1, 18, 32)),
            np.zeros((1, 90, 160)),
            np.zeros((1, 576), dtype=bool),
            np.zeros((1, 576), dtype=complex),
            np.zeros((1, 576), dtype=object),
            np.zeros((1, 575)),
            np.ma.masked_all((1, 576)),
        ]
        for value in (np.nan, np.inf, -np.inf, -0.001, 255.001):
            frames = self.clip.copy()
            frames[-1, -1] = value
            invalid.append(frames)
        for i, frames in enumerate(invalid):
            with self.subTest(i=i):
                with self.assertRaises(ValueError):
                    ReferenceBank({"a": frames})
                with self.assertRaises(ValueError):
                    self.bank.match(frames)

    def test_empty_or_ambiguous_ids_rejected(self):
        class DuplicateKeys(dict):
            def items(self):
                return list(super().items()) * 2

        for bank in (
            None,
            {},
            {1: self.clip},
            {" ": self.clip},
            {"a": self.clip, "a ": self.clip},
            DuplicateKeys(a=self.clip),
        ):
            with self.assertRaises(ValueError):
                ReferenceBank(bank)
