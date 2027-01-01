"""Local MP4 controls for post-take review. Patterns carry no semantic or approval claims."""
from hashlib import file_digest, sha256
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from araclar import agent_tracks
from araclar.submission_review import review
from backend.draft_pilot import PROMPT as PILOT_PROMPT, request_bytes


def make_fixture(path: Path, *, corrected: bool = False, variant: int = 0) -> str:
    """Five-second 480p pattern with foreground motion and an optional camera pan."""
    # Independent textures prevent a comparison by reference pixels. Keep the same
    # red vertical sweep and white horizontal sweep in both takes.
    seed, pan = (91, "0") if corrected else (37, "2*n")
    graph = (
        f"color=c=gray:s=1094x480:r=24:d=5,noise=c0_seed={seed + variant}:c0s=94:c0f=u,"
        f"crop=854:480:{pan}:0[bg];"
        "color=c=white:s=70x20:r=24:d=5[bar];"
        "[bg][bar]overlay=x='130+4*(n-1)':y=198[sweep];"
        "color=c=red:s=52x38:r=24:d=5[patch];"
        f"[sweep][patch]overlay=x={390+17*variant}:y='290-120*sin(PI*(n-1)/119)',setdar=16/9"
    )
    subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-f", "lavfi", "-i", graph,
                    "-frames:v", "120", "-an", "-c:v", "libx264", "-threads", "1", "-preset", "veryfast",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path.absolute())],
                   check=True, timeout=30, capture_output=True)
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _box(x, y):
    return dict(left=x, top=y, right=x+.1, bottom=y+.1)


_pixels = unittest.skipUnless(find_spec("numpy"), "Run pixel checks in the local QC NumPy environment")


class TestSubmissionReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.pan, cls.fixed = cls.root / "take1.mp4", cls.root / "take2.mp4"
        cls.first = make_fixture(cls.pan)
        cls.second = make_fixture(cls.fixed, corrected=True)

    def assert_bound(self, result, source, prompt):
        self.assertFalse(result["allowed"])
        self.assertTrue(result["requires_director"])
        self.assertEqual(result["sha256"], source)
        self.assertEqual(result["media"]["sha256"], source)
        self.assertEqual(result["prompt_sha256"], sha256(prompt.encode()).hexdigest())
        body = {k: v for k, v in result.items() if k != "review_sha256"}
        self.assertEqual(result["review_sha256"], sha256(request_bytes(body)).hexdigest())
        self.assertNotIn(str(self.root), str(result))

    @_pixels
    def test_measured_revision_and_independent_rerun(self):
        first = review(self.pan, self.first, PILOT_PROMPT)
        self.assert_bound(first, self.first, PILOT_PROMPT)
        self.assertEqual(first["state"], "revise")
        flag, = first["signals"]
        self.assertEqual((flag["kind"], flag["state"]), ("stability", "flag"))
        self.assertIn("translation", flag["note"])
        self.assertTrue(0 <= min(flag["frames"]) < max(flag["frames"]) < 120)
        correction = first["correction"]
        self.assertTrue(correction.startswith(PILOT_PROMPT))
        self.assertIn("tripod", correction)
        self.assertNotIn(flag["note"], correction)
        self.assertNotEqual(self.first, self.second)
        second = review(self.fixed, self.second, correction)
        self.assert_bound(second, self.second, correction)
        self.assertEqual(second["prompt_sha256"], first["correction_sha256"])
        self.assertEqual(second["state"], "director")
        self.assertIsNone(second["correction"])
        self.assertEqual(second["signals"][0]["state"], "supported")
        self.assertEqual(second["media"]["frames"], 120)
        self.assertIsNotNone(second["measurements"]["red_cue"])
        self.assertTrue(any("ticket" in check for check in second["manual_checks"]))
        # Changing the prompt alone cannot make the first file pass the camera check.
        unchanged = review(self.pan, self.first, correction)
        self.assertEqual(unchanged["signals"], first["signals"])
        self.assertEqual(unchanged["state"], "inspect")
        self.assertIsNone(unchanged["correction"])

    @_pixels
    def test_explicit_approach_measures_selected_static_landmarks(self):
        view = dict(kind="approach", tip=_box(.07, .1), target=_box(.75, .1))
        prompt = "Bring the tip toward the target."
        result = review(self.fixed, self.second, prompt, view=view)
        self.assert_bound(result, self.second, prompt)
        self.assertEqual(result["view"], view)
        self.assertEqual(result["state"], "revise")
        self.assertEqual(result["signals"][0]["kind"], "approach")
        self.assertIn("0.0 px over 120 frames", result["reason"])
        self.assertIn("keeping both visible", result["correction"])

    @_pixels
    def test_unresolved_timing_never_rewrites(self):
        view = dict(kind="timing", left=_box(.32, .12), right=_box(.61, .12),
                    anchor=_box(.43, .28), mouth=_box(.42, .6))
        result = review(self.fixed, self.second, "Look up at the end.", view=view)
        self.assertEqual(result["state"], "inspect")
        self.assertIsNone(result["correction"])
        self.assertEqual(result["signals"][0]["state"], "uncertain")
        self.assertEqual(result["measurements"]["timing"]["cross_check"], "unavailable")

    def test_no_implicit_camera_constraint_or_unmeasured_approval(self):
        unknown = review(self.pan, self.first, "Pan across the platform.")
        self.assertEqual((unknown["state"], unknown["signals"]), ("inspect", []))
        self.assertIsNone(unknown["correction"])
        with patch.dict(sys.modules, {"numpy": None}):
            held = review(self.pan, self.first, PILOT_PROMPT)
        self.assert_bound(held, self.first, PILOT_PROMPT)
        self.assertEqual(held["state"], "inspect")
        self.assertEqual(held["signals"][0]["state"], "uncertain")
        self.assertIsNone(held["correction"])

    def test_bad_binding_media_and_untrusted_views_rejected(self):
        bad = self.root / "broken.mp4"
        bad.write_bytes(b"invalid")
        link = self.root / "linked.mp4"
        link.symlink_to(self.pan)
        for path, sha, prompt, view in (
                (self.pan, self.second, PILOT_PROMPT, None),
                (link, self.first, PILOT_PROMPT, None),
                (bad, sha256(b"invalid").hexdigest(), PILOT_PROMPT, None),
                (self.pan, self.first, "  ", None),
                (self.pan, self.first, PILOT_PROMPT, {"kind": "locked_view", "state": "supported"}),
                (self.pan, self.first, PILOT_PROMPT, {"kind": "unknown"}),
                (self.pan, self.first, "approach", dict(kind="approach", tip=_box(.2,.2), target=_box(.2,.2)))):
            with self.subTest(path=path.name, view=view), self.assertRaises(ValueError):
                review(path, sha, prompt, view=view)

    def test_changed_after_decode_rejected(self):
        path = self.root / "mutated.mp4"
        path.write_bytes(self.pan.read_bytes())
        measure = agent_tracks.measure

        def change_file(*args):
            result = measure(*args)
            path.write_bytes(self.fixed.read_bytes())
            return result

        with patch.object(agent_tracks, "measure", side_effect=change_file):
            with self.assertRaisesRegex(ValueError, "review_media_changed"):
                review(path, self.first, "A separate wide shot.")
