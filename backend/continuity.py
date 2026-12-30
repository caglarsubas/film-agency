"""Local observations at marked cuts. Rechecking never grants approval."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend import db, library

router = APIRouter(prefix="/api/library/{project}/{work}/clips/{clip}/continuity")
ReviewKey = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    review_key: ReviewKey


class Finding(Change):
    cut_frame: int = Field(strict=True, ge=1, le=9223372036854775807)
    severity: Literal["blocker", "major", "minor", "note"]
    owner: str = Field(min_length=1, max_length=80)
    observation: str = Field(min_length=1, max_length=1000)

    @field_validator("owner", "observation", mode="before")
    @classmethod
    def clean(cls, value):
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError("Invalid text.")
        value.encode("utf-8")
        return value.strip()


class Recheck(Change):
    last_event_id: UUID
    status: Literal["rechecked", "open"]


def _verified(project, work, clip, key):
    root, projects = library.snapshot()
    version = library.select(library.select(projects, project).works, work)
    media = library.select(version.clips, clip)
    if len(media.markers) < 2 or key != library.review_key(project, version, media):
        raise HTTPException(409, "The local cut has changed.")
    try:
        library.verified_media(root, media.source)
    except HTTPException:
        raise HTTPException(409, "Local media unavailable or changed.") from None
    return media


# Each event has at most one successor. Looking up the tip by reference also
# handles concurrent requests and clock adjustments without sorting by time.
_RESULT = """SELECT f.request_id, f.cut_frame, f.severity, f.owner, f.observation, f.created_at,
                    e.status, e.request_id AS last_event_id, e.created_at AS updated_at
             FROM continuity_events f JOIN continuity_events e ON e.finding_id=f.request_id
             WHERE f.previous_id IS NULL AND f.project_id=%s AND f.work_id=%s
             AND f.clip_id=%s AND f.review_key=%s"""


def current_findings(conn, scope):
    return conn.execute(_RESULT + """
            AND NOT EXISTS (SELECT 1 FROM continuity_events n WHERE n.previous_id=e.request_id)
            ORDER BY f.cut_frame, f.created_at DESC, f.request_id""", scope).fetchall()


@router.get("")
def history(project: str, work: str, clip: str, session: library.Session, review_key: ReviewKey):
    _verified(project, work, clip, review_key)
    with db.connect() as conn:
        rows = current_findings(conn, (project, work, clip, review_key))
    return dict(items=rows, allowed=False)


@router.post("")
def observe(project: str, work: str, clip: str, session: library.Session, body: Finding):
    scope = (project, work, clip, body.review_key)
    media = _verified(*scope)
    if not any(m.frame == body.cut_frame for m in media.markers[1:]):
        raise HTTPException(422, "Select the first frame of a marked cut.")
    with db.connect() as conn:
        conn.execute("""INSERT INTO continuity_events
            (project_id, work_id, clip_id, review_key, request_id, finding_id,
             cut_frame, severity, owner, observation, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'open') ON CONFLICT DO NOTHING""",
            (*scope, body.request_id, body.request_id, body.cut_frame, body.severity, body.owner, body.observation))
        row = conn.execute(_RESULT + " AND e.request_id=%s AND e.previous_id IS NULL",
                           (*scope, body.request_id)).fetchone()
        if not row or any(row[k] != v for k, v in body.model_dump(exclude={"review_key"}).items()):
            raise HTTPException(409, "Request already used for another observation.")
    return dict(row, allowed=False)


@router.post("/{finding_id}/status")
def recheck(project: str, work: str, clip: str, finding_id: UUID, session: library.Session, body: Recheck):
    scope = (project, work, clip, body.review_key)
    _verified(*scope)
    if body.request_id in (body.last_event_id, finding_id):
        raise HTTPException(409, "Use a new event identifier.")
    with db.connect() as conn:
        # The unique predecessor constraint serializes competing rechecks.
        conn.execute("""INSERT INTO continuity_events (request_id, finding_id, previous_id, status)
            SELECT %s, f.request_id, e.request_id, %s
            FROM continuity_events f JOIN continuity_events e ON e.finding_id=f.request_id
            WHERE f.project_id=%s AND f.work_id=%s AND f.clip_id=%s AND f.review_key=%s
            AND f.request_id=%s AND e.request_id=%s AND e.status<>%s ON CONFLICT DO NOTHING""",
            (body.request_id, body.status, *scope, finding_id, body.last_event_id, body.status))
        # Return the exact event on a retry, even after another review.
        row = conn.execute(_RESULT + """ AND f.request_id=%s AND e.request_id=%s
                           AND e.previous_id=%s AND e.status=%s""",
                           (*scope, finding_id, body.request_id, body.last_event_id, body.status)).fetchone()
        if not row:
            raise HTTPException(409, "The observation has changed. Reload and check it again.")
    return dict(row, allowed=False)
