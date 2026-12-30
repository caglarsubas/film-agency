"""Atomic first-version import from a private, edit-pinned local manifest."""
import argparse
import json
import sys
from typing import Annotated, Literal

from fastapi import HTTPException
from psycopg import Error
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend import db, library, storyboard
from backend.after_cut import Signal, topics_for
from backend.continuity import ReviewKey

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]+$")]


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    take_id: library.Slug
    take_key: ReviewKey
    purpose: Literal["picture", "voice"] = "picture"


class Archive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence: list[Label] = Field(min_length=1, max_length=24)
    feedback: list[Label] = Field(max_length=24)
    review: list[Label] = Field(max_length=24)
    candidates: list[Candidate] = Field(max_length=12)
    # null means no measurement, [] means measured with no signals.
    signals: list[Signal] | None = Field(max_length=500)



class Initial(storyboard.Blueprint):
    project: library.Slug
    work: library.Slug
    clip: library.Slug
    end_exclusive: int = Field(strict=True, gt=0)
    archive: Archive

    @model_validator(mode="after")
    def only_new(self):
        candidates = [item.take_id for item in self.archive.candidates]
        if (self.base_version != 0 or self.take_id in candidates or len(set(candidates)) != len(candidates)
                or (candidates and not self.archive.review)):
            raise ValueError("Check first version and review candidates.")
        return self


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[Initial] = Field(min_length=1, max_length=5000)


def ingest(manifest: Manifest, *, apply=False):
    root, projects = library.snapshot()
    scopes = {}
    seen = set()
    created = 0
    # Dry runs exercise identical media, version, unique-key and transaction checks.
    with db.connect() as conn, conn.transaction(force_rollback=not apply):
        for item in manifest.rows:
            scope = (item.project, item.work, item.clip, item.review_key)
            if scope not in scopes:
                work = library.select(library.select(projects, item.project).works, item.work)
                clip = library.select(work.clips, item.clip)
                _, resolve = storyboard.bind(root, item.project, work, clip, item.review_key)
                starts = [m.frame for m in clip.markers]
                scopes[scope] = (dict(zip(starts, starts[1:]+[clip.frames], strict=True)), resolve, clip.frames)
            stops, resolve, frames = scopes[scope]
            if (scope, item.frame) in seen or stops.get(item.frame) != item.end_exclusive:
                raise ValueError("Duplicate or changed range.")
            seen.add((scope, item.frame))
            for event in item.archive.signals or ():
                if not (item.frame <= event.frame < item.end_exclusive and event.frame <= event.through < frames):
                    raise ValueError("Unexpected measurement range.")
            for candidate in item.archive.candidates:
                if resolve(candidate.take_id)[1] != candidate.take_key:
                    raise ValueError("Invalid candidate.")
            pin, key = resolve(item.take_id)
            if key != item.take_key:
                raise ValueError("Invalid reference.")
            payload = {name: getattr(item, name) for name in storyboard.NOTE_RULES}
            archive = item.archive.model_dump()
            archive["topics"] = topics_for(item.archive.feedback)
            payload.update(take_id=item.take_id, archive=archive)
            # The same scoped immutable insert also arbitrates concurrent UI saves.
            _, inserted = storyboard.insert(conn, scope, item, payload, pin)
            created += int(inserted)
    return dict(applied=apply, rows=len(seen), new=created, repeated=len(seen)-created, allowed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(32 * 1024 * 1024 + 1)
        if len(raw) > 32 * 1024 * 1024:
            raise ValueError()
        print(json.dumps(ingest(Manifest.model_validate_json(raw), apply=args.apply)))
    except (ValueError, HTTPException, Error, OSError):
        # Never echo a private manifest, validation input, DB error or path.
        sys.exit("Import not confirmed. Recheck the manifest, scope and versions before retrying.")


if __name__ == "__main__":
    main()
