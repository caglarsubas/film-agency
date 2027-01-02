"""Read back the submitted pilot amendment without ever calling submit, preflight or a provider."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
import sys

from araclar import pilot_amendment, pilot_approval, pilot_decision, pilot_guide, pilot_revision
from backend import db, draft_pilot, pilot_record, pilot_scope, pilot_snapshot, provider_access
from backend.pilot_mapping import PILOT
from m3.contract import require


def _submitted():
    """Validate submitted content without treating the historical receipt as a release."""
    original, _, display = pilot_decision._documents()
    draft = pilot_revision.build()
    digest = pilot_approval._digest(draft)
    path = pilot_approval._folder() / (digest + ".v3.json")
    same = pilot_record._same
    require(same(draft, pilot_snapshot._read(path)),
            "Different submitted document")
    receipt = pilot_snapshot._read(path.with_suffix(".receipt.json"))
    counts = dict(total=85, active=70, excluded=15, unresolved=0, proposed=70, missing_rules=0,
                  inputs=0, plans=0, risks=0, issues=0)
    sent = receipt["sent"]
    expected = dict(allowed=False, status="EVALUATED", work=PILOT.remote_work, attempt=3,
                    sent=sent, source="Pictal-M1-pilot-v3.json", edition=db.EDITION, verdict="GEÇER",
                    stage="AWAITING_HUMAN_REVIEW", counts=counts, title=PILOT.production,
                    revision="v3", scenes=[PILOT.scene], plans=1, total=0, next_offset=None, duplicate=False)
    stamp = datetime.fromisoformat(sent)
    now = provider_access._now()
    require(same(receipt, expected) and stamp.tzinfo == timezone.utc and
            datetime.fromisoformat(display["submitted_at"]) < stamp <= now, "Unverified v3 receipt")
    amendment = pilot_amendment.read(draft_pilot.build_pilot(), display)
    require(amendment and datetime.fromisoformat(amendment["recorded_at"]) <= stamp, "No scope match")
    checks = draft["t"]["checks"]
    require(all(item["ok"] is False for item in checks.values()) and set(checks) == pilot_scope.ACTIVE
            and original["c"]["v"]["source"] == draft["c"]["v"]["source"], "Changed scope")
    decisions = [dict(id=r["id"], title=r["title"], answer=checks[r["id"]]["answer"],
                      ref=checks[r["id"]]["ref"]) for r in display["decisions"]]
    mapping = dict(version=1, draft_sha256=digest, receipt_sha256=pilot_approval._digest(receipt),
                   revision="v3", attempt=3, work=PILOT.remote_work, sent=sent, plan=display["plan"],
                   stage=receipt["stage"], counts=counts, allowed=False, release="no_release",
                   max_live_spend_usd="0")
    review = dict(display, revision="v3", submitted_at=sent, decisions=decisions)
    return display, review, mapping, draft, receipt


def verify_worker_scope(request):
    """Confirm document identity only. Authorization still requires a fresh PanelGate and Grant."""
    pilot_scope.route(request)
    try:
        _, _, mapping, _, _ = _submitted()
        path = pilot_approval._folder() / (mapping["draft_sha256"] + ".v3.mapping.json")
        saved = pilot_snapshot._read(path)
    except pilot_snapshot.INVALID:
        raise ValueError("Unverified worker submission") from None
    require(pilot_record._same(saved, mapping)
            and mapping["attempt"] == request.scope.attempt and mapping["revision"] == request.scope.revision
            and mapping["plan"] == request.scope.plan and mapping["work"] == request.remote_work,
            "Unmatched worker submission")
    variant = draft_pilot.build_pilot()["variants"][int(request.scope.take[1:]) - 1]
    require(variant["provider"] == request.provider and variant["payload_sha256"] == request.fingerprint,
            "Different pilot settings")


def _verified(observation):
    display, local_review, mapping, draft, receipt = _submitted()
    same = pilot_record._same
    counts = receipt["counts"]
    require(same(draft, observation["draft"]) and
            pilot_decision._instant(observation["checked_at"], provider_access._now()) >=
            datetime.fromisoformat(receipt["sent"]), "Unverified v3 readback")
    for status in (observation["before"], observation["after"]):
        require(pilot_record._reply(status, "BLOCKED") and status["reason"] == "NO_RELEASE"
                and status["project"] == "film-agency" and status["work"] == PILOT.remote_work
                and status["epoch"] == "0" and status["edition"] == db.EDITION and same(status["total"], 85),
                "Changed panel status")
    review = observation["review"]
    require(pilot_record._reply(review, "EVALUATED") and review["items"] == [] and same(review["total"], 0)
            and review["next_offset"] is None, "Outstanding review issues")
    for name in ("inbox", "second_inbox"):
        inbox = observation[name]
        require(pilot_record._inbox(inbox), "Ambiguous inbox")
        for row in (inbox["works"][0], review):
            require(same(pilot_record._metadata(row), pilot_record._metadata(receipt))
                    and same(row["counts"], counts) and row.get("allowed", False) is False
                    and row.get("isError", False) is False and "error" not in row
                    and row.get("active_release") is None and row.get("release") is None,
                    "Changed review")
    return display, local_review, mapping


def _checklist(packet):
    """Hand the director a non-executable index of this revision and its exact take settings."""
    pilot = draft_pilot.build_pilot()
    mapping, proposal = packet["panel_v3"], packet["review_proposal"]
    amendment = packet["budget_amendment"]
    require(amendment["proposal_sha256"] == pilot_approval._digest(proposal)
            and amendment["pilot_id"] == pilot["pilot_id"] and packet["review"]["prompt"] == pilot["prompt"]
            and proposal["retry"] is False and proposal["fallback"] is False, "Different approved proposal")
    priced = packet.get("purpose") != "review_only"
    route = packet.get("loopling_route", {})
    checks = packet.get("quota_checks", {})
    verified = {
        "higgsfield": priced and packet["preparation"]["items"][0].get("quote") == "zero_credit_quote",
        "brioi": priced and bool(packet.get("brioi_terms")) and "brioi" in checks,
        "loopling": priced and route.get("within_cap") is True and route.get("rate_match") is True
                    and "loopling" in checks,
    }
    takes = []
    for variant, request, item in zip(pilot["variants"], proposal["requests"], packet["preparation"]["items"],
                                      strict=True):
        name = variant["provider"]
        require(name == request["provider"] == item["provider"]
                and request["settings_sha256"] == variant["payload_sha256"]
                and request["take"] == f"T{variant['take']:02d}" and request["count"] == 1,
                "Different take settings")
        evidence = verified[name]
        if name != "higgsfield":
            evidence = (evidence and packet["director"]["console_match"] is True
                        and item["limit"] != "insufficient"
                        and Decimal(item["required_headroom_usd"]) <= Decimal(request["cap_usd"]))
        takes.append(dict(request, model=variant["model_id"], provider_check=evidence,
                          requires_director=True, allowed=False))
    require(len(takes) == 3 and sum(Decimal(t["cap_usd"]) for t in takes)
            == Decimal(amendment["combined_cap_usd"]), "Different combined cap")
    binding_matches = ((pilot_scope.ATTEMPT, pilot_scope.REVISION) == (mapping["attempt"], mapping["revision"])
                       and set(pilot_scope.TAKES.items()) == {(t["provider"], t["take"]) for t in takes})
    return dict(version=1, purpose="director_review_only", work=mapping["work"], plan=mapping["plan"],
                revision=mapping["revision"], attempt=mapping["attempt"], draft_sha256=mapping["draft_sha256"],
                receipt_sha256=mapping["receipt_sha256"], panel_stage=mapping["stage"],
                panel_checked_at=packet["panel_checked_at"], expires_at=packet["expires_at"],
                takes=takes, combined_cap_usd=amendment["combined_cap_usd"], retry=False, fallback=False,
                budget_worker_revision=pilot_scope.REVISION, budget_revision_matches=binding_matches,
                release="no_release", allowed=False, requires_director=True, submissions=0, max_live_spend_usd="0")


def build(observation, *, review_only=False):
    original, review, mapping = _verified(observation)
    packet = (pilot_decision._review_only(observation, original) if review_only
              else pilot_decision._priced(observation, original))
    packet.pop("brief_sha256")
    require(packet.get("budget_amendment") and packet["allowed"] is False, "No scope match")
    # Keep the two original decisions bound to v2. Only this verified panel record is submitted.
    packet.update(review=review, panel_v3=mapping, version=3, panel_submitted=True,
                  panel_checked_at=observation["checked_at"])
    packet["guide"] = pilot_guide.collect(original, review, observation["draft"])
    packet["checklist"] = _checklist(packet)
    return dict(packet, brief_sha256=pilot_approval._digest(packet))


def publish(packet):
    digest = packet["brief_sha256"]
    require(digest == pilot_approval._digest({k: v for k, v in packet.items() if k != "brief_sha256"})
            and pilot_record._same(packet["checklist"], _checklist(packet)), "Changed director packet")
    mapping = packet["panel_v3"]
    path = pilot_approval._folder() / (mapping["draft_sha256"] + ".v3.mapping.json")
    pilot_revision._publish(path, draft_pilot.request_bytes(mapping))
    pilot_revision._publish(path.with_name(digest + ".review.json"),
                            draft_pilot.request_bytes(dict(packet["checklist"], brief_sha256=digest)))
    pilot_decision.publish(packet)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] in (["--stdio"], ["--stdio", "--review-only"]), "Explicit read required")
        observation = pilot_decision.observe(sys.stdin.buffer, version=3)
        packet = build(observation, review_only="--review-only" in sys.argv)
        publish(packet)
        print(json.dumps({k: packet[k] for k in ("brief_sha256", "expires_at", "release", "allowed",
                                                  "requires_director", "submissions", "max_live_spend_usd")}))
    except pilot_snapshot.INVALID:
        print(json.dumps(dict(allowed=False, state="unverified")))
        raise SystemExit(2) from None
