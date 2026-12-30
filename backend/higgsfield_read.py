"""Two read-only MCP tools, through a trusted client's narrow JSONL bridge."""
from datetime import datetime
import json
import re

from backend import provider_access, provider_http


def _read(replies, output, tool, arguments):
    print(json.dumps(dict(tool=tool, arguments=arguments)), file=output, flush=True)
    line = replies.readline(16385)
    if not line.endswith(b"\n") or len(line) > 16384:
        raise ValueError("invalid_response")
    result = provider_http.parse(line)
    if result.get("isError", False) is not False or "error" in result:
        raise ValueError("unavailable")
    return result


def _compatible(model, body):
    if (set(model) != {"id", "output_type", "supports_unlim", "parameters", "aspect_ratios"}
            or model["id"] != body["model"] or model["output_type"] != "video"
            or type(model["supports_unlim"]) is not bool or type(model["parameters"]) is not list
            or type(model["aspect_ratios"]) is not list or body["aspect_ratio"] not in model["aspect_ratios"]):
        return False
    params = {p["name"]: p for p in model["parameters"]}
    if len(params) != len(model["parameters"]) or set(params) != {"mode", "duration", "resolution"}:
        return False
    mode, duration, resolution = params["mode"], params["duration"], params["resolution"]
    return (mode.get("default") == "t2v" and type(mode.get("options")) is list and "t2v" in mode["options"]
            and type(duration.get("min")) is int and type(duration.get("max")) is int
            and 0 < duration["min"] <= body["duration"] <= duration["max"]
            and type(resolution.get("options")) is list and body["resolution"] in resolution["options"])


def _coverage(balance, body, now):
    # The account flag and the model flag alone do not establish this combination.
    keys = {"unlim_available", "unlim_remaining", "unlim_expires_at", "unlimited_line"}
    if set(balance) != keys or type(balance["unlim_available"]) is not bool:
        return "unlimited_unverified"
    remaining, expires = balance["unlim_remaining"], balance["unlim_expires_at"]
    if remaining is not None and (type(remaining) is not int or remaining < 0):
        return "unlimited_unverified"
    if not balance["unlim_available"] or remaining == 0:
        return "unlimited_unavailable"
    if expires is not None:
        end = datetime.fromisoformat(expires)
        if end.tzinfo is None or end <= now:
            return "unlimited_unavailable"
        if end <= now + provider_access.LIFETIME:
            return "unlimited_unverified"
    line = balance["unlimited_line"]
    prefix = "Unlimited generations: available for "
    if type(line) is not str or not line.startswith(prefix):
        return "unlimited_unverified"
    entries = re.split(r", (?=[a-zA-Z0-9_]+(?: \(|, |$))", line[len(prefix):])
    candidates = [e for e in entries if e.split(" ", 1)[0] == body["model"]]
    if len(candidates) != 1:
        return "unlimited_unverified"
    pattern = re.escape(body["model"]) + r" \((\d+p), up to (\d{1,3})s\)"
    match = re.fullmatch(pattern, candidates[0])
    if not match or match[1] != body["resolution"] or int(match[2]) < body["duration"]:
        return "unlimited_unverified"
    return "unlimited_covered"


def probe(replies, output, *, body, now):
    if body.get("model") != "seedance_2_5" or body.get("use_unlim") is not True or body.get("use_credits") is not False:
        return provider_access.empty("pilot_unsupported")
    result = provider_access.empty()
    try:
        model = _read(replies, output, "models_get", dict(model_id=body["model"]))
        if not _compatible(model, body):
            return provider_access.empty("pilot_unsupported")
        result["catalog"] = "listed"
        if not model["supports_unlim"]:
            return dict(result, reason="unlimited_unavailable")
        balance = _read(replies, output, "balance", {})
        reason = _coverage(balance, body, now)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return dict(result, reason="invalid_response")
    return dict(result, access="verified" if reason == "unlimited_covered" else "unverified", reason=reason)
