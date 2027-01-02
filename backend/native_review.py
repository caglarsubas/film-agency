"""Fictional pilot review. Studio can prepare or cancel. Only the local Mac worker can claim subscription work."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import sys
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, UUID4, field_validator

from backend import db, desktop
from backend.pilot_mapping import PLAN

router = APIRouter(prefix="/api/v1/desktop/review")
Slug = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._:-]{1,128}$")]
Focus = Literal["framing", "continuity", "motion"]
SAMPLES: dict[Focus, desktop.Correction] = {
    "framing": "show_shoes", "continuity": "right_hand", "motion": "ferry_direction",
}
CheckedAt = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Item(Strict):
    request_id: UUID4


class Prepare(Item):
    context_id: str = Field(pattern="^[0-9a-f]{64}$")
    revision: Literal["v2", "v3"]
    base_version: int = Field(strict=True, ge=0, le=5)
    model: Slug
    focus: Focus
    catalog_checked_at: CheckedAt


class Model(Strict):
    slug: Slug
    display_name: str = Field(min_length=1, max_length=160)

    @field_validator("display_name")
    @classmethod
    def printable(cls, value):
        if not value.isprintable() or value != value.strip() or any(c in value for c in "<>@/\\"):
            raise ValueError()
        return value


class Catalog(Strict):
    catalog_checked_at: CheckedAt
    models: list[Model] = Field(min_length=1, max_length=100)
    weekly_limit_pct: int = Field(strict=True, ge=10, le=10)

    @field_validator("catalog_checked_at")
    @classmethod
    def timestamp(cls, value):
        if datetime.fromisoformat(value) > datetime.now(timezone.utc):
            raise ValueError()
        return value

    @field_validator("models")
    @classmethod
    def unique(cls, rows):
        if len({m.slug for m in rows}) != len(rows):
            raise ValueError()
        return rows


class Sync(Catalog):
    op: Literal["sync"]


class Inspect(Item):
    op: Literal["inspect"]


class Claim(Item):
    op: Literal["claim"]
    source: Literal["simulation", "subscription"]


class Finish(Item):
    op: Literal["finish"]
    lease: UUID4
    correction: desktop.Correction | None


COMMAND = TypeAdapter(Annotated[Sync | Inspect | Claim | Finish, Field(discriminator="op")])


def _require(ok):
    if not ok:
        raise HTTPException(409, "Refresh this shot and its local review.")


def _active():
    return os.getenv("PICTAL_DESKTOP_PAUSED", "0") == "0"


def _state(conn, *, write=False):
    # The same work lock guards revision changes, desktop proposals and worker commands.
    context = desktop._scope(conn, write=write)
    cid = context["context_id"]
    version = conn.execute("""SELECT count(*) AS n, COALESCE(max(version),0) AS last
                            FROM desktop_proposals WHERE context_id=%s""", (cid,)).fetchone()
    _require(version["n"] == version["last"])
    row = conn.execute("SELECT catalog_checked_at,weekly_limit_pct,models FROM native_review_catalog").fetchone()
    catalog = None
    if row:
        try:
            catalog = Catalog.model_validate(row)
        except ValueError:
            raise HTTPException(409, "Invalid model catalog.") from None
    return dict(context_id=cid, revision=context["revision"], base_version=version["last"],
                catalog_checked_at=catalog.catalog_checked_at if catalog else None), catalog


def _view(conn, scope, catalog):
    current = conn.execute("""SELECT request_id,model,focus,status,correction,source FROM native_reviews
                            WHERE context_id=%s AND base_version=%s AND catalog_checked_at=%s
                            ORDER BY ordinal DESC LIMIT 1""",
                           (scope["context_id"], scope["base_version"], scope["catalog_checked_at"])).fetchone()
    return dict(context_id=scope["context_id"], revision=scope["revision"], proposal_version=scope["base_version"],
                catalog_checked_at=scope["catalog_checked_at"], latest=current,
                models=catalog.models if catalog else [], weekly_limit_pct=catalog.weekly_limit_pct if catalog else None,
                mode="offline" if catalog and _active() else "unavailable")


def _current(conn, scope, request_id):
    row = conn.execute("""SELECT request_id,context_id,revision,base_version,model,focus,catalog_checked_at,
                           status,lease_sha,correction FROM native_reviews WHERE request_id=%s""",
                       (request_id,)).fetchone()
    if row:
        _require(all(row[key] == value for key, value in scope.items()))
    return row


@router.get("")
def review(request: Request, session: desktop.Session):
    if (request.query_params or request.headers.get("content-length", "0") != "0"
            or "transfer-encoding" in request.headers):
        raise HTTPException(422, "No selectors permitted.")
    with db.connect() as conn:
        return _view(conn, *_state(conn))


@router.post("")
def prepare(request: Request, session: desktop.Session, body: Prepare):
    if request.query_params:
        raise HTTPException(422, "No selectors permitted.")
    with db.connect() as conn:
        scope, catalog = _state(conn, write=True)
        _require(_active() and catalog and body.model in {m.slug for m in catalog.models})
        _require(all(getattr(body, key) == value for key, value in scope.items()))
        old = _current(conn, scope, body.request_id)
        if old:
            _require(old["focus"] == body.focus and old["model"] == body.model)
        else:
            saved = conn.execute("""INSERT INTO native_reviews
                (request_id,project_id,work_id,attempt,revision,shot,context_id,base_version,catalog_checked_at,model,focus)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING request_id""",
                (body.request_id, *desktop.TARGET, int(body.revision[1:]), body.revision, PLAN, body.context_id,
                 body.base_version, scope["catalog_checked_at"], body.model, body.focus)).fetchone()
            _require(saved)
        return _view(conn, scope, catalog)


@router.post("/cancel")
def cancel(request: Request, session: desktop.Session, body: Item):
    if request.query_params:
        raise HTTPException(422, "No selectors permitted.")
    with db.connect() as conn:
        scope, catalog = _state(conn, write=True)
        row = _current(conn, scope, body.request_id)
        _require(row and row["status"] in ("prepared", "cancelled"))
        if row["status"] == "prepared":
            conn.execute("UPDATE native_reviews SET status='cancelled' WHERE request_id=%s", (body.request_id,))
        return _view(conn, scope, catalog)


def _sync(conn, catalog, command):
    new = command.model_dump(exclude={"op"})
    if catalog:
        if catalog.model_dump() == new:
            return {"ok": True}
        _require(datetime.fromisoformat(command.catalog_checked_at) > datetime.fromisoformat(catalog.catalog_checked_at))
    conn.execute("""INSERT INTO native_review_catalog(catalog_checked_at,weekly_limit_pct,models)
                    VALUES (%s,10,%s) ON CONFLICT(singleton) DO UPDATE
                    SET catalog_checked_at=excluded.catalog_checked_at, models=excluded.models""",
                 (command.catalog_checked_at, Jsonb(new["models"])))
    return {"ok": True}


def _command(conn, command):
    scope, catalog = _state(conn, write=not isinstance(command, Inspect))
    if isinstance(command, Sync):
        return _sync(conn, catalog, command)
    row = _current(conn, scope, command.request_id)
    _require(row and catalog and row["model"] in {m.slug for m in catalog.models})
    lease_sha = row.pop("lease_sha")
    correction = row.pop("correction")
    if isinstance(command, Inspect):
        return row
    if isinstance(command, Claim):
        _require(_active() and row["status"] == "prepared")
        lease = str(uuid4())
        conn.execute("""UPDATE native_reviews SET status='running',source=%s,lease_sha=%s
                        WHERE request_id=%s""",
                     (command.source, sha256(lease.encode()).hexdigest(), command.request_id))
        if command.source == "simulation":
            row["sample"] = SAMPLES[row["focus"]]
        return dict(row, status="running", lease=lease)
    _require(lease_sha == sha256(str(command.lease).encode()).hexdigest())
    status = "pending" if command.correction is not None else "blocked"
    if row["status"] == "running":
        _require(_active() or status == "blocked")
        conn.execute("UPDATE native_reviews SET status=%s,correction=%s WHERE request_id=%s",
                     (status, command.correction, command.request_id))
    else:
        _require(row["status"] == status and correction == command.correction)
    return {"ok": True, "status": status}


@router.post("/simulate")
def simulate(request: Request, session: desktop.Session, body: Item):
    """Consume a prepared request locally. The sample is fixed by the shot focus."""
    if request.query_params:
        raise HTTPException(422, "No selectors permitted.")
    with db.connect() as conn:
        # Share the worker lock and transitions. No external I/O or token leaves this transaction.
        claim = _command(conn, Claim(op="claim", request_id=body.request_id, source="simulation"))
        _command(conn, Finish(op="finish", request_id=body.request_id, lease=claim["lease"],
                              correction=claim["sample"]))
        return _view(conn, *_state(conn))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


def main(args, source, target):
    # One private stdin operation. Do not surface rejected input, leases or database errors.
    try:
        if args:
            raise ValueError()
        data = source.read(65537)
        if len(data) > 65536:
            raise ValueError()
        command = COMMAND.validate_python(json.loads(data.decode("utf8"), object_pairs_hook=_unique))
        with db.connect() as conn:
            result = _command(conn, command)
        target.write(json.dumps(result, default=str) + "\n")
        return 0
    except Exception:
        target.write('{"ok":false}\n')
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], sys.stdin.buffer, sys.stdout))
