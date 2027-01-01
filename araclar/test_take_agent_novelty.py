"""Synthetic local evidence for the watcher. No footage or service accounts required."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import numpy as np

from araclar import agent_novelty as novelty


class NoveltyTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "reference.npz"
        self.rng = np.random.default_rng(1842)
        self.clip = self.frames(19)
        np.savez(self.path, features=self.clip, ends=np.array([8, 19], np.int64))
        self.bank = novelty.Bank(self.path)

    def frames(self, count):
        return self.rng.integers(50, 196, (count, 576)).astype(np.float32)

    def test_trimmed_reversed_mirrored_and_rate_changed_reuse(self):
        mirror = self.clip.reshape(-1, 18, 32)[:, :, ::-1].reshape(-1, 576)
        for take in (self.clip, self.clip[::-1], mirror[::-2], self.clip[2:7].repeat(3, axis=0),
                     self.clip[[3, 13]] * .8 + 15):
            with self.subTest(frames=len(take)):
                self.assertEqual(self.bank.match(take), "overlap")

    def test_one_interior_reused_frame_and_noisy_near_matches(self):
        partial = self.frames(196)
        partial[159] = self.clip[11] + 10
        self.assertEqual(self.bank.match(partial), "overlap")
        noisy = self.clip[9:16] + self.rng.choice([-5., 5.], (7, 576))
        self.assertEqual(self.bank.match(noisy), "overlap")

    def test_short_low_information_and_local_patch_are_held(self):
        self.assertEqual(self.bank.match(self.frames(3)), "ambiguous")
        self.assertEqual(self.bank.match(np.full_like(self.clip, 45)), "ambiguous")
        patch = self.clip[:5].copy()
        patch[:, :48] = 240 - patch[:, :48]
        self.assertEqual(self.bank.match(patch), "ambiguous")

    def test_weak_pairs_cannot_pool_across_sources(self):
        fragment = self.clip[6:10] + self.rng.choice([-5., 5.], (4, 576))
        self.assertEqual(self.bank.match(fragment), "ambiguous")

    def test_add_is_immediate_independent_and_in_memory_only(self):
        a = self.frames(27)
        other = a.copy()
        self.assertIsNone(self.bank.match(a))
        self.bank.add(a)
        a.fill(0)
        self.assertEqual(self.bank.match(other), "overlap")
        self.assertIsNone(novelty.Bank(self.path).match(other))

    def test_bad_features_cannot_clear_or_enter_bank(self):
        values = [np.zeros((0, 576)), np.zeros((2, 575)), np.zeros((1, 576), dtype=object),
                  np.ma.masked_all((2, 576)), self.clip.astype(np.uint8), None]
        values.extend(np.full_like(self.clip, n) for n in (-1, 256, np.nan, np.inf))
        for fn in (self.bank.add, self.bank.match):
            for invalid in values:
                with self.assertRaises(ValueError):
                    fn(invalid)

    def test_invalid_bank_does_not_fall_back_to_an_empty_bank(self):
        for ends in ([], [0, 19], [2, 2, 19], [5, 4, 19], [6, 20], [7, 18], [19.]):
            np.savez(self.path, features=self.clip, ends=ends)
            with self.assertRaises(ValueError):
                novelty.Bank(self.path)
        self.path.write_bytes(b"incomplete")
        with self.assertRaises(ValueError):
            novelty.Bank(self.path)

    def test_no_remote_or_symlink_decode(self):
        path = self.root / "test.mp4"
        path.write_bytes(b"container")
        link = self.root / "alias.mp4"
        link.symlink_to(path)
        with mock.patch.object(novelty.subprocess, "run") as run:
            for bad in (link, Path("https://invalid.example/test.mp4"), self.path):
                with self.assertRaises(ValueError):
                    novelty.signature(bad)
            run.assert_not_called()

    def test_full_decode_bounds_and_pooling(self):
        path = self.root / "test.mp4"
        path.write_bytes(b"container")
        def result(data):
            return mock.Mock(stdout=data, stderr=b"", returncode=0)
        def probe(n):
            return result(json.dumps({"streams": [{"width": 160, "height": 90, "nb_frames": n}]}).encode())
        raw = self.clip.reshape(-1, 18, 32).repeat(5, 1).repeat(5, 2).astype(np.uint8).tobytes()
        with mock.patch.object(novelty.subprocess, "run", side_effect=[probe(19), result(raw)]) as run:
            actual = novelty.signature(path)
            np.testing.assert_array_equal(actual, self.clip)
            self.assertEqual(actual.dtype, np.float32)
            for call in run.call_args_list:
                args = call.args[0]
                self.assertEqual(args[args.index("-protocol_whitelist")+1], "file")
                self.assertEqual(args[args.index("-enable_drefs")+1], "0")
                self.assertIn("/dev/fd/0", args)
                self.assertNotIn(str(path), args)
                self.assertGreater(call.kwargs["timeout"], 0)
        for responses in ([probe(19), result(raw[:-1])], [probe(18), result(raw)], [probe(7201)]):
            with mock.patch.object(novelty.subprocess, "run", side_effect=responses):
                with self.assertRaises(ValueError):
                    novelty.signature(path)
