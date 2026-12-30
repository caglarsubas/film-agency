"""Director requirements must remain scoped to a named view and a matching pose timeline."""

from unittest import TestCase

from backend.take_constraints import Cast, cast_cues
from backend.take_scan import Brief
from backend.tests.test_take_scan import A, B, C, row

KEY = "a" * 64


class CastChecks(TestCase):
    def setUp(self):
        self.spec = Cast(minimum=3, phase="opening", min_height=0.35, with_luggage=True)
        self.rows = [row(n, A, B, (0.74, 0.4, 0.77, 0.5)) for n in (0, 4, 9, 15)]
        self.poses = [
            dict(frame=n, people=[{"neck": [x, 0.35, 0.8]} for x in (0.2, 0.55)]) for n in range(0, 18, 3)
        ]
        self.raw = dict(
            starts=[0], key=KEY, frames=18, landmarks=dict(take_key=KEY, frames=18, rows=self.poses)
        )

    def check(self):
        return cast_cues(self.raw, self.rows, [None] * 18, self.spec)

    def test_small_bystander_and_two_corroborated_subjects(self):
        (s,) = self.check()
        self.assertEqual((s.kind, s.before, s.after, s.value), ("arrival_shortfall", 0, 15, 2))
        self.assertFalse(s.uncertain)
        self.rows[2].detections.extend(row(9, C, label="suitcase").detections)
        self.assertEqual(self.check()[0].kind, "cast_shortfall")

    def test_counterevidence_and_bad_alignment(self):
        self.poses[1]["people"].append({"neck": [0.8, 0.25, 0.9]})
        self.assertTrue(self.check()[0].uncertain)
        self.poses[1]["people"].pop()
        self.poses[1]["people"][0]["neck"][0] = 0.8
        self.assertTrue(self.check()[0].uncertain)

    def test_visibility_and_uncertain_detections(self):
        for boxes in [(A,), (A, B, C), (A, (0.4, 0.1, 1.0, 0.9))]:
            self.rows[1] = row(4, *boxes)
            self.assertTrue(self.check()[0].uncertain)
        self.rows[1] = row(4, A, B)
        self.rows[1].detections[0].score = 0.45
        self.assertTrue(self.check()[0].uncertain)

    def test_cannot_pool_across_cut(self):
        self.raw["starts"] = [0, 8]
        self.assertTrue(self.check()[0].uncertain)
        self.spec.phase = "end"
        self.assertTrue(self.check()[0].uncertain)

    def test_persistent_visible_group(self):
        self.spec.minimum = 2
        self.assertFalse(self.check())
        self.spec.minimum = 3
        self.spec.phase = "wide"
        self.spec.with_luggage = False
        self.assertEqual(self.check()[0].kind, "cast_shortfall")

    def test_landmarks_must_match_take_and_coverage(self):
        self.raw["landmarks"]["take_key"] = "b" * 64
        with self.assertRaises(ValueError):
            self.check()
        self.raw["landmarks"]["take_key"] = KEY
        self.poses.pop()
        with self.assertRaises(ValueError):
            self.check()

    def test_invalid_brief(self):
        for bay in ([0.6, 0.5], [-0.1, 0.5], [0.1], [0.3, 0.33]):
            with self.assertRaises(ValueError):
                Brief(cast=dict(minimum=3, phase="end", min_height=0.4, bay=bay))
        with self.assertRaises(ValueError):
            Brief(stairs="either")

    def test_close_portrait_requires_an_explicit_opening_group(self):
        self.rows = [row(n, (0.24, 0.05, 0.6, 0.96)) for n in (0, 4, 9, 15)]
        for p in self.poses:
            p["people"] = [dict(nose=[0.5, 0.25, 0.88])]
        self.assertEqual(self.check()[0].kind, "tight_opening")
        self.spec.phase = "wide"
        self.assertTrue(self.check()[0].uncertain)
        self.spec.phase = "opening"
        self.poses[1]["people"].append(dict(nose=[0.7, 0.25, 0.88]))
        self.assertTrue(self.check()[0].uncertain)

    def test_small_occupant_inside_vehicle_vetoes_missing_person(self):
        self.spec.phase = "wide"
        self.spec.with_luggage = False
        self.rows[1].detections.extend(row(4, (0.45, 0.35, 0.98, 0.9), label="car").detections)
        self.assertTrue(self.check()[0].uncertain)
        self.rows[1].detections.pop()
        self.assertFalse(self.check()[0].uncertain)

    def test_declared_view_excludes_close_up_after_cut(self):
        self.raw["starts"] = [0, 12]
        self.spec.phase = "end"
        self.assertTrue(self.check()[0].uncertain)
        self.spec.view_frame = 5
        self.assertEqual(self.check()[0].after, 9)
        self.spec.view_frame = 18
        with self.assertRaises(ValueError):
            self.check()
