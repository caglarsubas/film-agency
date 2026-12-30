"""Read-only synchronization of versioned archive links via a trusted local caller.

Keep archive observations out of application and authorization tables. First
observation pins only a digest. Verification requires a separate fresh exchange.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from backend import db, panel


@dataclass(frozen=True, repr=False)
class ArchiveLink:
    # Resolved independently from the local catalog, episode and take ledger.
    project: str
    episode: str
    local_work: str
    remote_work: str
    production: str
    scene: str
    attempt: int
    revision: str
    edition: str
    active_count: int
    plan_count: int
    recorded_plans: tuple[str, ...]

    def valid(self):
        return (all(type(x) is str and x.strip() for x in
                    (self.project, self.episode, self.local_work, self.remote_work, self.production,
                     self.scene, self.revision, self.edition))
                and self.edition == db.EDITION and type(self.attempt) is int and self.attempt > 0
                and type(self.active_count) is int and 0 < self.active_count <= len(db.RULES)
                and type(self.plan_count) is int and self.plan_count > 0
                and type(self.recorded_plans) is tuple and 0 < len(self.recorded_plans) <= self.plan_count
                and all(type(p) is str and p.strip() for p in self.recorded_plans)
                and len(set(self.recorded_plans)) == len(self.recorded_plans))


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def synchronize(read_links, read_status, read_works, *, baseline=None):
    """Return anonymous counts and, only on success, a separate local comparison pin.

    Callers must load links from independent, trusted local evidence before
    each read. This function never derives an episode, work or version from
    the panel. An old ledger need not contain the *current* decision epoch.
    """
    def result(state, pin=None):
        ok = state == "archive_matched"
        return (dict(state=state, allowed=False, matched=len(links) if ok else 0,
                     plans=sum(link.plan_count for link in links) if ok else 0), pin)

    links = tuple(read_links())
    if not links or not all(isinstance(x, ArchiveLink) and x.valid() for x in links):
        return result("invalid_local_scope")
    for keys in (("project", "local_work"), ("project", "episode", "scene"), ("remote_work",)):
        if len({tuple(getattr(x, k) for k in keys) for x in links}) != len(links):
            return result("ambiguous_scope")
    scope = _digest([asdict(link) for link in links])
    if baseline is not None and (type(baseline) is not dict or baseline.get("scope") != scope):
        return result("scope_changed")

    observations = []
    for link in links:
        code = link.remote_work
        try:
            before = read_status(code)
            inbox = read_works(code)
            after = read_status(code)
        except (ConnectionError, TimeoutError):
            return result("unavailable")
        epoch = before.get("epoch") if isinstance(before, dict) else None
        if type(epoch) is not str or not epoch.strip() or epoch == "0":
            return result("missing_epoch")
        # The dated ledger has no epoch. Check response consistency here.
        # Only comparison against an earlier independent pin below can match.
        local = {key: getattr(link, key) for key in panel.Binding.__annotations__ if key != "epoch"}
        comparison = panel._compare(panel.Binding(**local, epoch=""), before, inbox, after, observation=True)
        if comparison["state"] != "observed":
            return result(comparison["state"])
        plans = [p["plan"] for p in after["plans"]]
        if len(plans) != link.plan_count or not set(link.recorded_plans).issubset(plans):
            return result("plan_mismatch")
        observations.append(_digest([code, epoch, after["release"], plans]))
    if tuple(read_links()) != links:
        return result("changed_during_read")
    pin = dict(version=1, scope=scope, observations=observations)
    if baseline is None:
        return result("observed", pin)
    if type(baseline.get("version")) is not int or baseline != pin:
        return result("decision_changed")
    return result("archive_matched", pin)
