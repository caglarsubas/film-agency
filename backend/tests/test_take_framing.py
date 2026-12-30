"""Shot scope, review permissions and valid evidence intervals."""

from unittest import TestCase

from backend.take_review import Observation, TakeReport
from backend.take_scan import Brief


class ShotContract(TestCase):
    def test_foot_tracking_requests_a_scoped_pose_scan(self):
        self.assertTrue(Brief(shot=dict(count=1, planted=True)).needs_pose)
        self.assertFalse(Brief(shot=dict(count=2, full_body=True)).needs_pose)
        self.assertFalse(Brief().needs_pose)

    def test_impossible_or_empty_scopes_are_rejected(self):
        for invalid in [
            {},
            {"count": 0},
            {"count": 2, "planted": True},
            {"count": 1, "side": "middle"},
            {"count": 2, "side": "right"},
            {"count": 1, "portrait": True, "full_body": True},
            {"portrait": True, "first": 5, "stop": 6},
            {"stop": 19, "flash_by": 19},
            {"flash_by": 4, "first": 5},
            {"throughout": True},
            {"count": 1, "prompt": "test"},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Brief(shot=invalid)

    def test_observations_cannot_approve_or_mask_alarms(self):
        item = dict(
            version=1,
            take_key="a" * 64,
            detector="b" * 64,
            frames=18,
            samples=6,
            cuts=[],
            baseline=0,
            signals=[dict(kind="wrong_side", before=0, after=14, value=-1)],
        )
        report = TakeReport(**item)
        self.assertNotIn("observations", report.public())
        reading = Observation(kind="subjects_visible", before=0, after=14, value=1)
        measured = TakeReport(**item, observations=[reading])
        self.assertEqual(measured.public()["signals"], report.public()["signals"])
        self.assertEqual(measured.public()["observations"], [reading.model_dump()])
        self.assertIsNone(measured.public()["assessment"])
        with self.assertRaises(ValueError):
            TakeReport(**item, observations=[reading.model_copy(update={"after": 18})])


class BlockingContracts(TestCase):
    def test_fixed_marks_and_deadlines_require_a_consistent_brief(self):
        self.assertTrue(Brief(shot=dict(lead=True, hold_from=35)).needs_pose)
        for invalid in [
            dict(cut_at=0),
            dict(cut_at=2, continuous=True),
            dict(cut_at=20, stop=20),
            dict(first=3, cut_at=2),
            dict(lead=True, full_body=True, count=1),
            dict(lead=True, hold_from=10, stop=8),
            dict(hold_from=15),
            dict(lead=True, hold_from=1, lane_left=0.8, lane_right=0.7),
            dict(count=1, lane_right=0.4),
            dict(hold_side="center"),
            dict(
                windows=dict(
                    left=0.1, pillar=0.9, right=0.8, top=0.1, bottom=0.4, nose="left", expected="rear"
                )
            ),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Brief(shot=invalid)

    def test_passenger_and_dense_sampling_require_explicit_geometry_or_task(self):
        band = dict(left=0.2, right=0.8, top=0.28, sill=0.43)
        self.assertTrue(Brief(shot=dict(passenger=band)).needs_pose)
        self.assertFalse(Brief(shot=dict(dense=True, lead=True, full_body=True)).needs_pose)
        self.assertTrue(Brief(shot=dict(dense=True, lead=True, hold_from=8)).shot.dense_pose)
        for shot in [
            dict(passenger=dict(band, left=0.83)),
            dict(passenger=dict(band, road_y=0.50)),
            dict(passenger=dict(band, road_y=0.99)),
            dict(passenger=dict(band, exclude_left=0.37)),
            dict(passenger=dict(band, exclude_left=0.17, exclude_right=0.31)),
            dict(passenger=band, count=1, planted=True),
            dict(passenger=band, count=2, full_body=True),
            dict(dense=True, continuous=True),
        ]:
            with self.subTest(shot=shot), self.assertRaises(ValueError):
                Brief(shot=shot)
