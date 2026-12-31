"""Consume local pilot evidence. No transport, download, dispatch, claim or release."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
from uuid import UUID

from araclar import pilot_video
from araclar.draft_archive import Failure, fingerprint, probe, publish, require, temporary
from araclar.take_archive import _source as check_path
from backend import db, draft_pilot, pilot_queue, pilot_snapshot, pilot_videos, receipts, result_events
from backend import result_links as links


def _fields(event, *keys):
    require(type(event) is dict and set(event) == {"kind", *keys}, "input")


def _save(path, data):
    """Append once. A replay must match the entire normalized event."""
    document = dict(data=data, key=links.digest(data))
    if os.path.lexists(path):
        require(draft_pilot.request_bytes(pilot_snapshot._read(path)) == draft_pilot.request_bytes(document),
                "conflict")
        return
    with temporary(path.parent) as tmp:
        with tmp.open("wb") as stream:
            stream.write(draft_pilot.request_bytes(document))
            stream.flush()
            os.fsync(stream.fileno())
        publish(tmp, path)


def _assignment(event, submission):
    _fields(event, "trial_id", "request_sha256", "response")
    trial_id = event["trial_id"]
    require(type(trial_id) is str and str(UUID(trial_id)) == trial_id, "trial")
    with db.connect() as conn:
        trial = pilot_queue.recorded_trial(conn, trial_id)
    variant = draft_pilot._variant(trial)
    require(variant["request_sha256"] == event["request_sha256"], "request")
    job = result_events.acknowledgment(trial.provider, event["response"])
    external = links.job_key(trial.provider, trial.account_alias, job)
    return variant, links.binding(submission, variant, trial.job.uid, trial_id, external)


def _source(bound, archive):
    scope = SimpleNamespace(project=bound["project"], work=bound["work"], attempt=bound["attempt"])
    video, _ = receipts._paths(db.data_root(), scope, links.pin(archive["sha256"]))
    require(type(archive["bytes"]) is int and 0 < archive["bytes"] <= 1024**3, "size")
    receipts._check_bytes(video, archive["bytes"], archive["sha256"])
    return video


def _observation(root, event, submission, *, staged=False):
    # The adapter supplies its local account alias, never a guessed provider,
    # plan, prompt, take, file path or candidate selected from the archive.
    kind = event["kind"]
    require(kind in ("completion", "archive"), "event")
    variants = [v for v in draft_pilot.build_pilot()["variants"]
                if event.get("account_alias") == "fixture-" + v["provider"]]
    require(len(variants) == 1, "account")
    variant = variants[0]
    provider = variant["provider"]
    bound = links.request(root, submission, variant)
    if kind == "completion":
        _fields(event, "account_alias", "response")
        job, output = result_events.completion(provider, event["response"])
    else:
        _fields(event, "account_alias", "provider_job", "model_id", "output_ref", "bytes", "sha256")
        require(event["model_id"] == bound["model_id"], "model")
        job, output = event["provider_job"], links.pin(event["output_ref"])
    require(links.job_key(provider, event["account_alias"], job) == bound["external_key"], "job")
    item = dict(binding=links.digest(bound), output_ref=output)
    other = "completion" if kind == "archive" else "archive"
    if os.path.lexists(links.path(root, provider, other)):
        previous = links.load(root, provider, other)
        require(all(previous[k] == v for k, v in item.items()), "output")
    for alternate in draft_pilot.TARGETS:
        if alternate[0] == provider:
            continue
        if kind == "archive":
            # A manually labelled slot has no event trail. Reject its bytes
            # before publishing anything that could prevent a corrected retry.
            _, video = pilot_videos.paths(root, alternate[0])
            if os.path.lexists(video):
                require(fingerprint(video)["sha256"] != event["sha256"], "duplicate")
        for phase in ("archive", "completion"):
            if os.path.lexists(links.path(root, alternate[0], phase)):
                other_data = links.load(root, alternate[0], phase)
                require(other_data["output_ref"] != output, "duplicate")
                if phase == kind == "archive":
                    require(other_data["sha256"] != event["sha256"], "duplicate")
    if kind == "archive":
        item.update(bytes=event["bytes"], sha256=event["sha256"])
        if not staged:
            _source(bound, item)
    return variant, item


def _finish(root, submission, variant):
    provider = variant["provider"]
    if not all(os.path.lexists(links.path(root, provider, phase))
               for phase in ("request", "completion", "archive")):
        return "pending"
    evidence = links.evidence(root, submission, variant)
    video = _source(links.request(root, submission, variant), evidence)
    status = pilot_video.register(provider, video, evidence=evidence)
    return "linked" if status == "archived" else status


def _context():
    require(os.getenv("PICTAL_PILOT_SNAPSHOT") != "1", "host_only")
    submission = pilot_snapshot.report()
    require(submission["state"] == "available", "submission")
    return pilot_videos.storage(), submission


def ingest(event):
    """Each delivery independently triggers matching, including an identical replay."""
    require(type(event) is dict and type(event.get("kind")) is str, "input")
    root, submission = _context()
    kind = event["kind"]
    ack = _assignment(event, submission) if kind == "request" else None
    with _locked(root, submission):
        variant, data = ack or _observation(root, event, submission)
        provider = variant["provider"]
        manual, _ = pilot_videos.paths(root, provider)
        require(not os.path.lexists(manual), "manual_conflict")
        _save(links.path(root, provider, kind), data)
    return _finish(root, submission, variant)


@contextmanager
def _locked(root, submission):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        require(os.path.samestat(root.lstat(), os.fstat(fd)) and pilot_snapshot.report() == submission, "changed")
        yield
    finally:
        os.close(fd)


def _archive_file(bound, manifest, source):
    """Store only independently identified local MP4 bytes. Never fetch the result URL."""
    identity = dict(bytes=manifest["bytes"], sha256=links.pin(manifest["sha256"]))
    require(type(identity["bytes"]) is int and fingerprint(source) == identity, "mismatch")
    folder = db.data_root() / "projects" / bound["project"] / "media" / identity["sha256"]
    require(folder.resolve() == folder, "directory")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(folder.resolve(strict=True) == folder and folder.stat().st_uid == os.getuid(), "directory")
    target = folder / "source.mp4"
    if os.path.lexists(target):
        require(fingerprint(target) == identity, "conflict")
        pilot_videos.Media(size=identity["bytes"], sha256=identity["sha256"], **probe(target))
    else:
        with temporary(folder) as stage:
            shutil.copyfile(source, stage)
            require(fingerprint(stage) == identity, "changed")
            pilot_videos.Media(size=identity["bytes"], sha256=identity["sha256"], **probe(stage))
            with stage.open("rb") as stream:
                os.fsync(stream.fileno())
            publish(stage, target)
    _source(bound, manifest)


def accept_file(completion, archive, source: Path):
    """Join a completed response, independent receipt and local file to a prior request.

    The host supplies the file separately. A response cannot supply a path or
    select a project. Replaying the same input repairs a partial publication.
    """
    require(isinstance(source, Path) and type(completion) is dict and type(archive) is dict
            and completion.get("kind") == "completion" and archive.get("kind") == "archive", "input")
    check_path(source)
    root, submission = _context()
    with _locked(root, submission):
        variant, observed = _observation(root, completion, submission)
        other, manifest = _observation(root, archive, submission, staged=True)
        require(variant == other and all(manifest[k] == v for k, v in observed.items()), "output")
        provider = variant["provider"]
        bound = links.request(root, submission, variant)
        manual, destination = pilot_videos.paths(root, provider)
        require(not os.path.lexists(manual), "manual_conflict")
        if os.path.lexists(destination):
            require(fingerprint(destination) == {k: manifest[k] for k in ("bytes", "sha256")}, "conflict")
        # Pin the bytes with the output in the first recoverable event.
        events = (("archive", manifest), ("completion", observed))
        for phase, item in events:
            path = links.path(root, provider, phase)
            if os.path.lexists(path):
                require(links.digest(links.load(root, provider, phase)) == links.digest(item), "conflict")
        _archive_file(bound, manifest, source)
        for phase, item in events:
            _save(links.path(root, provider, phase), item)
    return _finish(root, submission, variant)


def main(args):
    os.umask(0o077)
    try:
        if args == ["--reconcile"]:
            root, submission = _context()
            result = []
            for variant in draft_pilot.build_pilot()["variants"]:
                try:
                    result.append(_finish(root, submission, variant))
                except Exception:
                    # A corrupt slot cannot prevent recovery of independent, pinned results.
                    result.append("unmatched")
            ok = "unmatched" not in result
        else:
            require(not args or args == ["--accept-file"], "input")
            raw = sys.stdin.buffer.read(65537)
            require(len(raw) <= 65536, "input")
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=pilot_snapshot._unique)
            if args:
                require(type(data) is dict and set(data) == {"completion", "archive", "file"}, "input")
                result = accept_file(data["completion"], data["archive"], Path(data["file"]))
            else:
                result = ingest(data)
            ok = True
    except Failure as exc:
        result, ok = str(exc), False
    except Exception:
        # No local paths, prompts, provider IDs, URL parameters or raw errors.
        result, ok = "unmatched", False
    print(json.dumps(dict(result=result, allowed=False, network=False)))
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
