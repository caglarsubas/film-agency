"""Host-only Pre-production Review adapter. No reader for saved approvals or panel files.

The host must inject a trusted, uncached caller for the two named panel tools.
It must reject transport errors, ambiguous responses and invalidated or expired
decisions before returning this strict structured projection:

* status identifies the approved application, release, rule counts and plans.
* preflight explicitly allows this one request, echoes every argument and
  identifies the same release. The worker reserves the UUID before checking.

These are required evidence fields, not a claim about a successful raw MCP
response. Keep activation blocked until the live response contract is verified.
Never infer a missing field from tool inputs, a previous read or display text.
"""
from collections.abc import Callable
import re
from uuid import UUID

from backend import db
from m3.contract import Scope, require


_TOOLS = ("clip_make", "generate_video", "POST /v1/videos", "POST /v1/video/generations")


def _text(value):
    return type(value) is str and bool(value) and value.strip() == value and value.isprintable()


def _match(row, expected):
    """Reject even type-coercible echoes such as True for attempt 1."""
    require(row.keys() == expected.keys() and all(
        type(row[k]) is type(v) and row[k] == v for k, v in expected.items()
    ), "panel_mismatch")


class PanelGate:
    def __init__(self, call: Callable[[str, dict], dict]):
        require(callable(call), "panel_unavailable")
        self._call = call
        self._pinned = None

    def _read(self, name, arguments):
        try:
            reply = self._call(name, arguments.copy())
        except Exception:
            # Raw panel failures may contain private records or transport details.
            raise ValueError("panel_unavailable") from None
        require(type(reply) is dict and all(type(k) is str for k in reply), "panel_invalid")
        data = reply.copy()
        require(data.pop("isError", False) is False and data.pop("reason", None) is None,
                "panel_blocked")
        return data

    def _status(self, application, scene, plan, active_count):
        data = self._read("film_agency_status", {"work": application["work"]})
        # M1 binds epoch to the application. The current release has its own ID.
        release = data.pop("release", None)
        plans = data.pop("plans", None)
        require(_text(release) and type(plans) is list, "panel_incomplete")
        expected = dict(application, status="AVAILABLE_FOR_CHECK", decision="APPROVED",
                        active=active_count, excluded=len(db.RULES) - active_count, total=len(db.RULES))
        if "scene" in data:
            expected["scene"] = scene
        _match(data, expected)
        names = []
        for item in plans:
            require(type(item) is dict and _text(item.get("plan")), "panel_invalid_plan")
            _match(item, {"scene": scene, "plan": item["plan"]})
            names.append(item["plan"])
        require(plan in names and len(set(names)) == len(names), "panel_invalid_plan")
        # Retain no mutable references to the caller's reply across the preflight.
        return release, tuple(names), "scene" in data

    @staticmethod
    def _application(scope, active_count):
        require(type(scope) is Scope, "panel_scope")
        scope.validate()
        require(all(_text(v) for k, v in vars(scope).items() if k != "attempt")
                and scope.edition == db.EDITION, "panel_scope")
        require(type(active_count) is int and 0 < active_count <= len(db.RULES), "panel_rules")
        return dict(project="film-agency", production=scope.production, work=scope.work,
                    attempt=scope.attempt, revision=scope.revision,
                    edition=scope.edition, epoch=scope.epoch)

    def pin(self, scope, active_count):
        """Read only. Keep the same release across quote, director decision and preflight."""
        binding = self._application(scope, active_count)
        status = self._status(binding, scope.scene, scope.plan, active_count)
        gate = PanelGate(self._call)
        gate._pinned = (scope, active_count, status)
        return gate

    def recheck(self):
        require(self._pinned is not None, "panel_unbound")
        scope, count, expected = self._pinned
        current = self._status(self._application(scope, count), scope.scene, scope.plan, count)
        require(expected == current, "panel_changed")

    def check(self, scope: Scope, tool: str, payload_sha256: str, request_id: str,
              *, active_count: int) -> None:
        """Use the mapped remote work and SHA-256 of the exact outgoing JSON bytes.

        The worker checks local project, episode, take, route, account and durable
        request uniqueness. Send none of those private identifiers to the panel.
        """
        application = self._application(scope, active_count)
        require(type(tool) is str and tool in _TOOLS, "panel_tool")
        require(type(payload_sha256) is str and re.fullmatch("[0-9a-f]{64}", payload_sha256),
                "panel_fingerprint")
        require(type(request_id) is str, "panel_request_id")
        uid = UUID(request_id)
        require(uid.version == 4 and str(uid) == request_id, "panel_request_id")

        request = dict(application, scene=scope.scene, plan=scope.plan, operation=scope.operation,
                       tool=tool, fingerprint=payload_sha256, request_id=request_id)
        before = self._status(application, scope.scene, scope.plan, active_count)
        if self._pinned is not None:
            require(self._pinned == (scope, active_count, before), "panel_changed")
        result = self._read("film_agency_preflight", request)
        _match(result, dict(request, allowed=True, release=before[0]))
        require(before == self._status(application, scope.scene, scope.plan, active_count),
                "panel_changed")
