"""Private recovery snapshots tested with generated receipts and synthetic bytes."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from araclar import draft_snapshot as snapshot


class DraftSnapshotTests(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = folder / "drafts"
        self.output = folder / "backups" / "first"
        for directory in (self.root / "media", self.root / "receipts", self.output.parent):
            directory.mkdir(parents=True)
        self.receipt, self.video = self.add(b"test")
        self.create = ["--root", str(self.root), "--output", str(self.output)]
        self.verify = ["--verify", str(self.output)]

    def add(self, data):
        key = str(uuid4())
        video = self.root / "media" / (key + ".mp4")
        receipt = self.root / "receipts" / (key + ".json")
        video.write_bytes(data)
        receipt.write_text(json.dumps(dict(id=key, bytes=len(data), sha256=sha256(data).hexdigest(),
                                           created=99, width=160, height=96, frames=24, fps=24.0,
                                           model="Example model")))
        return receipt, video

    def run_cli(self, args, success=False):
        stdout, stderr = StringIO(), StringIO()
        with patch("sys.argv", ["draft_snapshot", *args]), redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(snapshot.main(), 0 if success else 1)
        self.assertEqual(stderr.getvalue(), "")
        text = stdout.getvalue()
        for private in (self.video.stem, str(self.root.parent), "Example model", sha256(b"test").hexdigest()):
            self.assertNotIn(private, text)
        return json.loads(text)

    def test_private_verified_copy_survives_edits_and_source_removal(self):
        (self.root / "receipts" / "last-check").write_text("excluded")
        before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.glob("*/*")}
        self.assertEqual(self.run_cli(self.create, True), dict(status="created", count=1, bytes=4))
        self.assertEqual({p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.glob("*/*")}, before)
        self.assertFalse((self.output / "receipts" / "last-check").exists())
        for path in [self.output, *self.output.rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)
        for source in (self.receipt, self.video):
            copy = self.output / source.relative_to(self.root)
            self.assertFalse(copy.samefile(source))
            self.assertEqual(copy.read_bytes(), source.read_bytes())
            source.write_bytes(b"changed")
        self.root.rename(self.root.parent / "moved")
        self.assertEqual(self.run_cli(self.verify, True), dict(status="verified", count=1, bytes=4))

    def test_no_overwrite_no_nested_destination_or_external_mapping(self):
        self.output.mkdir()
        self.run_cli(self.create)
        self.assertEqual(list(self.output.iterdir()), [])
        self.output.rmdir()
        self.run_cli(self.create[:-1] + [str(self.root / "nested")])
        self.assertFalse((self.root / "nested").exists())
        self.output.symlink_to(self.root)
        self.run_cli(self.create)
        self.assertTrue(self.output.is_symlink())
        self.output.unlink()
        (self.root / "existing.json").write_text('{"external": {}}')
        self.run_cli(self.create)
        self.assertFalse(self.output.exists())

    def test_empty_malformed_or_incomplete_input(self):
        valid = self.receipt.read_text()
        for invalid in ("{}", valid.replace("Example model", "invalid://path"), valid[:-1] + ', "bytes": 4}'):
            self.receipt.write_text(invalid)
            self.run_cli(self.create)
        self.receipt.unlink()
        self.run_cli(self.create)
        self.video.unlink()
        self.run_cli(self.create)
        self.receipt.write_text(valid)
        self.run_cli(self.create)
        self.assertFalse(self.output.exists())

    def test_symlinked_or_mismatched_media_rejected(self):
        source = self.root.parent / "outside"
        self.video.rename(source)
        self.video.symlink_to(source)
        self.run_cli(self.create)
        self.video.unlink()
        for data in (b"same", b"longer"):
            self.video.write_bytes(data)
            self.run_cli(self.create)
        self.assertFalse(self.output.exists())

    def test_detect_lost_pair_or_modified_snapshot(self):
        self.add(b"additional")
        self.run_cli(self.create, True)
        video = self.output / self.video.relative_to(self.root)
        receipt = self.output / self.receipt.relative_to(self.root)
        video.write_bytes(b"same")
        self.run_cli(self.verify)
        video.write_bytes(b"test")
        receipt.write_text(self.receipt.read_text().replace("Example model", "Different"))
        self.run_cli(self.verify)
        receipt.unlink()
        video.unlink()
        self.run_cli(self.verify)
        self.assertTrue(self.output.is_dir())

    def test_copy_fallback_and_failed_copy_cleanup(self):
        with patch.object(snapshot.sys, "platform", "linux"):
            self.run_cli(self.create, True)
            self.run_cli(self.verify, True)
        second = self.output.parent / "second"
        with patch.object(snapshot, "_copy", side_effect=OSError("private")):
            self.run_cli(self.create[:-1] + [str(second)])
        self.assertFalse(second.exists())
        self.run_cli(self.verify, True)

    def test_changed_source_during_copy_fails_without_partial_result(self):
        copy = snapshot._copy

        def change(source, target):
            copy(source, target)
            if source == self.video:
                self.add(b"new")

        with patch.object(snapshot, "_copy", side_effect=change):
            self.run_cli(self.create)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.video.read_bytes(), b"test")
