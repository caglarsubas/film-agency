"""Manually labelled synthetic MP4s under an isolated temporary data root."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from araclar import pilot_video
from backend import db, draft_pilot, pilot_record, pilot_snapshot, pilot_videos
from backend.main import app
from backend.tests.test_pilot_snapshot import write


def make_clip(path, color="blue", codec="mpeg4"):
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
        f"color=c={color}:s=854x480:r=12", "-frames:v", "60", "-an",
        "-c:v", codec, "-threads", "1", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
    ], check=True, timeout=20)
    return path


def make_submission(root):
    (root / "pilot" / "videos").mkdir(mode=0o700, parents=True)
    checks = {r["id"]: dict(answer=f"Örnek karar {i}", ref=f"PILOT480 v2 · {i}", ok=False)
              for i, r in enumerate(db.RULES) if r["when"] == "*" or r["when"] in pilot_record.FLAGS}
    data = dict(mapping=pilot_snapshot._mapping(), sent="2026-01-01T01:02:03.000Z",
                checks=checks, prompt=draft_pilot.PROMPT)
    path = root / "pilot" / "studio-pilot.json"
    write(path, dict(data=data, sha256=pilot_videos.digest(data)))
    return path


class PilotVideosTests(TestCase):
    url = "/api/pilot/videos"

    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root), PICTAL_PILOT_SNAPSHOT="0"))
        self.enterContext(patch.object(db, "connect", side_effect=AssertionError("database")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.snapshot = make_submission(self.root)
        self.directory = self.root / "pilot/videos"
        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client.headers["X-Session-Id"] = str(uuid4())

    def items(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn(str(self.root), response.text)
        report = response.json()
        self.assertIs(report["allowed"], False)
        return report["items"]

    def cli(self, provider, data, *, interactive=False):
        argv = ["pilot_video", "--provider", provider]
        if interactive:
            argv.append("--interactive")
        out, err = StringIO(), StringIO()
        with patch("sys.argv", argv), patch("sys.stdin", StringIO(data)) as stdin, \
                patch.object(stdin, "isatty", return_value=interactive), \
                patch.object(pilot_video.getpass, "getpass", return_value=data), \
                redirect_stdout(out), redirect_stderr(err):
            code = pilot_video.main()
        self.assertNotIn(str(self.root), out.getvalue() + err.getvalue())
        return code, json.loads(out.getvalue())["result"]

    def test_empty_catalog_and_scope(self):
        self.assertEqual(self.items(), [
            dict(provider=provider, model=model, take=f"T{i:02d}", state="empty", media=None)
            for i, (provider, model, *_) in enumerate(draft_pilot.TARGETS, 1)])
        data = self.client.get(self.url).json()
        del data["items"]
        self.assertEqual(data, dict(view="videos", version=1, pilot_id=draft_pilot.build_pilot()["pilot_id"],
                                    allowed=False, work="demo-D01-S04", plan="PILOT480", revision="v2",
                                    seconds=5, height=480, aspect="16:9", submission="available"))
        self.assertEqual(self.client.get(self.url + "?provider=brioi").status_code, 422)
        self.assertEqual(self.client.request("GET", self.url, content=b"{}").status_code, 422)
        self.assertEqual(self.client.post(self.url, json={}).status_code, 405)
        self.client.headers.pop("X-Session-Id")
        self.assertEqual(self.client.get(self.url).status_code, 422)
        self.assertFalse(list(self.directory.iterdir()))

    def test_three_manual_copies_private_metadata_and_range_playback(self):
        sources = []
        for index, (provider, color) in enumerate(zip(("higgsfield", "brioi", "loopling"), ("blue", "red", "green"))):
            source = make_clip(self.root / f"Local file {index}.mp4", color)
            sources.append(source)
            self.assertEqual(self.cli(provider, f"'{source}'", interactive=True), (0, "archived"))
            self.assertEqual(self.cli(provider, json.dumps({"file": str(source)})), (0, "verified"))
        rows = self.items()
        self.assertEqual(len({r["media"]["key"] for r in rows}), 3)
        self.client.headers.pop("X-Session-Id")
        for row, path in zip(rows, sources, strict=True):
            provider, media = row["provider"], row["media"]
            key = media["key"]
            self.assertRegex(key, "^[a-f0-9]{64}$")
            self.assertEqual(media, dict(key=key, width=854, height=480, frames=60, fps=12.0))
            receipt = (self.directory / f"manual-pilot-{provider}.json").read_text()
            self.assertNotIn(str(path), receipt)
            self.assertNotIn(json.loads(receipt)["data"]["media"]["sha256"], str(row))
            self.assertEqual(row["state"], "ready")
            url = f"{self.url}/{provider}/{key}"
            self.assertEqual(self.client.head(url).status_code, 200)
            response = self.client.get(url, headers={"Range": "bytes=12-31", "Sec-Fetch-Site": "same-origin"})
            self.assertEqual(response.status_code, 206)
            self.assertEqual(response.headers["content-type"], "video/mp4")
            self.assertEqual(response.headers["cross-origin-resource-policy"], "same-origin")
            self.assertEqual(response.content, path.read_bytes()[12:32])
            self.assertEqual(self.client.get(url + "?allow=1").status_code, 422)
            self.assertEqual(self.client.get(url, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            self.assertEqual(self.client.get(url, headers={"Range": "bytes=0-1,3-4"}).status_code, 416)
            self.assertEqual(self.client.get(url + "0").status_code, 404)
            other = "higgsfield" if provider == "brioi" else "brioi"
            self.assertEqual(self.client.get(f"{self.url}/{other}/{key}").status_code, 404)
        self.assertTrue(all((p.stat().st_mode & 0o077) == 0 for p in self.directory.iterdir()))

    def test_refuses_duplicate_slots_and_recovers_interrupted_publish(self):
        source = make_clip(self.root / "one.mp4")
        other = make_clip(self.root / "two.mp4", "red")
        payload = json.dumps({"file": str(source)})
        video = self.directory / "brioi.mp4"
        video.write_bytes(source.read_bytes())
        self.assertEqual(self.items()[1]["state"], "invalid")
        self.assertEqual(self.cli("brioi", payload), (0, "archived"))
        self.assertEqual(self.cli("loopling", payload), (1, "duplicate"))
        self.assertEqual(self.cli("brioi", json.dumps({"file": str(other)})), (1, "conflict"))
        self.assertEqual(video.read_bytes(), source.read_bytes())
        self.assertEqual([r["state"] for r in self.items()], ["empty", "ready", "empty"])
        # Simulate a manually copied and relabelled file outside the importer.
        receipt = json.loads((self.directory / "manual-pilot-brioi.json").read_text())
        pilot = draft_pilot.build_pilot()
        repeated = pilot_videos.record(pilot, pilot_snapshot.report(), pilot["variants"][2],
                                       pilot_videos.Media(**receipt["data"]["media"]))
        (self.directory / "loopling.mp4").write_bytes(source.read_bytes())
        write(self.directory / "manual-pilot-loopling.json", repeated)
        self.assertEqual([r["state"] for r in self.items()], ["empty", "invalid", "invalid"])

    def test_parallel_registration_is_idempotent_across_threads(self):
        source = make_clip(self.root / "same.mp4")

        def attempt(provider):
            try:
                return pilot_video.register(provider, source)
            except pilot_video.Failure as exc:
                return str(exc)

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt, ("loopling", "brioi", "brioi", "loopling")))
        self.assertCountEqual(results, ["archived", "verified", "duplicate", "duplicate"])
        self.assertCountEqual([r["state"] for r in self.items()], ["empty", "empty", "ready"])
        self.assertFalse(list(self.directory.glob(".partial-*")))

    def test_changed_bytes_manifest_and_resubmission_invalidate_keys(self):
        source = make_clip(self.root / "one.mp4")
        pilot_video.register("brioi", source)
        key = self.items()[1]["media"]["key"]
        url = f"{self.url}/brioi/{key}"
        video = self.directory / "brioi.mp4"
        video.write_bytes(bytes(video.stat().st_size))
        self.assertEqual(self.client.get(url).status_code, 404)
        video.write_bytes(source.read_bytes())
        video.chmod(0o644)
        self.assertEqual(self.items()[1]["state"], "invalid")
        video.unlink()
        video.symlink_to(source)
        self.assertEqual(self.client.get(url).status_code, 404)
        video.unlink()
        video.write_bytes(source.read_bytes())
        receipt = self.directory / "manual-pilot-brioi.json"
        saved = json.loads(receipt.read_text())
        for change in (dict(provider="higgsfield"), dict(request_sha256="0"*64), dict(allowed=True),
                       dict(pilot_id="0"*64), dict(model="other"), dict(take=3)):
            altered = saved["data"] | change
            write(receipt, dict(data=altered, key=pilot_videos.digest(altered)))
            self.assertEqual(self.items()[1]["state"], "invalid")
        write(receipt, saved)
        self.assertEqual(self.client.get(url).status_code, 200)
        data = json.loads(self.snapshot.read_text())["data"]
        data["sent"] = "2026-02-02T01:02:03.000Z"
        write(self.snapshot, dict(data=data, sha256=pilot_videos.digest(data)))
        self.assertEqual(self.items()[1]["state"], "invalid")
        self.assertEqual(self.client.head(url).status_code, 404)
        self.snapshot.unlink()
        self.assertEqual(self.client.get(self.url).json()["submission"], "unavailable")
        self.assertTrue(all(r["state"] == "unavailable" and r["media"] is None for r in self.items()))

    def test_unsafe_sources_and_media_outside_scope(self):
        source = self.root / "file.mp4"
        source.write_bytes(b"bad mp4")
        payload = json.dumps(dict(file=str(source)))
        self.assertEqual(self.cli("brioi", payload)[0], 1)
        for item in (dict(file="https://example.org/a.mp4"), dict(file="//share/a.mp4"),
                     dict(file=str(source), model="other"), {}, [], dict(file="relative.mp4")):
            self.assertEqual(self.cli("brioi", json.dumps(item))[0], 1)
        self.assertEqual(self.cli("brioi", '{"file":"x","file":"y"}')[0], 1)
        for fields in (dict(height=720), dict(width=720), dict(frames=61), dict(fps=0)):
            dims = dict(width=854, height=480, frames=60, fps=12.0) | fields
            with patch.object(pilot_video, "probe", return_value=dims):
                self.assertEqual(self.cli("brioi", payload), (1, "format"))
        self.assertFalse(list(self.directory.iterdir()))

    def test_mount_never_reads_local_fallback_or_writes(self):
        self.assertTrue(all(r["state"] == "empty" for r in self.items()))
        with patch.dict(os.environ, PICTAL_PILOT_SNAPSHOT="1"), patch.object(pilot_snapshot, "MOUNT", self.snapshot), \
                patch.object(db, "data_root", side_effect=AssertionError("fallback")), \
                patch.object(pilot_videos, "MOUNT", self.root / "missing"):
            self.assertTrue(all(r["state"] == "unavailable" for r in self.items()))
            self.assertEqual(self.cli("brioi", '{"file":"/a.mp4"}'), (1, "host_only"))
            with patch.object(pilot_videos, "MOUNT", self.directory):
                self.assertTrue(all(r["state"] == "empty" for r in self.items()))
                self.directory.chmod(0o755)
                self.assertTrue(all(r["state"] == "unavailable" for r in self.items()))
