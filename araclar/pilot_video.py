"""Attach one existing MP4 to a manually selected pilot slot on this Mac."""
import argparse
import fcntl
import getpass
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import warnings

from araclar.draft_archive import Failure, fingerprint, probe, publish, require, temporary
from araclar.take_archive import _source, _unique
from backend import db, draft_pilot, pilot_snapshot, pilot_videos, result_links


def register(provider, source, *, evidence=None):
    require(os.getenv("PICTAL_PILOT_SNAPSHOT") != "1", "host_only")
    pilot = draft_pilot.build_pilot()
    variant = next((v for v in pilot["variants"] if v["provider"] == provider), None)
    require(variant is not None, "provider")
    _source(source)
    folder = db.data_root() / "pilot"
    require(folder.resolve(strict=True) == folder, "directory")
    submission = pilot_snapshot.report()
    require(submission["state"] == "available", "submission")
    (folder / "videos").mkdir(mode=0o700, exist_ok=True)
    root = pilot_videos.storage()
    receipt, video = pilot_videos.paths(root, provider, linked=evidence is not None)
    other_receipt, _ = pilot_videos.paths(root, provider, linked=evidence is None)
    identity = fingerprint(source)
    if evidence is not None:
        require(all(evidence[k] == v for k, v in identity.items()), "mismatch")
    with temporary(root) as staging:
        shutil.copyfile(source, staging)
        require(fingerprint(staging) == identity, "changed")
        try:
            media = pilot_videos.Media(size=identity["bytes"], sha256=identity["sha256"], **probe(staging))
        except ValueError:
            raise Failure("format") from None
        row = pilot_videos.record(pilot, submission, variant, media, evidence=evidence)
        # Serialize manual imports, including attempts to reuse identical bytes
        # across providers. A private copy is published first, its manifest last.
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            require(os.path.samestat(root.lstat(), os.fstat(fd)) and pilot_snapshot.report() == submission, "changed")
            require(not os.path.lexists(other_receipt), "conflict")
            if evidence is not None:
                require(result_links.evidence(root, submission, variant) == evidence, "changed")
            else:
                require(not os.path.lexists(result_links.path(root, provider, "request")), "conflict")
            for item in pilot["variants"]:
                alternate = item["provider"]
                if alternate == provider:
                    continue
                # An automated import reserves its bytes before the gallery copy
                # exists. A manual import must leave that slot recoverable.
                if evidence is None and os.path.lexists(result_links.path(root, alternate, "archive")):
                    require(result_links.load(root, alternate, "archive")["sha256"] != identity["sha256"], "duplicate")
                _, other = pilot_videos.paths(root, alternate)
                if os.path.lexists(other):
                    require(fingerprint(other) != identity, "duplicate")
            if os.path.lexists(receipt):
                require(draft_pilot.request_bytes(pilot_snapshot._read(receipt)) == draft_pilot.request_bytes(row),
                        "conflict")
            if os.path.lexists(video):
                require(fingerprint(video) == identity and not video.stat().st_mode & 0o077, "conflict")
                if receipt.exists():
                    return "verified"
            else:
                with staging.open("rb") as stream:
                    os.fsync(stream.fileno())
                publish(staging, video)
            if not receipt.exists():
                with temporary(root) as record:
                    with record.open("wb") as stream:
                        stream.write(draft_pilot.request_bytes(row))
                        stream.flush()
                        os.fsync(stream.fileno())
                    publish(record, receipt)
        finally:
            os.close(fd)
    return "archived"


def _input(interactive):
    if interactive:
        require(sys.stdin.isatty(), "terminal_required")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            path = getpass.getpass("Local MP4 path (hidden) / Yerel MP4 yolu (gizli): ").strip()
        if path.startswith(("'", '"')) or "\\" in path:
            path, = shlex.split(path, comments=False, posix=True)
    else:
        data = json.load(sys.stdin, object_pairs_hook=_unique)
        require(isinstance(data, dict) and set(data) == {"file"}, "input")
        path = data["file"]
    require(isinstance(path, str) and not path.startswith("//"), "input")
    return Path(path)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--provider", required=True, choices=[row[0] for row in draft_pilot.TARGETS])
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()
    try:
        result = register(args.provider, _input(args.interactive))
    except (KeyboardInterrupt, EOFError):
        result = "cancelled"
    except getpass.GetPassWarning:
        result = "terminal_required"
    except Failure as exc:
        result = str(exc)
    except Exception:
        result = "input_or_media_error"
    print(json.dumps({"result": result}))
    return int(result not in ("archived", "verified"))


if __name__ == "__main__":
    raise SystemExit(main())
