"""Host-side tests with NumPy and synthetic, isolated recordings."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from araclar.continuity_pass import Plan, check, inspect
from araclar.test_take_stutter import pan
from backend.library import Source
from backend.tests.test_pilot_videos import make_clip


class TestPass(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        folder = self.root / "drafts/media"
        folder.mkdir(parents=True)
        self.path = make_clip(folder / "test.mp4")
        self.digest = sha256(self.path.read_bytes()).hexdigest()
        source = Source(path="incoming/test.mp4", size=self.path.stat().st_size, sha256=self.digest)
        self.entry = SimpleNamespace(source=source, fps=12, frames=60, id="test", damaged=False, resolution=None)
        self.view = dict(first=12, stop=36)
        self.face = dict(**self.view, roi=[0, 0, 1, 1])
        self.hand = dict(**self.view, hand=[.1, .3, .2, .5], prop=[.5, .2, .7, .5])

    def plan(self, **kw):
        return Plan.model_validate_json(json.dumps(dict(sha256=self.digest, first=10, stop=40) | kw))

    def test_unmarked_run_never_implies_approval(self):
        result = inspect(self.root, self.entry)
        self.assertFalse(result["allowed"])
        self.assertEqual(set(result["checks"]), {"stutter"})
        self.assertEqual(result["checks"]["stutter"]["status"], "unverified")

    def test_stale_or_misbound_recording_rejected(self):
        for plan in (self.plan(kind="guide"), self.plan(sha256="0"*64), self.plan(stop=61)):
            with self.assertRaises(ValueError):
                inspect(self.root, self.entry, plan)
        self.path.write_bytes(b"x" * self.path.stat().st_size)
        with self.assertRaises(ValueError):
            inspect(self.root, self.entry)

    def test_bad_plans(self):
        for fields in (dict(stop=10), dict(cuts=[9]), dict(cuts=[12, 12]),
                       dict(direction=dict(left=self.face, right=self.face)),
                       dict(lift=dict(view=self.face, deadline=36)), dict(allowed=True),
                       dict(reach=self.hand | {"first": 0}), dict(release=dict(placed=11, views=[self.hand]))):
            with self.assertRaises(ValueError):
                self.plan(**fields)

    def test_camera_and_view_gates(self):
        for cuts in ([20], []):
            plan = self.plan(cuts=cuts, lift=dict(view=self.face, deadline=32, stable_view=bool(cuts)),
                             reach=self.hand, release=dict(placed=12, views=[self.hand]))
            result = inspect(self.root, self.entry, plan)
            checks = result["checks"]
            self.assertEqual(checks["lift"]["reason"], "cut" if cuts else "view_unverified")
            self.assertEqual(checks["reach"]["reason"], "cut" if cuts else "camera_unverified")
            self.assertEqual(checks["release"]["status"], "unverified")
            if not cuts:
                self.assertEqual(checks["release"]["coverage"][0]["first"], 12)
                self.assertNotIn("views", checks["release"])
                self.assertEqual(checks["release"]["inspect"], dict(first=12, stop=15, lost_at=12))

    def test_cut_after_deadline_trims_only_the_tail(self):
        with patch("araclar.continuity_pass.gaze_continuity.sample", return_value=[]) as sample:
            def run(cut):
                plan = self.plan(cuts=[cut], lift=dict(view=self.face, deadline=30, stable_view=True))
                return inspect(self.root, self.entry, plan)["checks"]["lift"]
            self.assertEqual(run(30)["reason"], "cut")
            sample.assert_not_called()
            cue = run(33)
            self.assertEqual((cue["state"], cue["trimmed_stop"]), ("uncertain", 33))
            self.assertEqual(sample.call_args.args[1:], (12, 33))

    def test_extra_review_cues_use_the_same_absolute_clock(self):
        cue = dict(before=4, hold=5, after=6, peer=8, anchors=[8, 11])
        with patch("backend.motion_cadence.analyze_cadence", return_value=[cue]):
            result = inspect(self.root, self.entry, self.plan())
        self.assertEqual(result["checks"]["stutter"]["cadence_review"],
                         [dict(before=14, hold=15, after=16, peer=18, anchors=[18, 21])])

    def test_split_and_absolute_frame_reporting(self):
        frames = pan(list(range(15)) + [14] + list(range(16, 60)), box=(50, 25, 100, 66))
        def scan(path, clip, observer):
            return observer((f.tobytes() for f in frames), clip)
        with patch("araclar.continuity_pass.after_cut.scan", scan):
            def run(**kw):
                return check(self.path, self.entry, self.plan(**kw))["checks"]["stutter"]
            self.assertEqual(run()["events"][0]["hold"], 15)
            self.assertEqual(run(cuts=[15])["events"], [])
            self.assertEqual(run(first=16)["events"], [])
