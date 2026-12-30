"""Read-only rehearsal of panel status. It never grants permission or contacts a server."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol

from backend import db
from m3.contract import Scope

Scenario = Literal["normal", "missing", "disconnected", "stale", "wrong_work", "expired"]
MESSAGES = {
    "normal": "Başvuru sonucu tek başına çekim izni vermez. Canlı karar ve işlem doğrulaması yok.",
    "missing": "Karar bilgileri eksik. Çekim izni doğrulanamadı.",
    "disconnected": "Panele ulaşılamadı. Önceki izinler kullanılamaz.",
    "stale": "Yanıt eski bir başvuruya veya sürüme ait.",
    "wrong_work": "Panel yanıtı seçili çalışmayla eşleşmiyor.",
    "expired": "İşlem izninin süresi dolmuş.",
}


class StatusSource(Protocol):
    def read(self, scope: Scope) -> dict: ...


class FixturePanel:
    def __init__(self, scenario: Scenario):
        self.scenario = scenario

    def read(self, scope):
        if self.scenario == "disconnected":
            raise ConnectionError()
        row = dict(asdict(scope), namespace="film-agency")
        if self.scenario == "missing":
            del row["epoch"]
        elif self.scenario == "stale":
            row["attempt"] -= 1
        elif self.scenario == "wrong_work":
            row["work"] = "OTHER"
        elif self.scenario == "expired":
            row["expires"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        return row


@dataclass(frozen=True, repr=False)
class Binding:
    """Only the current application. No prompts, notes, permissions or job defaults."""
    project: str
    episode: str
    local_work: str
    remote_work: str
    production: str
    scene: str
    attempt: int
    revision: str
    edition: str
    epoch: str
    active_count: int

    def matches(self, scope: Scope):
        return (self.local_work == scope.work and type(scope.attempt) is int and
                all(getattr(scope, k) == getattr(self, k) for k in (
                    "project", "episode", "production", "scene", "attempt", "revision", "edition", "epoch"
                )))


def binding(conn, project: str, local_work: str) -> Binding | None:
    row = conn.execute("""SELECT b.project_id AS project, w.episode_id AS episode,
                                b.work_id AS local_work, b.remote_work, p.name AS production,
                                w.scene, a.attempt, a.revision, a.edition, a.epoch,
                                cardinality(a.active) AS active_count
                         FROM panel_mapping b
                         JOIN works w USING (project_id, work_id)
                         JOIN applications a USING (project_id, work_id)
                         JOIN projects p USING (project_id)
                         WHERE b.project_id=%s AND b.work_id=%s
                           AND w.current_attempt=a.attempt""", (project, local_work)).fetchone()
    return Binding(**row) if row else None


def snapshot(project: str, local_work: str) -> Binding | None:
    """Close the read-only transaction before consulting an independent source."""
    with db.connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        return binding(conn, project, local_work)


def status(conn, scope: Scope, source: StatusSource):
    """Resolve a local production and episode before asking for its simulated panel status."""
    bound = binding(conn, scope.project, scope.work)
    if bound is None or not bound.matches(scope):
        return {"state": "missing", "message": MESSAGES["missing"], "allowed": False}
    return evaluate(replace(scope, work=bound.remote_work), source)


def evaluate(scope: Scope, source: StatusSource):
    expected = dict(asdict(scope), namespace="film-agency")
    try:
        row = source.read(scope)
    except (ConnectionError, TimeoutError):
        state = "disconnected"
    else:
        if (not isinstance(row, dict) or
                any(type(row.get(k)) is not type(value) or not row[k] for k, value in expected.items())):
            state = "missing"
        elif any(row[k] != expected[k] for k in ("namespace", "project", "production", "episode",
                                                 "work", "scene", "plan", "take", "operation")):
            state = "wrong_work"
        elif any(row[k] != v for k, v in expected.items()):
            state = "stale"
        elif "expires" in row:
            expiry = row["expires"]
            if not isinstance(expiry, datetime) or expiry.tzinfo is None:
                state = "missing"
            else:
                state = "expired" if expiry <= datetime.now(timezone.utc) else "normal"
        else:
            state = "normal"
    return {"state": state, "message": MESSAGES[state], "allowed": False}


def _result(state, *, missing=(), different=()):
    return {"state": state, "missing": list(missing), "different": list(different),
            "allowed": False}


def verify_mapping(project: str, episode: str, local_work: str, remote_work: str, read_status, read_works,
                   *, expected: Binding | None = None, required_plan: str | None = None):
    """Compare a scoped, independently read status. Never expose a raw decision.

    Both readers take only the mapped remote code. The works reader must use
    the work filter and view=works. This never calls a preflight or a provider.
    """
    first = snapshot(project, local_work)
    if first is None or first.episode != episode or first.remote_work != remote_work:
        return _result("unmapped")
    if first.edition != db.EDITION:
        return _result("local_rule_mismatch")
    if expected is not None and first != expected:
        return _result("invalid_local_scope")
    try:
        before = read_status(remote_work)
        inbox = read_works(remote_work)
        row = read_status(remote_work)
    except (ConnectionError, TimeoutError):
        return _result("unavailable")
    if first != snapshot(project, local_work):
        return _result("changed_during_read")
    result = _compare(first, before, inbox, row)
    if (required_plan is not None and result["state"] == "matched"
            and not any(p["plan"] == required_plan for p in row["plans"])):
        return _result("mismatch", different=["plans"])
    return result


def _compare(first: Binding, before, inbox, row, *, observation=False):
    """The application bridge and archive observer share all response checks."""
    remote_work = first.remote_work
    if not all(isinstance(r, dict) and not r.get("isError") for r in (row, before, inbox)):
        return _result("invalid_response")
    stable = ("project", "work", "attempt", "revision", "edition", "epoch", "status",
              "reason", "production", "release", "scene", "plans", "active", "excluded", "total")
    if any(type(before.get(k)) is not type(row.get(k)) or before.get(k) != row.get(k) for k in stable):
        return _result("changed_during_read")
    records = inbox.get("works")
    if not isinstance(records, list) or "next_works" not in inbox:
        return _result("invalid_response")
    if inbox["next_works"] is not None or len(records) > 1:
        return _result("ambiguous")
    if not records:
        # The status tool can echo an unknown work. A response for a different
        # scope, or a positive status without an inbox row, is inconsistent.
        if not row.get("work") or not row.get("project") or not row.get("status"):
            return _result("invalid_response")
        if row["project"] != "film-agency" or row["work"] != remote_work:
            return _result("mismatch", different=["work" if row["work"] != remote_work else "project"])
        if row["status"] == "AVAILABLE_FOR_CHECK":
            return _result("inconsistent")
        return _result("not_found")
    record = records[0]
    if not isinstance(record, dict):
        return _result("invalid_response")
    if record.get("work") != remote_work:
        return _result("mismatch", different=["work"])
    if row.get("reason") == "NO_RELEASE":
        return _result("no_release")
    if row.get("status") != "AVAILABLE_FOR_CHECK":
        return _result("blocked")
    required = {"project": "film-agency", "production": first.production, "work": remote_work,
                "attempt": first.attempt, "revision": first.revision, "edition": first.edition,
                "total": len(db.RULES), "active": first.active_count,
                "excluded": len(db.RULES) - first.active_count}
    if not observation:
        required["epoch"] = first.epoch
    missing = []
    different = []

    def check(source, key, expected):
        value = source.get(key)
        if value is None or value == "":
            missing.append(key)
        elif type(value) is not type(expected) or value != expected:
            different.append(key)

    for key, expected in required.items():
        check(row, key, expected)
    for key in ("attempt", "revision", "edition"):
        check(record, key, required[key])
    counts = record.get("counts")
    if not isinstance(counts, dict):
        missing.append("counts")
    else:
        for key in ("active", "excluded", "total"):
            check(counts, key, required[key])
    check(record, "scenes", [first.scene])
    if "scene" in row:
        check(row, "scene", first.scene)
    if not isinstance(row.get("release"), str) or not row["release"].strip():
        missing.append("release")
    else:
        check(record, "active_release", row["release"])
    plans = row.get("plans")
    if not isinstance(plans, list) or not plans:
        missing.append("plans")
    elif (any(not isinstance(p, dict) or p.get("scene") != first.scene
              or not isinstance(p.get("plan"), str) or not p["plan"].strip() for p in plans)
          or len({p["plan"] for p in plans}) != len(plans)):
        different.append("plans")
    else:
        check(record, "plans", len(plans))
    success = "observed" if observation else "matched"
    state = "mismatch" if different else "incomplete" if missing else success
    return _result(state, missing=sorted(set(missing)), different=sorted(set(different)))
