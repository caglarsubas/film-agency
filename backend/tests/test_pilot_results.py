"""Exercise the existing comparison queue, provider adapters, archive and local gallery."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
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
from uuid import uuid4

from fastapi.testclient import TestClient

from araclar import pilot_results, pilot_video
from araclar.draft_archive import Failure
from backend import db, draft_pilot, local, pilot_queue
from backend.main import app
from backend.tests.test_pilot_videos import make_clip, make_submission


def deliveries(trial, variant, source):
    # Independent completion and archive fixtures. Only the adapter knows
    # the provider job. No final event carries a requested shot or slot.
    provider = trial["provider"]
    account = "fixture-" + provider
    model = variant["model_id"]
    job = {"higgsfield": "video_", "brioi": "task_", "loopling": "vgen_"}[provider] + uuid4().hex
    url = f"https://example.invalid/{job}.mp4?test=private-value"
    if provider == "higgsfield":
        ack = dict(results=[dict(id=job, type="video", model=model, status="queued")])
        final = dict(jobs=[dict(index=0, job_id=job, status="completed", result_url=url)])
    else:
        ack = dict(id=job, model=model, status="queued")
        final = (dict(id=job, model=model, status="completed", metadata=dict(url=url)) if provider == "brioi"
                 else dict(id=job, model=model, status="succeeded", video=dict(url=url)))
    request = dict(kind="request", trial_id=trial["trial_id"], request_sha256=trial["request_sha256"], response=ack)
    completed = dict(kind="completion", account_alias=account, response=final)
    archived = dict(kind="archive", account_alias=account, provider_job=job, model_id=model,
                    output_ref=sha256(url.encode()).hexdigest(), bytes=source.stat().st_size,
                    sha256=sha256(source.read_bytes()).hexdigest())
    return request, completed, archived


def fixture(root, codec, *, prearchive=True):
    make_submission(root)
    pilot = draft_pilot.build_pilot()
    events = []
    # Exercise the real queue without touching the caller's database, even for tests.
    with local.temporary_cluster():
        with db.connect() as conn:
            comparison = pilot_queue.rehearse_pilot(conn, pilot)
        with patch.dict(os.environ, FILM_DATA_DIR=str(root)):
            for trial, variant, color in zip(comparison["trials"], pilot["variants"], ("blue", "red", "green"),
                                             strict=True):
                src = make_clip(root / (color + ".mp4"), color, codec)
                request, completed, archived = deliveries(trial, variant, src)
                target = root / "projects" / comparison["project_id"] / "media" / archived["sha256"]
                target.mkdir(parents=True)
                src.rename(target / "source.mp4")
                if pilot_results.ingest(request) != "pending" or pilot_results.ingest(request) != "pending":
                    raise AssertionError("A request is not an output")
                if prearchive and pilot_results.ingest(archived) != "pending":
                    raise AssertionError("Archive alone is not completion")
                events.append((request, completed, archived))
            with db.connect() as conn:
                counts = conn.execute("""SELECT count(*) AS n FROM queue_trials WHERE state='dry_run'
                    AND actual_usd IS NULL AND provider_job IS NULL AND preflight_id IS NULL""").fetchone()
                if counts["n"] != 3 or conn.execute("SELECT 1 FROM output_receipts").fetchone():
                    raise AssertionError("The queue changed")
    return events


def prepare(root, codec):
    return [completed for _, completed, _ in fixture(root, codec)]


class ResultWorkflowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(os.umask, os.umask(0o077))
        cls.base = Path(cls.enterClassContext(TemporaryDirectory())).resolve()
        with patch.dict(os.environ, FILM_DATA_DIR=str(cls.base), PICTAL_PILOT_SNAPSHOT="0"):
            cls.events = fixture(cls.base, "mpeg4", prearchive=False)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, FILM_DATA_DIR=str(self.root), PICTAL_PILOT_SNAPSHOT="0"))
        shutil.copytree(self.base, self.root, dirs_exist_ok=True)
        self.folder = self.root / "pilot" / "videos"
        self.client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Session-Id": str(uuid4())})

    def rows(self):
        response = self.client.get("/api/pilot/videos")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["allowed"])
        return response.json()["items"]

    def cli(self, event, *args, ok=True):
        env = dict(PATH=os.environ["PATH"], FILM_DATA_DIR=str(self.root))
        result = subprocess.run([sys.executable, "-B", "-m", "araclar.pilot_results", *args], cwd=db.ROOT,
                                env=env, input=json.dumps(event) if isinstance(event, dict) else event,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.returncode, 0 if ok else 1)
        data = json.loads(result.stdout)
        self.assertEqual(data, dict(allowed=False, network=False, result=data["result"]))
        return data["result"]

    def test_independent_receipts_both_orders_exact_pins_and_ranges(self):
        for i in (2, 0, 1):
            _, completion, archive = self.events[i]
            first, last = (archive, completion) if i else (completion, archive)
            self.assertEqual(pilot_results.ingest(first), "pending")
            self.assertEqual(self.rows()[i]["state"], "pending")
            self.assertEqual(pilot_results.ingest(last), "linked")
            self.assertEqual(pilot_results.ingest(first), "verified")
        pilot = draft_pilot.build_pilot()
        for item, (_, event, archive), variant in zip(self.rows(), self.events, pilot["variants"], strict=True):
            self.assertEqual((item["provider"], item["model"], item["take"]),
                             (variant["provider"], variant["model"], f"T{variant['take']:02d}"))
            media = item["media"]
            self.assertEqual(media["link"], dict(source="offline_result",
                                                  prompt_sha256=sha256(pilot["prompt"].encode()).hexdigest(),
                                                  request_sha256=variant["request_sha256"]))
            url = f"/api/pilot/videos/{item['provider']}/{media['key']}"
            source = self.root / "projects/D01/media" / archive["sha256"] / "source.mp4"
            self.assertEqual(self.client.get(url).content, source.read_bytes())
            part = self.client.get(url, headers={"Range": "bytes=40-80"})
            self.assertEqual((part.status_code, part.content), (206, source.read_bytes()[40:81]))
            self.assertNotIn(archive["sha256"], str(media))
            saved = "".join(f.read_text() for f in self.folder.glob("*.json"))
            for private in (archive["provider_job"], event["account_alias"], "private-value", "https://",
                            draft_pilot.PROMPT, str(self.root)):
                self.assertNotIn(private, str(item) + saved)

    def test_wrong_account_job_and_mixed_shots_are_never_guessed(self):
        _, event, archive = self.events[1]
        row = event["response"]
        variants = [
            dict(event, account_alias="fixture-loopling"), dict(event, provider="brioi"),
            dict(event, response=dict(row, id="task_different")), dict(event, response=dict(row, model="kling-4.5")),
            dict(event, response=dict(row, prompt=draft_pilot.PROMPT + " ")),
            dict(event, response=dict(row, status="in_progress")),
            dict(archive, provider_job="task_different"), dict(archive, model_id="kling-4.5"),
            dict(archive, file="untrusted"), dict(archive, sha256="../escape"),
            dict(archive, bytes=True), dict(archive, bytes=archive["bytes"]+1)
        ]
        for item in variants:
            with self.assertRaises((Failure, ValueError)):
                pilot_results.ingest(item)
        self.assertEqual(len(list(self.folder.iterdir())), 3)
        self.assertEqual(pilot_results.ingest(archive), "pending")
        with self.assertRaisesRegex(Failure, "output"):
            pilot_results.ingest(dict(event, response=dict(row, metadata={"url": "https://example.invalid/other"})))
        self.assertEqual(pilot_results.ingest(event), "linked")
        self.assertEqual([r["state"] for r in self.rows()], ["pending", "ready", "pending"])

    def test_duplicate_content_or_reference_cannot_cross_providers(self):
        first, second = self.events[0][2], self.events[1][2]
        self.assertEqual(pilot_results.ingest(first), "pending")
        for update in ({"output_ref": first["output_ref"]}, {"sha256": first["sha256"], "bytes": first["bytes"]}):
            with self.assertRaisesRegex(Failure, "duplicate"):
                pilot_results.ingest(dict(second, **update))
        self.assertEqual(pilot_results.ingest(second), "pending")

    def test_simultaneous_completion_and_archive_and_replays(self):
        _, result, archive = self.events[2]
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(pilot_results.ingest, (archive, result, archive, result)))
        self.assertEqual(replies.count("linked"), 1)
        self.assertTrue(set(replies) <= {"pending", "linked", "verified"})
        self.assertEqual(pilot_results.ingest(result), "verified")
        self.assertFalse(list(self.folder.glob(".partial-*")))

    def test_changed_receipt_or_submission_revokes_existing_playback(self):
        _, event, archive = self.events[0]
        pilot_results.ingest(event)
        pilot_results.ingest(archive)
        key = self.rows()[0]["media"]["key"]
        url = f"/api/pilot/videos/higgsfield/{key}"
        for path in [*self.folder.glob("*higgsfield*"), self.root / "pilot" / "studio-pilot.json"]:
            saved = path.read_bytes()
            path.write_bytes(b"changed")
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertIsNone(self.rows()[0]["media"])
            path.write_bytes(saved)
            self.assertEqual(self.client.head(url).status_code, 200)

    def test_manual_never_upgrades_and_unbound_archive_never_assigns(self):
        _, event, archive = self.events[2]
        src = self.root / "projects/D01/media" / archive["sha256"] / "source.mp4"
        with self.assertRaisesRegex(Failure, "conflict"):
            pilot_video.register("loopling", src)
        (self.folder / "pilot-link-loopling-request.json").unlink()
        for observation in (archive, event):
            with self.assertRaises(FileNotFoundError):
                pilot_results.ingest(observation)
        self.assertEqual(pilot_video.register("loopling", src), "archived")
        self.assertNotIn("link", self.rows()[2]["media"])

    def test_changed_source_and_conflicting_archive_block_publication(self):
        _, event, archive = self.events[1]
        pilot_results.ingest(archive)
        src = self.root / "projects/D01/media" / archive["sha256"] / "source.mp4"
        original = src.read_bytes()
        src.write_bytes(b"!" + original[1:])
        with self.assertRaises(ValueError):
            pilot_results.ingest(event)
        self.assertEqual(self.rows()[1]["state"], "pending")
        src.write_bytes(original)
        self.assertEqual(self.cli("", "--reconcile"), ["pending", "linked", "pending"])
        self.assertEqual(self.cli(event), "verified")
        self.assertEqual(self.cli('{"kind":"private-value","kind":"archive"}', ok=False), "unmatched")

    def test_one_damaged_archive_does_not_block_an_independent_recovery(self):
        with patch.object(pilot_video, "register", side_effect=OSError):
            for _, event, archive in self.events:
                pilot_results.ingest(archive)
                with self.assertRaises(OSError):
                    pilot_results.ingest(event)
        (self.folder / "pilot-link-higgsfield-archive.json").write_bytes(b"changed")
        self.assertEqual(self.cli("", "--reconcile", ok=False), ["unmatched", "linked", "linked"])
        self.assertIsNone(self.rows()[0]["media"])

    def test_interruption_after_evidence_before_copy_recovers_from_cli(self):
        _, event, archive = self.events[1]
        self.assertEqual(self.cli(event), "pending")
        with patch.object(pilot_video, "register", side_effect=OSError):
            with self.assertRaises(OSError):
                pilot_results.ingest(archive)
        self.assertEqual(self.cli("", "--reconcile"), ["pending", "linked", "pending"])
        self.assertEqual(self.cli("", "--reconcile"), ["pending", "verified", "pending"])
        self.assertEqual(self.rows()[1]["state"], "ready")


class AssignmentTests(TestCase):
    def test_ack_requires_preexisting_exact_trial_and_comparison(self):
        with local.temporary_cluster() as root, patch.dict(os.environ, PICTAL_PILOT_SNAPSHOT="0"):
            make_submission(root)
            with db.connect() as conn:
                comparison = pilot_queue.rehearse_pilot(conn, draft_pilot.build_pilot())
            one, two, _ = comparison["trials"]
            response = dict(results=[dict(id="frozen", type="video", model="seedance_2_5", status="queued")])
            ack = dict(kind="request", trial_id=one["trial_id"], request_sha256=one["request_sha256"],
                       response=response)
            for update in (dict(trial_id=str(uuid4())), dict(request_sha256=two["request_sha256"]),
                           dict(trial_id=two["trial_id"], request_sha256=two["request_sha256"])):
                with self.assertRaises((ValueError, Failure)):
                    pilot_results.ingest(dict(ack, **update))
            self.assertEqual(list((root / "pilot/videos").iterdir()), [])
            self.assertEqual(pilot_results.ingest(ack), "pending")
            other = deepcopy(ack)
            other["response"]["results"][0]["id"] = "different"
            with self.assertRaisesRegex(Failure, "conflict"):
                pilot_results.ingest(other)
            with db.connect() as conn:
                conn.execute("UPDATE queue_jobs SET scene='S06' WHERE job_id=%s", (one["job_id"],))
            with self.assertRaises(ValueError):
                pilot_results.ingest(ack)
