"""Mac process only. Compose the three v3 routes without enabling a service or a CLI send."""
from dataclasses import replace
from http.client import HTTPSConnection

from araclar import pilot_release
from araclar.pilot_higgsfield import HiggsfieldWire
from araclar.pilot_paid import PaidBindings
from araclar.submission_worker import Worker
from backend import db, draft_pilot, pilot_binding, pilot_readiness, pilot_scope, submission_queue as ledger
from backend.pilot_mapping import PILOT, PLAN
from m3.contract import require


def _no_fallback(*_):
    raise ValueError("No alternate pricing or transport for the pilot")


class PilotHost:
    """A trusted host supplies authenticated, non-retrying clients and human decisions.

    Construction does no I/O. bind(), prepare() and step() are distinct operations.
    Never expose this object to a browser, a provider response or a stored report.
    """

    def __init__(self, *, panel_call, higgsfield_account, higgsfield_call,
                 brioi_key, loopling_key, budget_read, director, settlement, https=HTTPSConnection):
        require(callable(panel_call) and higgsfield_account not in ("brioi-budget-pilot", "loopling-pilot"),
                "Trusted pilot accounts required")
        self._call = panel_call
        self._accounts = dict(higgsfield=higgsfield_account, brioi="brioi-budget-pilot", loopling="loopling-pilot")
        hf = HiggsfieldWire(higgsfield_account, higgsfield_call)
        self._paid = PaidBindings(brioi_key=brioi_key, loopling_key=loopling_key,
                                  budget_read=budget_read, mcp_call=hf.call, https=https)
        self._worker = Worker(panel_call=self._panel, quote=_no_fallback, director=director, settlement=settlement,
                              transports=self._paid.transports, loopling=self._paid.loopling,
                              budget_check=self._paid.budget_check, higgsfield=hf)

    def _current(self):
        return pilot_release.current_release(self._call)

    def bind(self):
        """Explicit local activation only after the owner has released the same document."""
        return pilot_binding.bind(self._current)

    def _panel(self, name, arguments):
        if name == "film_agency_status":
            require(arguments == {"work": PILOT.remote_work}, "Wrong application")
            row = self._current()
            # Validate even optional fields before dropping panel-only display metadata.
            pilot_binding._evidence(lambda: row)
            return {k: v for k, v in row.items() if k not in {
                "allowed", "active_release", "evaluation", "message", "ruleVersion", "episode", "plan"}}
        # Only PanelGate constructs the operation after a current quote and a human grant.
        require(name == "film_agency_preflight" and arguments["work"] == PILOT.remote_work
                and arguments["plan"] == PLAN and arguments["operation"] == "ai_video"
                and arguments["tool"] in ("generate_video", "POST /v1/videos", "clip_make"),
                "Unexpected pilot operation")
        # The gate compares every field in this uncached answer. Do not synthesize echoes.
        return self._call(name, arguments)

    def prepare(self, provider, *, request_id):
        """One immutable request. No pricing, preflight, dispatch or automatic retry."""
        ledger._uuid(request_id)
        require(provider in self._accounts, "Unsupported provider")
        live = self._current()
        pilot_binding._evidence(lambda: live)
        with db.connect() as conn:
            scope = pilot_readiness._active(conn)
            require(scope and scope.epoch == live["epoch"] and pilot_readiness._schema(conn) == "verified",
                    "Pilot mapping unavailable")
        scope = replace(scope, take=pilot_scope.TAKES[provider])
        return ledger.prepare(scope, provider, self._accounts[provider], draft_pilot.PROMPT,
                              request_id=request_id, loopling_mcp=provider == "loopling",
                              budget_key_sha=self._paid.brioi_key_sha() if provider == "brioi" else None)

    def step(self, request):
        """Explicit trusted-host operation only. Never infer human authority from bind/prepare."""
        require(type(request) is ledger.Request, "Missing v3 request")
        pilot_scope.route(request)
        require(self._accounts[request.provider] == request.account, "Different account")
        return self._worker.step(request)
