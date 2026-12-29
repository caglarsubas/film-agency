"""Read-only rehearsal of panel status. It never grants permission or contacts a server."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol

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


def evaluate(scope: Scope, source: StatusSource):
    expected = dict(asdict(scope), namespace="film-agency")
    try:
        row = source.read(scope)
    except (ConnectionError, TimeoutError):
        state = "disconnected"
    else:
        if not isinstance(row, dict) or any(not row.get(k) for k in expected):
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
