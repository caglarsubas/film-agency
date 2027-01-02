"""Compare a support rate and a console readback with the private pilot. No transaction authority."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
import re
import sys

from araclar import pilot_approval
from backend import draft_pilot, pilot_preparation, pilot_quotes, pilot_record, pilot_snapshot, provider_access
from m3.contract import require


def _file():
    return pilot_approval._folder() / "brioi-budget.json"


def _amount(text):
    require(type(text) is str and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,10})?", text)
            and Decimal(text) > 0, "Invalid observation")
    return Decimal(text)


def _summary(pilot, preparation, decision, observation):
    """Retain no key, balance, correspondence or account identifiers."""
    current = provider_access.report()
    scope = pilot_quotes.scope(current)
    rate = pilot_quotes.matched(current)["brioi"]
    take = pilot["variants"][1]
    require(decision["console_match"] is True and scope["pilot_id"] == pilot["pilot_id"]
            and scope["checked_at"] == preparation["checked_at"] and rate["model"] == "happywan"
            and rate["request_sha256"] == take["request_sha256"], "Changed pilot")
    observed = observation["observed_at"]
    stamp = datetime.fromisoformat(observed)
    require(stamp.tzinfo == timezone.utc and stamp.isoformat(timespec="seconds") == observed
            and datetime.fromisoformat(scope["checked_at"]) <= stamp <= provider_access._now(),
            "Stale key check")
    base, ratio = observation["base_usd_per_second"], observation["group_multiplier"]
    expected = _amount(base) * _amount(ratio) * pilot["seconds"]
    cap = decision["approved_caps_usd"]["brioi"]
    require(expected == _amount(rate["estimatedUsd"]) == _amount(preparation["items"][1]["price_usd"])
            and expected <= _amount(cap), "Different account rate or cap")
    return dict(version=1, scope=scope, request_sha256=rate["request_sha256"], observed_at=observed,
                base_usd_per_second=base, group_multiplier=ratio, budget_only=True, unused_cap_match=True,
                terms="live_rate_hard_quota", price_locked=False, requires_director=True,
                allowed=False, max_live_spend_usd="0")


def record(source):
    """Host only. Invalidate earlier checks even if this observation fails."""
    path = _file()
    provider_access._store(path, dict(allowed=False, state="unverified"))
    raw = source.readline(1025)
    require(len(raw) <= 1024 and raw.endswith(b"\n"), "One bounded observation required")
    observed = json.loads(raw.decode(), object_pairs_hook=provider_access._unique)
    pilot, preparation = draft_pilot.build_pilot(), pilot_preparation.report()
    decision = pilot_approval.summary(pilot, pilot_snapshot.report(), preparation)
    summary = _summary(pilot, preparation, decision, observed)
    cap = decision["approved_caps_usd"]["brioi"]
    expected = dict(pilot_id=pilot["pilot_id"], observed_at=summary["observed_at"],
                    base_usd_per_second=summary["base_usd_per_second"],
                    group_multiplier=summary["group_multiplier"], strategy="custom",
                    groups=["HappyWan | Budget"], quota_usd=cap, remaining_usd=cap,
                    support_confirmed_pre_execution_limit=True, price_locked=False)
    require(pilot_record._same(observed, expected), "Incorrect quota, group or terms")
    provider_access._store(path, summary)


def matched(pilot, preparation, decision):
    try:
        row = pilot_snapshot._read(_file())
        summary = _summary(pilot, preparation, decision, row)
        if pilot_record._same(summary, row):
            return summary
    except pilot_snapshot.INVALID:
        pass
    return None


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] == ["--record"] and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1",
                "Host only")
        record(sys.stdin.buffer)
    except pilot_snapshot.INVALID:
        raise SystemExit("Unverified Budget route. No release.") from None
