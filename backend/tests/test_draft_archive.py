"""Synthetic media and in-memory HTTP responses only."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from araclar import draft_archive as archive


class Response(BytesIO):
    def __init__(self, data, *, status=200, size=None):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Length": str(size if size is not None else len(data))}

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class DraftArchiveTests(TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(TemporaryDirectory()))
        sample = folder / "fixture.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=black:s=160x96:r=24",
            "-frames:v", "6", "-an", "-c:v", "mpeg4", str(sample),
        ], check=True, timeout=20)
        cls.data = sample.read_bytes()
        cls.digest = sha256(cls.data).hexdigest()

    def setUp(self):
        self.connect = self.enterContext(patch.object(archive.http.client, "HTTPSConnection"))
        self.enterContext(patch.object(archive.time, "sleep"))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve() / "archive"
        self.row = dict(id=str(uuid4()), type="video", draft=True, status="completed",
                        created=123.5, model="Synthetic sample",
                        url=f"https://{archive.HOST}/fixtures/clip.mp4")
        self.video = self.root / "media" / (self.row["id"] + ".mp4")
        self.file = self.root / "receipts" / (self.row["id"] + ".json")

    def run_cli(self, rows):
        buffer = StringIO()
        with patch("sys.argv", ["draft_archive", "--root", str(self.root)]), \
                patch("sys.stdin", StringIO(json.dumps(rows))), redirect_stdout(buffer):
            code = archive.main()
        text = buffer.getvalue()
        for private in (self.row["id"], self.row["url"], self.row["model"], "sensitive"):
            self.assertNotIn(private, text)
        return code, json.loads(text)

    def test_download_receipt_and_idempotent_replay(self):
        self.connect.return_value.getresponse.return_value = Response(self.data)
        code, result = self.run_cli([self.row, self.row])
        self.assertEqual((code, result["downloaded"], result["duplicates"]), (0, 1, 1))
        self.connect.assert_called_once_with(archive.HOST, timeout=45)
        self.connect.return_value.request.assert_called_once_with(
            "GET", "/fixtures/clip.mp4", headers={"Accept-Encoding": "identity"})
        self.assertEqual(self.video.read_bytes(), self.data)
        for p in (self.video, self.file):
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        receipt = json.loads(self.file.read_text())
        self.assertEqual(receipt, dict(id=self.row["id"], created=123.5, model=self.row["model"],
                                       bytes=len(self.data), sha256=self.digest, width=160, height=96,
                                       frames=6, fps=24.0))
        self.assertEqual(archive.run(self.root, [self.row])["skipped"], 1)
        self.assertEqual(self.connect.call_count, 1)
        self.video.write_bytes(b"changed")
        self.assertEqual(archive.run(self.root, [self.row])["failed"], 1)
        self.assertEqual(self.video.read_bytes(), b"changed")
        self.assertEqual(self.connect.call_count, 1)

    def test_reject_manifest_before_any_request(self):
        for changes in (
            dict(id="../invalid"), dict(id="0" * 32), dict(prompt="sensitive"),
            dict(type="image"), dict(status="pending"), dict(draft=False), dict(draft=1),
            dict(created=float("inf")), dict(url="http://" + archive.HOST + "/clip.mp4"),
            dict(url="https://sensitive@" + archive.HOST + "/clip.mp4"),
            dict(url="https://" + archive.HOST + ".invalid/clip.mp4"),
            dict(url=self.row["url"] + "?sensitive"), dict(url=self.row["url"] + "#sensitive"),
            dict(url=self.row["url"].replace("clip.mp4", "../other.mp4")),
            dict(url=self.row["url"].replace("clip.mp4", "clip.mov")),
            dict(url=self.row["url"].replace("clip.mp4", "other.mp4")),
        ):
            self.assertEqual(self.run_cli([self.row, self.row | changes])[0], 1)
        self.connect.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_existing_file_is_read_in_place(self):
        self.root.mkdir()
        original = self.root.parent / "previous.mp4"
        original.write_bytes(self.data)
        mapping = {self.row["id"]: dict(path=str(original), sha256=self.digest)}
        (self.root / "existing.json").write_text(json.dumps(mapping))
        self.assertEqual(archive.run(self.root, [self.row])["existing"], 1)
        self.assertEqual(archive.run(self.root, [self.row])["skipped"], 1)
        self.assertEqual(json.loads(self.file.read_text())["sha256"], self.digest)
        self.assertFalse(self.video.exists())
        original.write_bytes(b"different")
        self.assertEqual(archive.run(self.root, [self.row])["errors"], {"mismatch": 1})
        self.assertEqual(original.read_bytes(), b"different")
        self.connect.assert_not_called()

    def test_no_redirects_or_invalid_streams(self):
        for reply in (Response(self.data, status=302), Response(self.data, size=archive.MAX_BYTES + 1),
                      Response(self.data, size=1), Response(b"invalid video")):
            self.connect.return_value.getresponse.return_value = reply
            self.assertEqual(self.run_cli([self.row])[0], 1)
            self.assertFalse(self.file.exists() or self.video.exists())
            self.assertFalse(list(self.root.rglob(".partial-*")))
        self.assertEqual(self.connect.call_count, 4)

    def test_retry_after_truncation_and_temporary_errors(self):
        self.connect.return_value.getresponse.side_effect = [
            Response(self.data[:10], size=len(self.data)), Response(b"", status=503), Response(self.data)
        ]
        self.assertEqual(archive.run(self.root, [self.row])["downloaded"], 1)
        self.assertEqual(self.video.read_bytes(), self.data)
        self.assertEqual(self.connect.call_count, 3)

    def test_no_clobber_and_no_symlink_destinations(self):
        self.video.parent.mkdir(parents=True)
        self.video.write_bytes(b"original")
        self.assertEqual(self.run_cli([self.row])[0], 1)
        self.assertEqual(self.video.read_bytes(), b"original")
        with archive.temporary(self.video.parent) as tmp:
            tmp.write_bytes(b"replacement")
            with self.assertRaises(archive.Failure):
                archive.publish(tmp, self.video)
        other = dict(self.row, id=str(uuid4()))
        alias = self.video.parent / (other["id"] + ".mp4")
        alias.symlink_to(self.video)
        self.assertEqual(self.run_cli([other])[0], 1)
        self.assertEqual(self.video.read_bytes(), b"original")
        self.connect.assert_not_called()
        for root in (Path("."), archive.CODE / "invalid-archive", Path("/")):
            with self.assertRaises(archive.Failure):
                archive.run(root, [self.row])

    def test_daily_protects_independent_jobs_and_audits_expired_files(self):
        self.connect.return_value.getresponse.return_value = Response(self.data)
        invalid = self.row | dict(id=str(uuid4()), draft=False)
        other = self.row | dict(id=str(uuid4()))
        reply = archive.daily(self.root, [None, invalid, other, other | dict(created=2),
                                          self.row, self.row])
        self.assertEqual(reply["errors"], {"invalid_id": 1, "rejected": 2})
        self.assertEqual((reply["downloaded"], reply["verified"], reply["duplicates"]), (1, 1, 1))
        with patch.object(archive, "probe", side_effect=AssertionError("No repeat decode")):
            reply = archive.daily(self.root, [])
            self.assertEqual((reply["outside_input"], reply["verified"], reply["failed"]), (1, 1, 0))
            self.assertEqual(archive.daily(self.root, [self.row])["outside_input"], 0)
        self.connect.assert_called_once()
        self.video.write_bytes(b"x" * len(self.data))
        self.assertEqual(archive.daily(self.root, [self.row])["errors"], {"audit": 1})
        self.assertEqual(self.video.read_bytes(), b"x" * len(self.data))
        self.connect.assert_called_once()

    def test_daily_restores_only_identical_missing_files(self):
        self.connect.return_value.getresponse.side_effect = [
            Response(self.data), Response(self.data + b" "), Response(self.data)]
        self.assertEqual(archive.daily(self.root, [self.row])["verified"], 1)
        self.video.unlink()
        self.assertGreater(archive.daily(self.root, [self.row])["failed"], 0)
        self.assertFalse(self.video.exists())
        self.assertEqual(archive.daily(self.root, [self.row])["downloaded"], 1)
        self.assertEqual(self.video.read_bytes(), self.data)
        self.file.unlink()
        self.assertEqual(archive.daily(self.root, [])["errors"], {"orphan": 1})

    def test_verification_snapshot_excludes_sources_and_reports_damage(self):
        self.connect.return_value.getresponse.return_value = Response(self.data)
        archive.daily(self.root, [self.row])
        path = self.root / "receipts" / "last-check"
        report = json.loads(path.read_text())
        self.assertGreater(report.pop("checked_at"), 0)
        self.assertEqual(report, dict(verified=1, receipts=1, verified_bytes=len(self.data), errors=0))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.video.write_bytes(b"broken")
        archive.daily(self.root, [])
        report = json.loads(path.read_text())
        self.assertEqual((report["verified"], report["verified_bytes"], report["errors"]), (0, 0, 1))
        self.connect.assert_called_once()
