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
