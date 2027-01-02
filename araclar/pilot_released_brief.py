"""Local director copy after panel approval. Never store a release token or create a grant."""
from datetime import datetime
from decimal import Decimal
from html import escape
import json
import os
import sys

from araclar import pilot_approval, pilot_brief, pilot_decision, pilot_release, pilot_review, pilot_revision
from araclar import pilot_socket
from backend import draft_pilot, pilot_binding, pilot_readiness, pilot_snapshot, provider_access
from m3.contract import require


def _host():
    require(os.getenv("PICTAL_PROVIDER_PROJECTION") != "1" and os.getenv("PICTAL_PILOT_SNAPSHOT") != "1",
            "Host evidence required")


def _verify_studio(epoch):
    """Match the fresh panel response in memory. Never copy the epoch or queue rows into the brief."""
    try:
        with pilot_socket.studio():
            local = pilot_readiness.observe(expected_epoch=epoch)
        require(local["revision"] == "v3" and local["schema"] == "verified"
                and all(local[key] is True for key in ("active_v3", "epoch_matches", "jobs_consistent",
                                                       "pilot_trials_clear", "provider_slots_clear"))
                and local["allowed"] is False and local["requires_director"] is True,
                "Studio pilot is not clear")
    except (*pilot_snapshot.INVALID, RuntimeError):
        raise ValueError("Studio pilot verification unavailable") from None


def build(status, *, checked_at=None):
    """Use only a fresh status from current_release. The historical receipt stays unchanged."""
    _host()
    if checked_at is None:
        checked_at = provider_access._now().isoformat()
    epoch, _ = pilot_binding._evidence(lambda: status)
    original, review, mapping, _, receipt = pilot_review._submitted()
    require(pilot_decision._instant(checked_at, provider_access._now()) >= datetime.fromisoformat(receipt["sent"]),
            "Stale release observation")
    # Reuse the original approved policy and caps while taking panel state only from the live read.
    priced = pilot_decision._priced(dict(checked_at=checked_at), original)
    sheet = pilot_review._checklist(dict(priced, review=review, panel_v3=mapping, panel_checked_at=checked_at))
    require(sheet["budget_revision_matches"] and priced.get("live_rate_approved") is True
            and all(row["provider_check"] is True for row in sheet["takes"]), "Incomplete provider evidence")
    prep, offer = priced["preparation"], priced["loopling_mcp"]
    require(offer["billing_key"] == "pilot" and offer["generate_audio"] is True
            and priced["loopling_route"]["settings_sha256"] == sheet["takes"][2]["settings_sha256"],
            "Different quoted route")
    takes = []
    for row, item in zip(sheet["takes"], prep["items"], strict=True):
        provider = row["provider"]
        # Never copy future provider identifiers or private fields into the director sidecar.
        take = {key: row[key] for key in ("provider", "take", "model", "transport", "settings_sha256",
                                         "count", "cap_usd", "provider_check")}
        take.update(model_name=item["model"], decision="pending", fresh_grant_required=True,
                    requires_director=True, allowed=False)
        if provider == "higgsfield":
            take.update(pricing="unlimited", cost_credits=0, estimate_usd="0", credit_fallback=False)
        else:
            take.update(quota_checked_at=priced["quota_checks"][provider], unused_cap_verified=True)
            if provider == "brioi":
                take.update(pricing="variable_budget", estimate_usd=item["price_usd"],
                            rate_checked_at=priced["brioi_terms"]["observed_at"], price_locked=False)
            else:
                take.update(pricing="mcp_quote", estimate_usd=offer["price_usd"], audio_required=True,
                            quoted_at=offer["checked_at"], quote_expires_at=offer["expires_at"])
        takes.append(take)
    _verify_studio(epoch)
    total = sum(Decimal(t["estimate_usd"]) for t in takes)
    require(total == Decimal(prep["total_usd"]) <= Decimal(sheet["combined_cap_usd"])
            and provider_access._now() < datetime.fromisoformat(priced["expires_at"]), "Expired or changed quote")
    pilot = draft_pilot.build_pilot()
    packet = dict(version=1, purpose="director_review_only", revision=mapping["revision"],
                  attempt=mapping["attempt"], plan=mapping["plan"], draft_sha256=mapping["draft_sha256"],
                  submitted_at=receipt["sent"], panel_checked_at=checked_at, panel_stage="APPROVED",
                  release="release_observed", studio_verified=True, active_checks=receipt["counts"]["active"],
                  excluded_checks=receipt["counts"]["excluded"], providers_checked_at=prep["checked_at"],
                  expires_at=priced["expires_at"], shot=pilot["prompt"], seconds=pilot["seconds"],
                  height=pilot["height"], aspect=pilot["aspect"], takes=takes, estimate_usd=prep["total_usd"],
                  combined_cap_usd=sheet["combined_cap_usd"], retry=False, fallback=False, allowed=False,
                  requires_director=True, submissions=0, max_live_spend_usd="0")
    return dict(packet, brief_sha256=pilot_approval._digest(packet))


def _card(take):
    provider = take["provider"]
    if provider == "higgsfield":
        terms = "Unlimited · 0 credits. Stop if capacity is unavailable or any credit use is requested."
    else:
        quota = "Full unused quota verified at " + escape(take["quota_checked_at"]) + "."
        if provider == "brioi":
            terms = ("HappyWan Budget only. The variable charge can exceed the estimate up to the hard cap. "
                     "Reconciliation requires matching task and settled usage records for the exact task ID. "
                     "Missing billing evidence keeps the charge unresolved. "
                     "Rate checked at " + escape(take["rate_checked_at"]) + ". " + quota)
        else:
            terms = (f'MCP quote from {escape(take["quoted_at"])} until {escape(take["quote_expires_at"])}. '
                     f'{quota} Audio is mandatory. Mute it and exclude it from delivery.')
    return f"""<article><small>{escape(take['take'])} · {escape(take['transport'].upper())}</small>
<h3>{escape(provider.title())} · {escape(take['model_name'])}</h3>
<div class="amount">${escape(take['estimate_usd'])}</div>
<p>Hard cap <strong>${escape(take['cap_usd'])}</strong></p>
<p>{terms}</p><p class="accent">Pending · Authorize one take or hold.</p>
<details><summary>Exact settings</summary><code>{escape(take['model'])}</code>
<small>Settings SHA-256</small><code>{escape(take['settings_sha256'])}</code></details></article>"""


def render(packet):
    cards = "".join(_card(row) for row in packet["takes"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pilot_brief._STYLE_HASH}'; base-uri 'none'; form-action 'none'">
<title>Pictal Studio · Director review · v3</title><style>{pilot_brief._STYLE}</style></head>
<body><main><header><strong>Pictal Studio</strong><small>Private · Read-only snapshot</small></header>
<h1>Three takes for your decision</h1>
<p>Pre-production Review · v3 approved by the owner. Shooting release active when checked at
<time>{escape(packet['panel_checked_at'])}</time>. {packet['active_checks']} active checks ·
{packet['excluded_checks']} excluded.
Studio matches the release. Pilot trials and provider slots were clear at review time.</p>
<aside><strong>All three takes are on hold.</strong> No submission or spending is authorized.
Each take requires a fresh preflight and your separate grant for its exact settings and terms.
Refresh all evidence before submission and whenever it expires or changes.</aside>
<section><small>{escape(packet['plan'])} · {packet['seconds']} s · {packet['height']}p · {escape(packet['aspect'])} · Text only</small>
<h2>Ferry pier</h2><blockquote>{escape(packet['shot'])}</blockquote>
<p>Compare picture only. Check both shoes, the yellow line, right-hand contact with the ticket and ferry direction throughout.</p></section>
<section><h2>One decision per provider</h2>
<p>Estimated total <strong>${escape(packet['estimate_usd'])}</strong> · Approved combined ceiling
<strong>${escape(packet['combined_cap_usd'])}</strong>. No retries, fallback or transfers between takes.</p>
<p class="muted">Provider checks at <time>{escape(packet['providers_checked_at'])}</time>.
This snapshot expires at <time>{escape(packet['expires_at'])}</time> or sooner if conditions change. All times UTC.</p>
<div class="grid">{cards}</div></section>
<footer>v3 submitted at {escape(packet['submitted_at'])} · Draft SHA-256
<code>{escape(packet['draft_sha256'])}</code>Director copy SHA-256<code>{escape(packet['brief_sha256'])}</code>
This file cannot record a decision or start a job.</footer></main></body></html>"""


def publish(packet):
    _host()
    digest = packet["brief_sha256"]
    require(digest == pilot_approval._digest({k: v for k, v in packet.items() if k != "brief_sha256"})
            and provider_access._now() < datetime.fromisoformat(packet["expires_at"]), "Changed or stale brief")
    folder = pilot_approval._folder()
    pilot_revision._publish(folder / (digest + ".released.json"), draft_pilot.request_bytes(packet))
    pilot_revision._publish(folder / (digest + ".released.html"), render(packet).encode("utf-8"))


def main(source, args):
    def call(tool, arguments):
        print(json.dumps(dict(tool=tool, arguments=arguments)), flush=True)
        return pilot_decision._read(source)

    try:
        require(args == ["--stdio"], "Explicit panel read required")
        _host()
        checked_at = provider_access._now().isoformat()
        packet = build(pilot_release.current_release(call), checked_at=checked_at)
        publish(packet)
        print(json.dumps({k: packet[k] for k in ("brief_sha256", "expires_at", "release", "allowed",
                                                  "requires_director", "submissions", "max_live_spend_usd")}))
        return 0
    except pilot_snapshot.INVALID:
        print(json.dumps(dict(state="unverified", allowed=False, requires_director=True,
                              submissions=0, max_live_spend_usd="0")))
        return 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main(sys.stdin.buffer, sys.argv[1:]))
