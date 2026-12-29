"""Copy an existing local MP4 to a provider slot. No remote I/O or queue."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

from araclar.draft_archive import CODE, Failure, fingerprint, probe, publish, require, temporary
from backend.library import ArchivedTake, Catalog


def register(root, source, fields):
    require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir()
            and not root.is_relative_to(CODE) and root not in (Path("/"), Path.home()), "root")
    require(source.is_absolute() and source.resolve(strict=True) == source
            and source.is_file() and source.suffix.lower() == ".mp4", "source")
    file = root / "catalog.json"
    require(not file.is_symlink() and file.is_file() and file.stat().st_size <= 8 * 1024**2, "catalog")
    catalog = Catalog.model_validate_json(file.read_bytes())
    require(isinstance(fields, dict) and set(fields) == {
        "project", "work", "revision", "plan", "take", "provider", "model"
    }, "input")
    work = next((w for p in catalog.projects if p.id == fields["project"] for w in p.works
                 if w.id == fields["work"] and w.revision == fields["revision"]), None)
    require(work is not None, "scope")
    directory = root / "takes"
    require(not directory.is_symlink(), "directory")
    directory.mkdir(mode=0o700, exist_ok=True)
    require(directory.is_dir() and directory.stat().st_uid == os.getuid(), "directory")
    identity = fingerprint(source)
    with temporary(directory) as staging:
        shutil.copyfile(source, staging)
        require(fingerprint(staging) == identity, "changed")
        info = ArchivedTake(**fields, size=identity["bytes"], sha256=identity["sha256"], **probe(staging))
        clip = info.clip()
        require(all(c.id != clip.id for c in work.clips), "conflict")
        record = directory / f"{info.key}.json"
        video = root / clip.source.path
        require(not record.is_symlink() and not video.is_symlink(), "conflict")
        if record.exists():
            require(record.is_file() and record.stat().st_size <= 4096
                    and ArchivedTake.model_validate_json(record.read_bytes()) == info, "conflict")
        if video.exists():
            require(fingerprint(video) == identity, "conflict")
            if record.exists():
                return "verified"
        else:
            with staging.open("rb") as fp:
                os.fsync(fp.fileno())
            publish(staging, video)
        if not record.exists():
            with temporary(directory) as receipt:
                with receipt.open("w") as fp:
                    fp.write(info.model_dump_json())
                    fp.flush()
                    os.fsync(fp.fileno())
                publish(receipt, record)
    return "archived"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.home() / "FilmAgencyData/library")
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        source = Path(data.pop("file"))
        result = register(args.root, source, data)
    except Failure as error:
        result = str(error)
    except Exception:
        result = "input_or_media_error"
    print(json.dumps({"result": result}))
    return int(result not in ("archived", "verified"))


if __name__ == "__main__":
    raise SystemExit(main())
