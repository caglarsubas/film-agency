"""Local pilot file intake, including retries across interrupted publications."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from araclar import pilot_results, pilot_video
from araclar.draft_archive import Failure
from backend import db, draft_pilot, local, pilot_queue, pilot_videos, result_links
from backend.tests.test_pilot_results import deliveries
from backend.tests.test_pilot_videos import make_clip, make_submission


class AcceptFileTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(os.umask, os.umask(0o077))
        cls.base = Path(cls.enterClassContext(TemporaryDirectory())).resolve()
        make_submission(cls.base)
        cls.events = {}
        # Keep only the initial request pins and three independent incoming files.
        # No archive, completion or gallery receipt exists until accept_file runs.
        pilot = draft_pilot.build_pilot()
        with local.temporary_cluster():
            with db.connect() as conn:
                rows = pilot_queue.rehearse_pilot(conn, pilot)["trials"]
            with patch.dict(os.environ, FILM_DATA_DIR=str(cls.base), PICTAL_PILOT_SNAPSHOT="0"):
                for row, variant, color in zip(rows, pilot["variants"], ("blue", "red", "green"), strict=True):
                    source = make_clip(cls.base / f"{color}.mp4", color)
                    request, completion, archive = deliveries(row, variant, source)
                    if pilot_results.ingest(request) != "pending":
                        raise AssertionError("A request must not publish media")
                    cls.events[row["provider"]] = completion, archive, source.name

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        shutil.copytree(self.base, self.root, dirs_exist_ok=True)
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root), PICTAL_PILOT_SNAPSHOT="0"))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("External transport")))
        self.folder = self.root / "pilot" / "videos"
        self.archive = self.root / "projects" / "D01" / "media"
        self.assertFalse(self.archive.exists())
        self.addCleanup(self.assert_clean)

    def assert_clean(self):
        self.assertEqual(list(self.root.rglob(".partial-*")), [])

    def delivery(self, provider):
        event, archive, name = self.events[provider]
        return event, archive, self.root / name

    def cli(self, data, result, *, ok=True, flag="--accept-file"):
        env = dict(PATH=os.environ["PATH"], FILM_DATA_DIR=str(self.root))
        stdin = data if isinstance(data, str) else json.dumps(data)
        proc = subprocess.run([sys.executable, "-B", "-m", "araclar.pilot_results", flag], cwd=db.ROOT,
                              env=env, input=stdin, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(json.loads(proc.stdout), dict(allowed=False, network=False, result=result))
        self.assertEqual(proc.returncode, 0 if ok else 1)

    def test_cli_strict_input_and_independent_archive(self):
        event, receipt, source = self.delivery("brioi")
        data = dict(completion=event, archive=receipt, file=str(source))
        alias = self.root / "alias.mp4"
        alias.symlink_to(source)
        self.cli(dict(data, provider="brioi"), "input", ok=False)
        self.cli('{"file":"private-value","file":"other"}', "unmatched", ok=False)
        self.cli(dict(data, file=str(alias)), "source", ok=False)
        self.cli(dict(data, archive=dict(receipt, output_ref="0" * 64)), "output", ok=False)
        self.assertFalse(self.archive.exists())
        self.cli(data, "linked")
        self.cli(data, "verified")
        target = self.archive / receipt["sha256"] / "source.mp4"
        self.assertFalse(source.samefile(target))
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertEqual(target.stat().st_mode & 0o077, 0)
        target.write_bytes(b"changed")
        self.cli(data, "conflict", ok=False)
        self.assertEqual(target.read_bytes(), b"changed")

    def test_invalid_video_with_matching_digest_leaves_only_requests(self):
        event, receipt, source = self.delivery("higgsfield")
        invalid = self.root / "invalid.mp4"
        invalid.write_bytes(b"unreadable MP4 data")
        wrong = dict(receipt, bytes=invalid.stat().st_size, sha256=sha256(invalid.read_bytes()).hexdigest())
        with self.assertRaisesRegex(Failure, "^video$"):
            pilot_results.accept_file(event, wrong, invalid)
        self.assertEqual(list(self.archive.glob("*/source.mp4")), [])
        self.assertEqual(len(list(self.folder.iterdir())), 3)
        self.assertEqual(pilot_results.accept_file(event, receipt, source), "linked")

    def test_concurrent_replay_and_duplicate_reference(self):
        delivery = self.delivery("higgsfield")
        with ThreadPoolExecutor(max_workers=3) as pool:
            states = list(pool.map(lambda args: pilot_results.accept_file(*args), [delivery] * 3))
        self.assertCountEqual(states, ["linked", "verified", "verified"])
        event, receipt, source = self.delivery("brioi")
        url = delivery[0]["response"]["jobs"][0]["result_url"]
        duplicate = dict(event, response=dict(event["response"], metadata={"url": url}))
        with self.assertRaisesRegex(Failure, "^duplicate$"):
            pilot_results.accept_file(duplicate, dict(receipt, output_ref=delivery[1]["output_ref"]), source)
        self.assertEqual(len(list(self.archive.glob("*/source.mp4"))), 1)
        self.assertEqual(pilot_results.accept_file(event, receipt, source), "linked")

    def test_manual_duplicate_cannot_pin_a_different_provider(self):
        result_links.path(self.folder, "loopling", "request").unlink()
        other = self.delivery("loopling")[2]
        self.assertEqual(pilot_video.register("loopling", other), "archived")
        event, receipt, source = self.delivery("brioi")
        duplicate = dict(receipt, bytes=other.stat().st_size, sha256=sha256(other.read_bytes()).hexdigest())
        with self.assertRaisesRegex(Failure, "^duplicate$"):
            pilot_results.accept_file(event, duplicate, other)
        self.assertFalse(result_links.path(self.folder, "brioi", "archive").exists())
        self.assertFalse(list(self.archive.glob("*/source.mp4")))
        self.assertEqual(pilot_results.accept_file(event, receipt, source), "linked")

    def test_manual_import_respects_pinned_bytes_before_gallery_publication(self):
        result_links.path(self.folder, "loopling", "request").unlink()
        delivery = self.delivery("higgsfield")
        with patch.object(pilot_video, "publish", side_effect=OSError), self.assertRaises(OSError):
            pilot_results.accept_file(*delivery)
        self.assertTrue(result_links.path(self.folder, "higgsfield", "archive").exists())
        self.assertFalse((self.folder / "higgsfield.mp4").exists())
        with self.assertRaisesRegex(Failure, "^duplicate$"):
            pilot_video.register("loopling", delivery[2])
        self.assertEqual(pilot_video.register("loopling", self.delivery("loopling")[2]), "archived")
        self.assertEqual(pilot_results.accept_file(*delivery), "linked")

    def test_replay_after_interrupted_evidence_write_reuses_original_archive(self):
        event, receipt, source = self.delivery("loopling")
        target = self.archive / receipt["sha256"] / "source.mp4"
        save = pilot_results._save

        def interrupt(path, data):
            save(path, data)
            raise OSError("Interrupted between evidence writes")

        with patch.object(pilot_results, "_save", side_effect=interrupt), self.assertRaises(OSError):
            pilot_results.accept_file(event, receipt, source)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        inode = target.stat().st_ino
        self.assertFalse((self.folder / "loopling.mp4").exists())
        # A crash must leave the byte identity pinned, even without a completion record.
        other = self.delivery("higgsfield")[2]
        changed = dict(receipt, bytes=other.stat().st_size, sha256=sha256(other.read_bytes()).hexdigest())
        with self.assertRaisesRegex(Failure, "^conflict$"):
            pilot_results.accept_file(event, changed, other)
        self.assertEqual(list(self.archive.glob("*/source.mp4")), [target])
        self.cli(dict(completion=event, archive=receipt, file=str(source)), "linked")
        self.assertEqual(target.stat().st_ino, inode)

    def test_reconcile_recovers_after_gallery_copy_without_input_file(self):
        event, receipt, source = self.delivery("higgsfield")
        gallery_receipt, video = pilot_videos.paths(self.folder, "higgsfield", linked=True)
        publish = pilot_video.publish

        def interrupt(stage, destination):
            publish(stage, destination)
            if destination == video:
                raise OSError("Interrupted before gallery receipt")

        with patch.object(pilot_video, "publish", side_effect=interrupt), self.assertRaises(OSError):
            pilot_results.accept_file(event, receipt, source)
        self.assertFalse(gallery_receipt.exists())
        self.assertEqual(source.read_bytes(), video.read_bytes())
        source.unlink()
        self.cli("", ["linked", "pending", "pending"], flag="--reconcile")
        self.assertTrue(gallery_receipt.exists())
        self.cli("", ["verified", "pending", "pending"], flag="--reconcile")
