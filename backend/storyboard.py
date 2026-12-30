"""Versioned, local shot blueprints. References never submit or approve a take."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend import db, library
from backend.cut_review import read_analysis
from backend.semantic import read_semantic
from backend.continuity import ReviewKey, current_findings

router = APIRouter(prefix="/api/library/{project}/{work}/clips/{clip}/storyboard")
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class Blueprint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    review_key: ReviewKey
    frame: int = Field(strict=True, ge=0, le=9223372036854775807)
    base_version: int = Field(strict=True, ge=0, lt=2147483647)
    intent: Note
    entry: Note
    exit: Note
    camera: Note
    lighting: Note
    continuity: Note
    take_id: library.Slug | None = None
    take_key: ReviewKey | None = None

    @model_validator(mode="after")
    def check_notes(self):
        if (self.take_id is None) != (self.take_key is None):
            raise ValueError("A selected take requires its original key.")
        notes = (self.intent, self.entry, self.exit, self.camera, self.lighting, self.continuity)
        if (not any(notes) and self.take_id is None) or any("\x00" in s for s in notes):
            raise ValueError("Provide notes or a reference take.")
        return self


def _scope(project, work, clip, key):
    root, projects = library.snapshot()
    try:
        version = library.select(library.select(projects, project).works, work)
        edit = library.select(version.clips, clip)
    except HTTPException:
        raise HTTPException(409, "The local edit is no longer available.") from None
    return root, *bind(root, project, version, edit, key)


def bind(root, project, version, edit, key):
    if len(edit.markers) < 2 or library.review_key(project, version, edit) != key:
        raise HTTPException(409, "The local edit has changed.")
    try:
        library.verified_media(root, edit.source)
    except HTTPException:
        raise HTTPException(409, "The local edit is no longer available.") from None
    takes = {item.id: item for item in version.clips if item.group == "take" and item.id != edit.id}

    def reference(take_id):
        take = takes.get(take_id)
        if take is None:
            return None, None
        try:
            library.verified_media(root, take.source)
        except HTTPException:
            return None, None
        return library.take_pin(take), library.reference_key(project, version, take)

    return edit, reference


def _public(row, pin, key):
    data = row["payload"].copy()
    missing = row["take_pin"] != pin
    if missing:
        data["take_id"] = None
    return dict(data, request_id=row["request_id"], review_key=row["review_key"], frame=row["frame"],
                base_version=row["version"] - 1, version=row["version"], created_at=row["created_at"],
                take_key=None if missing else key, take_available=data["take_id"] is not None,
                take_missing=missing, allowed=False)


_SCOPE = "project_id=%s AND work_id=%s AND clip_id=%s AND review_key=%s"

# Reading pointers only. Never infer panel activation from a library work.
NOTE_RULES = dict(intent=["6.1"], entry=["1.3"], exit=["1.3"], camera=["7.1", "7.3"],
                  lighting=["8.1"], continuity=["1.1", "1.9"])
GUIDANCE = dict(**NOTE_RULES, timing=["1.2", "3.5"], handoff=["1.9", "11.2"],
                reference=["12.1", "14.1"], review=["16.3", "16.4"])


@router.get("/preflight")
def preflight(project: str, work: str, clip: str, session: library.Session, review_key: ReviewKey):
    """Inventory evidence in the current marked edit, without grading its content."""
    scope = (project, work, clip, review_key)
    root, edit, reference = _scope(*scope)
    with db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return read_checks(conn, scope, edit, reference, root)


def read_checks(conn, scope, edit, reference, root):
    """Share one check implementation across the player and production report."""
    rows = conn.execute(f"""SELECT DISTINCT ON (frame) frame, version, payload, take_pin
        FROM storyboard_versions WHERE {_SCOPE} ORDER BY frame, version DESC""", scope)
    latest = {row["frame"]: row for row in rows}
    archives = {r["frame"]: r["archive"] for r in conn.execute(f"""
        SELECT frame, payload->'archive' AS archive FROM storyboard_versions
        WHERE {_SCOPE} AND version=1 AND payload ? 'archive'""", scope)}
    findings = current_findings(conn, scope)

    # Report a cut once, on the incoming side. No finding is not a review.
    counts = {}
    for event in findings:
        totals = counts.setdefault(event["cut_frame"], dict(open=0, blockers=0, rechecked=0))
        totals[event["status"]] += 1
        if event["status"] == "open" and event["severity"] == "blocker":
            totals["blockers"] += 1

    pins = {}
    starts = [m.frame for m in edit.markers]
    shots = []
    for marker, stop in zip(edit.markers, starts[1:] + [edit.frames], strict=True):
        start = marker.frame
        row = latest.get(start, {})
        notes = row.get("payload", {})
        missing = [field for field in NOTE_RULES if not notes.get(field, "").strip()]
        take = notes.get("take_id")
        state = "none"
        if take is not None:
            if take not in pins:
                pins[take] = reference(take)[0]
            state = "verified" if pins[take] and pins[take] == row["take_pin"] else "changed"
        incoming = None
        if shots:
            gaps = []
            if "exit" in shots[-1]["missing"]:
                gaps.append("previous_exit")
            if "entry" in missing:
                gaps.append("entry")
            incoming = dict(frame=start, missing=gaps,
                            **counts.get(start, dict(open=0, blockers=0, rechecked=0)))
        shots.append(dict(title=marker.title.model_dump(), frame=start, end_exclusive=stop, version=row.get("version", 0),
                          missing=missing, reference=state, incoming=incoming))
        if start in archives:
            origin = archives[start]
            # Expose structured review targets, never history text or the private evidence list.
            shots[-1]["after_cut"] = dict(
                source_version=1, review_items=len(origin["review"]), topics=origin["topics"],
                candidates=len(origin["candidates"]), feedback_checks=len(origin["feedback"]),
                signals=origin["signals"])
    return dict(review_key=scope[3], basis="marker_ranges", unmarked_frames=starts[0], shots=shots, guidance=GUIDANCE,
                semantic=read_semantic(root, scope[3], edit),
                analysis=read_analysis(root, scope, edit, reference),
                edition=db.EDITION, panel="unchecked", allowed=False)


@router.get("")
def history(project: str, work: str, clip: str, session: library.Session, review_key: ReviewKey):
    scope = (project, work, clip, review_key)
    root, edit, reference = _scope(*scope)
    with db.connect() as conn:
        rows = conn.execute(f"""SELECT * FROM storyboard_versions WHERE {_SCOPE}
            ORDER BY created_at DESC, version DESC, request_id""", scope).fetchall()
    # Verify once per referenced take even when it appears in many versions.
    pins = {key: reference(key) for key in {r["payload"]["take_id"] for r in rows}}
    return dict(items=[_public(row, *pins[row["payload"]["take_id"]]) for row in rows], allowed=False,
                semantic=read_semantic(root, scope[3], edit, private=True),
                analysis=read_analysis(root, scope, edit, reference, private=True))


@router.post("")
def save(project: str, work: str, clip: str, session: library.Session, body: Blueprint):
    scope = (project, work, clip, body.review_key)
    _, edit, reference = _scope(*scope)
    if not any(marker.frame == body.frame for marker in edit.markers):
        raise HTTPException(422, "Select a marked shot.")
    pin, take_key = reference(body.take_id)
    if body.take_key != take_key:
        raise HTTPException(409, "Reference take unavailable or changed.")
    payload = body.model_dump(exclude={"request_id", "review_key", "frame", "base_version", "take_key"})
    with db.connect() as conn:
        row, _ = insert(conn, scope, body, payload, pin)
    return _public(row, pin, take_key)


def insert(conn, scope, body, payload, pin):
    key = (*scope, body.frame)
    version = body.base_version + 1
    # The per-shot unique constraint arbitrates simultaneous edits. A retry
    # must match the original request even when a newer version now exists.
    inserted = conn.execute(f"""INSERT INTO storyboard_versions
        (project_id, work_id, clip_id, review_key, frame, version, request_id, payload, take_pin)
        SELECT %s,%s,%s,%s,%s,%s,%s,%s,%s
        WHERE (SELECT coalesce(max(version),0) FROM storyboard_versions
               WHERE {_SCOPE} AND frame=%s)=%s ON CONFLICT DO NOTHING""",
        (*key, version, body.request_id, Jsonb(payload), Jsonb(pin) if pin else None, *key, body.base_version)).rowcount
    row = conn.execute(f"""SELECT * FROM storyboard_versions WHERE {_SCOPE}
        AND frame=%s AND version=%s AND request_id=%s""", (*key, version, body.request_id)).fetchone()
    if not row or row["payload"] != payload or row["take_pin"] != pin:
        raise HTTPException(409, "The shot or reference has changed. Reload the storyboard.")
    return row, bool(inserted)
