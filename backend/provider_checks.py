"""Explicit local command for a read-only provider snapshot. No worker or submission."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import re
import sys

from backend import brioi_read, draft_pilot, higgsfield_read, loopling_read, mac_account, provider_access, provider_http


def _caps(stream, pilot_id, now):
    """Consume only console-observed amounts and time. No raw console, key or user data."""
    raw = stream.readline(513)
    if not raw.endswith(b"\n") or len(raw) > 512:
        raise ValueError("invalid_caps")
    limits = provider_http.parse(raw)
    if set(limits) != {"pilot_id", "observed_at", "brioi", "loopling"} or limits["pilot_id"] != pilot_id:
        raise ValueError("invalid_caps")
    observed = datetime.fromisoformat(limits["observed_at"])
    if (observed.tzinfo != timezone.utc or observed.isoformat(timespec="seconds") != limits["observed_at"]
            or not timedelta() <= now - observed < provider_access.LIFETIME):
        raise ValueError("invalid_time")
    amounts = {}
    for provider in ("brioi", "loopling"):
        value = limits[provider]
        if type(value) is not str or not re.fullmatch(r"(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,12})?", value):
            raise ValueError("invalid_quota")
        amounts[provider] = Decimal(value)
    return observed, amounts


def refresh(*, account=False, keychain=False, budget_confirmed=False, replies=None, output=None, caps=None):
    if (account and keychain) or ((budget_confirmed or caps is not None) and not keychain):
        raise ValueError("conflicting_auth")
    pilot = draft_pilot.build_pilot()
    checked = provider_access._now()
    amounts = {}
    if caps is not None:
        checked, amounts = _caps(caps, pilot["pilot_id"], checked)
    params = pilot["variants"][0]["request"]["payload"]["params"]
    if (pilot["seconds"], pilot["aspect"], pilot["height"], pilot["reference_kind"],
        [v["model_id"] for v in pilot["variants"]]) != (
            5, "16:9", 480, "text", ["seedance_2_5", "happywan", "kling-4.5"]):
        raise ValueError("scope_changed")
    rows = {"higgsfield": provider_access.empty("not_configured")}
    if replies is not None:
        rows["higgsfield"] = higgsfield_read.probe(replies, output, body=params, now=checked)
    for name, adapter, env in (("brioi", brioi_read, "BRIOI_API_KEY"),
                               ("loopling", loopling_read, "LOOPLING_API_KEY")):
        get = mac_account.reader(name) if keychain else provider_http.reader(name, key=os.environ.get(env) if account else None)
        try:
            options = {"routing_group": "HappyWan"} if budget_confirmed and name == "brioi" else {}
            rows[name] = adapter.probe(get, **options)
            provider_access._row(next(v for v in pilot["variants"] if v["provider"] == name), rows[name])
        except (ArithmeticError, TypeError, ValueError, KeyError):
            rows[name] = provider_access.empty("invalid_response")
    # Only compare exact per-output account rates, never catalog or fixture amounts.
    blocked = [name for name, remaining in amounts.items() if rows[name]["price_scope"] == "account_rate"
               and remaining < Decimal(rows[name]["price_usd"])]
    provider_access.save(pilot["pilot_id"], rows, checked_at=checked, cap_blocked=blocked or None)
    return provider_access.report()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--refresh", action="store_true", help="Yalnızca izinli fiyat ve katalog okumaları")
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument("--keychain", action="store_true", help="Mac’te iki sabit hesap okumasını kullan")
    auth.add_argument("--account", action="store_true", help="Yapılandırılmış API hesabını da salt okunur denetle")
    parser.add_argument("--brioi-budget-confirmed", action="store_true",
                        help="Yalnız bu anahtarın HappyWan Budget grubuyla sınırlı olduğu doğrulandığında")
    parser.add_argument("--higgsfield-stdio", action="store_true", help="İki salt okunur MCP yanıtını istemciden al")
    parser.add_argument("--caps-stdin", action="store_true", help="İlk satırda iki anahtarın kalan limitini karşılaştır")
    args = parser.parse_args()
    if args.caps_stdin and not args.keychain:
        parser.error("Limit denetimi için Mac anahtarı gerekli.")
    if args.brioi_budget_confirmed and not args.keychain:
        parser.error("Grup denetimi için Mac anahtarı gerekli.")
    if not args.refresh and (args.account or args.keychain or args.higgsfield_stdio):
        parser.error("Okuma için --refresh gerekli.")
    try:
        result = (refresh(account=args.account, keychain=args.keychain, budget_confirmed=args.brioi_budget_confirmed,
                          caps=sys.stdin.buffer if args.caps_stdin else None,
                          replies=sys.stdin.buffer if args.higgsfield_stdio else None,
                          output=sys.stdout) if args.refresh else provider_access.report())
    except (KeyError, ValueError, TypeError, OSError, RuntimeError):
        print(json.dumps(dict(error="check_failed", allowed=False)))
        return 2
    print(json.dumps(result))
    # Exit status describes evidence, never authorization to submit a job.
    higgsfield, brioi, loopling = result["items"]
    if result.get("cap_blocked"):
        return 3
    complete = (result["state"] == "fresh" and higgsfield["access"] == "verified"
                and higgsfield["reason"] == "unlimited_covered"
                and brioi["access"] == "verified" and loopling["access"] == "authenticated"
                and all(r["catalog"] == "listed" and r["price_usd"]
                        and r["reason"] == r["price_scope"] == "account_rate" for r in (brioi, loopling)))
    return 0 if complete else 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
