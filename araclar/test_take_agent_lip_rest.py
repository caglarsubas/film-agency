"""Numerical mouth and landmark controls. No archive or native sensors required."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from araclar import agent_lip_rest as lip, agent_timing as timing
from araclar.test_take_agent_timing import VIEW, sequence
from araclar.test_take_agent_watch_cases import detections


class LipRestTests(TestCase):
    def test_motion_can_continue_after_opening_narrows(self):
        frames = sequence(stop=28, lift=46)
        signal, data = timing.review(frames, 0, 24., VIEW, detections(18, 64))
        self.assertEqual((data["low_aperture"], data["closure"], data["shape_rest"]), (18, 28, 28))
        self.assertEqual((data["sensor_delta"], data["shape_delta"]), (10, 0))
        self.assertEqual(data["mouth_reason"], "motion_after_narrowing")
        self.assertEqual(data["rise_gap_frames"], [18, 18])
        self.assertEqual(signal.state, "flag")
        self.assertEqual(data["cross_check"], "within_3")

    def test_delayed_small_movement_is_not_lost_after_a_pause(self):
        frames = sequence(stop=22, lift=43)
        # Change a thin edge, covering too little of the crop to trigger a
        # second large activity peak. It returns to the resting shape at 42.
        frames[35:42, 251, 362:438] = 40
        signal, data = timing.review(frames, 0, 24., VIEW, detections(22, 64))
        self.assertEqual(data["closure"], 42)
        self.assertEqual(data["shape_rest"], 42)
        self.assertEqual(signal.state, "supported")
        self.assertEqual(data["mouth_reason"], "separate_movements")
        self.assertEqual(data["cross_check"], "review")

    def test_real_disagreement_or_late_opening_stays_visible(self):
        for shape, opening, reason in ((27, 22, "motion_disagreement"), (22, 31, "opening_still_visible"),
                                       (31, 22, "delay_boundary")):
            with patch.object(lip, "estimate", return_value=lip.ShapeRest(shape, tuple(range(shape)), 6)):
                signal, data = timing.review(sequence(), 0, 24., VIEW, detections(opening, 64))
            self.assertEqual(data["mouth_reason"], reason)
            self.assertEqual(signal.state, "uncertain")
            self.assertEqual(data["cross_check"], "review")
            self.assertEqual(data["closure"], 22)
            self.assertEqual(data["shape_rest"], shape)

    def test_events_have_source_clock_even_with_a_nonzero_window(self):
        rows = {100+k: row for k, row in detections(18, 64).items()}
        signal, data = timing.review(sequence(), 100, 24., VIEW, rows)
        self.assertEqual(data["settling"], [122, 122])
        self.assertEqual(data["low_aperture"], 118)
        self.assertIn("F118", signal.note)
        self.assertIn("F122", signal.note)
        self.assertEqual(data["rise"], 140)
        self.assertEqual(data["shape_delta"], 0)
        self.assertEqual(data["sensor_delta"], 4)

    def test_unusable_landmarks_cannot_explain_an_offset(self):
        for rows in (detections(18), {}, detections(18, 64) | {30: []},
                     detections(18, 64) | {44: [dict(detections()[1][0], mouth=np.nan)]}):
            _, data = timing.review(sequence(), 0, 24., VIEW, rows)
            self.assertEqual(data["cross_check"], "unavailable")
            self.assertIsNone(data["low_aperture"])
            self.assertIsNone(data["sensor_delta"])

    def test_static_open_ending_and_motion_loss_require_inspection(self):
        frames = sequence()
        for i, image in enumerate(frames):
            image[240:270, 350:450] = 130
            h = 6 if i >= 22 else 6+(i % 3)*5
            image[255-h//2:255+h//2, 362:438] = 35
        signal, data = timing.review(frames, 0, 24., VIEW, detections(22, 64))
        self.assertEqual(signal.state, "uncertain")
        self.assertIsNone(data["closure"])
        self.assertEqual(data["cross_check"], "unavailable")
        frames[-1, 174:214, 380:420] = 0
        self.assertIsNone(lip.estimate(frames, 24., VIEW, timing._aligned))

    def test_low_relative_opening_with_an_absolute_gap_is_held(self):
        for peak in (.12, .045):
            rows = detections(22, 64)
            for i, faces in rows.items():
                faces[0]["mouth"] = peak if i < 22 else .035
            signal, data = timing.review(sequence(), 0, 24., VIEW, rows)
            self.assertEqual((data["cross_check"], data["mouth_reason"]), ("review", "held_open"))
            self.assertEqual(signal.state, "uncertain")
            self.assertIsNone(data["closure"])
            self.assertEqual(data["shape_rest"], 22)

    def test_unstable_tail_cannot_claim_early_rest(self):
        frames = sequence()
        frames[-2:, 251:259, 362:438] = 40
        _, data = timing.review(frames, 0, 24., VIEW, detections(22, 64))
        self.assertIsNone(data["closure"])
        self.assertIsNone(data["shape_rest"])
        self.assertEqual(data["cross_check"], "unavailable")

    def test_report_distinguishes_delay_boundary_and_unresolved_opening(self):
        from araclar.agent_watch import _timing_summary

        case = dict(signal={"kind": "timing"}, low_aperture=8, closure=18, shape_rest=21,
                    rise=49, sensor_delta=10, shape_delta=-3, cross_check="within_3",
                    mouth_reason="motion_after_narrowing", rise_gap_frames=[28, 31])
        markers, note = _timing_summary(case)
        self.assertEqual(markers, "F8 / F18 / F21 / F49")
        self.assertIn("28 to 31", note)
        self.assertIn("continued", note)
        held = dict(case, mouth_reason="held_open", closure=None, rise=None,
                    cross_check="review", sensor_delta=None, rise_gap_frames=None)
        self.assertIn("remains open", _timing_summary(held)[1])
        del held["mouth_reason"]
        self.assertIn("Earlier", _timing_summary(held)[1])


class SlightOpeningTests(TestCase):
    @staticmethod
    def rows(baseline, ending, *, count=80, start=0):
        rows = detections(22, count)
        for i, faces in rows.items():
            faces[0]["mouth"] = baseline if i < 15 else .08 if i < 22 else ending
        return {i+start: faces for i, faces in rows.items()}

    def test_smaller_residual_gaps_do_not_become_late_reactions(self):
        from araclar.agent_watch import _timing_summary

        for fps, width, separation in ((20, 390, 5), (25, 410, 6), (30, 460, 8)):
            with self.subTest(fps=fps):
                rows = self.rows(1/width, separation/width, count=64, start=100)
                signal, data = timing.review(sequence(), 100, fps, VIEW, rows)
                self.assertEqual((signal.state, data["cross_check"]), ("uncertain", "review"))
                self.assertEqual(data["mouth_reason"], "slight_opening")
                self.assertTrue(all(data[key] is None for key in ("closure", "rise", "sustained")))
                self.assertEqual(data["shape_rest"], 122)
                evidence = data["opening_check"]
                hold = round(.25*fps)
                self.assertEqual(evidence["reference"], [100, 100+hold])
                self.assertEqual(evidence["ending"], [164-hold, 164])
                self.assertEqual(signal.frames, [100, 99+hold, 164-hold, 163])
                self.assertGreater(evidence["ending_low"]-evidence["reference_high"], evidence["margin"])
                _, summary = _timing_summary(dict(data, signal=signal.model_dump()))
                self.assertIn("F100", summary)
                self.assertIn("163", summary)

    def test_quiet_landmark_floor_does_not_suppress_real_delay(self):
        for baseline, final in ((.016, .019), (.021, .021), (.002, .002)):
            signal, data = timing.review(sequence(), 0, 24., VIEW, self.rows(baseline, final, count=64))
            self.assertEqual((signal.state, data["closure"]), ("flag", 22))
            self.assertNotIn("opening_check", data)

    def test_nonoverlapping_reference_must_be_sustained(self):
        rows = self.rows(.015, .015)
        rows[4][0]["mouth"] = 0.
        rows[77][0]["mouth"] = .044
        self.assertIsNone(lip.measure_opening(rows, 24., VIEW.mouth).reason)
        # No early window as narrow as a single observation at the end.
        self.assertIsNone(lip.measure_opening(self.rows(.02, .01), 24., VIEW.mouth).reason)

    def test_noise_changes_the_required_separation(self):
        rows = self.rows(.001, .015)
        for i in range(74, 80):
            rows[i][0]["mouth"] = .011 if i % 2 else .019
        self.assertIsNone(lip.measure_opening(rows, 24., VIEW.mouth).reason)

    def test_comparison_survives_a_shared_offset_and_multiple_rates(self):
        for rate in (12., 23.976, 30., 48., 60.):
            for offset in (0, .005, .009):
                rows = self.rows(offset+.002, offset+.013)
                evidence = lip.measure_opening(rows, rate, VIEW.mouth)
                self.assertEqual(evidence.reason, "slight_opening")
                self.assertLessEqual(evidence.reference+evidence.hold, evidence.end)
                self.assertEqual(evidence.end+evidence.hold, len(rows))

    def test_no_relative_decision_from_missing_or_ambiguous_reference(self):
        for fps in (0., float("nan"), 241.):
            self.assertEqual(lip.measure_opening(self.rows(.002, .017), fps, VIEW.mouth), lip.Opening())
        rows = self.rows(.002, .017)
        rows[2].append(rows[2][0].copy())
        self.assertEqual(lip.opening_evidence(rows, 24., VIEW.mouth), (None, False))


class ResumedMotionTests(TestCase):
    @staticmethod
    def sample(rise=40, start=0):
        frames = sequence(lift=rise)
        # The aperture drops to a quiet baseline, then both the texture
        # and the measured gap change twice before returning to rest.
        frames[35:42, 251, 362:438] = 40
        frames[36:41, 252, 362:438] = 40
        rows = detections(22, 64)
        for i in range(35, 42):
            rows[i][0]["mouth"] += .003 if i in (35, 41) else .005
        return frames, {i+start: faces for i, faces in rows.items()}

    def test_eye_rise_before_return_is_not_timed_from_first_pause(self):
        from araclar.agent_watch import _timing_summary

        frames, rows = self.sample(start=180)
        signal, data = timing.review(frames, 180, 20., VIEW, rows)
        self.assertEqual((signal.state, data["cross_check"]), ("supported", "within_3"))
        self.assertEqual(data["mouth_reason"], "resumed_motion")
        self.assertEqual(data["pause"], [202, 215])
        self.assertEqual((data["closure"], data["shape_rest"], data["rise"]), (222, 222, 220))
        self.assertEqual(data["rise_gap_frames"], [-2, -2])
        self.assertIn("F202–214", signal.note)
        self.assertIn("F215", signal.note)
        signal.check_window(180, 244)
        _, summary = _timing_summary(dict(data, signal=signal.model_dump()))
        self.assertIn("pause F202–214", summary)
        self.assertIn("restart F215", summary)

    def test_a_real_delay_survives_the_reopening(self):
        for fps in (20., 23.976, 24.):
            with self.subTest(fps=fps):
                frames, rows = self.sample(rise=54)
                signal, data = timing.review(frames, 0, fps, VIEW, rows)
                self.assertEqual((signal.state, data["mouth_reason"]), ("flag", "resumed_motion"))
                self.assertEqual(data["pause"], [22, 35])
                self.assertEqual(data["rise_gap_frames"], [12, 12])
                self.assertEqual(data["cross_check"], "within_3")

    def test_landmark_spike_or_different_return_stays_in_review(self):
        for mode in ("spike", "late", "shift", "noise"):
            with self.subTest(mode=mode):
                frames, rows = self.sample()
                for i in range(22, len(rows)):
                    if mode == "spike":
                        rows[i][0]["mouth"] = .016 if i == 37 else .01
                    elif mode == "late":
                        rows[i][0]["mouth"] = .015 if 45 <= i < 51 else .01
                    elif mode == "shift" and i >= 42:
                        rows[i][0]["mouth"] = .013
                    elif mode == "noise" and i < 35:
                        rows[i][0]["mouth"] = (.007, .013, .01)[i % 3]
                _, data = timing.review(frames, 0, 20., VIEW, rows)
                self.assertEqual((data["cross_check"], data["mouth_reason"]), ("review", "separate_movements"))
                self.assertNotIn("pause", data)

    def test_a_single_pixel_flash_cannot_confirm_a_restart(self):
        frames, rows = self.sample()
        frames[35:41, 251:253, 362:438] = 130
        _, data = timing.review(frames, 0, 20., VIEW, rows)
        self.assertEqual(data["cross_check"], "review")
        self.assertNotIn("pause", data)

    def test_later_unresolved_opening_takes_priority(self):
        frames, rows = self.sample()
        for i in range(51, 64):
            rows[i][0]["mouth"] = .02
        signal, data = timing.review(frames, 0, 20., VIEW, rows)
        self.assertEqual((signal.state, data["mouth_reason"]), ("uncertain", "slight_opening"))
        self.assertNotIn("pause", data)
        self.assertIsNone(data["closure"])

    def test_a_missing_measurement_cannot_confirm_a_restart(self):
        frames, rows = self.sample()
        rows[38] = []
        _, data = timing.review(frames, 0, 20., VIEW, rows)
        self.assertEqual(data["cross_check"], "unavailable")
        self.assertNotIn("pause", data)


class OutlineTimingTests(TestCase):
    @staticmethod
    def narrow():
        mouth = np.full((56, 62, 140), 155, np.int16)
        motion = [0]*23 + [2, 4, 6, 8, 10, 8, 6, 4, 2] + [0]*24
        for i, change in enumerate(motion):
            mouth[i, 31, 15+change:125-change] = 20
        return mouth, np.full((len(mouth), 34, 34), 110, np.int16)

    def test_opposing_corner_movement_survives_a_tiny_pixel_area(self):
        mouth, anchor = self.narrow()
        self.assertEqual(lip.lateral_end(mouth, anchor, 16, 6), 32)
        self.assertEqual(lip.lateral_end(mouth, anchor, 31, 6), 32)

    def test_clipped_single_or_translated_edges_do_not_extend_the_clock(self):
        for mode in ("clip", "one_edge", "translate", "anchor", "late"):
            mouth, anchor = self.narrow()
            for i, frame in enumerate(mouth):
                if mode == "clip":
                    frame[31, :32] = 20
                if mode == "one_edge":
                    frame[31, 100:125] = 20
                if mode == "translate":
                    frame[:] = np.roll(mouth[0], i % 8, axis=1)
                if mode == "anchor":
                    anchor[i] += i % 2*20
                if mode == "late" and i == 47:
                    frame[31, 15:20] = frame[31, 120:125] = 155
            with self.subTest(mode=mode):
                self.assertEqual(lip.lateral_end(mouth, anchor, 16, 6), 16)

    def test_vertical_travel_with_constant_aperture_is_not_a_reopening(self):
        frames = sequence()
        for i, amount in enumerate((1, 2, 3, 4, 5, 4, 3, 2, 1), 33):
            frames[i, 240:270, 350:450] = np.roll(frames[22, 240:270, 350:450], amount, axis=0)
        _, data = timing.review(frames, 0, 20., VIEW, detections(22, 64))
        self.assertEqual((data["pause"], data["mouth_reason"]), ([22, 33], "resumed_position"))
        self.assertEqual((data["closure"], data["cross_check"]), (42, "within_3"))

    def test_brief_hold_does_not_become_a_confirmed_pause(self):
        frames, rows = ResumedMotionTests.sample()
        frames[28:35] = frames[35:42]
        frames[35:42] = frames[22]
        for i in range(28, 42):
            rows[i][0]["mouth"] = .015 if i < 35 else .01
        _, data = timing.review(frames, 0, 20., VIEW, rows)
        self.assertEqual((data["cross_check"], data["mouth_reason"]), ("review", "short_hold"))
        self.assertNotIn("pause", data)

    def test_resolved_eye_feature_can_move_before_its_darkest_row(self):
        eye = np.full((30, 40, 70), 182, np.int16)
        for i, frame in enumerate(eye):
            shift = min(10, max(0, i-12))
            frame[20-shift:29-shift, 30:40] = 37
            frame[24-max(0, shift-1), 30:40] = 31
        _, position, visible = timing._rise(eye, 5)
        self.assertEqual(timing._departure(position, visible, 19, 5), 13)

    def test_paired_thin_changes_and_one_sided_specks_are_distinct(self):
        # Each band is too small for the broad shape-change threshold.
        # Relative to the same reference only bilateral motion should qualify.
        reference = np.full((80, 160), 145, np.int16)
        reference[39:43, 25:135] = 25
        rigid = lip._similarity(reference, [reference])
        shifted = reference.copy()
        shifted[38, 27:41] = 25
        self.assertFalse(lip._changing(lip._similarity(shifted, [reference]), rigid))
        shifted[38, 119:133] = 25
        self.assertTrue(lip._changing(lip._similarity(shifted, [reference]), rigid))
        same = lip._similarity(shifted, [reference])
        self.assertFalse(lip._changing(same, same))

    def test_opposite_sign_translation_does_not_count_as_width(self):
        reference = np.full((80, 160), 145, np.int16)
        reference[36:44, 25:135] = 25
        shifted = np.roll(reference, 1, axis=1)
        self.assertFalse(lip._changing(lip._similarity(shifted, [reference]),
                                       lip._similarity(reference, [reference])))
