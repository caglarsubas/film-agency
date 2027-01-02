"""Read-only pilot key checks. Keep keys, wallet amounts and the quote handle inside the Mac helper."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from araclar import brioi_pricing, loopling_mcp, pilot_amendment, pilot_approval
from backend import draft_pilot, pilot_preparation, pilot_quotes, pilot_record, pilot_snapshot, provider_access
from m3.contract import require


def _file(provider):
    require(provider in ("brioi", "loopling"), "Unsupported pilot key")
    return pilot_approval._folder() / (provider + "-quota.json")


def _native(provider, payload):
    """Launch only the fixed quota projections. No key, command, URL or model from stdin."""
    _file(provider)
    bundle = Path.home() / "FilmAgencyData" / "Pictal Quota.app"
    exe = bundle / "Contents/MacOS/Pictal Quota"
    for path in (bundle, exe):
        info = path.stat()
        require(path.resolve() == path and info.st_uid == os.getuid() and not info.st_mode & 0o022,
                "Private quota companion required")
    try:
        result = subprocess.run([str(exe), "--" + provider], input=draft_pilot.request_bytes(payload),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=bundle,
                                timeout=360, env={"PATH": "/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        raise ValueError("Quota check timed out") from None
    require(result.returncode == 0 and len(result.stdout) <= 5120, "No verified quota")
    return result.stdout


def _parse(raw, provider, payload, pilot):
    require(type(raw) is bytes and raw.endswith(b"\n") and len(raw) <= 5120, "Missing quota")
    lines = raw[:-1].split(b"\n")
    require(len(lines) == (3 if provider == "loopling" else 1), "Unexpected quota response")
    row, *more = [json.loads(line.decode(), object_pairs_hook=provider_access._unique) for line in lines]
    require(pilot_record._same(row, dict(**payload, provider=provider, unused=True, allowed=False)),
            "Changed challenge, limit or usage")
    if provider == "brioi":
        return None
    models, quote = more
    require(quote["quote"] == "observed" and quote["price_cents"] <= payload["cents"], "Over limit or unredacted")

    def reader(name, args):
        if name == "clip_models" and args == {}:
            return models
        require(name == "clip_quote" and pilot_record._same(args, pilot["variants"][2]["request"]["payload"]),
                "Unexpected settings")
        return quote

    return dict(loopling_mcp.quote(reader, pilot, provider_access._now), billing_key="pilot")


def _scope(provider, pilot, prep):
    display = pilot_snapshot.report()
    approval = pilot_amendment.read(pilot, display)
    decision = pilot_approval.summary(pilot, display, prep)
    scope = pilot_quotes.scope(provider_access.report())
    require(approval and decision and decision["console_match"] and scope["pilot_id"] == pilot["pilot_id"]
            and prep["state"] == "fresh" and scope["checked_at"] == prep["checked_at"]
            and prep["allowed"] is False and prep["submissions"] == 0 and prep["max_live_spend_usd"] == "0",
            "Pilot, amendment and current console evidence required")
    evidence = brioi_pricing.matched(pilot, prep, decision)
    require(evidence, "Check the Budget route first")
    cap = Decimal(decision["approved_caps_usd"][provider])
    return dict(scope=scope, amendment_sha256=pilot_approval._digest(approval),
                terms_sha256=pilot_approval._digest(evidence), provider=provider), int(cap * 100)


def _summary(base, checked, offer):
    stamp = datetime.fromisoformat(checked)
    require(stamp.tzinfo == timezone.utc and stamp.isoformat(timespec="seconds") == checked
            and datetime.fromisoformat(base["scope"]["checked_at"]) <= stamp <= provider_access._now(),
            "Stale quota")
    require((base["provider"] == "loopling") == (offer is not None), "Different quote")
    return dict(base, version=1, checked_at=checked, unused_cap_match=True,
                quote_sha256=pilot_approval._digest(offer) if offer else None,
                allowed=False, requires_director=True, max_live_spend_usd="0")


def matched(provider, pilot, prep):
    try:
        saved = pilot_snapshot._read(_file(provider))
        base, cents = _scope(provider, pilot, prep)
        offer = None
        if provider == "loopling":
            offer = loopling_mcp.matched(pilot, prep, provider_access._now(), dedicated=True)
            require(offer and Decimal(offer["price_usd"]) * 100 <= cents, "Recheck quote")
        expected = _summary(base, saved["checked_at"], offer)
        if pilot_record._same(saved, expected):
            return expected
    except pilot_snapshot.INVALID:
        pass
    return None


def collect(provider, *, reader=_native):
    """Fail closed even when a repeat read fails or the scope changes during Keychain access."""
    path = _file(provider)
    pending = dict(allowed=False, state="unverified")
    provider_access._store(path, pending)
    if provider == "loopling":
        provider_access._store(loopling_mcp._file(dedicated=True), pending)
    pilot, prep = draft_pilot.build_pilot(), pilot_preparation.report()
    base, cents = _scope(provider, pilot, prep)
    payload = dict(cents=cents, challenge=str(uuid4()))
    raw = reader(provider, payload.copy())
    offer = _parse(raw, provider, payload, pilot)
    require((base, cents) == _scope(provider, pilot, pilot_preparation.report()), "Scope changed during read")
    row = _summary(base, provider_access._now().isoformat(), offer)
    if offer:
        provider_access._store(loopling_mcp._file(dedicated=True), dict(scope=base["scope"], offer=offer))
    provider_access._store(path, row)
    require(matched(provider, pilot, prep) == row, "Changed evidence")
    return dict(provider=provider, unused_cap_match=True, allowed=False,
                price_usd=offer["price_usd"] if offer else None, quote_ends=offer["expires_at"] if offer else None)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] in (["--brioi"], ["--loopling"]) and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1",
                "Choose one pilot key on this Mac")
        print(json.dumps(collect(sys.argv[1][2:])))
    except pilot_snapshot.INVALID:
        raise SystemExit("Quota check unavailable. No production authorization.") from None
