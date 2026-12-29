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

    def matches(self, scope: Scope):
        return (self.local_work == scope.work and
                all(getattr(scope, k) == getattr(self, k) for k in (
                    "project", "episode", "production", "scene", "attempt", "revision", "edition", "epoch"
                )))


def binding(conn, project: str, local_work: str) -> Binding | None:
    row = conn.execute("""SELECT b.project_id AS project, w.episode_id AS episode,
                                b.work_id AS local_work, b.remote_work, p.name AS production,
                                w.scene, a.attempt, a.revision, a.edition, a.epoch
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
