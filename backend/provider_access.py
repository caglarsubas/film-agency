"""Non-authorizing, local-only projection of provider checks. Never refresh over HTTP."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from backend import db, draft_pilot

LIFETIME = timedelta(minutes=15)
REASONS = {"unavailable", "not_configured", "unauthorized", "invalid_response", "model_missing",
           "model_unavailable", "pilot_unsupported", "public_price", "account_rate", "account_only", "price_unverified",
           "unlimited_covered", "unlimited_unverified", "unlimited_unavailable"}
ITEM = {"access", "catalog", "price_usd", "price_scope", "reason", "allowed"}


PROJECTION_DIR = Path("/run/pictal-checks")
MAX_REPORT_BYTES = 8192


def _file() -> Path:
    if os.getenv("PICTAL_PROVIDER_PROJECTION") == "1":
        return PROJECTION_DIR / "access.json"
    return db.data_root() / "provider-checks" / "access.json"


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def empty(reason="unavailable"):
    return dict(access="unverified", catalog="unknown", price_usd=None, price_scope="unknown",
                reason=reason, allowed=False)


def _row(variant, fields):
    if (type(fields) is not dict or set(fields) != ITEM or fields["allowed"] is not False
            or fields["reason"] not in REASONS or fields["catalog"] not in ("listed", "unknown", "missing")
            or fields["access"] not in ("verified", "authenticated", "unverified", "denied")):
        raise ValueError("invalid_response")
    provider = variant["provider"]
    price = fields["price_usd"]
    if fields["price_scope"] == "account_rate" or fields["reason"] == "account_rate":
        required = {"brioi": "verified", "loopling": "authenticated"}
        if (not price or fields["access"] != required.get(provider)
                or fields["reason"] != fields["price_scope"]):
            raise ValueError("invalid_response")
    elif fields["price_scope"] != ("unknown" if price is None else "public"):
        raise ValueError("invalid_response")
    if price is not None and (type(price) is not str or not re.fullmatch(r"(?:0|[1-9]\d{0,4})(?:\.\d{1,12})?", price, re.ASCII)
                              or not price.strip("0.") or fields["catalog"] != "listed"):
        raise ValueError("invalid_response")
    if provider == "higgsfield":
        if (price is not None or fields["access"] not in ("verified", "unverified")
                or (fields["access"] == "verified") != (fields["reason"] == "unlimited_covered")
                or fields["access"] == "verified" and fields["catalog"] != "listed"):
            raise ValueError("invalid_response")
    elif fields["reason"].startswith("unlimited_") or (provider == "loopling" and fields["access"] == "verified"):
        raise ValueError("invalid_response")
    elif provider == "brioi" and fields["reason"] != "account_rate":
        expected = "public_price" if price else "price_unverified"
        if fields["access"] == "authenticated" or (fields["access"] == "verified") != (fields["reason"] == expected):
            raise ValueError("invalid_response")
    elif (fields["reason"] == "account_only" and (fields["access"] != "authenticated" or not price)
          or fields["reason"] in ("not_configured", "unauthorized") and fields["access"] == "authenticated"):
        raise ValueError("invalid_response")
    return dict(provider=provider, model=variant["model"], **fields)


def _view(pilot, *, state="unavailable", stamp=None, rows=None, cap_blocked=None):
    items = [_row(v, empty() if rows is None else rows[v["provider"]]) for v in pilot["variants"]]
    report = dict(view="access", version=1, pilot_id=pilot["pilot_id"], checked_at=stamp, state=state,
                  allowed=False, network=False, max_live_spend_usd="0", items=items)
    if cap_blocked is not None:
        # A limit is evidence against dispatch only. Never encode an approval or balance.
        if (state != "fresh" or type(cap_blocked) is not list or not cap_blocked or
                cap_blocked != [v["provider"] for v in items if v["price_scope"] == "account_rate"
                                and v["provider"] in cap_blocked]):
            raise ValueError("invalid_caps")
        report["cap_blocked"] = cap_blocked
    return report


def save(pilot_id, rows, *, checked_at, cap_blocked=None):
    """Only the standalone checker writes here. Persist no raw replies or balances."""
    pilot = draft_pilot.build_pilot()
    if pilot_id != pilot["pilot_id"] or checked_at.tzinfo != timezone.utc:
        raise ValueError("scope_changed")
    value = _view(pilot, state="fresh", stamp=checked_at.isoformat(timespec="seconds"), rows=rows,
                  cap_blocked=cap_blocked)
    if os.getenv("PICTAL_PROVIDER_PROJECTION") == "1":
        raise ValueError("host_only")
    path = _file()
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    _store(path, value)


def _store(path, value):
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("invalid_path")
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False, encoding="utf-8") as fp:
        try:
            json.dump(value, fp, allow_nan=False)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(fp.name, path)
        finally:
            Path(fp.name).unlink(missing_ok=True)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("invalid_response")
    return result


def decode_report(raw, pilot):
    """One strict schema and lifetime for local files and Compose transfers."""
    try:
        if len(raw) > MAX_REPORT_BYTES:
            return _view(pilot)
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        stamp = value["checked_at"]
        checked = datetime.fromisoformat(stamp)
        if checked.tzinfo != timezone.utc or checked.isoformat(timespec="seconds") != stamp:
            return _view(pilot)
        rows = {item["provider"]: {k: item[k] for k in ITEM} for item in value["items"]}
        clean = _view(pilot, state="fresh", stamp=stamp, rows=rows, cap_blocked=value.get("cap_blocked"))
        if draft_pilot.request_bytes(value) != draft_pilot.request_bytes(clean):
            return _view(pilot)
        age = _now() - checked
        if age < timedelta():
            return _view(pilot)
        if age >= LIFETIME:
            return _view(pilot, state="stale", stamp=stamp)
        return clean
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        return _view(pilot)


def report():
    """Reconstruct the allowed output fields. Stale and malformed caches lose all claims."""
    pilot = draft_pilot.build_pilot()
    try:
        path = _file()
        if path.parent.is_symlink():
            return _view(pilot)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as fp:
            attr = os.fstat(fp.fileno())
            if not stat.S_ISREG(attr.st_mode) or attr.st_mode & 0o077 or attr.st_size > MAX_REPORT_BYTES:
                return _view(pilot)
            return decode_report(fp.read(MAX_REPORT_BYTES + 1), pilot)
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        return _view(pilot)
