"""Synthetic motion and visibility checks without private footage or model weights."""

from unittest import TestCase

from backend.take_motion import Motion, pose_cues
from backend.take_scan import Brief, luggage_cues, track
from backend.tests.test_take_scan import A, B, CLOSE, row


def actor(nose, ankle=0.86):
    def joint(y):
        return [0.50, y, 0.8]

    return dict(nose=joint(nose), root=joint(0.5), neck=joint(0.3), left=joint(ankle), right=joint(0.87))


def cues(people, action="head", cuts=None, key="a" * 64, fps=24):
    rows = [dict(frame=i * 3, people=g) for i, g in enumerate(people)]
    raw = dict(
        frames=len(rows) * 3,
        fps=fps,
        key="a" * 64,
        landmarks=dict(take_key=key, frames=len(rows) * 3, rows=rows),
    )
    return pose_cues(raw, Motion(action=action, left=0.4, right=0.7), [0] + (cuts or []))


class MotionTests(TestCase):
    def test_high_step_requires_sustained_height_and_one_planted_foot(self):
        people = [[actor(0.2, 0.72)] for _ in range(4)]
        self.assertEqual(cues(people, "walk")[0].kind, "high_step")
        people[1][0]["right"][1] = 0.92
        self.assertEqual(cues(people, "walk"), [])
        people[1] = [actor(0.2, 0.86)]
        self.assertEqual(cues(people, "walk"), [])

    def test_rapid_lift_is_relative_to_neck(self):
        people = [[actor(y)] for y in (0.3, 0.28, 0.25, 0.2)]
        (cue,) = cues(people)
        self.assertEqual((cue.kind, cue.before, cue.after), ("head_lift", 0, 9))
        self.assertEqual(cues([[actor(y)] for y in (0.24, 0.22, 0.2, 0.19)]), [])
        self.assertEqual(cues([[actor(y)] for y in (0.3, 0.23, 0.26, 0.2)]), [])

    def test_ambiguous_subject_occlusion_and_cut_abstain(self):
        people = [[actor(y)] for y in (0.3, 0.28, 0.25, 0.2)]
        self.assertTrue(cues(people, cuts=[6])[0].uncertain)
        self.assertTrue(cues([p + p for p in people])[0].uncertain)
        del people[2][0]["nose"]
        self.assertTrue(cues(people)[0].uncertain)

    def test_timeline_binding(self):
        people = [[actor(0.2)]] * 4
        with self.assertRaises(ValueError):
            cues(people, fps=30)
        with self.assertRaises(ValueError):
            cues(people, key="b" * 64)

    def test_only_use_uncropped_interval_to_review_luggage(self):
        shot = [row(i, A) for i in (0, 4, 9)] + [row(i, CLOSE) for i in (10, 14, 19, 24, 30)]
        (cue,) = luggage_cues(shot, [0, 10], 31)
        self.assertEqual((cue.kind, cue.before, cue.after), ("blocked_view", 0, 9))
        self.assertTrue(cue.uncertain)
        self.assertTrue(luggage_cues(shot[:3], [0], 10)[0].uncertain)
        self.assertFalse(luggage_cues(shot + [row(i, B, label="suitcase") for i in (33, 35)], [0, 10], 36))

    def test_approach_pause_requires_both_visible(self):
        far = (0.76, 0.1, 0.90, 0.85)
        rows = [row(i, A, far) for i in (0, 4)] + [row(i, A, B) for i in (9, 15, 20, 21)]
        brief = Brief(passing_greeting=True)
        self.assertEqual(track(rows, brief)[0].kind, "approach_stop")
        rows[-1] = row(21, A, CLOSE)
        self.assertEqual(track(rows, brief), [])

    def test_beyond_floor_at_opening_requires_three_clear_samples(self):
        brief = Brief(floor=dict(left=0.42, right=0.75, limit=0.80))
        rows = [row(i, B) for i in (0, 4, 9, 15)]
        self.assertEqual(track(rows, brief)[0].kind, "floor_start")
        rows[1] = row(4)
        self.assertEqual(track(rows, brief), [])

    def test_mark_requires_one_repeated_detection_and_declared_side(self):
        rows = [row(i, B) for i in (0, 4, 9, 15)]
        brief = Brief(staging=dict(side="left", anchor=0.4))
        self.assertEqual(track(rows, brief)[0].kind, "screen_side")
        self.assertFalse(track(rows, Brief(staging=dict(side="right", anchor=0.4))))
        rows[1] = row(4, B, A)
        self.assertFalse(track(rows, brief))
