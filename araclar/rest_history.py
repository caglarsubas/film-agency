"""Read already known video jobs through the dedicated local Mac helper.

Neither provider publishes an account-wide clip list in its REST reference.
The caller owns the job ledger. Never infer job IDs, print returned rows or
save a signed media URL. This module cannot create a job or access a key.
"""
from datetime import datetime
from itertools import islice
import os
from pathlib import Path
import re
from stat import S_ISREG
import subprocess
import sys
from urllib.parse import urlsplit

from backend import draft_wire, provider_http


APP = Path.home() / "FilmAgencyData" / "Pictal History.app"
MAX_JOBS = 500
_BRIOI = "https://vip.brioi.com/v1/videos/"
_LOOPLING = "https://media.loopling.ai/"
_FIELDS = {"id", "model", "created", "url", "prompt_sha256"}


def allowed_url(provider, url) -> bool:
    """Only Brioi's exact API stream or a signed Loopling delivery URL."""
    if not isinstance(url, str) or not url.isascii() or not 0 < len(url) <= 8192:
        return False
    if provider == "brioi":
        match = re.fullmatch(re.escape(_BRIOI) + r"(task_[A-Za-z0-9][A-Za-z0-9_-]{0,122})/content", url)
        return bool(match)
    if provider != "loopling" or not url.startswith(_LOOPLING):
        return False
    if not url.isprintable() or re.search(r"[\\#\s]|%(?![A-Fa-f0-9]{2})", url):
        return False
    parts = urlsplit(url)
    return bool(parts.query and re.fullmatch(r"/[a-zA-Z0-9_./~-]+", parts.path)
                and all(s not in ("", ".", "..") for s in parts.path[1:].split("/")))


def _helper(provider, job, stream=None):
    # One job per process. IDs travel on stdin and the helper repeats path checks.
    draft_wire.status_request(provider, job)
    if sys.platform != "darwin" or not APP.is_dir():
        raise ValueError("not_configured")
    binary = APP / "Contents/MacOS/Pictal History"
    try:
        for path in (APP, APP / "Contents", binary.parent, binary):
            info = path.lstat()
            if path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise ValueError("unavailable")
        mode = "--video" if stream is None else "--content"
        result = subprocess.run([binary, mode, provider], input=job.encode("ascii"),
                                stdout=subprocess.PIPE if stream is None else stream,
                                stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"},
                                timeout=25 if stream is None else 190, cwd=APP)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("unavailable") from None
    if result.returncode:
        raise ValueError({2: "not_configured", 4: "unauthorized", 5: "rate_limit"}.get(
            result.returncode, "unavailable"))
    return result.stdout


def download_content(job, stream):
    """Stream a Brioi result to a fresh private staging file. Caller verifies and publishes it."""
    info = os.fstat(stream.fileno())
    if not S_ISREG(info.st_mode) or info.st_size or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("unsafe_stage")
    _helper("brioi", job, stream)
    if not 0 < os.fstat(stream.fileno()).st_size <= 1024**3:
        raise ValueError("unavailable")


def _created(value):
    if type(value) is str:
        try:
            stamp = datetime.fromisoformat(value)
            if stamp.tzinfo is not None:
                value = int(stamp.timestamp())
        except (ValueError, OSError, OverflowError):
            return 0
    return value if type(value) is int and 0 <= value <= 253402300799 else 0


def _read(provider, job):
    raw = _helper(provider, job)
    if not raw or len(raw) > 16384:
        raise ValueError("invalid_response")
    row = provider_http.parse(raw)
    if (row.keys() - {"draft"} != _FIELDS or row["id"] != job or type(row.get("draft", False)) is not bool
            or type(row["model"]) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", row["model"])
            or type(row["prompt_sha256"]) is not str or not re.fullmatch(r"(?:[a-f0-9]{64})?", row["prompt_sha256"])
            or not allowed_url(provider, row["url"])
            or (provider == "brioi" and row["url"] != _BRIOI + job + "/content")):
        raise ValueError("invalid_response")
    row["created"] = _created(row["created"])
    return row


def collect(provider, jobs=()) -> tuple[list[dict], str]:
    """Read each supplied ID at most once. Empty input makes no network calls."""
    if provider not in ("brioi", "loopling"):
        return [], "unsupported"
    if isinstance(jobs, (str, bytes, dict)):
        return [], "partial"
    result, seen, failures = [], set(), False
    for index, job in enumerate(islice(jobs, MAX_JOBS + 1)):
        if index == MAX_JOBS:
            return result, "partial"
        if type(job) is not str:
            failures = True
            continue
        if job in seen:
            continue
        seen.add(job)
        try:
            result.append(_read(provider, job))
        except ValueError as exc:
            if str(exc) in ("unauthorized", "not_configured", "rate_limit"):
                code = "unavailable" if str(exc) == "rate_limit" else str(exc)
                return result, "partial" if result else code
            failures = True
    return result, "partial" if failures else "known_only"
