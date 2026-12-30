"""Synthetic geometry and view tests for the NumPy scanner."""

from unittest import TestCase

from araclar.test_take_pixels import raw, scene
from backend.take_constraints import rail_gap
from backend.take_scan import Brief, evaluate_take


def trim():
    a = scene(16)
    a[:] = 155
    a[:, 22:40, [40, 54]] = 25
    a[:, 22, 29:40] = 53
    a[:, 22, 55:65] = 45
    return a


class GeometryTests(TestCase):
    def test_an_interrupted_dark_rail_must_persist(self):
        a = trim()
        self.assertFalse(rail_gap(a, [0, 8]))
        self.assertFalse(rail_gap(a[:8], [0]))
        gap = rail_gap(a, [0])
        self.assertEqual((gap.before, gap.after, gap.value), (0, 8, 14))
        a[4] = 155
        self.assertFalse(rail_gap(a, [0]))

    def test_intact_trim_and_unconnected_posts(self):
        for region in [(40, 55), (55, 65)]:
            a = trim()
            x, y = region
            a[:, 22, x:y] = 25 if x == 40 else 155
            self.assertFalse(rail_gap(a, [0]))
        a = trim()
        a[:, 21, 40:55] = 30
        self.assertFalse(rail_gap(a, [0]))
        a = trim()
        a[:, 23:, 40] = 155
        self.assertFalse(rail_gap(a, [0]))

    def test_only_requested_view_checks(self):
        a = trim()
        data = raw([0], len(a))
        self.assertFalse(evaluate_take(data, a.tobytes(), Brief()).signals)
        brief = Brief(roof_join=True, unbroken=True)
        self.assertEqual(evaluate_take(data, a.tobytes(), brief).signals[0].kind, "rail_gap")
        result = evaluate_take(raw([0, 8], len(a)), a.tobytes(), brief)
        self.assertEqual([s.kind for s in result.signals if not s.uncertain], ["view_break"])
        self.assertIn("rail_unverified", [s.kind for s in result.signals if s.uncertain])

    def test_exposed_bay_requires_detail_and_no_foreground_occluder(self):
        a = scene(31)
        data = raw([0], len(a))
        data["landmarks"] = dict(
            take_key=data["key"],
            frames=len(a),
            rows=[dict(frame=n, people=[{"neck": [0.8, 0.4, 0.9]}]) for n in range(0, len(a), 3)],
        )
        for row in data["samples"]:
            row["detections"] = [dict(label="person", score=0.9, box=[0.7, 0.3, 0.9, 0.92])]
        brief = Brief(cast=dict(minimum=2, phase="end", min_height=0.12, bay=[0.2, 0.6]))
        self.assertTrue(evaluate_take(data, a.tobytes(), brief).signals[0].uncertain)
        a[:, :, ::2] = 90
        self.assertEqual(evaluate_take(data, a.tobytes(), brief).signals[0].kind, "cast_shortfall")
        brief.cast.bay = [0.4, 0.78]
        self.assertTrue(evaluate_take(data, a.tobytes(), brief).signals[0].uncertain)

    def test_visible_risers_depend_on_the_declared_view(self):
        a = scene(16)
        a[:] = 18
        a[:, [20, 24, 29, 35, 43, 53, 66, 81], 32:64] = 75
        raw_take = raw([0], len(a))
        for direction, count in (("descending_toward", 0), ("descending_away", 1)):
            report = evaluate_take(raw_take, a.tobytes(), Brief(stairs=direction))
            self.assertEqual([s.kind for s in report.signals], ["riser_pattern"] * count)
