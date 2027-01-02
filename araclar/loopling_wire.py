"""Single-request Loopling MCP transport for a dedicated, capped pilot key.

No ambient credentials, redirects, OAuth fallback, retries or logging. The host
supplies the account resolver and must revalidate the dispatch at send time.
"""
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPSConnection
from threading import Lock
import re

from araclar.loopling_result import job_id
from backend import draft_pilot, provider_http
from m3.contract import require


def _body(name, args, before_send):
    require(type(name) is str and type(args) is dict, "Invalid tool")
    if name == "clip_models":
        expected = {}
    elif name == "clip_get":
        expected = dict(id=job_id(args.get("id")), wait_s=0)
    else:
        require(name in ("clip_quote", "clip_make"), "Unknown tool")
        expected = draft_pilot.build_pilot()["variants"][2]["request"]["payload"].copy()
        if name == "clip_make":
            quote = args.get("quote")
            require(callable(before_send) and type(quote) is str and 1 <= len(quote) <= 200
                    and quote.isprintable() and quote.strip() == quote and quote != "observed",
                    "Missing dispatch authorization")
            expected["quote"] = quote
    require(name == "clip_make" or before_send is None, "Unexpected dispatch callback")
    require(draft_pilot.request_bytes(args) == draft_pilot.request_bytes(expected), "Unexpected settings")
    # Freeze the exact parameters before calling the host or connecting.
    return draft_pilot.request_bytes(dict(jsonrpc="2.0", id=1, method="tools/call",
                                          params=dict(name=name, arguments=expected)))


def _event(raw):
    """One finite message. Never follow a stream resume or reconnect instruction."""
    fields = {}
    for line in raw.replace(b"\r\n", b"\n").split(b"\n"):
        if not line or line.startswith(b":"):
            continue
        key, sep, value = line.partition(b":")
        require(sep and key in (b"event", b"data", b"id") and key not in fields, "Ambiguous event")
        fields[key] = value.lstrip(b" ")
    require(fields.get(b"event", b"message") == b"message", "Unexpected event")
    return fields[b"data"]


def _same(a, b):
    # Both have already passed the strict JSON reader. Keep true distinct from 1.
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _decode(raw):
    envelope = provider_http.parse(raw)
    require(set(envelope) == {"jsonrpc", "id", "result"} and envelope["jsonrpc"] == "2.0"
            and type(envelope["id"]) is int and envelope["id"] == 1, "Unexpected JSON-RPC result")
    result = envelope["result"]
    require(type(result) is dict and "error" not in result and result.get("isError", False) is False,
            "Tool error")
    data = result.get("structuredContent")
    if "structuredContent" in result:
        require(type(data) is dict, "Invalid structured content")
    if "content" in result and result["content"] != []:
        block, = result["content"]
        require(block["type"] == "text" and type(block["text"]) is str, "Unexpected content")
        text = provider_http.parse(block["text"].encode())
        require(data is None or _same(data, text), "Conflicting tool content")
        data = text
    require(type(data) is dict and data and data.get("isError", False) is False
            and (data.get("error") is None or data.get("status") == "failed"), "Missing result")
    return data


def _read(response, *, account=False):
    mime = response.getheader("Content-Type", "").split(";")[0].strip().lower()
    encoding = response.getheader("Content-Encoding", "identity").lower()
    size = response.getheader("Content-Length")
    coding = response.getheader("Transfer-Encoding", "").lower()
    require(response.status == 200 and (mime == "application/json" or not account and mime == "text/event-stream")
            and encoding == "identity" and coding in ("", "chunked")
            and (size is None or not coding and size.isdecimal() and 0 < int(size) <= provider_http.MAX_BYTES),
            "Unexpected response")
    raw = response.read(provider_http.MAX_BYTES + 1)
    require(0 < len(raw) <= provider_http.MAX_BYTES and (size is None or int(size) == len(raw)),
            "Incomplete response")
    if account:
        require(response.getheader("Age", "0") == "0", "Cached quota")
        return provider_http.parse(raw)
    return _decode(_event(raw) if mime == "text/event-stream" else raw)


class LooplingWire:
    def __init__(self, key, *, https=HTTPSConnection):
        self._key = key
        self._https = https
        self._pin = None
        self._identity = None
        self._lock = Lock()

    def _pinned_key(self, account):
        key = self._key(account)
        require(type(key) is str and re.fullmatch(r"lpl_[!-~]{16,508}", key), "Invalid pilot key")
        pin = (account, sha256(key.encode()).digest())
        # The dispatch callback needs a second read on this same client.
        # Never hold the pin lock across a network operation or a host callback.
        with self._lock:
            if self._pin is None:
                self._pin = pin
            require(self._pin == pin, "Changed provider account")
        return key

    def verify_quota(self, account, limit):
        """Check the calling key's unused lifetime cap and spendable wallet in integer cents."""
        try:
            require(type(account) is str and account == "loopling-pilot"
                    and type(limit) is Decimal and limit.is_finite() and 0 < limit <= 10**9
                    and limit.as_tuple().exponent >= -2, "Wrong pilot limit")
            cents = int(limit * 100)
            key = self._pinned_key(account)
            headers = {"Authorization": "Bearer " + key, "Accept": "application/json",
                       "Cache-Control": "no-cache, no-store", "Accept-Encoding": "identity", "Connection": "close"}
            with closing(self._https("loopling.ai", timeout=10)) as conn:
                conn.set_debuglevel(0)
                conn.connect()
                conn.request("GET", "/v1/me", headers=headers)
                data = _read(conn.getresponse(), account=True)
            require(data["object"] == "account" and "error" not in data
                    and data.get("success", True) is True, "Unknown account")
            row = data["key"]
            ids = dict(user=data["user_id"], key=row["id"])
            require(all(type(v) is str and v.strip() for v in ids.values())
                    and row.get("prefix", key[:12]) == key[:12], "Wrong key")
            cap, spent, held, balance = row["ink_limit"], row["ink_charged"], row["ink_reserved"], data["ink"]["balance"]
            require(all(type(v) is int for v in (cap, spent, held, balance))
                    and cap == cents and spent == held == 0 and balance >= cents, "Quota unavailable")
            identity = sha256(draft_pilot.request_bytes(ids)).digest()
            with self._lock:
                if self._identity is None:
                    self._identity = identity
                require(self._identity == identity, "Different billing identity")
            return
        except Exception:
            pass
        raise ValueError("quota_unverified")

    def call(self, account, name, args, *, before_send=None):
        try:
            require(type(account) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", account),
                    "Invalid account")
            body = _body(name, args, before_send)
            key = self._pinned_key(account)
            headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json",
                       "Accept": "application/json, text/event-stream", "Cache-Control": "no-store",
                       "Accept-Encoding": "identity", "Connection": "close"}
            with closing(self._https("loopling.ai", timeout=30)) as conn:
                conn.set_debuglevel(0)
                conn.connect()
                if name == "clip_make":
                    require(before_send() is None, "Send check failed")
                conn.request("POST", "/mcp", body=body, headers=headers)
                return _read(conn.getresponse())
        except Exception:
            # A lost acknowledgement can indicate a charged job. Report no
            # internals or raw exceptions, and leave reconciliation to the host.
            pass
        raise ValueError("transport_uncertain")
