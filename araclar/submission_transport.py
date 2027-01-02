"""Host worker transport for one already authorized 5 s, 480p text request or lookup.

No CLI or default credential source. The caller owns account selection, authorization,
preflight, persistence and reconciliation. Inject a single-call, non-retrying MCP client.
A transport error never means that a job was not created.
"""
from collections.abc import Callable
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPSConnection
import os
from pathlib import Path
import re
from stat import S_ISREG
from time import time
from urllib.parse import urlsplit

from araclar import draft_archive as archive, rest_history
from araclar import loopling_result
from backend import draft_pilot, draft_wire, provider_http


_ROUTES = {
    "brioi": ("vip.brioi.com", "/v1/videos"),
    "loopling": ("loopling.ai", "/v1/video/generations"),
}
_MODELS = {"higgsfield": ("Seedance 2.5", "unlimited", "seedance_2_5"),
           "brioi": ("HappyWan", "standard", "happywan"),
           "loopling": ("Kling 4.5", "text_or_frames", "kling-4.5")}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_QUOTA = "/api/usage/token/"


def _matches_quota(response, units, used):
    """Compare raw Brioi key units. The wallet and rounded MCP display cannot verify this cap."""
    row = response.get("data", response)
    if (type(row) is not dict or any("error" in obj or obj.get("success", True) is not True
                                     for obj in (response, row))):
        return False
    expected = {"total_granted": units, "total_available": units - used, "total_used": used}
    if row is not response and (expected.keys() | {"unlimited_quota", "expires_at"}) & response.keys():
        return False
    if row.get("unlimited_quota") is not False or any(
            type(row.get(k)) is not int or row[k] != n for k, n in expected.items()):
        return False
    expires = row.get("expires_at")
    return expires is None or (type(expires) is int and
                               (expires in (-1, 0) or time() + 900 < expires <= 253402300799))


def _check(provider, account):
    if (type(provider) is not str or provider not in _MODELS
            or type(account) is not str or not _ID.fullmatch(account)):
        raise ValueError("invalid_route")


def _body(provider, payload):
    """Match exact wire bytes, including booleans. Never repair a preflighted payload."""
    if type(payload) is not bytes or not 0 < len(payload) <= 144 * 1024:
        raise ValueError("invalid_payload")
    data = provider_http.parse(payload)
    row = data.get("params") if provider == "higgsfield" else data
    prompt = row.get("prompt") if type(row) is dict else None
    if type(prompt) is not str or not prompt.strip() or re.search(r"[\x00\ud800-\udfff]", prompt):
        raise ValueError("invalid_prompt")
    name, mode, model = _MODELS[provider]
    request = draft_pilot.text_request(dict(provider=provider, model=name, mode=mode, height=480),
                                       model, prompt)
    if draft_pilot.request_bytes(request["payload"]) != payload:
        raise ValueError("payload_mismatch")
    return data


def _job_path(provider, job):
    if provider == "higgsfield":
        if type(job) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", job):
            raise ValueError("invalid_job")
        return None
    lookup = draft_wire.status_request(provider, job)
    path = _ROUTES[provider][1] + "/" + job
    if lookup["operation"] != "GET " + path:
        raise ValueError("invalid_job")
    return path


def _media_target(provider, job, url, *, loopling_mcp=False):
    if loopling_mcp:
        if provider != "loopling":
            raise ValueError("Wrong MCP provider")
        loopling_result.job_id(job)
        path = None
    else:
        path = _job_path(provider, job)
    if type(url) is not str:
        raise ValueError
    if provider == "higgsfield":
        target = archive.child_url(url)
        if url != "https://" + archive.HOST + target:
            raise ValueError
        return archive.HOST, target
    if not rest_history.allowed_url(provider, url):
        raise ValueError
    if provider == "brioi":
        host = _ROUTES[provider][0]
        if url != "https://" + host + path + "/content":
            raise ValueError
        return host, path + "/content"
    parts = urlsplit(url)
    return "media.loopling.ai", parts.path + "?" + parts.query


def _stream(response, output):
    if response.status != 200 or response.getheader("Content-Encoding", "identity").lower() != "identity":
        raise ValueError
    mime = response.getheader("Content-Type", "").split(";")[0].strip().lower()
    length = response.getheader("Content-Length")
    coding = response.getheader("Transfer-Encoding", "").lower()
    if (mime not in ("video/mp4", "application/octet-stream") or coding not in ("", "chunked")
            or (length is not None and (coding or not length.isdecimal() or not 0 < int(length) <= archive.MAX_BYTES))):
        raise ValueError
    limit = archive.MAX_BYTES if length is None else int(length)
    size = 0
    while chunk := response.read(min(archive.CHUNK, limit-size+1)):
        size += len(chunk)
        if size > limit:
            raise ValueError
        output.write(chunk)
    if not size or (length is not None and size != limit):
        raise ValueError
    output.flush()
    os.fsync(output.fileno())


class Transports:
    """One send per call. Return the provider object for the worker's existing decoder."""

    def __init__(self, *, rest_key, mcp_call, https=HTTPSConnection):
        self._rest_key = rest_key
        self._mcp_call = mcp_call
        self._https = https

    def submit(self, provider: str, account: str, payload: bytes, replay_key: str, *,
               before_send: Callable[[], None], budget_key_sha=None) -> dict:
        """Recheck the one-use grant after setup. Only a normal None return permits dispatch."""
        _check(provider, account)
        if budget_key_sha is not None and provider != "brioi":
            raise ValueError("Wrong Budget route")
        if not callable(before_send):
            raise ValueError("missing_send_check")
        body = _body(provider, payload)
        if provider == "higgsfield":
            return self._mcp(account, "generate_video", body, before_send=before_send)
        if provider == "loopling" and (type(replay_key) is not str or not _ID.fullmatch(replay_key)):
            raise ValueError("invalid_replay_key")
        return self._rest(provider, account, "POST", _ROUTES[provider][1], payload, replay_key,
                          before_send=before_send, budget_key_sha=budget_key_sha)

    def poll(self, provider: str, account: str, job: str, *, budget_key_sha=None) -> dict:
        _check(provider, account)
        path = _job_path(provider, job)
        if provider == "higgsfield":
            return self._mcp(account, "jobs_wait", dict(jobs=[dict(index=0, job_id=job)], timeout_seconds=0))
        return self._rest(provider, account, "GET", path, budget_key_sha=budget_key_sha)

    def _bearer(self, provider, account, budget_key_sha=None):
        key = self._rest_key(provider, account)
        if type(key) is not str or not re.fullmatch(r"[!-~]{1,4096}", key):
            raise ValueError
        if account == "brioi-budget-pilot" or budget_key_sha is not None:
            if (provider != "brioi" or account != "brioi-budget-pilot" or type(budget_key_sha) is not str
                    or sha256(key.encode()).hexdigest() != budget_key_sha):
                raise ValueError("Changed Budget key")
        return "Bearer " + key

    def verify_budget_quota(self, request, limit: Decimal) -> None:
        """Read once with the exact T02 key. A match has no dispatch or routing authority."""
        if not self._budget_matches(request, limit, Decimal(0)):
            raise ValueError("budget_quota_unverified")

    def verify_budget_usage(self, request, limit: Decimal, actual: Decimal) -> None:
        """Corroborate an independent final T02 bill. Never derive a charge from key totals."""
        if not self._budget_matches(request, limit, actual):
            raise ValueError("budget_usage_unverified")

    def _budget_matches(self, request, limit, actual):
        try:
            if (request.provider != "brioi" or request.account != "brioi-budget-pilot"
                    or request.budget_key_sha is None
                    or request.wire != draft_pilot.build_pilot()["variants"][1]["request"]
                    or type(limit) is not Decimal or not limit.is_finite()
                    or not 0 < limit <= 100 or limit.as_tuple().exponent < -2
                    or type(actual) is not Decimal or not actual.is_finite()
                    or not 0 <= actual <= limit or actual.as_tuple().exponent < -12):
                return False
            # The API uses 500,000 integer units per USD. Never round near a ceiling.
            numerator, denominator = limit.as_integer_ratio()
            units = numerator * 500_000 // denominator
            numerator, denominator = actual.as_integer_ratio()
            used, remainder = divmod(numerator * 500_000, denominator)
            if remainder:
                return False
            row = self._rest("brioi", request.account, "GET", _QUOTA, budget_key_sha=request.budget_key_sha)
            return _matches_quota(row, units, used)
        except Exception:
            # Keep the key, usage, account metadata and underlying exceptions private.
            return False

    def download(self, provider: str, account: str, job: str, url: str, path: Path, *,
                 loopling_mcp=False, budget_key_sha=None) -> None:
        """Write only to the worker's empty private staging file. Worker verifies before publishing."""
        _check(provider, account)
        try:
            host, target = _media_target(provider, job, url, loopling_mcp=loopling_mcp)
            if not path.is_absolute() or path.resolve().is_relative_to(archive.CODE):
                raise ValueError
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "wb") as output:
                st = os.fstat(output.fileno())
                if (not S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size
                        or st.st_nlink != 1 or st.st_mode & 0o077):
                    raise ValueError
                headers = {"Accept-Encoding": "identity", "Cache-Control": "no-store"}
                if provider == "brioi":
                    headers["Authorization"] = self._bearer(provider, account, budget_key_sha)
                with closing(self._https(host, timeout=45)) as conn:
                    conn.set_debuglevel(0)
                    conn.request("GET", target, headers=headers)
                    _stream(conn.getresponse(), output)
            return
        except Exception:
            # A failed stage is discarded by the caller, never resumed or followed.
            pass
        raise ValueError("download_failed")

    def _mcp(self, account, tool, args, *, before_send=None):
        try:
            if tool == "generate_video" and before_send() is not None:
                raise ValueError
            result = self._mcp_call(account, tool, args)
            if type(result) is dict and result.get("isError", False) is False:
                data = result.get("structuredContent", result)
                if type(data) is dict and len(draft_pilot.request_bytes(data)) <= provider_http.MAX_BYTES:
                    return data
        except Exception:
            # Bridge exceptions may include payloads or signed output URLs.
            pass
        raise ValueError("transport_uncertain")

    def _rest(self, provider, account, method, path, payload=None, replay_key=None, *, before_send=None,
              budget_key_sha=None):
        try:
            fresh = path == _QUOTA or (method == "GET" and provider == "brioi" and budget_key_sha is not None)
            headers = {"Accept": "application/json", "Accept-Encoding": "identity",
                       "Authorization": self._bearer(provider, account, budget_key_sha),
                       "Cache-Control": "no-cache, no-store" if fresh else "no-store"}
            if method == "POST":
                headers["Content-Type"] = "application/json"
                if provider == "loopling":
                    headers["Idempotency-Key"] = replay_key
            with closing(self._https(_ROUTES[provider][0], timeout=30)) as conn:
                conn.set_debuglevel(0)
                if method == "POST":
                    # Both account access and TLS setup may outlast the approved window.
                    conn.connect()
                    if before_send() is not None:
                        raise ValueError
                conn.request(method, path, body=payload, headers=headers)
                response = conn.getresponse()
                statuses = (200, 201, 202) if method == "POST" else (200,)
                if (response.status not in statuses
                        or (fresh and response.getheader("Age", "0") != "0")
                        or response.getheader("Content-Type", "").split(";")[0].strip().lower() != "application/json"
                        or response.getheader("Content-Encoding", "identity").strip().lower() != "identity"):
                    raise ValueError
                raw = response.read(provider_http.MAX_BYTES + 1)
                if len(raw) <= provider_http.MAX_BYTES:
                    return provider_http.parse(raw)
        except Exception:
            # Do not chain callback, HTTP or response errors into the worker's logs.
            pass
        raise ValueError("transport_uncertain")
