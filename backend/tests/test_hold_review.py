from functools import partial
from random import Random
from types import SimpleNamespace
from unittest import TestCase

from backend.after_cut import HEIGHT, PIXELS, WIDTH, Signal, observe
from backend.hold_review import review_holds


def picture(x=None, y=28, level=80):
    data = bytearray([level]) * PIXELS
    if x is not None:
        for row in range(y, y + 4):
            i = row * WIDTH + x
            data[i:i + 4] = bytes([level + 55]) * 4
    return bytes(data)


def hold(start, end):
    return Signal(kind="hold", frame=start, through=end)


def review(frames, signals=None):
    edit = SimpleNamespace(frames=len(frames), fps=24, markers=[])
    if signals is None:
        signals = observe(iter(frames), edit)
    observer = partial(review_holds, signals=signals)
    return observer(iter(frames), edit)


class HoldReviewTests(TestCase):
    def test_identical_thumbnails_are_a_measurement_only(self):
        result, = review([picture()] * 24)
        self.assertEqual((result.frame, result.through), (0, 23))
        self.assertEqual(result.state, "identical_gray")
        self.assertEqual(result.changed_pixels, 0)
        self.assertIsNone(result.region)
        self.assertIsNone(result.sample_frame)

    def test_slow_motion_inside_a_whole_frame_hold(self):
        # Four pixels across, crossing tile boundaries over one second.
        frames = [picture(7 + i // 4) for i in range(24)]
        edit = SimpleNamespace(frames=24, fps=24, markers=[])
        signals = observe(iter(frames), edit)
        self.assertEqual(signals, [hold(0, 23)])
        result, = review(frames, signals)
        self.assertEqual(result.state, "regional_change")
        self.assertGreaterEqual(result.changed_pixels, 8)
        x, y, width, height = result.region
        self.assertTrue(x < 16 and x + width > 7 and y < 32 and y + height > 28)
        self.assertEqual(signals, [hold(0, 23)])

    def test_inclusive_tail_and_bottom_right_corner(self):
        frames = [picture()] * 11 + [picture(WIDTH - 4, HEIGHT - 4)] * 2
        result, = review(frames)
        self.assertEqual((result.state, result.sample_frame), ("regional_change", 11))
        self.assertEqual(result.region, (WIDTH - 10, HEIGHT - 10, 10, 10))

    def test_mild_noise_and_global_exposure_drift_do_not_imply_local_change(self):
        rng = Random(14)
        frames = [bytes(70 + n + rng.randrange(-2, 3) for _ in range(PIXELS)) for n in range(12)]
        result, = review(frames, [hold(0, 11)])
        self.assertEqual(result.state, "weak_signal")
        self.assertEqual(result.changed_pixels, 0)

    def test_isolated_outlier_including_opening_frame(self):
        for n in (0, 6, 11):
            with self.subTest(frame=n):
                frames = [picture()] * 12
                frames[n] = picture(41)
                result, = review(frames)
                self.assertEqual(result.state, "weak_signal")

    def test_sparse_hot_pixels_are_insufficient(self):
        noisy = bytearray(picture())
        for i in range(0, PIXELS, 37):
            noisy[i] = 135
        result, = review([picture()] * 6 + [bytes(noisy)] * 6, [hold(0, 11)])
        self.assertEqual(result.state, "weak_signal")

    def test_disjoint_windows_do_not_compare_across_a_cut(self):
        frames = [picture()] * 8 + [picture(2)] * 2 + [picture(level=190)] * 8
        signals = [hold(1, 7), Signal(kind="internal_change", frame=8, through=8), hold(10, 16)]
        self.assertEqual([r.state for r in review(frames, signals)], ["identical_gray"] * 2)
        self.assertEqual(review(frames, []), [])

    def test_reject_invalid_intervals_and_incomplete_or_extra_decode(self):
        for spans in ([hold(0, 12)], [hold(1, 5)], [hold(0, 6), hold(6, 11)]):
            with self.assertRaises(ValueError):
                review([picture()] * 12, spans)
        edit = SimpleNamespace(frames=12)
        for frames in ([picture()] * 3, [picture()] * 11, [picture()] * 13,
                       [picture()] * 11 + [b""]):
            with self.assertRaises(ValueError):
                review_holds(iter(frames), edit, signals=[hold(0, 5)])
