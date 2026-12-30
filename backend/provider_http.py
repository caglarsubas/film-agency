"""Bounded, read-only HTTPS transport for the independent pilot checker only.

No arbitrary URL, proxy, redirect, cookie jar, POST, request body or retry.
The Studio application never imports this module to refresh provider data.
"""
from decimal import Decimal
from http.client import HTTPException, HTTPSConnection
import json
import re


# A credential can be attached to exactly one host and path per provider.
_ENDPOINTS = {
    ("brioi", "/en/pricing/data.json", False): "brioi.com",
    ("brioi", "/api/pricing", False): "vip.brioi.com",
    ("brioi", "/v1/models", True): "vip.brioi.com",
    ("loopling", "/v1/models/kling-4.5", False): "loopling.ai",
    ("loopling", "/v1/me", True): "loopling.ai",
}
MAX_BYTES = 768 * 1024


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _invalid(_):
    raise ValueError


def _decimal(number):
    value = Decimal(number)
    if not value.is_finite() or abs(value.adjusted()) > 32:
        raise ValueError
    return value


def parse(raw):
    try:
        data = json.loads(raw.decode("utf-8"), parse_float=_decimal, parse_constant=_invalid,
                          object_pairs_hook=_unique)
    except (ValueError, ArithmeticError, RecursionError):
        raise ValueError("invalid_response") from None
    if type(data) is not dict:
        raise ValueError("invalid_response")
    return data


def reader(provider, *, key=None):
    if provider not in ("brioi", "loopling"):
        raise ValueError("unknown_provider")

    def get(path, *, authenticated):
        if type(path) is not str or type(authenticated) is not bool:
            raise ValueError("unsupported_read")
        host = _ENDPOINTS.get((provider, path, authenticated))
        if not host:
            raise ValueError("unsupported_read")
        headers = {"Accept": "application/json", "User-Agent": "Pictal-Studio/1 (read-only)",
                   "Cache-Control": "no-cache"}
        if authenticated:
            if type(key) is not str or not re.fullmatch(r"[!-~]{1,4096}", key):
                raise ValueError("not_configured")
            headers["Authorization"] = "Bearer " + key
        conn = HTTPSConnection(host, timeout=10)
        try:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            status = response.status
            if status == 200:
                if response.getheader("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                    raise ValueError("invalid_response")
                data = response.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ValueError("invalid_response")
                return parse(data)
        except (OSError, HTTPException):
            raise ValueError("unavailable") from None
        finally:
            conn.close()
        if status in (401, 403):
            raise ValueError("unauthorized")
        if status == 404:
            raise ValueError("not_found")
        raise ValueError("unavailable")

    return get
