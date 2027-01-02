"""Local pilot status for Studio. Never read a key, a price or the live release."""
import psycopg

from backend import db, pilot_readiness, pilot_scope
from m3.contract import require


def _state(row):
    if row["state"] in ("completed", "failed"):
        return "reconcile" if row["pending"] else "settled"
    return "reconcile" if row["state"] == "uncertain" else "recorded"


def report():
    try:
        with db.connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            conn.execute("SET LOCAL statement_timeout='3s'")
            require(pilot_readiness._schema(conn) == "verified", "Unknown schema")
            scope = pilot_readiness._active(conn)
            require(scope and pilot_readiness._queue(conn, scope)["jobs_consistent"], "Unbound")
            rows = conn.execute("""SELECT j.take, t.provider, t.state, t.actual_usd IS NULL AS pending
                                   FROM queue_trials t JOIN queue_jobs j USING(job_id)
                                   WHERE j.project_id=%s AND j.work_id=%s AND j.plan=%s AND j.attempt=%s
                                     AND t.intent_sha IS NOT NULL""",
                                (scope.project, scope.work, scope.plan, scope.attempt))
            states = {}
            for row in rows:
                provider = row["provider"]
                require(pilot_scope.TAKES[provider] == row["take"] and provider not in states, "Ambiguous trial")
                states[provider] = _state(row)
        return dict(revision=scope.revision, state="bound", allowed=False, requires_director=True,
                    takes=[dict(take=take, provider=name, billing=states.get(name, "no_trial"))
                           for name, take in pilot_scope.TAKES.items()])
    except (psycopg.Error, OSError, ValueError, KeyError, TypeError):
        return dict(state="unavailable", allowed=False)
