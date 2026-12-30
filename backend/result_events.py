"""Strict offline projections for matching one pilot job to one archived output.

The caller checks the account and the prior request binding. An event alone is
never evidence that a file belongs to a shot. Nothing here resolves a URL.
"""
from hashlib import sha256
import re

from backend import draft_pilot


_MODELS = {provider: model_id for provider, _, _, model_id, _ in draft_pilot.TARGETS}


def _require(ok):
    if not ok:
        raise ValueError("Invalid pilot event")


def _fields(row, allowed):
    _require(type(row) is dict and row.keys() <= allowed)


def _identity(row, provider):
    # A compact status may omit the model and prompt. Never allow overrides.
    _require(row.get("model", _MODELS[provider]) == _MODELS[provider]
             and row.get("prompt", draft_pilot.PROMPT) == draft_pilot.PROMPT
             and row.get("error") is None)
    if "request" in row:
        request = row["request"]
        _fields(request, {"prompt", "model"})
        _require(request.get("prompt") == draft_pilot.PROMPT
                 and request.get("model", _MODELS[provider]) == _MODELS[provider])


def _event(provider, response, finished):
    _require(type(provider) is str and provider in _MODELS and type(response) is dict)
    output = None
    common = {"status", "model", "prompt", "request", "error"}
    if provider == "higgsfield":
        # jobs_wait is only a lookup. It cannot establish a job assignment.
        compact = "jobs" in response
        name = "jobs" if compact else "results"
        _fields(response, {name, "error", "prompt", "request"})
        _identity(response, provider)
        rows = response.get(name)
        _require(type(rows) is list and len(rows) == 1)
        row = rows[0]
        if compact:
            _require(finished)
            _fields(row, common | {"index", "job_id", "type", "result_url"})
            response = draft_pilot._wait_response(response, _MODELS[provider])
            output = row.get("result_url")
        else:
            _fields(row, common | {"id", "type"} | ({"results"} if finished else set()))
            if finished:
                _fields(row.get("results"), {"rawUrl"})
                output = row["results"].get("rawUrl")
    else:
        row = response
        allowed = common | {"id", "task_id", "object"}
        if finished:
            container = "metadata" if provider == "brioi" else "video"
            if provider == "brioi" and "result_url" in row:
                # Do not choose between two candidate outputs, even if one is invalid.
                allowed.add("result_url")
                output = row["result_url"]
            else:
                allowed.add(container)
                _fields(row.get(container), {"url"})
                output = row[container].get("url")
        _fields(row, allowed)
    _identity(row, provider)
    event = draft_pilot.decode(provider, response)
    _require(not event["ambiguous"] and event["status"] == ("completed" if finished else "sent"))
    return event["provider_job"], output


def acknowledgment(provider: str, response: dict) -> str:
    """Accept only the initial acknowledgment, without a result or a retry hint."""
    job, _ = _event(provider, response, False)
    return job


def completion(provider: str, response: dict) -> tuple[str, str]:
    """Hash the exact output reference, including the original query and encoding."""
    job, output = _event(provider, response, True)
    _require(type(output) is str and len(output) <= 8192 and output.isprintable())
    url = re.fullmatch(r"https://([A-Za-z0-9.-]{1,253})(?::([0-9]{1,5}))?/[^\\?#\s][^\\#\s]*", output)
    _require(url and (not url[2] or 0 < int(url[2]) <= 65535)
             and not re.search(r"%(?![0-9a-fA-F]{2})", output))
    _require(all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                 for label in url[1].split(".")))
    return job, sha256(output.encode("utf-8")).hexdigest()
