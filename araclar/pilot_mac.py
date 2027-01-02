"""Opt-in Mac host only. Fixed Keychain aliases and read-only T02 evidence. No dispatch entry point."""
from contextlib import ExitStack, closing
import ctypes as ct
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPSConnection
import os
import sys

from araclar import brioi_budget, brioi_policy, brioi_pricing, loopling_wire, pilot_amendment, pilot_approval
from araclar.pilot_paid import _read
from araclar.submission_transport import Transports
from backend import brioi_read, draft_pilot, pilot_preparation, pilot_scope, pilot_snapshot, provider_access
from backend import submission_queue as ledger
from m3.contract import require


_SERVICE = "Pictal Studio · pilot reads"
_BRIOI = "Brioi · HappyWan Budget"
_LOOPLING = "Loopling · Kling 4.5"


def _copy_password(account, allow_ui):
    """Same generic-password identity as Pictal Quota. Only macOS may ask for access."""
    # Some legacy login-keychain ACL dialogs ignore authentication UI hints.
    # Never touch Security.framework at all without an interactive host.
    require(allow_ui is True and account in (_BRIOI, _LOOPLING) and sys.platform == "darwin"
            and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1", "Mac pilot host required")
    cf = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    sec = ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
    ptr, size = ct.c_void_p, ct.c_long

    def api(lib, name, output, *args):
        func = getattr(lib, name)
        func.restype, func.argtypes = output, args
        return func

    release = api(cf, "CFRelease", None, ptr)
    string = api(cf, "CFStringCreateWithCString", ptr, ptr, ct.c_char_p, ct.c_uint32)
    create = api(cf, "CFDictionaryCreateMutable", ptr, ptr, size, ptr, ptr)
    put = api(cf, "CFDictionarySetValue", None, ptr, ptr, ptr)
    copy = api(sec, "SecItemCopyMatching", ct.c_int32, ptr, ct.POINTER(ptr))
    type_id = api(cf, "CFGetTypeID", ct.c_ulong, ptr)
    data_id = api(cf, "CFDataGetTypeID", ct.c_ulong)
    length = api(cf, "CFDataGetLength", size, ptr)
    data = api(cf, "CFDataGetBytePtr", ptr, ptr)

    def constant(name):
        value = ptr.in_dll(cf if name == "kCFBooleanTrue" else sec, name).value
        require(value, "Missing platform constant")
        return value

    with ExitStack() as owned:
        def retain(value):
            require(value, "Missing Keychain value")
            owned.callback(release, value)
            return value

        # All keys are constant CFString pointers. Keep the two dynamic values alive
        # for the full query since the dictionary has no retain/release callbacks.
        service = retain(string(None, _SERVICE.encode(), 0x08000100))  # kCFStringEncodingUTF8
        alias = retain(string(None, account.encode(), 0x08000100))
        query = retain(create(None, 0, None, None))
        put(query, constant("kSecClass"), constant("kSecClassGenericPassword"))
        put(query, constant("kSecAttrService"), service)
        put(query, constant("kSecAttrAccount"), alias)
        put(query, constant("kSecMatchLimit"), constant("kSecMatchLimitOne"))
        put(query, constant("kSecReturnData"), constant("kCFBooleanTrue"))
        item = ptr()
        require(copy(query, ct.byref(item)) == 0, "Keychain access unavailable")
        value = retain(item.value)
        require(type_id(value) == data_id(), "Unexpected Keychain result")
        count = length(value)
        require(20 <= count <= 512, "Invalid credential length")
        address = data(value)
        require(address, "Missing credential")
        return ct.string_at(address, count).decode("ascii")


def _console(request):
    """Only the current console readback can attest custom single-group routing."""
    pilot, display = draft_pilot.build_pilot(), pilot_snapshot.report()
    prep = pilot_preparation.report()
    decision = pilot_approval.summary(pilot, display, prep)
    require(prep["state"] == "fresh" and pilot_amendment.read(pilot, display)
            and decision and decision["console_match"] is True, "Missing current pilot evidence")
    terms = brioi_pricing.matched(pilot, prep, decision)
    require(terms and terms["budget_only"] is True and terms["unused_cap_match"] is True
            and terms["terms"] == "live_rate_hard_quota" and terms["price_locked"] is False
            and terms["scope"]["checked_at"] == prep["checked_at"]
            and terms["request_sha256"] == pilot["variants"][1]["request_sha256"],
            "Budget routing not verified")
    cap = Decimal(decision["approved_caps_usd"]["brioi"])
    brioi_policy.check(request, cap)
    expires = datetime.fromisoformat(prep["checked_at"]) + provider_access.LIFETIME
    require(expires.tzinfo == timezone.utc and expires - provider_access.LIFETIME <= provider_access._now() < expires,
            "Stale console evidence")
    return terms, cap, expires


def _account_rate(key, https):
    """Match the authenticated model, 480p catalog and the provider's Budget tariff."""
    tariff = None

    def get(path, *, authenticated):
        nonlocal tariff
        host = {("/v1/models", True): "vip.brioi.com", ("/api/pricing", False): "vip.brioi.com",
                ("/en/pricing/data.json", False): "brioi.com"}[path, authenticated]
        headers = {"Accept": "application/json", "Cache-Control": "no-cache, no-store",
                   "Accept-Encoding": "identity"}
        if authenticated:
            headers["Authorization"] = "Bearer " + key
        with closing(https(host, timeout=10)) as conn:
            conn.set_debuglevel(0)
            conn.request("GET", path, headers=headers)
            row = loopling_wire._read(conn.getresponse(), account=True)
        if path == "/api/pricing":
            tariff = row
        return row

    rate = brioi_read.probe(get, routing_group="HappyWan")
    require(rate["access"] == "verified" and rate["price_scope"] == "account_rate" and tariff,
            "Missing account rate")
    model, = (row for row in tariff["data"] if row["model_name"] == "happywan")
    return (brioi_read._amount(model["model_price"]), brioi_read._amount(tariff["group_ratio"]["HappyWan"]),
            Decimal(rate["price_usd"]))


def public_estimate(*, https=HTTPSConnection):
    """Single anonymous MCP estimate. No prompt, references, account or quote reservation."""
    args = dict(model="happywan", resolution="480p", duration=5, count=1, reference_count=0)
    body = draft_pilot.request_bytes(dict(jsonrpc="2.0", id=1, method="tools/call",
                                          params=dict(name="estimate_cost", arguments=args)))
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "Cache-Control": "no-cache, no-store", "Accept-Encoding": "identity"}
    try:
        with closing(https("mcp.brioi.com", timeout=10)) as conn:
            conn.set_debuglevel(0)
            conn.request("POST", "/public", body=body, headers=headers)
            response = conn.getresponse()
            require(response.getheader("Age", "0") == "0", "Cached estimate")
            row = loopling_wire._read(response)
        expected = dict(model=args["model"], billing="per_second", tier=args["resolution"],
                        seconds=args["duration"], count=args["count"])
        require(all(loopling_wire._same(row.get(k), v) for k, v in expected.items())
                and all(loopling_wire._same(row[k], args[k]) for k in row.keys() & args.keys())
                and loopling_wire._same(row.get("referenceCount", 0), 0)
                and row.get("success", True) is True and "error" not in row, "Different estimate")
        unit = brioi_read._amount(row["unitUsd"])
        total = brioi_read._amount(row["estimatedUsd"])
        require(total == unit * 5, "Inconsistent estimate")
        return total
    except Exception:
        pass
    raise ValueError("Brioi estimate unavailable")


class MacPilotAccounts:
    """Pass these three methods to PilotHost explicitly. Construction performs no I/O."""

    def __init__(self, *, allow_keychain_ui=False, https=HTTPSConnection):
        require(type(allow_keychain_ui) is bool, "Explicit Keychain UI preference required")
        self._allow_ui = allow_keychain_ui
        self._https = https

    def brioi_key(self):
        return _read(lambda: _copy_password(_BRIOI, self._allow_ui), "sk-")

    def loopling_key(self):
        return _read(lambda: _copy_password(_LOOPLING, self._allow_ui), "lpl_")

    def budget_read(self, request, challenge):
        try:
            require(type(request) is ledger.Request and request.provider == "brioi", "Expected Budget request")
            ledger._uuid(challenge)
            pilot_scope.route(request)
            ledger._validate(request)
            terms, cap, expires = _console(request)
            observed = provider_access._now()
            key = self.brioi_key()
            require(sha256(key.encode()).hexdigest() == request.budget_key_sha, "Different Budget key")
            unit, multiplier, amount = _account_rate(key, self._https)
            require(unit == Decimal(terms["base_usd_per_second"]) and multiplier == Decimal(terms["group_multiplier"])
                    and 0 < multiplier <= 1 and amount == unit * multiplier * 5 <= cap
                    and public_estimate(https=self._https) == amount, "Changed Budget terms")
            # Read the key again. The quota transport checks the original request fingerprint.
            quota = Transports(rest_key=lambda *_: self.brioi_key(), mcp_call=None, https=self._https)
            quota.verify_budget_quota(request, cap)
            require(_console(request) == (terms, cap, expires) and observed <= provider_access._now() < expires,
                    "Changed console evidence")
            return brioi_budget.Observation(challenge, request.identity, request.budget_key_sha, observed, expires,
                                            "custom", ("HappyWan | Budget",), True, cap, cap, unit, multiplier, amount)
        except Exception:
            pass
        raise ValueError("Budget evidence unavailable")
