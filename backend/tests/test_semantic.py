"""Synthetic continuity checks. No images, network or model downloads."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from backend.semantic import Evidence, Rule, evaluate, read_semantic
from backend.semantic_regions import Probe, Reading
from backend.semantic_scan import sample_indexes, suppress, windows

KEY = "a" * 64


def point(n, expected, actual, visibility="clear"):
    return dict(frame=n, expected=expected, actual=actual, visibility=visibility)


def rule(*points):
    return dict(
        source="private note",
        subject="parcel",
        feedback="Track its carrier",
        kind="ownership",
        points=list(points),
        observed="Sample",
        next="Inspect",
    )


def outcome(*points):
    return Rule.model_validate(rule(*points)).compare(False)["status"]


def example(key=KEY, starts=None, frames=40):
    starts = starts or [0, 20]
    samples = []
    for n in sample_indexes(starts, frames):
        rows = [dict(label="person", score=0.95, box=[0.1, 0.1, 0.4, 0.9])]
        if n >= 20:
            rows.append(dict(label="backpack", score=0.8, box=[0.2, 0.3, 0.35, 0.6]))
        samples.append(dict(frame=n, detections=rows))
    return dict(
        version=1,
        review_key=key,
        detector="b" * 64,
        frames=frames,
        starts=starts,
        samples=samples,
        views=[dict(frame=n, textured=80, matching=72) for n in starts[1:]],
        cases=[rule(point(1, "courier", "courier"), point(21, "guest", "courier"))],
    )


def result(d):
    return evaluate(Evidence.model_validate(d))


class SemanticTests(TestCase):
    def test_intentional_handoff_and_costume_change(self):
        for a, b in [("left", "right"), ("coat", "shirt"), ("courier", "guest")]:
            self.assertEqual(outcome(point(0, a, a), point(1, b, b)), "consistent")

    def test_check_earlier_wide_against_later_requirement(self):
        self.assertEqual(outcome(point(1, "present", "absent"), point(22, "present", "present")), "conflict")

    def test_hidden_is_not_absent(self):
        for state in ("occluded", "offscreen", "ambiguous"):
            self.assertEqual(outcome(point(1, "held", "held"), point(2, "held", None, state)), "review")
            with self.assertRaises(ValueError):
                outcome(point(1, "held", "held"), point(2, "held", "absent", state))

    def test_middle_of_action_matters(self):
        self.assertEqual(outcome(point(1, "1", "1"), point(2, "1", "2"), point(3, "1", "1")), "conflict")

    def test_version_gap_never_carries_approval(self):
        self.assertEqual(
            outcome(point(1, "left", "right"), point(2, "left", None, "version_gap")), "version_gap"
        )

    def test_reject_missing_or_duplicate_observations(self):
        for p in [point(0, "a", "a"), point(1, "a", "a"), point(2, "a", None), point(2, " ", "b")]:
            with self.assertRaises(ValueError):
                outcome(point(1, "a", "a"), p)

    def test_missing_view_sample_and_wrong_range(self):
        for change in ("views", "samples", "frame", "score", "box", "kind", "status", "overcount"):
            d = example()
            det = d["samples"][0]["detections"][0]
            if change in ("views", "samples"):
                d[change].pop()
            if change == "score":
                det["score"] = float("nan")
            if change == "box":
                det["box"] = [0.6, 0.5, 0.3, 0.8]
            if change == "kind":
                det["label"] = "stranger"
            if change == "frame":
                d["cases"][0]["points"][-1]["frame"] = 40
            if change == "status":
                d["cases"][0]["status"] = "consistent"
            if change == "overcount":
                d["views"][0]["matching"] = 100
            with self.assertRaises(ValueError):
                result(d)

    def test_public_result_has_only_structural_data(self):
        d = example()
        self.assertNotIn("private", json.dumps(result(d)))
        self.assertNotIn("courier", json.dumps(result(d)))
        self.assertNotIn(KEY, json.dumps(result(d)))
        self.assertIn("private", json.dumps(evaluate(Evidence.model_validate(d), private=True)))

    def test_cut_windows_include_first_and_last_and_stay_sorted(self):
        edit = SimpleNamespace(frames=26, markers=[SimpleNamespace(frame=12)])
        starts, frames = windows(edit, SimpleNamespace(cues=[SimpleNamespace(frame=13, kind="change")]))
        self.assertEqual(starts, [0, 12, 13])
        self.assertEqual(frames, sorted(set(frames)))
        self.assertTrue({0, 11, 12, 13, 25}.issubset(frames))

    def test_short_insert_counts_as_untested(self):
        self.assertEqual(result(example(starts=[0, 19, 20]))["summary"]["tested"], 0)

    def test_look_in_both_directions(self):
        d = example()
        self.assertEqual(result(d)["cues"][0]["kind"], "look_back")
        for row in d["samples"]:
            if row["frame"] >= 20:
                row["detections"].pop()
            else:
                row["detections"].append(dict(label="cup", score=0.8, box=[0.2, 0.3, 0.4, 0.5]))
        self.assertEqual(result(d)["cues"][0]["kind"], "look_ahead")

    def test_camera_change_and_flat_background_are_not_evidence(self):
        for total, same in [(90, 5), (9, 9), (90, 29)]:
            d = example()
            d["views"][0].update(textured=total, matching=same)
            self.assertEqual(result(d)["cues"], [])

    def test_different_anchor_and_intermittent_detection(self):
        d = example()
        for s in d["samples"]:
            if s["frame"] == 20:
                s["detections"][0]["box"] = [0.6, 0.1, 0.9, 0.9]
        self.assertEqual(result(d)["cues"], [])
        d = example()
        for s in d["samples"]:
            if s["frame"] == 19:
                s["detections"].append(dict(label="backpack", score=0.26, box=[0.2, 0.3, 0.4, 0.5]))
        self.assertEqual(result(d)["cues"], [])

    def test_single_hit_and_overlapping_props(self):
        d = example()
        for s in d["samples"]:
            if s["frame"] > 20:
                s["detections"].pop()
        self.assertEqual(result(d)["cues"], [])
        rows = d["samples"][-1]["detections"]
        self.assertEqual(len(suppress(rows * 2 + [dict(rows[0], label="handbag")])), 2)

    def test_pinned_read_only_sidecar(self):
        e = SimpleNamespace(frames=40, markers=[SimpleNamespace(frame=20)])
        with TemporaryDirectory() as t:
            root = Path(t).resolve()
            path = root / "reviews" / "semantic" / (KEY + ".json")
            self.assertIsNone(read_semantic(root, KEY, e))
            path.parent.mkdir(parents=True)
            for obj in [example(key="c" * 64), example(starts=[0, 21]), {}, example()]:
                path.write_text(json.dumps(obj))
                status = read_semantic(root, KEY, e)["state"]
                self.assertEqual(status, "measured" if obj == example() else "unavailable")
            path.rename(path.with_suffix(".old"))
            path.symlink_to(path.with_suffix(".old"))
            self.assertEqual(read_semantic(root, KEY, e)["state"], "unavailable")


def span(a, b):
    return dict(x=1, y=0, w=25, h=26, start=a, stop=b)


class RegionTests(TestCase):
    def anchor(self, **changes):
        return Reading.model_validate(
            dict(
                probe=dict(
                    kind="anchor_shift",
                    channel="blue",
                    left=span(2, 3),
                    right=span(3, 4),
                    background=dict(x=30, y=0, w=15, h=15),
                ),
                left=[0.2, 0.4],
                right=[0.4, 0.4],
                support=[120, 100],
                background_mae=2.0,
                texture=18.0,
                spread=0.03,
            )
            | changes
        )

    def test_prop_jump_with_stationary_landmark(self):
        self.assertEqual(self.anchor().cue()["dx"], 0.2)
        for params in [
            dict(right=[0.21, 0.42]),
            dict(support=[15, 200]),
            dict(background_mae=22.0),
            dict(texture=3.0),
            dict(spread=0.15),
        ]:
            self.assertIsNone(self.anchor(**params).cue())

    def test_landmark_cannot_be_the_prop(self):
        p = self.anchor().probe.model_dump()
        p["background"]["x"] = 2
        with self.assertRaises(ValueError):
            Probe.model_validate(p)

    def test_motion_requires_visible_unclipped_mask(self):
        def check(level):
            return Reading(
                probe=Probe(kind="span_motion", left=span(0, 12), right=span(15, 27)),
                left=[level] * 12,
                right=[0.4, 0.8] * 6,
            ).cue()

        self.assertIsNotNone(check(0.5))
        self.assertIsNone(check(0.0))
        self.assertIsNone(check(1.0))

    def test_small_highlight_drift_and_detail_change(self):
        p = Probe(kind="bright_detail", left=span(0, 3), right=span(4, 7))
        self.assertIsNone(Reading(probe=p, left=[0.1] * 3, right=[0.09] * 3).cue())
        self.assertEqual(Reading(probe=p, left=[0.12] * 3, right=[0.0, 0.9, 0.0]).cue()["previous"], 2)


class TargetTests(TestCase):
    def test_unresolved_establishing_view_is_not_a_missing_actor(self):
        d = example()
        d["cases"] = [
            dict(
                rule(point(0, "visible", "visible"), point(20, "visible", "visible")),
                target=dict(mode="establish", label="backpack"),
            )
        ]
        report = result(d)
        self.assertEqual(report["cases"][0]["status"], "consistent")
        self.assertEqual(report["cues"][-1]["kind"], "unverified_count")
        self.assertEqual(report["cues"][-1]["before"], 0)
        d["cases"][0]["target"]["label"] = "person"
        self.assertNotIn("unverified_count", [c["kind"] for c in result(d)["cues"]])

    def test_repeated_edge_clipping_then_recovery(self):
        d = example(starts=[0])
        d["cases"] = [
            dict(
                rule(point(0, "full", "partial"), point(39, "full", "full")),
                target=dict(mode="full_width", label="person"),
            )
        ]
        for s in d["samples"][:3]:
            s["detections"][0]["box"][0] = 0.004
        cue = result(d)["cues"][0]
        self.assertEqual((cue["previous"], cue["frame"], cue["kind"]), (0, 19, "edge_crop"))
        for s in d["samples"][:2]:
            s["detections"][0]["box"][0] = 0.11
        self.assertEqual(result(d)["cues"], [])

    def test_version_gap_and_lack_of_evidence(self):
        d = example(starts=[0])
        d["cases"] = [
            dict(
                rule(point(0, "full", "partial"), point(4, "full", None, "version_gap")),
                target=dict(mode="full_width", label="person"),
            )
        ]
        self.assertEqual(result(d)["cues"], [])
        d["cases"][0]["points"][-1]["visibility"] = "occluded"
        self.assertEqual(result(d)["cues"][0]["kind"], "insufficient")
        d["cases"][0]["target"]["label"] = "actor name"
        with self.assertRaises(ValueError):
            result(d)

    def test_target_never_bleeds_into_another_shot(self):
        d = example()
        d["cases"] = [
            dict(
                rule(point(0, "full", "full"), point(25, "full", "full")),
                target=dict(mode="full_width", label="person"),
            )
        ]
        with self.assertRaises(ValueError):
            result(d)
        d["cases"][0]["target"]["mode"] = "establish"
        d["cases"][0]["points"][-1]["frame"] = 18
        with self.assertRaises(ValueError):
            result(d)
