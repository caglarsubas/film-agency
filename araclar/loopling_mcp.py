"""Loopling's free single-clip quote, kept separate from the REST worker.

The local Codex client manages OAuth. No key, quote handle, balance or raw
provider content goes to the Studio server or to the director sheet.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import os
import re
import sys

from backend import db, draft_pilot, pilot_quotes, pilot_record, pilot_snapshot, provider_access
from m3.contract import require


def _price(data):
    require(type(data) is dict and "error" not in data and data.get("isError", False) is False
            and type(data["models"]) is list, "Invalid model list")
    rows = [r for r in data["models"] if r["model"] == "kling-4.5"]
    require(len(rows) == 1, "Unconfirmed model")
    row = rows[0]
    times = row["seconds"]
    require(type(times["min"]) is type(times["max"]) is int and 0 < times["min"] <= 5 <= times["max"]
            and type(row["aspect_ratios"]) is list and "16:9" in row["aspect_ratios"]
            and row["audio"] == "always", "Unsupported settings")
    rates = [r["usd_per_second"] for r in row["rates"] if r["resolution"] == "480p"]
    require(len(rates) == 1 and re.fullmatch(r"\$[0-9]{1,5}(?:\.[0-9]{1,10})?", rates[0]), "Unknown price")
    return int((Decimal(rates[0][1:]) * 500).to_integral_value(rounding=ROUND_CEILING))


def _time(value):
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo == timezone.utc, "UTC required")
    return stamp


def _summary(pilot, cents, checked, expires):
    require(type(cents) is int and 0 < cents < 10000000 and checked.tzinfo == timezone.utc
            and checked < expires <= checked + timedelta(minutes=30), "Invalid quote window")
    return dict(version=1, pilot_id=pilot["pilot_id"], provider="loopling", transport="mcp",
                request_sha256=pilot["variants"][2]["request_sha256"], billing_key="playground",
                price_usd=f"{cents // 100}.{cents % 100:02d}", checked_at=checked.isoformat(),
                expires_at=expires.isoformat(), generate_audio=True, rest_compatible=False,
                allowed=False, max_live_spend_usd="0")


def _read_quote(call, pilot, now):
    """Request the approved synthetic text only. Validate every effective setting."""
    try:
        require(pilot_record._same(pilot, draft_pilot.build_pilot()), "Wrong pilot")
        payload = dict(model="kling-4.5", duration=5, resolution="480p", aspect_ratio="16:9",
                       prompt=draft_pilot.PROMPT)
        require(pilot_record._same(pilot["variants"][2]["request"]["payload"], payload), "Changed clip")
        cents = _price(call("clip_models", {}))
        require(cents > 0, "Unknown rate")
        priced = dict(model=payload["model"], duration=5, resolution="480p", aspect_ratio="16:9",
                      generate_audio=True)
        response = call("clip_quote", payload)
        require(type(response) is dict and "error" not in response and response.get("isError", False) is False
                and type(response["quote"]) is str and response["quote"].strip()
                and response["enough"] is True and response.get("at_most", False) is False
                and type(response["price_cents"]) is int and response["price_cents"] == cents
                and response["price"] == f"${cents // 100}.{cents % 100:02d}"
                and pilot_record._same(response["priced_as"], priced), "Invalid quote")
        return (_summary(pilot, cents, now() if callable(now) else now, _time(response["quote_ends_at"])),
                response["quote"])
    except pilot_snapshot.INVALID:
        raise ValueError("Unverified Loopling quote") from None


def quote(call, pilot, now):
    return _read_quote(call, pilot, now)[0]


def _file(*, dedicated=False):
    folder = db.data_root() / "pilot" / "approval"
    require(folder.resolve() == folder, "Private folder required")
    return folder / ("loopling-key-mcp.json" if dedicated else "loopling-mcp.json")


def matched(pilot, preparation, now, *, dedicated=False):
    """Replay only a filtered observation for the current checks. No REST authority."""
    try:
        data = pilot_snapshot._read(_file(dedicated=dedicated))
        current = provider_access.report()
        row = data["offer"]
        start, end = _time(row["checked_at"]), _time(row["expires_at"])
        require(current["checked_at"] == preparation["checked_at"] and current["state"] == "fresh"
                and _time(current["checked_at"]) <= start <= now < end
                and re.fullmatch(r"[0-9]{1,5}\.[0-9]{2}", row["price_usd"]), "Stale result")
        expected = _summary(pilot, int(row["price_usd"].replace(".", "")), start, end)
        if dedicated:
            expected["billing_key"] = "pilot"
        require(pilot_record._same(data, dict(scope=pilot_quotes.scope(current), offer=expected)),
                "Different scope")
        return expected
    except pilot_snapshot.INVALID:
        return None


def collect(reader, *, dedicated=False):
    from araclar import pilot_approval

    pilot = draft_pilot.build_pilot()
    require(pilot_approval._decision(pilot, pilot_snapshot.report()) is not None, "Missing creative approval")
    path = _file(dedicated=dedicated)
    provider_access._store(path, dict(allowed=False, state="unverified"))
    scope = pilot_quotes.scope(provider_access.report())
    with reader() as call:
        offer = quote(call, pilot, provider_access._now)
    require(_time(offer["checked_at"]) <= provider_access._now() < _time(offer["expires_at"])
            and scope == pilot_quotes.scope(provider_access.report()), "Evidence changed")
    if dedicated:
        offer["billing_key"] = "pilot"
    provider_access._store(path, dict(scope=scope, offer=offer))
    return offer


if __name__ == "__main__":
    from araclar.loopling_reader import connect, dedicated, profile

    os.umask(0o077)
    try:
        if sys.argv[1:] == ["--configure"]:
            profile(create=True)
            print("Local quote profile configured. OAuth requires separate login.")
        elif sys.argv[1:] == ["--pilot-quote"]:
            print(draft_pilot.request_bytes(collect(dedicated, dedicated=True)).decode())
        else:
            require(sys.argv[1:] == ["--quote"], "Explicit command required")
            print(draft_pilot.request_bytes(collect(connect)).decode())
    except (*pilot_snapshot.INVALID, RuntimeError):
        raise SystemExit("Loopling MCP check unavailable. No release.") from None
