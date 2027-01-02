"""A small, closed vocabulary for cloud-facing clients. Only the fictional pilot is mapped."""
from hashlib import sha256
import os
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, UUID4

from backend import db, draft_pilot, panel, pilot_readiness
from backend.pilot_mapping import PILOT, PLAN

router = APIRouter(prefix="/api/v1/desktop")
Session = Annotated[UUID, Header(alias="X-Session-Id")]
Correction = Literal["lock_wide", "show_shoes", "right_hand", "ferry_direction", "hold_line"]
RULES = ("1.1", "1.3", "1.5", "7.1", "16.2")
TARGET = (PILOT.project, PILOT.local_work)
POLICY = dict(allowed=False, requires_director=True, native_inference=False,
              paid_fallback=False, submissions=0, max_live_spend_usd="0")


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    revision: Literal["v2", "v3"]
    context_id: str = Field(pattern=r"^[0-9a-f]{64}$", min_length=64, max_length=64)
    base_version: int = Field(strict=True, ge=0, le=4)
    correction: Correction


def enabled():
    # This local pause switch can only deny access. No model credentials or calls exist here.
    return (os.getenv("PICTAL_DESKTOP_PROPOSALS") == "1"
            and os.getenv("PICTAL_DESKTOP_PAUSED", "0") == "0")


def _check(ok):
    if not ok:
        raise HTTPException(409, "Refresh the synthetic pilot context in Studio.")


def _scope(conn, *, write=False):
    # Match the exact existing mapping. Never infer a link by scene or expose the live epoch.
    lock = "FOR UPDATE OF w FOR SHARE OF a,p,b" if write else "FOR SHARE OF w,a,p,b"
    row = conn.execute("""SELECT w.current_attempt AS attempt,a.revision,a.active,a.result
        FROM works w JOIN applications a USING(project_id,work_id)
        JOIN projects p USING(project_id) JOIN panel_mapping b USING(project_id,work_id)
        WHERE w.project_id=%s AND w.work_id=%s AND w.current_attempt=a.attempt """ + lock, TARGET).fetchone()
    _check(row and row["result"] == "GEÇER" and len(db.RULES) == 85 and set(RULES) <= set(row["active"]))
    if row["attempt"] == PILOT.attempt:
        scope = panel.binding(conn, *TARGET)
        flags = {"cast", "wear", "dynamic", "audio", "ai", "digital", "*"}
        _check(scope == PILOT and set(row["active"]) == {r["id"] for r in db.RULES if r["when"] in flags})
    else:
        scope = pilot_readiness._active(conn)
        _check(scope is not None)
    evidence = conn.execute("""SELECT attempt,result,
        (attempt=1 AND result='DÜZELT' AND summary='İskelede bekleyiş için bakış yönü ve çıkış noktası eksik.')
        AS gaze_exit FROM applications WHERE project_id=%s AND work_id=%s
        AND attempt < %s AND edition=%s ORDER BY attempt DESC LIMIT 2 FOR SHARE""",
                            (*TARGET, row["attempt"], db.EDITION)).fetchall()
    history = [dict(revision=f"v{r['attempt']}", result="revise" if r["result"] == "DÜZELT" else "checks_passed",
                    finding="missing_gaze_and_exit" if r["gaze_exit"] else None)
               for r in evidence]
    data = dict(project=PILOT.project, work=PILOT.local_work, shot=PLAN, revision=row["revision"],
                scene=PILOT.scene, synthetic=True, brief=draft_pilot.PROMPT,
                rules=[dict(id=r["id"], title=r["title"]) for r in db.RULES if r["id"] in RULES],
                rule_count=len(db.RULES), active_count=len(row["active"]), previous_reviews=history)
    binding = dict(data, edition=db.EDITION, epoch=scope.epoch, active=sorted(row["active"]))
    return dict(data, context_id=sha256(draft_pilot.request_bytes(binding)).hexdigest())


@router.get("/context")
def context(request: Request, session: Session):
    if (request.query_params or request.headers.get("content-length", "0") != "0"
            or "transfer-encoding" in request.headers):
        raise HTTPException(422, "No selectors permitted.")
    with db.connect() as conn:
        view = _scope(conn)
        rows = conn.execute("""SELECT version,correction FROM desktop_proposals
            WHERE context_id=%s ORDER BY version DESC LIMIT 5""", (view["context_id"],)).fetchall()
    return dict(**view, **POLICY, proposal_version=len(rows), proposals_enabled=enabled(),
                proposals=[dict(r, status="pending") for r in rows])


@router.post("/proposals")
def propose(request: Request, session: Session, change: Proposal):
    if request.query_params:
        raise HTTPException(422, "No selectors permitted.")
    if not enabled():
        raise HTTPException(403, "Desktop proposals are off.")
    with db.connect() as conn:
        view = _scope(conn, write=True)
        _check(change.context_id == view["context_id"] and change.revision == view["revision"])
        version = change.base_version + 1
        # The work lock serializes retries across clients, even with different session IDs.
        row = conn.execute("""SELECT context_id,revision,version,correction FROM desktop_proposals
                              WHERE request_id=%s""", (change.request_id,)).fetchone()
        if row:
            _check(row == dict(context_id=change.context_id, revision=change.revision,
                               version=version, correction=change.correction))
        else:
            current = conn.execute("""SELECT COALESCE(max(version),0) AS n FROM desktop_proposals
                                      WHERE context_id=%s""", (change.context_id,)).fetchone()
            _check(current["n"] == change.base_version)
            saved = conn.execute("""INSERT INTO desktop_proposals
                (request_id,project_id,work_id,attempt,revision,shot,context_id,version,correction)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING version""",
                (change.request_id, *TARGET, int(view["revision"][1:]), view["revision"], PLAN,
                 change.context_id, version, change.correction)).fetchone()
            _check(saved)
    return dict(**POLICY, status="pending", revision=change.revision, context_id=change.context_id,
                version=version, correction=change.correction, request_id=str(change.request_id))
