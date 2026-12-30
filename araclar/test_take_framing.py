"""Numerical checks for interval boundaries, flash timing, visible bodies and pose tracking."""

from unittest import TestCase

import numpy as np

from araclar.test_take_pixels import raw, scene
from backend.take_scan import Brief, evaluate_take


def scan(a, data, **kwargs):
    result = evaluate_take(data, a.tobytes(), Brief(shot=kwargs))
    return {s.kind: s for s in result.signals}, {s.kind: s for s in result.observations}


def person(x=0.1, right=0.42, bottom=0.85):
    return dict(label="person", score=0.9, box=[x, 0.12, right, bottom])


class FramingChecks(TestCase):
    def setUp(self):
        self.a = scene(61)
        self.a[:, :, ::2] = 100
        self.data = raw([0], len(self.a))
        for r in self.data["samples"]:
            r["detections"] = [person()]

    def test_flash_and_recovery_are_one_event(self):
        self.a[22] += 70
        data = raw([0, 22, 23], len(self.a))
        alerts, seen = scan(self.a, data, continuous=True, flash_by=12)
        self.assertEqual(list(alerts), ["late_flash"])
        self.assertEqual(
            (alerts["late_flash"].after, alerts["late_flash"].value), (22, 10)
        )
        self.assertIn("continuous_view", seen)
        alerts, seen = scan(self.a, data, flash_by=22)
        self.assertFalse(alerts)
        self.assertEqual(seen["flash_seen"].after, 22)
        alerts, seen = scan(self.a, data, stop=22, flash_by=10)
        self.assertEqual(list(alerts), ["flash_unverified"])

    def test_a_white_insert_and_a_real_cut_are_not_flashes(self):
        data = raw([0, 22, 23], len(self.a))
        self.a[22] = 235
        alerts, _ = scan(self.a, data, continuous=True, flash_by=26)
        self.assertEqual(set(alerts), {"view_break", "flash_unverified"})
        self.a[22:] = np.flip(self.a[0], axis=1) + 95
        alerts, _ = scan(self.a, data, continuous=True, flash_by=26)
        self.assertEqual(set(alerts), {"view_break", "flash_unverified"})

    def test_only_the_selected_angle_counts(self):
        data = raw([0, 30], len(self.a))
        for r in data["samples"]:
            r["detections"] = [person()] if r["frame"] < 30 else [person(0.6, 0.8)]
        alerts, seen = scan(
            self.a, data, count=1, side="right", continuous=True, first=30
        )
        self.assertFalse(alerts)
        self.assertIn("subject_side", seen)
        alerts, _ = scan(self.a, data, count=1, side="right", stop=30)
        self.assertEqual(alerts["wrong_side"].before, 0)
        with self.assertRaises(ValueError):
            scan(self.a, data, count=1, stop=64)

    def test_solo_and_group_evidence_are_not_interchangeable(self):
        alerts, _ = scan(self.a, self.data, count=2)
        self.assertIn("subject_missing", alerts)
        for r in self.data["samples"]:
            if r["frame"] >= 30:
                r["detections"].append(person(0.6, 0.88))
        alerts, seen = scan(self.a, self.data, count=2)
        self.assertFalse(alerts)
        self.assertIn("subjects_visible", seen)
        self.assertIn(
            "subject_missing", scan(self.a, self.data, count=2, throughout=True)[0]
        )
        self.assertIn("extra_subject", scan(self.a, self.data, count=1)[0])

    def test_full_body_requires_visible_feet(self):
        self.assertIn(
            "body_visible", scan(self.a, self.data, count=1, full_body=True)[1]
        )
        for r in self.data["samples"]:
            r["detections"] = [person(bottom=1.0)]
        self.assertIn("body_crop", scan(self.a, self.data, count=1, full_body=True)[0])
        self.assertIn("framing_unverified", scan(self.a, self.data, count=2)[0])

    def test_neck_bend_with_stable_ankles_and_incomplete_poses(self):
        poses = [
            dict(
                frame=n,
                people=[
                    dict(
                        neck=[0.3, 0.65 - abs(30 - n) / 100, 0.9],
                        left=[0.23, 0.86, 0.8],
                        right=[0.31, 0.86, 0.8],
                    )
                ],
            )
            for n in range(0, 61, 3)
        ]
        self.data["landmarks"] = dict(take_key=self.data["key"], frames=61, rows=poses)

        def check():
            return scan(self.a, self.data, count=1, planted=True, bend_return=True)

        self.assertTrue({"steady_feet", "bend_return"} <= set(check()[1]))
        poses[5]["people"][0]["left"][0] = 0.6
        self.assertNotIn("foot_shift", check()[0])
        for p in poses[6:10]:
            p["people"][0]["left"][0] = 0.6
        self.assertIn("foot_shift", check()[0])
        for p in poses[7:13]:
            p["people"] = []
        self.assertIn("pose_unverified", check()[0])
        self.data["landmarks"]["take_key"] = "c" * 64
        with self.assertRaises(ValueError):
            check()

    def test_small_vehicle_occupant_requires_a_stable_independent_track(self):
        for r in self.data["samples"]:
            r["detections"].extend(
                [
                    person(0.82, 0.95),
                    dict(label="car", box=[0.2, 0.2, 0.9, 0.85], score=0.9),
                    dict(label="person", box=[0.6, 0.3, 0.65, 0.41], score=0.84),
                ]
            )

        def has_candidate(**opts):
            return "cabin_figure" in scan(self.a, self.data, count=3, **opts)[1]

        self.assertTrue(has_candidate())
        self.assertFalse(has_candidate(full_body=True))
        for i, r in enumerate(self.data["samples"]):
            if i % 2:
                r["detections"][-1]["box"] = [0.45, 0.3, 0.49, 0.41]
        self.assertFalse(has_candidate())
        for r in self.data["samples"]:
            r["detections"][-1]["box"] = [0.25, 0.3, 0.31, 0.41]
        self.assertFalse(has_candidate())

    def test_retreating_foreground_requires_stable_companion(self):
        from backend.tests.test_take_scan import row
        from backend.take_scan import walking_out

        for mirror in (False, True):

            def box(x, r):
                return (1 - r, 0, 1 - x, 0.95) if mirror else (x, 0, r, 0.95)

            rows = [
                row(n, box(0, w), box(0.62, 0.94))
                for n, w in zip([0, 4, 9, 15], [0.5, 0.43, 0.29, 0.21])
            ]
            tiles = np.zeros((9, 16), bool)
            tiles[4, 14 if mirror else 1] = True
            self.assertTrue(walking_out(rows, [0], 9, tiles))
            self.assertFalse(walking_out(rows, [0, 8], 9, tiles))
            tiles[3, 8] = True
            self.assertFalse(walking_out(rows, [0], 9, tiles))
            tiles[3, 8] = False
            rows[-1] = row(15, box(0, 0.2), box(0.75, 0.92))
            self.assertFalse(walking_out(rows, [0], 9, tiles))


class BlockingChecks(TestCase):
    def setUp(self):
        self.a = scene(91)
        self.data = raw([0], len(self.a))
        self.windows = dict(
            left=0.36,
            pillar=0.55,
            right=0.72,
            top=0.25,
            bottom=0.44,
            nose="right",
            expected="rear",
        )
        for r in self.data["samples"]:
            r["detections"] = [
                dict(label="car", score=0.83, box=[0.1, 0.18, 0.89, 0.87]),
                dict(label="person", score=0.72, box=[0.62, 0.29, 0.68, 0.4]),
                person(0.76, 0.94),
            ]
            if r["frame"] < 50:
                r["detections"].append(person(0.08, 0.2))

    def test_occupant_location_and_exterior_hold_are_independent(self):
        alerts, seen = scan(
            self.a, self.data, count=3, windows=self.windows, hold_side="left"
        )
        self.assertIn("cabin_figure", seen)
        self.assertIn("window_mismatch", alerts)
        self.assertEqual(alerts["side_loss"].after, 90)
        self.windows["nose"] = "left"
        alerts, seen = scan(self.a, self.data, stop=50, windows=self.windows)
        self.assertIn("window_aligned", seen)
        self.assertNotIn("window_mismatch", alerts)

    def test_conflicting_tracks_divider_and_ambiguous_companions_abstain(self):
        for r in self.data["samples"]:
            if r["frame"] >= 60:
                r["detections"][1]["box"] = [0.42, 0.3, 0.48, 0.42]
                r["detections"][2] = person(0.61, 0.72)
        a, _ = scan(self.a, self.data, windows=self.windows, hold_side="left")
        self.assertTrue(a["window_unverified"].uncertain)
        self.assertTrue(a["hold_unverified"].uncertain)
        for r in self.data["samples"]:
            r["detections"][1]["box"] = [0.51, 0.3, 0.57, 0.42]
        self.assertIn(
            "window_unverified", scan(self.a, self.data, windows=self.windows)[0]
        )

    def test_cut_deadline_respects_range_and_invalidates_fixed_geometry(self):
        data = raw([0, 40], 91)
        for r in data["samples"]:
            r["detections"] = self.data["samples"][0]["detections"]
        alerts, seen = scan(
            self.a, data, cut_at=43, windows=self.windows, hold_side="left"
        )
        self.assertIn("cut_on_time", seen)
        self.assertTrue({"window_unverified", "hold_unverified"} <= set(alerts))
        self.assertEqual(scan(self.a, data, cut_at=44)[0]["cut_timing"].value, -4)
        self.assertEqual(
            scan(self.a, data, first=40, cut_at=60)[0]["cut_count"].value, 0
        )
        with self.assertRaises(ValueError):
            scan(self.a, data, cut_at=91)

    def test_cropped_principal_must_be_distinguishable(self):
        for r in self.data["samples"]:
            r["detections"] = [person(bottom=1.0), person(0.6, 0.88, 0.63)]
        self.assertIn(
            "lead_crop", scan(self.a, self.data, lead=True, full_body=True)[0]
        )
        for r in self.data["samples"]:
            r["detections"][1] = person(0.6, 0.88, 0.99)
        self.assertIn(
            "body_unverified", scan(self.a, self.data, lead=True, full_body=True)[0]
        )

    def test_late_motion_requires_sustained_ankles_and_a_supported_rate(self):
        poses = [
            dict(
                frame=n,
                people=[
                    dict(
                        root=[0.4, 0.55, 0.9],
                        neck=[0.4, 0.25, 0.9],
                        left=[0.36, 0.75, 0.8],
                        right=[0.44, 0.75, 0.8],
                    )
                ],
            )
            for n in range(0, 91, 3)
        ]
        self.data["landmarks"] = dict(take_key=self.data["key"], frames=91, rows=poses)

        def check():
            return scan(
                self.a,
                self.data,
                lead=True,
                hold_from=42,
                lane_left=0.2,
                lane_right=0.6,
            )

        poses[18]["people"][0]["left"][1] = 0.88
        self.assertIn("steady_feet", check()[1])
        for p in poses[20:]:
            p["people"][0]["left"][1] = 0.85
        self.assertIn("late_stop", check()[0])
        self.data["fps"] = 30
        self.assertIn("pose_unverified", check()[0])

    def test_moving_flash_preserves_motion_and_cannot_cover_a_title(self):
        ramp = np.arange(160) * np.pi / 20
        for i in range(len(self.a)):
            self.a[i] = 98 + 60 * np.sin(ramp - i * 0.16)
        self.a[29] += 30
        data = raw([0, 29, 30], len(self.a))
        alerts, seen = scan(self.a, data, continuous=True)
        self.assertNotIn("view_break", alerts)
        self.assertIn("continuous_view", seen)
        self.a[30] = 220
        self.assertIn("view_break", scan(self.a, data, continuous=True)[0])
        self.a[30:] = np.flip(self.a[30:], axis=2)
        self.assertIn("view_break", scan(self.a, data, continuous=True)[0])

    def test_partial_profile_allowed_only_for_explicit_lead(self):
        for r in self.data["samples"]:
            r["detections"] = [person(0.02, 0.68), person(0.8, 1.0)]
        self.assertIn(
            "subject_side", scan(self.a, self.data, lead=True, side="left")[1]
        )
        self.assertIn("extra_subject", scan(self.a, self.data, count=1, side="left")[0])
        for r in self.data["samples"]:
            r["detections"] = [person(0.02, 0.49), person(0.52, 1.0)]
        self.assertIn(
            "side_unverified", scan(self.a, self.data, lead=True, side="left")[0]
        )

    def test_dominant_floor_crossing_is_bound_to_the_hold_and_view(self):
        brief = Brief(
            shot=dict(lead=True, hold_from=42),
            floor=dict(left=0.2, right=0.75, limit=0.85),
        )

        def cues(data):
            for r in data["samples"]:
                r["detections"] = [
                    person(0.25, 0.48, 0.92 if r["frame"] >= 60 else 0.75),
                    person(0.49, 0.61, 0.64),
                ]
            data["landmarks"] = dict(
                take_key=data["key"],
                frames=91,
                rows=[dict(frame=n, people=[]) for n in range(0, 91, 3)],
            )
            return {
                x.kind: x for x in evaluate_take(data, self.a.tobytes(), brief).signals
            }

        self.assertEqual(cues(self.data)["floor_crossing"].before, 60)
        self.assertNotIn("floor_crossing", cues(raw([0, 51], 91)))


class DetailedChecks(TestCase):
    def setUp(self):
        self.frames = scene(61)
        self.data = raw([0], 61)
        self.pose = dict(
            take_key=self.data["key"],
            frames=61,
            rows=[
                dict(
                    frame=n,
                    people=[
                        dict(
                            neck=[0.5, 0.38, 0.9],
                            root=[0.5, 0.57, 0.9],
                            left=[0.46, 0.81, 0.9],
                            right=[0.54, 0.81, 0.9],
                        )
                    ],
                )
                for n in range(61)
            ],
        )
        self.data["landmarks"] = self.pose
        self.band = dict(left=0.21, right=0.79, top=0.24, sill=0.42)

    def test_dense_crop_never_reads_beyond_its_interval(self):
        from backend.take_scan import indexes

        shot = dict(first=10, stop=22, lead=True, full_body=True, dense=True)
        selected = indexes([0], 61, Brief(shot=shot).shot)
        self.assertEqual(sorted(set(range(10, 22)) | set(indexes([0], 61))), selected)
        with self.assertRaises(ValueError):
            scan(self.frames, self.data, **shot)
        self.data["samples"] = [
            dict(
                frame=n,
                detections=[person(bottom=1.0 if n in (0, 4, 9, 16, 17, 18) else 0.85)],
            )
            for n in selected
        ]
        self.assertEqual(
            scan(self.frames, self.data, **shot)[0]["lead_crop"].before, 16
        )
        for r in self.data["samples"]:
            if r["frame"] == 17:
                r["detections"] = []
        self.assertNotIn("lead_crop", scan(self.frames, self.data, **shot)[0])

    def test_short_step_requires_multiple_samples_and_the_correct_timeline(self):
        def check():
            return scan(self.frames, self.data, dense=True, lead=True, hold_from=24)

        self.pose["rows"][29]["people"][0]["left"][1] = 0.892
        self.assertNotIn("late_stop", check()[0])
        for row in self.pose["rows"][29:]:
            row["people"][0]["left"][1] = 0.882
        self.assertEqual(check()[0]["late_stop"].before, 27)
        self.pose["rows"] = self.pose["rows"][::3]
        with self.assertRaises(ValueError):
            check()

    def test_small_residual_descent_gets_review_and_not_a_pass(self):
        for n, y in enumerate([0.76, 0.777, 0.789, 0.801, 0.805, 0.807, 0.81], 24):
            self.pose["rows"][n]["people"][0]["left"][1] = y
        signals, seen = scan(
            self.frames, self.data, lead=True, hold_from=24, dense=True
        )
        self.assertTrue(signals["stop_boundary"].uncertain)
        self.assertNotIn("steady_feet", seen)

    def test_legs_must_belong_to_the_figure_in_the_marked_band(self):
        self.pose["rows"] = self.pose["rows"][::3]
        for row in self.data["samples"]:
            row["detections"] = [
                dict(label="car", box=[0.1, 0.14, 0.93, 0.93], score=0.9),
                dict(label="person", box=[0.42, 0.3, 0.58, 0.87], score=0.8),
            ]

        def check():
            return scan(self.frames, self.data, passenger=self.band)[0]

        self.assertIn("feet_below_window", check())
        for pose in self.pose["rows"]:
            pose["people"][0]["right"][0] = 0.8
        self.assertTrue(check()["window_unverified"].uncertain)
        for row in self.data["samples"]:
            row["detections"][-1]["box"] = [0.34, 0.28, 0.39, 0.41]
        self.band.update(exclude_left=0.25, exclude_right=0.45)
        self.assertIn("window_mismatch", check())
        self.band["exclude_right"] = 0.37
        self.assertTrue(check()["window_unverified"].uncertain)

    def test_light_changes_do_not_bury_an_edit_or_hide_a_second_edit(self):
        rng = np.random.default_rng(123)
        images = rng.integers(10, 185, (3, 90, 160), dtype=np.uint8)
        self.frames[:14] = images[0]
        self.frames[14:35] = images[0] + 17
        self.frames[35:43] = images[1] + 26
        self.frames[43:] = images[1]
        data = raw([0, 14, 35, 43], 61)
        signals, _ = scan(self.frames, data, cut_at=45)
        self.assertEqual(signals["cut_timing"].after, 35)
        self.assertIn("view_break", scan(self.frames, data, continuous=True)[0])
        for insert in (images[2], 255):
            self.frames[43:] = insert
            self.assertIn("cut_count", scan(self.frames, data, cut_at=35)[0])

    def test_dense_prefers_supported_edge_and_tracks_the_same_person(self):
        shot = dict(dense=True, full_body=True, lead=True)
        rows = [dict(frame=n, detections=[person()]) for n in range(61)]
        self.data["samples"] = rows
        for row in rows[5:16]:
            row["detections"] = [person(0.65, 0.86, 0.64)]
        self.assertIn("body_unverified", scan(self.frames, self.data, **shot)[0])
        for row in rows[5:16]:
            row["detections"] = [person()]
        for row in rows[27:29]:
            row["detections"] = [person(bottom=1.0)]
        self.assertIn("body_unverified", scan(self.frames, self.data, **shot)[0])
        rows[29]["detections"] = [person(bottom=1.0)]
        for n, b in enumerate([0.991, 0.996, 0.991], 5):
            rows[n]["detections"] = [person(bottom=b)]
        self.assertEqual(
            scan(self.frames, self.data, **shot)[0]["lead_crop"].before, 27
        )

    def test_two_frame_pose_spike_and_slow_step(self):
        shot = dict(dense=True, lead=True, hold_from=24)
        rows = self.pose["rows"]
        for row in rows[37:39]:
            row["people"][0]["right"][0] = 0.60
        self.assertIn("pose_unverified", scan(self.frames, self.data, **shot)[0])
        for n, row in enumerate(rows):
            person_pose = row["people"][0]
            step = max(0, min(n - 38, 12)) * 0.0036
            person_pose["right"][0] = 0.54 + step
            person_pose["root"][0] = 0.5 + step / 2
        self.assertIn("late_stop", scan(self.frames, self.data, **shot)[0])

    def test_seated_passenger_requires_corroborated_road_evidence(self):
        self.pose["rows"] = self.pose["rows"][::3]
        for row in self.pose["rows"]:
            row["people"][0]["nose"] = [0.48, 0.32, 0.85]
        for row in self.data["samples"]:
            row["detections"] = [
                dict(label="car", box=[0.1, 0.14, 0.93, 0.93], score=0.9),
                dict(label="person", box=[0.42, 0.28, 0.58, 0.87], score=0.8),
            ]

        def check(**kw):
            return scan(self.frames, self.data, passenger=dict(self.band, **kw))[0]

        self.assertIn("passenger_outside", check(road_y=0.75))
        self.assertIn("feet_below_window", check())
        self.assertNotIn("passenger_outside", check(road_y=0.82))
        for row in self.pose["rows"]:
            row["people"][0]["left"][2] = 0.36
        self.assertNotIn("passenger_outside", check(road_y=0.75))
        for row in self.pose["rows"]:
            row["people"][0]["left"][2] = 0.9
        for row in self.data["samples"]:
            row["detections"][1]["score"] = 0.55
        self.assertNotIn("passenger_outside", check(road_y=0.75))
        for row in self.data["samples"]:
            row["detections"].append(dict(label="person", box=[0.43, 0.28, 0.56, 0.42], score=0.75))
        self.assertIn("passenger_outside", check(road_y=0.75))
        for row in self.data["samples"]:
            row["detections"][-1]["box"] = [0.25, 0.28, 0.36, 0.42]
        self.assertIn("window_unverified", check(road_y=0.75))

    def test_full_frame_boxes_prefer_real_border_detail_within_track(self):
        shot = dict(dense=True, full_body=True, lead=True)
        self.data["samples"] = [
            dict(frame=i, detections=[person(bottom=1.0)]) for i in range(61)
        ]
        for light, dark in [(220, 45), (25, 185)]:
            self.frames.fill(dark)
            self.frames[1, -1, 22:38] = light
            self.frames[5:14, -1, 90:120] = light
            self.frames[18:24, -2, 26:40] = light
            self.frames[39:47, -1, 26:40] = light
            pulse = scan(self.frames, self.data, **shot)[0]["lead_crop"]
            self.assertGreaterEqual(pulse.before, 39)
            self.assertLess(pulse.after, 47)

    def test_native_row_separates_a_ground_gap_from_a_crop(self):
        shot = Brief(shot=dict(dense=True, full_body=True, count=1))
        self.data["samples"] = [
            dict(frame=i, detections=[person(bottom=1.0)]) for i in range(61)
        ]
        self.frames[:, -1, 26:40] = 200
        line = np.full((61, 640, 3), 80, dtype=np.uint8)

        def check():
            return {s.kind: s for s in evaluate_take(
                self.data, self.frames.tobytes(), shot, bottom=line
            ).signals}

        line[3, 110:150] = 250
        line[:, 380:] = 210
        self.assertTrue(check()["body_unverified"].uncertain)
        line[27:30, 110:150] = [180, 30, 30]
        crop = check()["body_crop"]
        self.assertEqual((crop.before, crop.after), (27, 29))
        for invalid in (line[:-1], line[:, :, 0], line.astype(float)):
            with self.assertRaises(ValueError):
                evaluate_take(self.data, self.frames.tobytes(), shot, bottom=invalid)

    def test_native_onset_precedes_stronger_contrast_later_in_the_same_crop(self):
        # The box nears the bottom before the toe actually arrives. The
        # downscaled row blends ground and shoe even on the last clear frame.
        self.data["samples"] = [
            dict(frame=i, detections=[person(bottom=0.992 if i < 16 else 1.0)])
            for i in range(61)
        ]
        self.frames[:, -1, 26:40] = 30
        line = np.full((61, 640, 3), 200, dtype=np.uint8)
        line[:, 190:220] = 8  # A dark fixed stripe inside the person box.
        line[16, 130:136] = 120
        line[17:26, 126:143] = 95
        line[26:, 126:150] = 15
        for key, subject in (("lead_crop", dict(lead=True)), ("body_crop", dict(count=1))):
            with self.subTest(key=key):
                shot = Brief(shot=dict(dense=True, full_body=True, **subject))
                result = evaluate_take(self.data, self.frames.tobytes(), shot, bottom=line)
                crop = next(s for s in result.signals if s.kind == key)
                self.assertEqual((crop.before, crop.after), (16, 18))

    def test_static_stripe_and_single_spike_do_not_confirm_a_crop(self):
        shot = Brief(shot=dict(lead=True, full_body=True, dense=True))
        self.data["samples"] = [
            dict(frame=i, detections=[person(bottom=1.0)]) for i in range(61)
        ]
        line = np.full((61, 640, 3), 220, dtype=np.uint8)
        line[:, 120:160] = 12
        line[24, 120:160] = 220
        line[10:12, 180:210] = 45  # Two contacts do not establish a run.
        result = evaluate_take(self.data, self.frames.tobytes(), shot, bottom=line)
        self.assertIn("body_unverified", {s.kind for s in result.signals})
        self.assertNotIn("lead_crop", {s.kind for s in result.signals})

    def test_native_motion_cannot_be_borrowed_across_a_cut(self):
        shot = Brief(shot=dict(count=1, full_body=True, dense=True))
        self.data = raw([0, 20], 61)
        self.data["samples"] = [
            dict(frame=i, detections=[person(bottom=1.0)]) for i in range(61)
        ]
        line = np.full((61, 640, 3), 220, dtype=np.uint8)
        line[20:, 100:130] = 20
        result = evaluate_take(self.data, self.frames.tobytes(), shot, bottom=line)
        self.assertIn("body_unverified", {s.kind for s in result.signals})
        self.assertNotIn("body_crop", {s.kind for s in result.signals})

    def test_weak_ground_transition_keeps_the_clearest_supported_interval(self):
        self.data["samples"] = [
            dict(frame=i, detections=[person(bottom=1.0)]) for i in range(61)
        ]
        line = np.full((61, 640, 3), 100, dtype=np.uint8)
        line[8:12, 100:130] = 77
        line[40:43, 100:130] = 136
        shot = Brief(shot=dict(lead=True, full_body=True, dense=True))
        result = evaluate_take(self.data, self.frames.tobytes(), shot, bottom=line)
        crop = next(s for s in result.signals if s.kind == "lead_crop")
        self.assertEqual((crop.before, crop.after), (40, 42))
