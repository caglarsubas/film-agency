"""Explicit local command for a read-only provider snapshot. No worker or submission."""
import argparse
import json
import os
import sys

from backend import brioi_read, draft_pilot, higgsfield_read, loopling_read, provider_access, provider_http


def refresh(*, account=False, replies=None, output=None):
    pilot = draft_pilot.build_pilot()
    checked = provider_access._now()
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
        get = provider_http.reader(name, key=os.environ.get(env) if account else None)
        try:
            rows[name] = adapter.probe(get)
            provider_access._row(next(v for v in pilot["variants"] if v["provider"] == name), rows[name])
        except (ArithmeticError, TypeError, ValueError, KeyError):
            rows[name] = provider_access.empty("invalid_response")
    provider_access.save(pilot["pilot_id"], rows, checked_at=checked)
    return provider_access.report()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--refresh", action="store_true", help="Yalnızca izinli fiyat ve katalog okumaları")
    parser.add_argument("--account", action="store_true", help="Yapılandırılmış API hesabını da salt okunur denetle")
    parser.add_argument("--higgsfield-stdio", action="store_true", help="İki salt okunur MCP yanıtını istemciden al")
    args = parser.parse_args()
    if not args.refresh and (args.account or args.higgsfield_stdio):
        parser.error("Okuma için --refresh gerekli.")
    try:
        result = (refresh(account=args.account, replies=sys.stdin.buffer if args.higgsfield_stdio else None,
                          output=sys.stdout) if args.refresh else provider_access.report())
    except (KeyError, ValueError, TypeError, OSError, RuntimeError):
        print(json.dumps(dict(error="check_failed", allowed=False)))
        return 2
    print(json.dumps(result))
    # A successful account call can coexist with a missing model or a stale tariff.
    higgsfield, brioi, loopling = result["items"]
    complete = (result["state"] == "fresh" and higgsfield["reason"] == "unlimited_covered"
                and brioi["access"] == "verified" and brioi["reason"] == "public_price"
                and loopling["access"] == "authenticated" and loopling["reason"] == "account_only"
                and all(r["catalog"] == "listed" and r["price_usd"] for r in (brioi, loopling)))
    return 0 if complete else 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
