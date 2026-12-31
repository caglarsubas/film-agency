"""Host-only PILOT480 round trip. All provider replies and video patterns are synthetic."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from uuid import uuid4

from araclar import pilot_results
from araclar.draft_archive import fingerprint, require
from backend import db, draft_pilot, local, pilot_queue, pilot_snapshot, pilot_videos
from backend import queue_service, result_links


# The colors and number of bars identify the slots even when played out of order.
_PATTERNS = {"higgsfield": ("0x174BA4", 1), "brioi": ("0xAC303E", 2), "loopling": ("0x087650", 3)}
_SAFETY = dict(synthetic=True, allowed=False, network=False, max_live_spend_usd="0", submissions=0)


@contextmanager
def _storage(root):
    settings = dict(FILM_DATA_DIR=str(root), PICTAL_PILOT_SNAPSHOT="0", PICTAL_LIBRARY="")
    previous = {key: os.environ.get(key) for key in settings}
    os.environ.update(settings)
    try:
        require(db.data_root() == root, "root")
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _submission(root):
    (root / "pilot").mkdir(mode=0o700)
    (root / "pilot" / "videos").mkdir(mode=0o700)
    data = pilot_snapshot.pattern_fixture()
    with (root / "pilot" / "studio-pilot.json").open("xb") as stream:
        stream.write(draft_pilot.request_bytes(dict(data=data, sha256=pilot_videos.digest(data))))
    report = pilot_snapshot.report()
    require(report["state"] == "available" and report["release_state"] == "no_release"
            and report["allowed"] is False, "snapshot")


def _clip(directory, provider):
    color, count = _PATTERNS[provider]
    source = directory / f"pattern-{count}.mp4"
    # One five-second sweep. White ticks are one second apart, the cursor
    # advances six pixels per frame. No fonts, external inputs or audio.
    boxes = ["drawgrid=w=72:h=72:t=1:c=white@0.09",
             "drawbox=x=66:y=400:w=722:h=4:color=white@0.42:t=fill"]
    boxes += [f"drawbox=x={66 + i * 144}:y=390:w=2:h=24:color=white@0.7:t=fill" for i in range(6)]
    boxes += [f"drawbox=x={400 + 76 * i - 38 * (count - 1)}:y=142:w=54:h=150:color=white:t=fill"
              for i in range(count)]
    graph = (f"color=c={color}:s=854x480:r=24:d=5," + ",".join(boxes)
             + "[base];color=c=white:s=8x40:r=24:d=5[cursor];"
               "[base][cursor]overlay=x='64+6*(n-1)':y=382")
    subprocess.run(["ffmpeg", "-nostdin", "-n", "-loglevel", "error", "-f", "lavfi", "-i", graph,
                    "-frames:v", "120", "-an", "-c:v", "libx264", "-threads", "1", "-preset", "veryfast",
                    "-profile:v", "baseline", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(source)],
                   check=True, timeout=30, capture_output=True, env={"PATH": os.environ.get("PATH", os.defpath)})
    return source


def _events(trial, variant, source):
    """Exercise request and poll adapters without ever passing them to a transport."""
    provider = trial.provider
    model = variant["model_id"]
    preview = draft_pilot.preview(trial)
    require(preview["allowed"] is False and preview["network"] is False
            and preview["payload_sha256"] == pilot_videos.digest(preview["payload"])
            and preview["payload"] == variant["request"]["payload"], "preview")
    job = {"higgsfield": "video_", "brioi": "task_", "loopling": "vgen_"}[provider] + trial.trial_id
    url = f"https://fixture.invalid/{job}.mp4"
    if provider == "higgsfield":
        ack = dict(results=[dict(id=job, type="video", model=model, status="queued")])
        active = dict(jobs=[dict(index=0, job_id=job, status="in_progress")])
        final = dict(jobs=[dict(index=0, job_id=job, status="completed", result_url=url)])
    else:
        ack = dict(id=job, model=model, status="queued")
        if provider == "brioi":
            active = dict(ack, status="in_progress")
            final = dict(ack, status="completed", metadata=dict(url=url))
        else:
            active = dict(ack, status="running")
            final = dict(ack, status="succeeded", video=dict(url=url))
    sent = draft_pilot.observe(trial, ack)
    require(sent.state == "sent" and sent.provider_job == job, "ack")
    poll = draft_pilot.preview_status(sent)
    require(poll["network"] is False and poll["allowed"] is False, "lookup")
    if provider == "higgsfield":
        require(poll["operation"] == "jobs_wait" and poll["payload"]["jobs"] == [dict(index=0, job_id=job)],
                "status")
    else:
        require(poll["operation"].startswith("GET ") and poll["operation"].endswith("/" + job), "status")
    running = draft_pilot.observe(sent, active)
    require(running.state == "running" and draft_pilot.preview_status(running) == poll, "running")
    done = draft_pilot.observe(running, final)
    require(done.state == "completed" and done.provider_job == job and draft_pilot.observe(done, final) == done,
            "completion")
    request = dict(kind="request", trial_id=trial.trial_id, request_sha256=trial.fingerprint, response=ack)
    completion = dict(kind="completion", account_alias=trial.account_alias, response=final)
    archive = dict(kind="archive", account_alias=trial.account_alias, provider_job=job, model_id=model,
                   output_ref=sha256(url.encode()).hexdigest(), **fingerprint(source))
    return request, completion, archive


def _verify_gallery(pilot, events):
    report, _, sources = pilot_videos._catalog()
    require(report["allowed"] is False and report["pilot_id"] == pilot["pilot_id"]
            and len(sources) == len(events) == 3, "gallery")
    for item, variant in zip(report["items"], pilot["variants"], strict=True):
        provider = variant["provider"]
        require(item["state"] == "ready" and item["provider"] == provider
                and item["take"] == f"T{variant['take']:02d}" and item["media"]["link"] == result_links.public_link(variant)
                and sources[provider].sha256 == events[provider][1]["sha256"]
                and item["media"]["frames"] == 120 and item["media"]["fps"] == 24, "playback")


def _run(root):
    pilot = draft_pilot.build_pilot()
    limits = dict(_SAFETY, auto_retry=False, auto_fallback=False)
    require(all(type(pilot[k]) is type(v) and pilot[k] == v for k, v in limits.items())
            and [v["provider"] for v in pilot["variants"]] == list(_PATTERNS)
            and all(v["allowed"] is False for v in pilot["variants"]), "pilot")
    with local.temporary_cluster() as cluster:
        require(cluster != root and db.socket_dir() == cluster / "socket", "cluster")
        with db.connect() as conn:
            group = pilot_queue.rehearse_pilot(conn, pilot)
        with db.connect() as conn:
            require(group == pilot_queue.rehearse_pilot(conn, pilot), "replay")
            trials = [pilot_queue.recorded_trial(conn, row["trial_id"]) for row in group["trials"]]
            for trial in trials:
                try:
                    queue_service.claim(conn, trial.job.scope, trial.trial_id, str(uuid4()))
                except ValueError:
                    require(queue_service.recover(conn, trial.job.scope, trial.trial_id) == "NO_DISPATCH", "claim")
                else:
                    raise ValueError("Unexpected claim")

        # The cluster owns its own socket and data directory. Only local
        # evidence goes into the separately disposable playback directory.
        with _storage(root), TemporaryDirectory(dir=cluster) as patterns:
            _submission(root)
            events = {}
            for trial, variant in zip(trials, pilot["variants"], strict=True):
                source = _clip(Path(patterns), trial.provider)
                request, completion, archive = _events(trial, variant, source)
                require(pilot_results.ingest(request) == "pending" and pilot_results.ingest(request) == "pending",
                        "acknowledgment")
                events[trial.provider] = (completion, archive, source)
            require(all(item["state"] == "pending" for item in pilot_videos._catalog()[0]["items"]), "pending")
            # A reversed completion order must not change the take assignments.
            for event in reversed(events.values()):
                require(pilot_results.accept_file(*event) == "linked", "link")
            _verify_gallery(pilot, events)
            for event in events.values():
                require(pilot_results.accept_file(*event) == "verified", "duplicate")
            _verify_gallery(pilot, events)

        with db.connect() as conn:
            pilot_queue._temporary_only(conn)
            require(group == pilot_queue.rehearse_pilot(conn, pilot), "queue changed")
            counts = conn.execute("""SELECT
                (SELECT count(*) FROM comparison_plans) AS comparisons,
                (SELECT count(*) FROM queue_jobs) AS jobs,
                count(*) AS trials, count(*) FILTER (WHERE state='dry_run' AND pilot_comparison_id=%s
                    AND actual_usd IS NULL AND provider_job IS NULL AND preflight_id IS NULL) AS dry_run
                FROM queue_trials""", (group["comparison_id"],)).fetchone()
            require(counts == dict(comparisons=1, jobs=3, trials=3, dry_run=3)
                    and not conn.execute("SELECT 1 FROM output_receipts").fetchone(), "dispatch")
    return dict(_SAFETY, **counts, blocked_claims=len(trials), linked=len(events), verified=len(events),
                idempotent=True, failed=0)


def rehearse(root: Path) -> dict:
    """Fill a caller-owned empty temporary directory. Run only in a host process."""
    info = root.lstat()
    require(root.resolve(strict=True) == root and root.parent in {Path("/tmp").resolve(), Path(gettempdir()).resolve()}
            and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077 and not any(root.iterdir()), "temporary directory")
    # initdb and pg_ctl write directly to inherited descriptors, including
    # user and temporary directory names. Also silence them for host callers.
    with os.fdopen(os.dup(1), "wb") as out, os.fdopen(os.dup(2), "wb") as err, open(os.devnull, "wb") as quiet:
        old_mask = os.umask(0o077)
        try:
            os.dup2(quiet.fileno(), 1)
            os.dup2(quiet.fileno(), 2)
            return _run(root)
        finally:
            os.umask(old_mask)
            os.dup2(out.fileno(), 1)
            os.dup2(err.fileno(), 2)


@contextmanager
def rehearsal():
    """Yield a verified temporary media root and aggregate summary for local playback checks."""
    with TemporaryDirectory(prefix="film-playback-", dir="/tmp") as directory:
        root = Path(directory).resolve()
        report = rehearse(root)
        with _storage(root):
            yield root, report


def main():
    try:
        require(len(sys.argv) == 1, "arguments")
        with rehearsal() as (_, report):
            pass
    except Exception:
        print(json.dumps(dict(_SAFETY, failed=1)))
        return 1
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    path = os.environ.get("PATH", os.defpath)
    os.environ.clear()
    os.environ.update(PATH=path, PGPASSFILE=os.devnull)
    raise SystemExit(main())
