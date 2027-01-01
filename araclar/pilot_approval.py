"""Private director and console observations for the offline brief only.

These records are never worker grants, panel decisions or transaction quotes.
"""
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import os
import re
import stat
import sys

from backend import db, draft_pilot, pilot_quotes, pilot_record, pilot_snapshot, provider_access, provider_checks
from m3.contract import require


def _folder():
    path = db.data_root() / "pilot" / "approval"
    require(path.resolve() == path, "Invalid approval folder")
    return path


def _digest(value):
    return sha256(draft_pilot.request_bytes(value)).hexdigest()


def _original(path, digest, pilot, caps):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077
                and info.st_size <= 262144, "Invalid original")
        raw = stream.read(262145)
    require(len(raw) == info.st_size and f"<code>{digest}</code>".encode() in raw
            and all(f"<code>{v['request_sha256']}</code>".encode() in raw for v in pilot["variants"]),
            "Wrong original")
    # The originally reviewed v1 sheet predates machine-readable decisions.
    # Its two proposed amounts were the rounded, per-route headroom values.
    headroom = re.findall(rb"<dt>Key headroom needed</dt><dd>([^<]+)</dd>", raw)
    require(headroom == [b"Not applicable", *[("$" + caps[k]).encode() for k in ("brioi", "loopling")]],
            "Different proposed limits")
    return sha256(raw).hexdigest()


def _decision(pilot, review):
    path = _folder() / (pilot["pilot_id"] + ".creative.json")
    try:
        row = pilot_snapshot._read(path)
    except FileNotFoundError:
        return None
    brief, caps = row["brief_sha256"], row["approved_caps_usd"]
    stamp = datetime.fromisoformat(row["recorded_at"])
    require(stamp.tzinfo == timezone.utc and stamp <= provider_access._now()
            and stamp.isoformat(timespec="seconds") == row["recorded_at"]
            and re.fullmatch("[a-f0-9]{64}", brief) and type(caps) is dict
            and set(caps) == {"brioi", "loopling"}
            and all(re.fullmatch(r"(?:0|[1-9][0-9]{0,6})\.[0-9]{2}", v) and Decimal(v) > 0
                    for v in caps.values()), "Invalid director record")
    html = _original(path.with_name(brief + ".html"), brief, pilot, caps)
    expected = dict(version=1, source="director_message", recorded_at=stamp.isoformat(), pilot_id=pilot["pilot_id"],
                    brief_sha256=brief, html_sha256=html, review_sha256=_digest(review), creative_approved=True,
                    approved_caps_usd=caps, allowed=False, max_live_spend_usd="0")
    require(pilot_record._same(row, expected), "Different director record")
    return expected


def _match(decision, current):
    scope = pilot_quotes.scope(current)
    require(scope["pilot_id"] == decision["pilot_id"] and scope["checked_at"] >= decision["recorded_at"]
            and not current.get("cap_blocked"), "Unmatched limits")
    for row in current["items"][1:]:
        cap = decision["approved_caps_usd"][row["provider"]]
        require(row["price_scope"] == "account_rate" and Decimal(row["price_usd"]) <= Decimal(cap),
                "Insufficient or unknown limit")
    return dict(version=1, source="provider_consoles", scope=scope, decision_sha256=_digest(decision),
                matches_approved=dict(brioi=True, loopling=True), allowed=False)


def _limits(decision):
    return _folder() / (decision["pilot_id"] + ".limits.json")


def record_limits(source):
    """Compare fresh, unused key limits from trusted console readback. Save no balances."""
    pilot = draft_pilot.build_pilot()
    decision = _decision(pilot, pilot_snapshot.report())
    require(decision is not None, "No director record")
    # Retire any prior match before a new attempt, including a failed readback.
    path = _limits(decision)
    if path.exists():
        provider_access._store(path, dict(version=1, allowed=False, state="unverified"))
    raw = source.readline(513)
    require(len(raw) <= 512 and raw.count(b"\n") == 1, "One bounded observation required")
    stamp, values = provider_checks._caps(BytesIO(raw), pilot["pilot_id"], provider_access._now())
    current = provider_access.report()
    require(stamp.isoformat() == current["checked_at"]
            and all(values[k] == Decimal(v) for k, v in decision["approved_caps_usd"].items()),
            "Different console values")
    provider_access._store(path, _match(decision, current))


def summary(pilot, review, preparation):
    decision = _decision(pilot, review)
    if decision is None:
        return None
    result = {k: decision[k] for k in ("recorded_at", "brief_sha256", "approved_caps_usd")}
    try:
        current = provider_access.report()
        require(current["checked_at"] == preparation["checked_at"]
                and all(a["price_usd"] == b["price_usd"] and a["provider"] == b["provider"]
                        and b["limit"] != "insufficient"
                        for a, b in zip(current["items"][1:], preparation["items"][1:], strict=True)),
                "Changed evidence")
        observed = pilot_snapshot._read(_limits(decision))
        matched = pilot_record._same(observed, _match(decision, current))
    except pilot_snapshot.INVALID:
        matched = False
    return dict(result, console_match=matched)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] == ["--observe-limits"], "Observation only")
        record_limits(sys.stdin.buffer)
    except pilot_snapshot.INVALID:
        raise SystemExit("Unverified limits") from None
