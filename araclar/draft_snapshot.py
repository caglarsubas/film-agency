"""Create or independently verify a private, same-volume draft recovery copy."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from araclar.draft_archive import CODE, Failure, fingerprint, require
from backend.inbox import _receipt


def _directory(path):
    require(path.is_absolute() and path.is_dir() and path.resolve(strict=True) == path
            and not path.is_relative_to(CODE) and path not in (Path("/"), Path.home()), "directory")


def _pairs(root, *, snapshot=False):
    _directory(root)
    if snapshot:
        require({p.name for p in root.iterdir()} == {"media", "receipts", "snapshot.json"}, "layout")
    else:
        index = root / "existing.json"
        require(not index.is_symlink() and (not index.exists() or (
            index.is_file() and index.stat().st_size <= 4096 and json.loads(index.read_bytes()) == {})), "external")
    paths = {}
    for name, extension in (("receipts", ".json"), ("media", ".mp4")):
        folder = root / name
        _directory(folder)
        paths[name] = {}
        for path in folder.iterdir():
            require(not path.is_symlink() and path.is_file(), "file")
            if not snapshot and (path.name == ".DS_Store" or (name == "receipts" and path.name == "last-check")):
                continue
            require(path.suffix == extension, "layout")
            paths[name][path.stem] = path
    require(paths["receipts"] and paths["receipts"].keys() == paths["media"].keys(), "incomplete")
    return [(file, paths["media"][key]) for key, file in sorted(paths["receipts"].items())]


def _audit(pairs):
    # The ordered receipt digest covers every job ID, media digest and metadata
    # field. Removing both sides of a pair must fail even if all others match.
    digest = sha256()
    total = 0
    for file, video in pairs:
        row = _receipt(file)
        data = file.read_bytes()
        require(len(json.loads(data, object_pairs_hook=list)) == len(row.model_fields_set), "receipt")
        require(fingerprint(video) == {"bytes": row.bytes, "sha256": row.sha256}, "mismatch")
        digest.update(sha256(data).digest())
        total += row.bytes
    return dict(version=1, count=len(pairs), bytes=total, sha256=digest.hexdigest())


def _copy(source, target):
    # APFS clones are copy-on-write, unlike hard links. The private destination
    # is new and the fallback opens it exclusively on filesystems without clones.
    if sys.platform == "darwin":
        proc = subprocess.run(["/bin/cp", "-c", "-n", "-P", "-X", source, target],
                              capture_output=True, timeout=120)
        if proc.returncode:
            require(not target.exists(), "copy")
    if not target.exists():
        with source.open("rb") as original, target.open("xb") as copy:
            shutil.copyfileobj(original, copy)
    require(not target.is_symlink() and target.is_file() and target.stat().st_nlink == 1
            and not target.samefile(source), "copy")
    target.chmod(0o600)


def verify(root):
    pairs = _pairs(root, snapshot=True)
    marker = root / "snapshot.json"
    require(not marker.is_symlink() and marker.is_file() and marker.stat().st_size <= 1024, "marker")
    info = _audit(pairs)
    require(json.loads(marker.read_bytes()) == info, "changed")
    return dict(status="verified", count=info["count"], bytes=info["bytes"])


def create(root, output):
    _directory(root)
    _directory(output.parent)
    require(output.parent == root.parent / "backups" and not output.is_relative_to(root)
            and root.stat().st_dev == output.parent.stat().st_dev
            and not output.is_symlink() and not output.exists(), "destination")
    pairs = _pairs(root)
    info = _audit(pairs)
    output.mkdir(mode=0o700)
    original = output.lstat()
    try:
        for folder in ("receipts", "media"):
            (output / folder).mkdir(mode=0o700)
        for receipt, video in pairs:
            for path in (receipt, video):
                _copy(path, output / path.parent.name / path.name)
        require(_audit(_pairs(root)) == info, "source_changed")
        with (output / "snapshot.json").open("x", encoding="utf-8") as fp:
            os.fchmod(fp.fileno(), 0o600)
            json.dump(info, fp)
            fp.flush()
            os.fsync(fp.fileno())
        return {**verify(output), "status": "created"}
    except BaseException:
        if os.path.samestat(original, output.lstat()):
            shutil.rmtree(output)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--root", type=Path)
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        require(bool(args.root) == bool(args.output), "arguments")
        result = verify(args.verify) if args.verify else create(args.root, args.output)
    except Failure as error:
        result = dict(status="failed", error=str(error))
    except (Exception, KeyboardInterrupt):
        result = dict(status="failed", error="input_or_copy")
    print(json.dumps(result))
    return int(result["status"] == "failed")


if __name__ == "__main__":
    raise SystemExit(main())
