"""Read one local queue snapshot. No migration, reservation, panel or provider call."""
from dataclasses import replace
from hashlib import sha256
import json
import sys

import psycopg

from backend import db, panel, pilot_scope, queue_service
from backend.pilot_mapping import PILOT, PLAN
from m3.contract import Scope


def _schema(conn):
    files = (db.ROOT / "backend/migrations").glob("[0-9][0-9][0-9]_*.sql")
    expected = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}
    applied = {r["version"]: r["digest"] for r in conn.execute("SELECT version,digest FROM schema_migrations")}
    if "010_submission_worker.sql" not in applied:
        return "missing"
    if applied != expected:
        return "mismatch"
    # Check the live schema too. A migration receipt alone cannot prove the slots still exist.
    required = conn.execute("""
        SELECT to_regclass('submission_media') IS NOT NULL
           AND (SELECT count(*)=4 FROM pg_attribute WHERE attrelid='queue_trials'::regclass
                AND NOT attisdropped AND attname IN ('intent_sha','director_request','correction_of','proposal_sha'))
           AND EXISTS (SELECT FROM pg_constraint WHERE conrelid='queue_trials'::regclass
                       AND conname='worker_not_fixture' AND convalidated)
           AND (SELECT count(*)=3 FROM pg_index WHERE indrelid='queue_trials'::regclass
                AND indisvalid AND indisunique AND indexrelid IN
                (to_regclass('worker_open_request'),to_regclass('queue_provider_slot'),to_regclass('queue_take_slot')))
           AS present""").fetchone()
    return "verified" if required["present"] else "mismatch"


def _active(conn):
    bound = panel.binding(conn, PILOT.project, PILOT.local_work)
    if not bound or bound.attempt != pilot_scope.ATTEMPT:
        return None
    row = conn.execute("""SELECT result,active FROM applications
                          WHERE project_id=%s AND work_id=%s AND attempt=%s""",
                       (PILOT.project, PILOT.local_work, pilot_scope.ATTEMPT)).fetchone()
    if (not row or row["result"] != "GEÇER" or not bound.epoch.isprintable()
            or bound.epoch != bound.epoch.strip()):
        return None
    scope = Scope(bound.project, bound.episode, bound.production, bound.local_work, bound.attempt,
                  bound.revision, bound.edition, bound.epoch, bound.scene, PLAN, "T01", "ai_video")
    try:
        pilot_scope.application(scope, bound.remote_work, row["active"])
    except ValueError:
        return None
    return scope


def _queue(conn, scope):
    target = (PILOT.project, PILOT.local_work, PLAN)
    jobs = conn.execute("""SELECT * FROM queue_jobs WHERE project_id=%s AND work_id=%s
                           AND plan=%s AND attempt=%s""", (*target, pilot_scope.ATTEMPT))
    consistent = all(row["take"] in pilot_scope.TAKES.values() and scope is not None
                     and queue_service._scope(row) == replace(scope, take=row["take"]) for row in jobs)
    checks = conn.execute("""
        SELECT NOT EXISTS (
             SELECT FROM queue_trials t JOIN queue_jobs j USING(job_id)
              WHERE j.project_id=%s AND j.work_id=%s AND j.plan=%s
                AND (j.attempt=%s OR t.intent_sha IS NOT NULL)
        ) AS pilot_trials_clear,
        NOT EXISTS (
             SELECT FROM queue_trials WHERE state <> 'dry_run'
                AND (state NOT IN ('failed','completed') OR actual_usd IS NULL)
        ) AS provider_slots_clear""", (*target, pilot_scope.ATTEMPT)).fetchone()
    return dict(jobs_consistent=consistent, **checks)


def observe(*, expected_epoch=None):
    """Only the trusted caller can supply a separately verified live epoch, in memory."""
    result = dict(version=1, revision=pilot_scope.REVISION, schema="unverified", active_v3=False,
                  epoch_matches=None, jobs_consistent=None, pilot_trials_clear=None, provider_slots_clear=None,
                  allowed=False, requires_director=True, submissions=0, max_live_spend_usd="0")
    try:
        with db.connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            conn.execute("SET LOCAL statement_timeout='3s'")
            schema = _schema(conn)
            if schema != "verified":
                return dict(result, schema=schema)
            scope = _active(conn)
            match = None if expected_epoch is None else (
                scope is not None and type(expected_epoch) is str and expected_epoch == scope.epoch)
            return dict(result, schema=schema, active_v3=scope is not None,
                        epoch_matches=match, **_queue(conn, scope))
    except (psycopg.Error, OSError, ValueError, TypeError, KeyError):
        return result


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit(2)
    report = observe()
    print(json.dumps(report))
    raise SystemExit(2 if report["schema"] == "unverified" else 0)
