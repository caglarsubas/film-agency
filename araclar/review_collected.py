"""Recheck local archive frames and refine hold intervals without changing a decision."""
import argparse
from dataclasses import asdict
from functools import partial
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

from araclar.collect_results import _path
from backend.after_cut import scan
from backend.collected import Index
from backend.hold_review import review_holds


def inspect(root, entry):
    path = _path(root, entry)
    if entry.damaged or path.is_symlink() or path.resolve() != path:
        raise ValueError
    clip = SimpleNamespace(frames=entry.frames, fps=entry.fps, markers=[], source=entry.source)
    # Both passes check the pinned bytes and exact number of source frames.
    signals = scan(path, clip)
    holds = scan(path, clip, observer=partial(review_holds, signals=signals)) if any(
        s.kind == "hold" for s in signals) else []
    return dict(id=entry.id, frames=entry.frames, signals=[s.model_dump() for s in signals],
                holds=[asdict(h) for h in holds])


def review(root, item_id=None, *, continuity=False, plan=None):
    root = root.resolve(strict=True)
    path = root / "collected/view/collection.json"
    if not path.is_file() or path.resolve() != path or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError
    index = Index.model_validate_json(path.read_bytes())
    if item_id is not None:
        item, = [e for e in index.items if e.id == item_id]
        selected = [item]
    else:
        selected = [e for e in index.items if e.resolution and e.resolution.match_note]
    if plan is not None and (not item_id or not continuity):
        raise ValueError("A plan applies to one result")
    if continuity:
        from araclar import continuity_pass

        return [continuity_pass.inspect(root, entry, plan) for entry in selected]
    return [inspect(root, entry) for entry in selected]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(os.getenv("FILM_DATA_DIR", "~/FilmAgencyData")).expanduser())
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--notes", action="store_true", help="Scan all sources with review notes")
    group.add_argument("--id", help="One local Studio result ID")
    parser.add_argument("--continuity", action="store_true", help="Local motion checks with optional subject marks")
    parser.add_argument("--plan", type=Path, help="Private JSON marks for one result")
    args = parser.parse_args()
    try:
        plan = None
        if args.plan is not None:
            from araclar.continuity_pass import Plan

            if (not args.id or not args.continuity or args.plan.is_symlink() or not args.plan.is_file()
                    or args.plan.stat().st_size > 65536):
                raise ValueError
            plan = Plan.model_validate_json(args.plan.read_bytes())
        items = review(args.root, args.id, continuity=args.continuity, plan=plan)
    except (OSError, ValueError, RuntimeError, ImportError, subprocess.SubprocessError):
        print('{"error":"review_unavailable"}')
        return 2
    print(json.dumps(dict(allowed=False, items=items), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
