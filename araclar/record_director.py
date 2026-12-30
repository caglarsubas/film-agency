"""Record explicit editorial acceptances on this host. Never authorize production."""

import argparse
import os
from pathlib import Path
import time

from araclar.collect_results import _directory, _lock, _save
from araclar.director_frames import _check
from araclar.draft_archive import Failure
from backend import collected, director


def record(root, keys):
    if not keys or len(keys) != len(set(keys)):
        raise ValueError("Specify each accepted comparison once")
    view = root / "collected/view"
    _directory(view)
    with _lock(root):
        board = director.board_at(view)
        cases = {c.key: c for c in board.cases}
        if set(keys) - cases.keys():
            raise ValueError("Unknown or replaced comparison")
        path = view / "collection.json"
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError
        raw = path.read_bytes()
        entries = {item.id: item for item in collected.Index.model_validate_json(raw).items}
        ledger = director.ledger(view)
        existing = {d.key: d for d in ledger.decisions}
        stamp = int(time.time())
        added = []
        sources = {}
        for key in keys:
            case = cases[key]
            for (_, entry, source, _), image in zip(case.resolve(entries), case.images, strict=True):
                for media in (entry.source, source, image.source()):
                    folder, name = media.path.split("/")
                    if folder not in ("collected", "incoming"):
                        raise ValueError
                    file = (view if folder == "collected" else root / "drafts/media") / name
                    if sources.setdefault(file, media) != media:
                        raise ValueError
            decision = director.Acceptance(
                key=key, id=case.id, project=case.project, recommendation=case.recommendation,
                status="accepted", recorded_at=existing[key].recorded_at if key in existing else stamp,
            )
            if key not in existing:
                added.append(decision)
            elif existing[key] != decision:
                raise ValueError("Different decision for this comparison")
        for file, media in sources.items():
            _check(file, media)
        if added:
            new = director.Ledger(version=1, decisions=ledger.decisions + added)
            if (len(new.model_dump_json().encode()) > 16_000_000 or path.read_bytes() != raw
                    or director.board_at(view) != board or director.ledger(view) != ledger):
                raise ValueError("Review changed")
            _save(view / "director-decisions.json", new, replace=True)
        return len(added)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(os.getenv("FILM_DATA_DIR", "~/FilmAgencyData")).expanduser())
    parser.add_argument("--accept", nargs="+", required=True, metavar="CASE_KEY")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        count = record(args.root.resolve(strict=True), args.accept)
    except (ValueError, OSError, RuntimeError, Failure):
        print("Could not verify these comparisons.")
        return 2
    print(f"Editorial decisions recorded: {count}. Production remains locked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
