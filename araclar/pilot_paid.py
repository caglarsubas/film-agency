"""Paid v3 dependencies for a trusted host. No default account, key, rate or permission."""
from hashlib import sha256
from http.client import HTTPSConnection
import re
from threading import Lock

from araclar import brioi_budget
from araclar.loopling_wire import LooplingWire
from araclar.submission_transport import Transports
from backend import draft_pilot, pilot_scope, submission_queue as ledger
from m3.contract import require


_BRIOI = "brioi-budget-pilot"
_LOOPLING = "loopling-pilot"


def _read(loader, prefix):
    # Match the private Mac companion. Never forward an alias, file path or key selector.
    try:
        key = loader()
        if type(key) is str and key.startswith(prefix) and re.fullmatch(r"[!-~]{20,512}", key):
            return key
    except Exception:
        pass
    raise ValueError("Pilot credential unavailable")


class _PilotTransports(Transports):
    """Do not expose the general REST client's alternate routes to this pilot."""

    def _bearer(self, provider, account, budget_key_sha=None):
        require(provider == "brioi" and account == _BRIOI and type(budget_key_sha) is str
                and re.fullmatch("[a-f0-9]{64}", budget_key_sha), "Expected the dedicated Budget key")
        return super()._bearer(provider, account, budget_key_sha)

    def submit(self, provider, account, payload, replay_key, *, before_send, budget_key_sha=None):
        require(provider in ("brioi", "higgsfield"), "Use the dedicated MCP route")
        variant = next(v for v in draft_pilot.build_pilot()["variants"] if v["provider"] == provider)
        require(type(payload) is bytes and payload == draft_pilot.request_bytes(variant["request"]["payload"]),
                "Different pilot request")
        return super().submit(provider, account, payload, replay_key, before_send=before_send,
                              budget_key_sha=budget_key_sha)

    def download(self, provider, account, job, url, path, *, loopling_mcp=False, budget_key_sha=None):
        if provider == "loopling":
            require(account == _LOOPLING and loopling_mcp is True and budget_key_sha is None,
                    "Use the dedicated MCP route")
        return super().download(provider, account, job, url, path, loopling_mcp=loopling_mcp,
                                budget_key_sha=budget_key_sha)


class PaidBindings:
    """Bind fixed zero-argument key readers and a fresh Budget evidence reader to one worker.

    Constructing the dependencies does no I/O. The caller must obtain the T02 fingerprint
    for ledger.prepare from brioi_key_sha(). Never copy it from a report or user input.
    The trusted Budget reader receives a request and a fresh challenge, never a raw key.
    """

    def __init__(self, *, brioi_key, loopling_key, budget_read, mcp_call, https=HTTPSConnection):
        require(all(callable(f) for f in (brioi_key, loopling_key, budget_read, mcp_call, https)),
                "Missing pilot dependency")
        self._brioi_key = brioi_key
        self._budget_read = budget_read
        self._lock = Lock()
        self._pin = None

        def dedicated(account):
            require(account == _LOOPLING, "Wrong MCP account")
            return _read(loopling_key, "lpl_")

        self.loopling = LooplingWire(dedicated, https=https)
        self.transports = _PilotTransports(rest_key=self._rest_key, mcp_call=mcp_call, https=https)

    def _rest_key(self, provider, account):
        require(provider == "brioi" and account == _BRIOI, "Wrong REST account")
        key = _read(self._brioi_key, "sk-")
        digest = sha256(key.encode()).hexdigest()
        with self._lock:
            if self._pin is None:
                self._pin = digest
            require(self._pin == digest, "Changed Budget credential")
        return key

    def brioi_key_sha(self):
        self._rest_key("brioi", _BRIOI)
        return self._pin

    def verify(self, request):
        """Check identity only. Quota, price, panel and director checks remain mandatory."""
        require(type(request) is ledger.Request and request.provider in ("brioi", "loopling"),
                "Expected a paid pilot request")
        pilot_scope.route(request)
        ledger._validate(request)
        if request.provider == "brioi":
            require(request.budget_key_sha == self.brioi_key_sha(), "Unbound Budget request")
        else:
            self.loopling._pinned_key(_LOOPLING)

    def budget_check(self, request, challenge):
        """brioi_budget.inspect additionally checks terms, amounts, timing and continuity."""
        require(type(request) is ledger.Request and request.provider == "brioi", "Expected Budget request")
        ledger._uuid(challenge)
        self.verify(request)
        try:
            row = self._budget_read(request, challenge)
            if (type(row) is brioi_budget.Observation and row.intent == request.identity
                    and row.challenge == challenge and row.key_sha == request.budget_key_sha):
                return row
        except Exception:
            pass
        raise ValueError("No matching Budget observation")
