"""Copy an existing local MP4 to a provider slot. No remote I/O or queue."""
import argparse
import getpass
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import warnings

from araclar.draft_archive import CODE, Failure, fingerprint, probe, publish, require, temporary
from backend.library import ArchivedTake, Catalog, TakeLabels


def _work(root, fields):
    require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir()
            and not root.is_relative_to(CODE) and root not in (Path("/"), Path.home()), "root")
    file = root / "catalog.json"
    require(not file.is_symlink() and file.is_file() and file.stat().st_size <= 8 * 1024**2, "catalog")
    catalog = Catalog.model_validate_json(file.read_bytes())
    TakeLabels.model_validate(fields)
    work = next((w for p in catalog.projects if p.id == fields["project"] for w in p.works
                 if w.id == fields["work"] and w.revision == fields["revision"]), None)
    require(work is not None, "scope")
    return work


def _source(source):
    require(source.is_absolute() and source.suffix.lower() == ".mp4"
            and source.is_file() and source.resolve(strict=True) == source, "source")
    return source


def register(root, source, fields):
    _source(source)
    work = _work(root, fields)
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


def _unique(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "input")
    return fields


def _interactive(root):
    require(sys.stdin.isatty(), "terminal_required")
    # Never allow getpass to fall back to echoing the operator's input.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        raw = getpass.getpass("1/2 Paste Pictal JSON (hidden) / Pictal JSON’unu yapıştır (gizli): ")
        fields = json.loads(raw, object_pairs_hook=_unique)
        _work(root, fields)
        raw = getpass.getpass("2/2 Drag or paste MP4 path (hidden) / MP4 yolunu sürükle veya yapıştır (gizli): ").strip()
    # Keep ordinary unquoted spaces and apostrophes literal. Parse Finder's
    # quoted or backslash-escaped paths without executing or expanding anything.
    if raw.startswith(("'", '"')) or "\\" in raw:
        parts = shlex.split(raw, comments=False, posix=True)
        require(len(parts) == 1, "source")
        raw = parts[0]
    require(not raw.startswith("//"), "source")
    return _source(Path(raw)), fields


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.home() / "FilmAgencyData/library")
    parser.add_argument("--interactive", action="store_true",
                        help="Enter two hidden values / İki değeri gizli gir")
    args = parser.parse_args()
    try:
        if args.interactive:
            source, data = _interactive(args.root)
        else:
            data = json.load(sys.stdin)
            source = Path(data.pop("file"))
        result = register(args.root, source, data)
    except (KeyboardInterrupt, EOFError):
        result = "cancelled"
    except getpass.GetPassWarning:
        result = "terminal_required"
    except Failure as error:
        result = str(error)
    except Exception:
        result = "input_or_media_error"
    print(json.dumps({"result": result}))
    success = result in ("archived", "verified")
    if args.interactive:
        if success:
            print("Ready. Choose Refresh and link in Studio. / Hazır. Stüdyo’da Yenile ve bağla’yı seçin.", file=sys.stderr)
        elif result == "terminal_required":
            print("Use an interactive terminal. / Etkileşimli terminal kullan.", file=sys.stderr)
        else:
            print("Import stopped. Check both inputs. / İçe aktarma durdu. İki girdiyi de kontrol et.", file=sys.stderr)
    return int(not success)


if __name__ == "__main__":
    raise SystemExit(main())
