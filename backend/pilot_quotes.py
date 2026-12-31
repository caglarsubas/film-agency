"""Match filtered, read-only estimates to the current pilot. No provider clients or authorizations."""
from decimal import Decimal
from hashlib import sha256
import json
import os
import stat
import sys

from backend import draft_pilot, pilot_snapshot, provider_access as access


def scope(current):
    if current["state"] != "fresh":
        raise ValueError("expired")
    return dict(pilot_id=current["pilot_id"], checked_at=current["checked_at"],
                access_sha256=sha256(draft_pilot.request_bytes(current)).hexdigest())


def _validate(data, current):
    """Reconstruct the only allowed evidence. Never accept a quote handle, key or raw response."""
    clean = scope(current)
    pilot = draft_pilot.build_pilot()
    h, b, _ = pilot["variants"]
    entitlement, rate, _ = current["items"]
    if current["pilot_id"] != pilot["pilot_id"] or type(data) is not dict:
        raise ValueError("scope_changed")
    if "higgsfield" in data and entitlement["reason"] == "unlimited_covered":
        clean["higgsfield"] = dict(request_sha256=h["request_sha256"], model=h["model_id"],
                                   quote_ref_present=True, cost=dict(credits=0, credits_exact=0),
                                   changes=[], error=False)
    if "brioi" in data and rate["price_scope"] == "account_rate":
        total = Decimal(rate["price_usd"])
        unit = total / pilot["seconds"]
        clean["brioi"] = dict(request_sha256=b["request_sha256"], model=b["model_id"],
                              billing="per_second", tier="480p", seconds=pilot["seconds"],
                              count=1, reference_count=0, unitUsd=format(unit.normalize(), "f"),
                              estimatedUsd=format(total.normalize(), "f"))
    if (not {"higgsfield", "brioi"}.intersection(clean)
            or draft_pilot.request_bytes(clean) != draft_pilot.request_bytes(data)):
        raise ValueError("unmatched_quote")
    return clean


def _file():
    path = access._file().with_name("quotes.json")
    if path.parent.is_symlink():
        raise ValueError("invalid_directory")
    if os.getenv("PICTAL_PROVIDER_PROJECTION") == "1":
        attr = path.parent.stat()
        if attr.st_uid != os.getuid() or stat.S_IMODE(attr.st_mode) != 0o700:
            raise ValueError("invalid_directory")
    return path


def matched(current):
    if current["state"] != "fresh":
        return {}
    try:
        return _validate(pilot_snapshot._read(_file()), current)
    except pilot_snapshot.INVALID:
        return {}


def main(args, source, target):
    try:
        current = access.report()
        container = os.getenv("PICTAL_PROVIDER_PROJECTION") == "1"
        if args == ["--scope"] and not container:
            value = scope(current)
        elif args == ["--export"] and not container:
            value = matched(current)
            if not value:
                return 2
        elif args == (["--import"] if container else ["--record"]):
            raw = source.read(access.MAX_REPORT_BYTES + 1)
            if len(raw) > access.MAX_REPORT_BYTES:
                return 2
            value = _validate(json.loads(raw.decode("utf-8"), object_pairs_hook=access._unique), current)
            access._store(_file(), value)
            return 0 if matched(access.report()) == value else 2
        else:
            return 2
        target.write(draft_pilot.request_bytes(value) + b"\n")
        return 0
    except pilot_snapshot.INVALID:
        return 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer))
