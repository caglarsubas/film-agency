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
        self.assertEqual(evaluate_take(data, a.tobytes(), brief).signals[0].kind, "bay_shortfall")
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

    def test_people_outside_the_required_region_cannot_fill_it(self):
        a = scene(31)
        a[:, :, ::2] = 90
        data = raw([0], len(a))
        data["landmarks"] = dict(
            take_key=data["key"],
            frames=len(a),
            rows=[dict(frame=n, people=[{"neck": [0.6, 0.5, 0.92]}]) for n in range(0, len(a), 3)],
        )
        for row in data["samples"]:
            row["detections"] = [
                dict(label="person", score=0.88, box=[0.5, 0.2, 0.7, 0.84]),
                dict(label="person", score=0.88, box=[0.79, 0.4, 0.87, 0.64]),
            ]
        brief = Brief(cast=dict(minimum=2, phase="end", min_height=0.12, bay=[0.1, 0.4]))

        def cue():
            return evaluate_take(data, a.tobytes(), brief).signals[0]

        self.assertEqual(cue().kind, "bay_shortfall")
        data["samples"][-1]["detections"].append(dict(label="car", score=0.89, box=[0, 0.2, 0.45, 0.75]))
        self.assertTrue(cue().uncertain)
        data["samples"][-1]["detections"].pop()
        data["landmarks"]["rows"][-1]["people"].append({"nose": [0.2, 0.3, 0.8]})
        self.assertTrue(cue().uncertain)
        data["landmarks"]["rows"][-1]["people"].pop()
        data["samples"][-1]["detections"].append(dict(label="person", score=0.3, box=[0.2, 0.4, 0.3, 0.6]))
        self.assertTrue(cue().uncertain)

    def test_walking_out_only_suppresses_a_change_inside_the_exit(self):
        from backend.take_scan import walking_out
        from backend.tests.test_take_scan import row
        import numpy as np

        frames = (15, 26, 30, 35)
        track = [(0.2, 0.4), (0.04, 0.24), (0, 0.2), (0, 0.1)]
        for mirror in (False, True):
            boxes = [(1 - r, 0.17, 1 - x, 0.99) if mirror else (x, 0.17, r, 0.99) for x, r in track]
            rows = [row(n, box) for n, box in zip(frames, boxes, strict=True)]
            tiles = np.zeros((9, 16), dtype=bool)
            tiles[5, 14 if mirror else 1] = True
            self.assertTrue(walking_out(rows, [0], 28, tiles))
            self.assertFalse(walking_out(rows, [0, 23], 28, tiles))
            self.assertFalse(walking_out(rows[:-1], [0], 28, tiles))
            tiles[5, 7] = True
            self.assertFalse(walking_out(rows, [0], 28, tiles))
            tiles[5, 7] = False
            rows[-1] = row(35, boxes[-2])
            self.assertFalse(walking_out(rows, [0], 28, tiles))

    def test_interruption_between_distant_supports(self):
        a = scene(16)
        a[:] = 185
        a[:, 10:55, (20, 140)] = 34
        a[:, 10:12, 20:72] = 40
        a[:, 10:12, 82:141] = 40
        self.assertEqual(rail_gap(a, [0]).value, 10)
        a[:, 12:, 140] = 185
        self.assertFalse(rail_gap(a, [0]))
        a[:, 10:12, 72:82] = 40
        self.assertFalse(rail_gap(a, [0]))
