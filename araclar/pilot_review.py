"""Read back the submitted pilot amendment without ever calling submit, preflight or a provider."""
from datetime import datetime, timezone
import json
import os
import sys

from araclar import pilot_approval, pilot_decision, pilot_revision
from backend import db, draft_pilot, pilot_record, pilot_snapshot, provider_access
from backend.pilot_mapping import PILOT
from m3.contract import require


def _verified(observation):
    original, _, display = pilot_decision._documents()
    draft = pilot_revision.build()
    digest = pilot_approval._digest(draft)
    path = pilot_approval._folder() / (digest + ".v3.json")
    same = pilot_record._same
    require(same(draft, pilot_snapshot._read(path)) and same(draft, observation["draft"]),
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
            datetime.fromisoformat(display["submitted_at"]) < stamp <= now and
            pilot_decision._instant(observation["checked_at"], now) >= stamp, "Unverified v3 receipt")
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
    checks = draft["t"]["checks"]
    require(all(item["ok"] is False for item in checks.values()) and len(checks) == 70
            and original["c"]["v"]["source"] == draft["c"]["v"]["source"], "Changed scope")
    decisions = [dict(id=r["id"], title=r["title"], answer=checks[r["id"]]["answer"],
                      ref=checks[r["id"]]["ref"]) for r in display["decisions"]]
    mapping = dict(version=1, draft_sha256=digest, receipt_sha256=pilot_approval._digest(receipt),
                   revision="v3", attempt=3, work=PILOT.remote_work, sent=sent, plan=display["plan"],
                   stage=receipt["stage"], counts=counts, allowed=False, release="no_release",
                   max_live_spend_usd="0")
    return display, dict(display, revision="v3", submitted_at=sent, decisions=decisions), mapping


def build(observation, *, review_only=False):
    original, review, mapping = _verified(observation)
    packet = (pilot_decision._review_only(observation, original) if review_only
              else pilot_decision._priced(observation, original))
    packet.pop("brief_sha256")
    require(packet.get("budget_amendment") and packet["allowed"] is False
            and datetime.fromisoformat(packet["budget_amendment"]["recorded_at"]) <=
            datetime.fromisoformat(mapping["sent"]), "No scope match")
    # Keep the two original decisions bound to v2. Only this verified panel record is submitted.
    packet.update(review=review, panel_v3=mapping, version=3, panel_submitted=True)
    return dict(packet, brief_sha256=pilot_approval._digest(packet))


def publish(packet):
    mapping = packet["panel_v3"]
    path = pilot_approval._folder() / (mapping["draft_sha256"] + ".v3.mapping.json")
    pilot_revision._publish(path, draft_pilot.request_bytes(mapping))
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
