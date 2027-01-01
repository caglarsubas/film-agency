"""Synthetic watch cases. No archive, external detector, provider or director decision."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from araclar import agent_watch_cases as cases
from araclar.test_take_agent_timing import VIEW, box, sequence
from backend.agent_evidence import Signal


KEYS = dict(sha256="a"*64, job_key="b"*64)
PAPER = cases.agent_approach.ApproachView(kind="approach", tip=box(155, 162, 36, 32),
                                         target=box(522, 185, 36, 32))


def detections(stop=14, count=32):
    return {i: [dict(x=.3, y=.2, w=.4, h=.5, mouth=.10 if i < stop else .01)] for i in range(count)}


def label(**changes):
    return cases.Label(**(KEYS | dict(kind="timing", independent=True, expected="delayed",
                                     closure=10, rise=22) | changes))


def prediction(state="flag", kind="timing", closure=10, rise=22):
    return dict(**KEYS, frames=64, fps=24., signal=dict(kind=kind, state=state), closure=closure, rise=rise)


class WatchInputs(TestCase):
    def test_only_pinned_media_in_the_corresponding_folder(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for prefix, directory in [("incoming", "drafts/media"), ("archive", "collected/view")]:
                path = root / directory / "synthetic.mp4"
                path.parent.mkdir(parents=True)
                path.write_bytes(b"sample")
                source = cases.library.Source(path=f"{prefix}/{path.name}", size=6, sha256=sha256(b"sample").hexdigest())
                item = SimpleNamespace(source=source)
                self.assertEqual(cases.verified(root, item), path)
                for payload in (b"short", b"change"):
                    path.write_bytes(payload)
                    with self.assertRaises(ValueError):
                        cases.verified(root, item)
                target = path.rename(path.with_suffix(".bin"))
                target.write_bytes(b"sample")
                path.symlink_to(target)
                with self.assertRaises(ValueError):
                    cases.verified(root, item)

    def test_rule_has_no_result_or_permission_fields_and_enforces_layout(self):
        data = dict(project="sample", plan="D01", sha256=KEYS["sha256"])
        for view in (VIEW, PAPER):
            rule = cases.Rule(**data, view=view.model_dump())
            self.assertEqual(rule.view, view)
            for extra in (dict(approved=True), dict(expected="absent"), dict(job_key=KEYS["job_key"])):
                with self.assertRaises(ValueError):
                    cases.Rule(**data, view=view, **extra)
        for invalid in (VIEW.model_dump() | {"left": VIEW.right}, PAPER.model_dump() | {"target": PAPER.tip}):
            with self.assertRaises(ValueError):
                cases.Rule(**data, view=invalid)

    def test_transfer_is_rigid_for_faces_and_independent_for_two_landmarks(self):
        sample = np.random.default_rng(371).integers(5, 240, (450, 800), dtype=np.int16)
        shifted = np.roll(sample, (3, -4), axis=(0, 1))
        aligned = cases.align(shifted, sample, VIEW)
        for name in ("anchor", "left", "right", "mouth"):
            original = getattr(VIEW, name)
            self.assertAlmostEqual(getattr(aligned, name).left, original.left-4/800)
            self.assertAlmostEqual(getattr(aligned, name).bottom, original.bottom+3/450)
        shifted[:, 450:] = np.roll(sample[:, 450:], (-5, 7), axis=(0, 1))
        aligned = cases.align(shifted, sample, PAPER)
        self.assertAlmostEqual(aligned.tip.left, PAPER.tip.left-4/800)
        self.assertAlmostEqual(aligned.target.left, PAPER.target.left+7/800)
        self.assertAlmostEqual(aligned.target.top, PAPER.target.top-5/450)

    def test_ambiguous_large_or_obscured_transfer_abstains(self):
        sample = np.random.default_rng(745).integers(5, 240, (450, 800), dtype=np.int16)
        pattern = np.tile(np.array([0, 255, 35, 70], dtype=np.int16), (450, 200))
        for view, marks in [(VIEW, (VIEW.left, VIEW.right, VIEW.anchor, VIEW.mouth)), (PAPER, (PAPER.tip, PAPER.target))]:
            self.assertIsNone(cases.align(pattern, pattern, view))
            self.assertIsNone(cases.align(np.roll(sample, 16, axis=1), sample, view))
            for mark in marks:
                x, y, r, b = cases.agent_timing._box(mark)
                for fill in (0, 255-sample[y:b, x:r]):
                    altered = sample.copy()
                    altered[y:b, x:r] = fill
                    self.assertIsNone(cases.align(altered, sample, view))


class WatchMeasurement(TestCase):
    def test_aperture_requires_one_consistent_face_and_sustained_low_value(self):
        rows = detections()
        rows[5].append(dict(rows[5][0], x=.02, w=.15))
        self.assertEqual(cases.aperture(rows, 24., VIEW.mouth), 14)
        self.assertEqual(cases.aperture(detections(26), 24., VIEW.mouth), 26)
        for missing in (detections(27), detections(0), detections(32), detections(12, 23)):
            self.assertIsNone(cases.aperture(missing, 24., VIEW.mouth))
        face = rows[0][0]
        for invalid in ([], [face, face], [dict(face, mouth=None)], [dict(face, y=.49)]):
            self.assertIsNone(cases.aperture(rows | {4: invalid}, 24., VIEW.mouth))
        self.assertIsNone(cases.aperture(rows | {30: [face]}, 24., VIEW.mouth))

    def test_secondary_sensor_never_overrides_or_supplies_primary_measurement(self):
        item = SimpleNamespace(frames=64, fps=24.)
        with (patch.object(cases.agent_checks, "clock", return_value=64),
              patch.object(cases.agent_checks, "_pixels", return_value=sequence()) as pixels,
              patch.object(cases.agent_faces, "faces", return_value=detections(18, 64))):
            data = cases.predict(Path("sample"), item, VIEW)
            self.assertEqual((data["closure"], data["rise"], data["sustained"]), (22, 40, 40))
            self.assertEqual((data["low_aperture"], data["sensor_delta"]), (18, 4))
            self.assertEqual(data["signal"]["state"], "flag")
            pixels.return_value = np.zeros_like(pixels.return_value)
            data = cases.predict(Path("sample"), item, VIEW)
            self.assertEqual(data["low_aperture"], 18)
            self.assertEqual(data["signal"]["state"], "uncertain")
            for key in ("closure", "rise", "sustained", "sensor_delta"):
                self.assertIsNone(data[key])

    def test_paper_avoids_face_sensor_and_checks_evidence_bounds(self):
        item = SimpleNamespace(frames=16, fps=24.)
        frame = np.random.default_rng(984).integers(0, 220, (450, 800), dtype=np.int16)
        with (patch.object(cases.agent_checks, "clock", return_value=16),
              patch.object(cases.agent_checks, "_pixels", return_value=[frame]*16),
              patch.object(cases.agent_faces, "faces") as faces):
            data = cases.predict(Path("sample"), item, PAPER)
            faces.assert_not_called()
            self.assertEqual(set(data), {"signal", "view"})
            self.assertEqual(data["signal"]["state"], "flag")
            outside = Signal(kind="approach", state="flag", frames=[16], note="Outside this example")
            with patch.object(cases.agent_approach, "measure", return_value=outside), self.assertRaises(ValueError):
                cases.predict(Path("sample"), item, PAPER)

    def test_duration_and_clock_verified_before_pixels(self):
        with patch.object(cases.agent_checks, "_pixels") as pixels:
            for n, decoded in [(3, 3), (601, 601), (32, 31)]:
                with patch.object(cases.agent_checks, "clock", return_value=decoded), self.assertRaises(ValueError):
                    cases.predict(Path("sample"), SimpleNamespace(frames=n, fps=24.), VIEW)
            pixels.assert_not_called()


class WatchComparison(TestCase):
    def test_criterion_independence_and_no_director_permissions(self):
        for change in (dict(independent=False), dict(approved=True), dict(expected="absent"), dict(rise=None),
                       dict(closure=-1), dict(expected="unclear"), dict(kind="approach", expected="normal")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                label(**change)

    def test_wrong_source_job_or_criterion_rejected(self):
        for change in (dict(sha256="c"*64), dict(job_key="c"*64), dict(signal=dict(kind="approach", state="flag"))):
            with self.assertRaises(ValueError):
                cases.compare(prediction() | change, label())

    def test_threshold_and_source_window_are_checked_against_independent_frames(self):
        for change in (dict(expected="on_time"), dict(rise=21), dict(rise=64),
                       dict(closure=64, rise=63, expected="on_time")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cases.compare(prediction(), label(**change))
        score = cases.compare(prediction("supported", rise=21), label(expected="on_time", rise=21))
        self.assertEqual(score["outcome"], "match")

    def test_signed_timing_errors_score_separately_from_classification(self):
        for dx, dy, tier in [(0, 0, "exact"), (-3, 3, "within_3"), (4, 0, "outside_3"),
                             (0, -4, "outside_3"), (None, 0, "missing"), (0, None, "missing")]:
            with self.subTest(dx=dx, dy=dy):
                data = prediction(closure=None if dx is None else 10+dx, rise=None if dy is None else 22+dy)
                self.assertEqual(cases.compare(data, label()), dict(expected="delayed", outcome="match",
                                                                    closure_error=dx, rise_error=dy, timing=tier))

    def test_ambiguous_labels_never_count_or_authorize(self):
        for kind in ("timing", "approach"):
            truth = label(kind=kind, expected="unclear", closure=None, rise=None)
            for state in ("supported", "flag", "uncertain"):
                score = cases.compare(prediction(state, kind), truth)
                self.assertEqual(score, dict(expected="unclear", outcome="inconclusive"))

    def test_approach_outcomes_do_not_authorize_even_a_match(self):
        for expected, outcomes in [("absent", ("match", "miss", "abstained")),
                                   ("normal", ("false_alert", "match", "abstained"))]:
            truth = label(kind="approach", expected=expected, closure=None, rise=None)
            for state, outcome in zip(("flag", "supported", "uncertain"), outcomes, strict=True):
                self.assertEqual(cases.compare(prediction(state, "approach"), truth),
                                 dict(expected=expected, outcome=outcome))
