"""Private, non-executable v3 planning sheet while final provider checks are outstanding."""
from datetime import datetime
from decimal import Decimal
from html import escape
import json
import os
import sys

from araclar import pilot_approval, pilot_brief, pilot_decision, pilot_release, pilot_review, pilot_revision
from araclar.pilot_released_brief import _host
from backend import pilot_binding, pilot_snapshot, provider_access
from m3.contract import require


def build(call):
    _host()
    checked = provider_access._now().isoformat()
    status = pilot_release.current_release(call)
    pilot_binding._evidence(lambda: status)
    original, review, mapping, _, receipt = pilot_review._submitted()
    priced = pilot_decision._priced(dict(checked_at=checked), original)
    sheet = pilot_review._checklist(dict(priced, review=review, panel_v3=mapping, panel_checked_at=checked))
    require(sheet["budget_revision_matches"] and priced.get("live_rate_approved") is True
            and priced["director"]["console_match"] and priced.get("brioi_terms")
            and provider_access._now() < datetime.fromisoformat(sheet["expires_at"]),
            "Missing current terms")
    prep = priced["preparation"]
    rows = []
    for row, item in zip(sheet["takes"], prep["items"], strict=True):
        price = "0" if row["provider"] == "higgsfield" else item["price_usd"]
        require(Decimal(price) <= Decimal(row["cap_usd"]), "Rate exceeds limit")
        rows.append(dict(take=row["take"], provider=row["provider"], model=item["model"],
                         settings=row["settings_sha256"], rate=price, cap=row["cap_usd"],
                         verified=row["provider_check"] is True))
    require(Decimal(prep["total_usd"]) == sum(Decimal(r["rate"]) for r in rows)
            <= Decimal(sheet["combined_cap_usd"]) and rows[0]["verified"]
            and not all(r["verified"] for r in rows), "Use the complete packet when available")
    # An OAuth comparison can inform planning but never clears the pilot key.
    comparison = None
    offer = priced.get("loopling_mcp")
    if offer and offer["billing_key"] == "playground":
        comparison = dict(price=offer["price_usd"], observed=offer["checked_at"], until=offer["expires_at"])
    return dict(playground=comparison, purpose="hold_only", revision=mapping["revision"], plan=mapping["plan"],
                panel_checked_at=checked, active=receipt["counts"]["active"], excluded=receipt["counts"]["excluded"],
                prompt=review["prompt"], takes=rows, total=prep["total_usd"], cap=sheet["combined_cap_usd"],
                checked_at=prep["checked_at"], expires_at=sheet["expires_at"], allowed=False, submissions=0)


def render(data):
    cards = []
    for row in data["takes"]:
        provider = row["provider"]
        terms = {
            "higgsfield": "Unlimited · 0 credits. Recheck capacity immediately before any decision. No credit fallback.",
            "brioi": "HappyWan Budget · variable estimate. Require the dedicated quota and task-level billing source.",
            "loopling": "Account rate. Require a fresh dedicated-key MCP quote and zero holds. Mute required audio.",
        }[provider]
        if provider == "loopling" and data["playground"]:
            comparison = data["playground"]
            terms += (f' The separate Playground MCP quote was ${escape(comparison["price"])} at '
                      f'{escape(comparison["observed"])} until {escape(comparison["until"])}. '
                      'This quote cannot be used with the pilot key.')
        evidence = "Observed" if row["verified"] else "Verification pending"
        cards.append(f"""<article><small>{escape(row['take'])} · {escape(provider.title())}</small>
<h3>{escape(row['model'])}</h3><div class="amount">${escape(row['rate'])}</div>
<p>Hard cap <strong>${escape(row['cap'])}</strong></p><p>{terms}</p>
<p class="accent">{evidence} · Hold</p>
<details><summary>Settings SHA-256</summary><code>{escape(row['settings'])}</code></details></article>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pilot_brief._STYLE_HASH}'; base-uri 'none'; form-action 'none'">
<title>Pictal Studio · v3 · On hold</title><style>{pilot_brief._STYLE}</style></head>
<body><main><header><strong>Pictal Studio</strong><small>Private · Planning copy</small></header>
<h1>Ferry pier · On hold</h1>
<aside><strong>Provider checks are incomplete.</strong> This copy cannot authorize a take.
This sheet submits no jobs. No spending, automatic retries or substitutions.</aside>
<section><small>Pre-production Review · v3 · {escape(data['plan'])}</small>
<h2>Shooting release verified</h2>
<p>Checked at {escape(data['panel_checked_at'])} · {data['active']} active rules · {data['excluded']} excluded.</p>
<blockquote>{escape(data['prompt'])}</blockquote>
<p>One text-only take per provider · 5 seconds · 480p · 16:9. Compare the picture only.
Check both shoes against the line, the ticket in the right hand and the direction of the ferry.</p></section>
<section><h2>Estimated total ${escape(data['total'])}</h2>
<p>Combined ceiling <strong>${escape(data['cap'])}</strong>. No transfers between takes.</p>
<div class="grid">{''.join(cards)}</div>
<p>Rates checked at {escape(data['checked_at'])}. Refresh by {escape(data['expires_at'])} or sooner
if terms change. All times UTC.</p></section>
<footer>After verification, the director decides separately on each take. Each approved operation needs
a new panel check. An estimate cannot settle an invoice.</footer></main></body></html>"""


def publish(data):
    _host()
    require(data["purpose"] == "hold_only" and data["allowed"] is False and data["submissions"] == 0
            and provider_access._now() < datetime.fromisoformat(data["expires_at"]), "Stale or changed sheet")
    path = pilot_approval._folder() / (pilot_approval._digest(data) + ".hold.html")
    pilot_revision._publish(path, render(data).encode())
    return path.name


def main(source, args):
    def call(tool, arguments):
        print(json.dumps(dict(tool=tool, arguments=arguments)), flush=True)
        return pilot_decision._read(source)

    try:
        require(args == ["--stdio"], "Explicit read required")
        data = build(call)
        print(json.dumps(dict(file=publish(data), state="hold_only", allowed=False, submissions=0,
                              refresh_by=data["expires_at"])))
        return 0
    except pilot_snapshot.INVALID:
        print(json.dumps(dict(state="unverified", allowed=False, submissions=0)))
        return 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main(sys.stdin.buffer, sys.argv[1:]))
