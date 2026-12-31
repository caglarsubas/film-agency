"""Read-only pilot checklist. Account rates and proposed headroom never authorize a job."""
from decimal import Decimal, ROUND_CEILING

from backend import draft_pilot, pilot_quotes, pilot_snapshot, provider_access
from backend.pilot_mapping import PILOT, PLAN


def _item(variant, row, checks, blocked):
    name = variant["provider"]
    item = dict(provider=name, model=variant["model"], request_sha256=variant["request_sha256"],
                access="unverified", quote="unverified", price_usd=None,
                required_headroom_usd=None, limit="unverified")
    if name == "higgsfield":
        item["limit"] = "not_applicable"
        if row["reason"] == "unlimited_covered":
            item["access"] = "unlimited"
            if name in checks:
                item["quote"] = "zero_credit_quote"
        return item
    if name == "brioi" and row["access"] == "verified":
        item["access"] = "model_list"
    # Loopling documents one API key for all models. Require a supported, currently
    # available model card as well as /v1/me. Neither guarantees live capacity.
    if (name == "loopling" and row["access"] == "authenticated" and row["catalog"] == "listed"
            and row["reason"] in ("account_rate", "account_only")):
        item["access"] = "catalog_key"
    if row["price_scope"] == "account_rate" and item["access"] != "unverified":
        price = Decimal(row["price_usd"])
        headroom = price.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
        item.update(quote="public_estimate" if name in checks else "account_rate",
                    price_usd=row["price_usd"], required_headroom_usd=format(headroom, "f"),
                    limit="insufficient" if name in blocked else "unverified")
    return item


def report():
    pilot = draft_pilot.build_pilot()
    current = provider_access.report()
    checks = pilot_quotes.matched(current)
    items = [_item(v, row, checks, current.get("cap_blocked", []))
             for v, row in zip(pilot["variants"], current["items"], strict=True)]
    total = headroom = None
    if items[0]["quote"] == "zero_credit_quote" and all(r["price_usd"] for r in items[1:]):
        total = format(sum(Decimal(r["price_usd"]) for r in items[1:]).normalize(), "f")
        headroom = format(sum(Decimal(r["required_headroom_usd"]) for r in items[1:]), "f")
    submission = pilot_snapshot.report()
    matched = (submission.get("state") == "available" and submission.get("stage") == "AWAITING_HUMAN_REVIEW"
               and submission.get("work") == PILOT.remote_work and submission.get("plan") == PLAN
               and submission.get("revision") == PILOT.revision and submission.get("prompt") == pilot["prompt"])
    return dict(view="preparation", version=1, pilot_id=pilot["pilot_id"], work=PILOT.remote_work,
                plan=PLAN, revision=PILOT.revision, allowed=False, network=False, submissions=0,
                max_live_spend_usd="0", state=current["state"], checked_at=current["checked_at"],
                review="awaiting_human_review" if matched else "unverified", release="unverified",
                items=items, total_usd=total, headroom_usd=headroom)
