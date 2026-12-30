"""Only synthetic files in a fresh archive. No network, providers, or database."""
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from araclar import group_drafts as review
from backend import inbox


def sample(n, value, *, aspect=Fraction(5, 3), created=None):
    channels = (value, value, value) if isinstance(value, int) else value
    return review.Sample(f"draft-{n:024x}", n if created is None else created, aspect,
                         tuple(bytes([color]) * review.FRAME_BYTES for color in channels))


class GroupTests(TestCase):
    def test_no_visual_or_temporal_chaining_and_all_samples_count(self):
        a, b, c = [sample(i, 16 * i, created=i * 1000) for i in range(3)]
        d = sample(3, (0, 0, 33), created=4000)
        e = sample(4, 0, aspect=Fraction(3, 5), created=4000)
        self.assertEqual(review._groups([a, b, c, d, e]), [
            dict(basis="single", clips=[e.key]), dict(basis="single", clips=[d.key]),
            dict(basis="visual", clips=[c.key, b.key]), dict(basis="single", clips=[a.key])])
        f, g, h = [sample(i, 70 * i, created=i * 600) for i in range(3)]
        self.assertEqual(review._groups([f, g, h]), [
            dict(basis="time", clips=[h.key, g.key]), dict(basis="single", clips=[f.key])])

    def test_stable_order_aspect_and_group_limit(self):
        items = [sample(i, 32, created=9) for i in range(26)]
        items.append(sample(26, 32, created=9, aspect=Fraction(1, 1)))
        groups = review._groups(reversed(items))
        self.assertEqual(groups, review._groups(items))
        self.assertEqual([len(group["clips"]) for group in groups], [1, 12, 12, 2])
        self.assertEqual([k for group in groups for k in group["clips"]], [s.key for s in reversed(items)])


class IndexTests(TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(cls.enterClassContext(TemporaryDirectory())) / "fixture.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=24",
                        "-frames:v", "6", "-an", "-c:v", "mpeg4", str(path)], check=True, timeout=20)
        cls.data = path.read_bytes()

    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root, self.output = folder / "archive", folder / "groups.json"
        for name in ("media", "receipts"):
            (self.root / name).mkdir(parents=True)
        self.key, self.video, self.receipt = self.add()

    def add(self, data=None, created=10, frames=6):
        data = self.data if data is None else data
        row = dict(id=str(uuid4()), bytes=len(data), sha256=sha256(data).hexdigest(), frames=frames,
                   fps=24.0, width=160, height=96, created=created, model="Synthetic fixture")
        video = self.root / "media" / (row["id"] + ".mp4")
        receipt = self.root / "receipts" / (row["id"] + ".json")
        video.write_bytes(data)
        receipt.write_text(json.dumps(row))
        key = inbox.display_id(inbox._receipt(receipt))
        return key, video, receipt

    def run_cli(self, keys, *, output=None, code=1):
        stdout, stderr = StringIO(), StringIO()
        args = ["group_drafts", "--root", str(self.root), "--output", str(output or self.output)]
        with patch("sys.argv", args), patch("sys.stdin", StringIO(json.dumps(keys))), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(review.main(), code)
        self.assertEqual(stderr.getvalue(), "")
        for private in (self.key, self.video.stem, str(self.root), "Synthetic fixture"):
            self.assertNotIn(private, stdout.getvalue())
        self.assertFalse(list(self.root.parent.rglob(".partial-*")))
        return json.loads(stdout.getvalue())

    def test_round_trip_is_read_only_atomic_and_exclusive(self):
        second, _, _ = self.add(created=5000)
        self.add(data=b"not requested")
        before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.glob("*/*")}
        expected = dict(version=1, groups=[dict(basis="visual", clips=[second, self.key])])
        self.assertEqual(self.run_cli([self.key, second], code=0),
                         dict(clips=2, groups=1, visual=1, time=0, single=0))
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(self.output.read_bytes()), expected)
        self.run_cli([self.key])
        self.assertEqual(json.loads(self.output.read_bytes()), expected)
        self.assertEqual({p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.glob("*/*")}, before)

    def test_reject_unresolved_inputs_and_unsafe_outputs(self):
        for keys in (None, {}, [self.key] * 2, [self.key, []], ["draft-123"], [sample(1, 0).key]):
            self.run_cli(keys)
            self.assertFalse(self.output.exists())
        alias = self.root.parent / "alias"
        alias.symlink_to(self.root)
        for path in (self.root / "out.json", alias / "out.json", self.root.parent / "missing" / "out.json",
                     review.CODE / "out.json"):
            self.run_cli([self.key], output=path)
        self.assertFalse((self.root / "out.json").exists())
        self.output.symlink_to(self.video)
        self.run_cli([self.key])
        self.assertEqual(self.video.read_bytes(), self.data)

    def test_bad_media_aborts_all_without_publication(self):
        damaged, video, _ = self.add(data=b"broken video")
        self.assertEqual(self.run_cli([self.key, damaged]), {"error": "decode"})
        self.assertFalse(self.output.exists())
        video.write_bytes(b"x" * video.stat().st_size)
        self.assertEqual(self.run_cli([self.key, damaged]), {"error": "digest"})
        video.write_bytes(b"x")
        self.assertEqual(self.run_cli([self.key, damaged]), {"error": "size"})
        video.unlink()
        self.run_cli([self.key, damaged])
        self.assertFalse(self.output.exists())

    def test_symlinked_input_and_invalid_receipt(self):
        source = self.root.parent / "copy.mp4"
        self.video.rename(source)
        self.video.symlink_to(source)
        self.run_cli([self.key])
        self.assertFalse(self.output.exists())
        self.video.unlink()
        source.rename(self.video)
        record = self.root.parent / "copy.json"
        self.receipt.rename(record)
        self.receipt.symlink_to(record)
        self.run_cli([self.key])
        self.receipt.unlink()
        self.receipt.write_text("{}")
        self.run_cli([self.key])
        self.assertFalse(self.output.exists())
