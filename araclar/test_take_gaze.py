"""Synthetic offline orientation tests. No Vision installation or recorded footage required."""

from unittest import TestCase

from backend.gaze_continuity import _bias, directions, head_lift, sample


def track(**kwargs):
    defaults = dict(x=0.4, y=0.3, width=68, yaw=0.5, roll=0, pitch=0.22, confidence=0.8)
    return [dict(defaults, frame=f, **kwargs) for f in range(10, 40, 3)]


class GazeTests(TestCase):
    def test_same_axis_is_an_explicit_precondition(self):
        first, second = track(), track(yaw=-0.41)
        self.assertEqual(directions(first, second)["reason"], "axis_unverified")
        self.assertEqual(directions(first, second, same_axis=True)["state"], "opposed")
        self.assertEqual(directions(first, track(), same_axis=True)["state"], "same_direction")
        second[-1]["yaw"] = 0.53
        self.assertEqual(directions(first, second, same_axis=True)["state"], "uncertain")

    def test_bilateral_contrast_can_suggest_a_side_but_not_a_precise_gaze(self):
        tone = [96] * 7 + [52] * 4 + [92] * 3
        a = _bias(tone)
        self.assertGreater(a, 0.15)
        self.assertAlmostEqual(a, -_bias(tone[::-1]))
        self.assertIsNone(_bias([100] * 18))
        self.assertIsNone(_bias(list(range(0, 96, 6))))
        reverse = track(yaw=0.02, pitch=0.01, bias=[a, a])
        result = directions(track(), reverse, same_axis=True)
        self.assertEqual(result["state"], "same_direction")
        self.assertEqual(result["right"]["method"], "eye_contrast")
        self.assertEqual(result["right"]["confidence"], "low")
        for bias in ([None, a], [-a, a], [0, 0]):
            ambiguous = track(yaw=0.02, pitch=0.01, bias=bias)
            self.assertEqual(directions(track(), ambiguous, same_axis=True)["state"], "uncertain")

    def test_small_occluded_or_discontinuous_faces_abstain(self):
        jump = track()
        jump[4]["width"] *= 2
        missing = track()
        missing[4:7] = [dict(frame=r["frame"]) for r in missing[4:7]]
        for rows in (jump, missing, track(width=19), track(confidence=0.2), track(roll=0.55), []):
            self.assertEqual(directions(rows, track(), same_axis=True)["state"], "uncertain")
            self.assertEqual(head_lift(rows, deadline=28, stable_view=True)["state"], "uncertain")

    def test_timing_requires_a_sustained_lift_and_preserves_frame_numbers(self):
        rows = track()
        rows[3]["pitch"] = -0.1
        self.assertEqual(head_lift(rows, deadline=25, stable_view=True)["state"], "no_clear_lift")
        rows[6:] = track(pitch=0.02)[6:]
        self.assertEqual(head_lift(rows, deadline=25)["state"], "uncertain")
        for deadline, expected in ((25, "late_lift"), (28, "lift")):
            cue = head_lift(rows, deadline=deadline, stable_view=True)
            self.assertEqual((cue["state"], cue["onset"]), (expected, 28))
        rows[6:] = track(yaw=-0.4, pitch=0)[6:]
        self.assertEqual(head_lift(rows, deadline=25, stable_view=True)["reason"], "turn_confounds_pitch")

    def test_level_baseline_and_missing_deadline_do_not_imply_a_miss(self):
        rows = track()
        rows[5] = dict(frame=25)
        for observations in (track(pitch=0.01), rows, track()[:-1] + track(pitch=0)[-1:]):
            self.assertEqual(head_lift(observations, deadline=25, stable_view=True)["state"], "uncertain")

    def test_sustained_relative_lift_is_distinct_from_level_head(self):
        rows = track(pitch=0.51)
        rows[5:] = track(pitch=0.22)[5:]
        cue = head_lift(rows, deadline=25, stable_view=True)
        self.assertEqual((cue["state"], cue["onset"], cue["by_deadline"]), ("partial_lift", 25, True))
        self.assertFalse(head_lift(rows, deadline=22, stable_view=True)["by_deadline"])
        rows[5:] = track(pitch=0.24, yaw=-0.2)[5:]
        self.assertEqual(head_lift(rows, deadline=25, stable_view=True)["reason"], "turn_confounds_pitch")
        rows[5:] = track(pitch=0.43)[5:]
        self.assertEqual(head_lift(rows, deadline=25, stable_view=True)["state"], "no_clear_lift")

    def test_invalid_frame_inputs_are_rejected_before_processing(self):
        for first, stop in ((-1, 5), (3, 3), (False, 2)):
            with self.assertRaises(ValueError):
                sample("unused", first, stop)
        with self.assertRaises(ValueError):
            sample("unused", 0, 5, roi=(0.8, 0, 0.5, 1))
        with self.assertRaises(ValueError):
            directions(track()[::-1], track(), same_axis=True)
