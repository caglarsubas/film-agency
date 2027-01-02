"""Activate the submitted v3 application locally only after two independent panel reads.

Host library only. The caller verifies each status/inbox/status exchange against the
submitted document. No preflight, director decision, release ID or job is stored here.
"""
import json
from time import monotonic

import psycopg

from backend import db, draft_pilot, panel, pilot_readiness, pilot_scope, provider_access
from backend.pilot_mapping import PILOT, PLAN
from m3.contract import require


def _evidence(read_release):
    try:
        status = read_release()
        expected = dict(project="film-agency", work=PILOT.remote_work, production=PILOT.production,
                        attempt=pilot_scope.ATTEMPT, revision=pilot_scope.REVISION, edition=db.EDITION,
                        ruleVersion=json.loads((db.ROOT / "kurallar/kabul.json").read_bytes())["version"],
                        status="AVAILABLE_FOR_CHECK", decision="APPROVED", allowed=False,
                        active=len(pilot_scope.ACTIVE), excluded=len(db.RULES) - len(pilot_scope.ACTIVE),
                        total=len(db.RULES), plans=[dict(scene=PILOT.scene, plan=PLAN)])
        require(type(status) is dict and all(type(status[k]) is type(v) and status[k] == v
                                             for k, v in expected.items()), "Wrong scope")
        for key in ("epoch", "release"):
            value = status[key]
            require(type(value) is str and value not in ("", "0") and not value.startswith("demo-")
                    and value.strip() == value and value.isprintable(), "Invalid identifier")
        optional = dict(active_release=status["release"], isError=False, reason=None, scene=PILOT.scene,
                        episode=PILOT.episode, plan=PLAN)
        require(all(k not in status or status[k] is v or (type(v) is str and status[k] == v)
                    for k, v in optional.items())
                and status.keys() <= expected.keys() | optional.keys() |
                {"epoch", "release", "evaluation", "message"}, "Unexpected status")
        # Freeze nested data before calling the client again, even if it reuses a dict.
        return status["epoch"], draft_pilot.request_bytes(status)
    except Exception:
        raise ValueError("Current pilot release required") from None


def _stage(conn, epoch):
    require(not conn.autocommit and pilot_readiness._schema(conn) == "verified", "Worker schema not verified")
    # Lock the same application scope as the worker. Never replace an earlier attempt.
    target = (PILOT.project, PILOT.local_work)
    row = conn.execute("""SELECT a.result FROM works w JOIN applications a USING (project_id,work_id)
                          JOIN projects p USING (project_id) JOIN panel_mapping m USING (project_id,work_id)
                          WHERE w.project_id=%s AND w.work_id=%s AND a.attempt=w.current_attempt
                          FOR UPDATE OF w FOR SHARE OF a,p,m""", target).fetchone()
    require(row and row["result"] == "GEÇER", "Local application missing")
    current = panel.binding(conn, *target)
    if current == PILOT:
        require(not conn.execute("""SELECT 1 FROM applications WHERE project_id=%s AND work_id=%s
                                   AND attempt>%s""", (*target, PILOT.attempt)).fetchone(),
                "Conflicting local revision")
        active = [r["id"] for r in db.RULES if r["id"] in pilot_scope.ACTIVE]
        conn.execute("""INSERT INTO applications
                        (project_id,work_id,attempt,revision,edition,epoch,result,summary,active)
                        VALUES (%s,%s,%s,%s,%s,%s,'GEÇER','Pre-production Review · v3',%s)""",
                     (*target, pilot_scope.ATTEMPT, pilot_scope.REVISION, db.EDITION, epoch, active))
        changed = conn.execute("""UPDATE works SET current_attempt=%s
                                  WHERE project_id=%s AND work_id=%s AND current_attempt=%s""",
                               (pilot_scope.ATTEMPT, *target, PILOT.attempt))
        require(changed.rowcount == 1, "Local application changed")
    scope = pilot_readiness._active(conn)
    require(scope is not None and scope.epoch == epoch, "Inconsistent v3 binding")
    return scope, "bound" if current == PILOT else "unchanged"


def bind(read_release):
    """Use an uncached, zero-argument host observer. This never authorizes dispatch."""
    started = monotonic()
    evidence = _evidence(read_release)
    try:
        with db.connect() as conn:
            conn.execute("SET LOCAL lock_timeout='2s'")
            scope, state = _stage(conn, evidence[0])
            require(all(pilot_readiness._queue(conn, scope).values()), "Pilot queue conflict")
            require(_evidence(read_release) == evidence, "Panel release changed")
            # Only the final check briefly excludes queue writes. No remote calls under these locks.
            conn.execute("LOCK TABLE queue_jobs, queue_trials IN SHARE MODE NOWAIT")
            require(all(pilot_readiness._queue(conn, scope).values()), "Pilot queue conflict")
            require(monotonic() - started < provider_access.LIFETIME.total_seconds(), "Stale panel observation")
    except psycopg.Error:
        raise ValueError("Local pilot binding unavailable") from None
    return dict(state=state, revision=pilot_scope.REVISION, attempt=pilot_scope.ATTEMPT,
                allowed=False, requires_director=True, submissions=0, max_live_spend_usd="0")
