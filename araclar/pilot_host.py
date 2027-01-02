"""Mac process only. Compose the three v3 routes without enabling a service or a CLI send."""
from dataclasses import replace
from http.client import HTTPSConnection
from uuid import uuid4

from araclar import brioi_budget, loopling_dispatch, pilot_release, pilot_review
from araclar.brioi_console import BrioiConsole
from araclar.pilot_billing import PilotBilling
from araclar.pilot_mac import MacPilotAccounts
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

    @classmethod
    def mac(cls, *, panel_call, higgsfield_call, director, brioi_read=None,
            higgsfield_read=None, brioi_console=None, allow_keychain_ui=False):
        """Identity-bound worker. Supply trusted clients, never data from Studio or a saved grant."""
        accounts = MacPilotAccounts(allow_keychain_ui=allow_keychain_ui)

        if brioi_console is not None:
            require(type(brioi_console) is BrioiConsole and brioi_read is None, "One Budget source required")
            brioi_read = brioi_console.receipt()

        def decide(request, quote):
            require(request.provider != "brioi" or callable(brioi_read), "No Budget task ledger")
            if request.provider == "brioi" and brioi_console is not None:
                brioi_console.check_access()
            return director(request, quote)

        require(callable(director) and (brioi_read is None or callable(brioi_read)), "Invalid pilot clients")
        host = cls(panel_call=panel_call, higgsfield_account="included", higgsfield_call=higgsfield_call,
                   brioi_key=accounts.brioi_key, loopling_key=accounts.loopling_key,
                   budget_read=accounts.budget_read, director=decide, settlement=_no_fallback)
        worker = host._worker
        worker.settlement = PilotBilling.from_connections(
            higgsfield=worker.higgsfield, loopling=worker.loopling, brioi_read=brioi_read,
            higgsfield_read=higgsfield_read, brioi_transport=host._paid.transports)
        return host

    def inspect(self, provider):
        """Read-only connection check on a disposable host. No trial, grant or preflight.

        The throwaway identity and price do not bind any future submission.
        """
        require(provider in self._accounts, "Unsupported provider")
        live = self._current()
        pilot_binding._evidence(lambda: live)
        with db.connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            current = pilot_readiness._active(conn)
            require(current and current.epoch == live["epoch"] and pilot_readiness._schema(conn) == "verified"
                    and all(pilot_readiness._queue(conn, current).values()), "Pilot not clear")
        scope = replace(current, take=pilot_scope.TAKES[provider])
        request = ledger.Request(scope, PILOT.remote_work, str(uuid4()), str(uuid4()), provider,
                                 self._accounts[provider], draft_pilot.PROMPT,
                                 loopling_mcp=provider == "loopling",
                                 budget_key_sha=self._paid.brioi_key_sha() if provider == "brioi" else None)
        pilot_review.verify_worker_scope(request)
        if provider == "higgsfield":
            quote = self._worker.higgsfield.prepare(request).quote
        else:
            limit = loopling_dispatch.pilot_limit(provider)
            if provider == "loopling":
                quote = loopling_dispatch.prepare(request, self._paid.loopling, limit).quote
            else:
                quote = brioi_budget.inspect(request, self._paid.budget_check, limit)
                require(self._paid.transports.verify_budget_quota(request, limit) is None, "Quota unavailable")
        ledger.validate_quote(request, quote)
        return dict(provider=provider, take=scope.take, expires=quote.expires.isoformat(),
                    estimate_usd=str(getattr(quote, "expected_usd", quote.usd)),
                    allowed=False, submissions=0, max_live_spend_usd="0")

    def reconcile(self, request):
        """Resume only a known durable trial. Never call submit even if the row is missing."""
        require(type(request) is ledger.Request and self._accounts.get(request.provider) == request.account,
                "Unknown account")
        pilot_scope.route(request)
        if request.provider == "brioi":
            self._paid.verify(request)
        return self._worker.advance(request)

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
