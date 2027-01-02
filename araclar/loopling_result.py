"""Validate a single Loopling clip_make or clip_get result without any I/O."""
from datetime import datetime, timezone
from decimal import Decimal
import re

from araclar import rest_history
from m3.contract import require


_STATES = {"queued": "sent", "running": "running", "succeeded": "completed", "failed": "failed"}


def job_id(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value),
            "Invalid Loopling clip ID")
    return value


def _echoes(row, clip, prompt, cents):
    settings = dict(model="kling-4.5", model_id="kling-4.5", prompt=prompt, duration=5, resolution="480p",
                    aspect_ratio="16:9", aspect="16:9", height=480, seconds=5, provider="loopling",
                    generate_audio=True, audio=True, count=1, reference_image_urls=[],
                    first_frame_url=None, last_frame_url=None, quality=None, id=clip, job_id=clip, task_id=clip,
                    price_cents=cents, price=f"${cents // 100}.{cents % 100:02d}")
    for key in (None, "request", "params", "priced_as"):
        if key and key not in row:
            continue
        echo = row if key is None else row[key]
        require(type(echo) is dict and (key != "request" or {"model", "prompt"} <= echo.keys()),
                "Invalid Loopling settings")
        if "duration_s" in echo:
            duration = echo["duration_s"]
            require((type(duration) in (int, float) or type(duration) is Decimal and duration.is_finite())
                    and duration == 5,
                    "Wrong Loopling duration")
        for field in settings.keys() & echo.keys():
            require(type(echo[field]) is type(settings[field]) and echo[field] == settings[field],
                    "Loopling settings changed")


def _video(row):
    url = row.get("video_url")
    expiry = row.get("video_expires_at")
    require(type(url) is str and rest_history.allowed_url("loopling", url)
            and type(expiry) is str and len(expiry) <= 40, "Invalid Loopling video")
    try:
        end = datetime.fromisoformat(expiry)
    except ValueError:
        raise ValueError("Invalid Loopling link expiry") from None
    require(end.tzinfo is not None and end > datetime.now(timezone.utc), "Expired Loopling video")
    require("duration_s" in row, "Missing Loopling duration")
    return url


def parse(response, known, ceiling, prompt):
    """Return clip ID, queue state, temporary URL and terminal USD charge. Never relay provider text."""
    require(type(response) is dict and type(prompt) is str and prompt.strip()
            and type(ceiling) is Decimal and ceiling.is_finite() and 0 < ceiling < 100000
            and ceiling.as_tuple().exponent >= -12 and ceiling * 100 == int(ceiling * 100),
            "Invalid Loopling result context")
    cents = int(ceiling * 100)
    clip = job_id(response.get("id"))
    status = response.get("status")
    require((known is None or job_id(known) == clip) and type(status) is str and status in _STATES,
            "Unexpected Loopling clip or state")
    _echoes(response, clip, prompt, cents)
    state = _STATES[status]
    require(response.get("isError", False) is False and response.get("success", True) is True
            and (state == "failed" or response.get("error") is None)
            and response.get("result_expired", False) is False
            and not any(response.get(k) for k in ("adjustments", "aborted", "results", "images"))
            and all(response.get(k) is None for k in ("image_url", "video", "result_url", "url")),
            "Conflicting Loopling result")
    held = response.get("held_cents", 0)
    charged = response.get("charged_cents", 0)
    require(type(held) is int and type(charged) is int, "Invalid Loopling billing units")
    if state != "completed":
        require(response.get("video_url") is None and response.get("video_expires_at") is None,
                "Unexpected Loopling output")
    if state in ("sent", "running"):
        require(held == cents and charged == 0, "Loopling hold mismatch")
        return clip, state, None, None
    require("charged_cents" in response and held == 0 and 0 <= charged <= cents
            and (state != "failed" or charged == 0), "Loopling settlement mismatch")
    return clip, state, _video(response) if state == "completed" else None, Decimal(charged).scaleb(-2)
