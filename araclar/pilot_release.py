"""Read a scoped panel release twice. Never request preflight, persist a release or issue a grant."""
from dataclasses import replace
from datetime import datetime, timedelta
import json
import re
import sys

from araclar import pilot_approval, pilot_decision, pilot_review
from backend import draft_pilot, panel, pilot_record, pilot_scope, pilot_snapshot, provider_access
from backend.pilot_mapping import PILOT, PLAN
from m3.contract import require


def _documents():
    _, _, mapping, draft, receipt = pilot_review._submitted()
    path = pilot_approval._folder() / (mapping["draft_sha256"] + ".v3.mapping.json")
    require(pilot_record._same(pilot_snapshot._read(path), mapping)
            and mapping["attempt"] == pilot_scope.ATTEMPT and mapping["revision"] == pilot_scope.REVISION
            and mapping["plan"] == PLAN, "Unmatched submitted revision")
    return mapping, receipt, draft["rules"]


def _approved(record, before, after):
    """Join the live single-work approval to both matching status reads.

    On this wire the inbox carries the decision. A status response alone
    (including AVAILABLE_FOR_CHECK) never supplies approval.
    """
    require(record["stage"] == "APPROVED" and record.get("decision", "APPROVED") == "APPROVED",
            "Decision missing or revoked")
    same = pilot_record._same
    for key in ("decision", "deliverable", "updated"):
        require((key in before) == (key in after) and same(before.get(key), after.get(key)), "Changed status")
    if "approval" in record or "decision" not in after:
        event = record["approval"]
        expected = dict(mode="single", work=record["work"], attempt=record["attempt"],
                        edition=record["edition"], at=after["release"], declaredAt=after["release"],
                        count=record["counts"]["active"], excluded=record["counts"]["excluded"])
        require(type(event) is dict and event.keys() == expected.keys() | {"hash"}
                and re.fullmatch("[0-9a-f]{64}", event["hash"])
                and all(same(event[k], v) for k, v in expected.items()), "Inconsistent approval")
        require(after["deliverable"] is False and record["counts"]["unresolved"] == 0
                and datetime.fromisoformat(record["sent"]) <= datetime.fromisoformat(event["at"])
                <= datetime.fromisoformat(after["updated"]) < provider_access._now() + timedelta(seconds=1),
                "Invalid approval timeline")
    for row in (before, after):
        require(row.get("decision", record["stage"]) == record["stage"]
                and row.get("deliverable", False) is False, "Conflicting decision")
        row["decision"] = record["stage"]
        row.pop("deliverable", None)
        if "approval" in record:
            row.pop("updated")


def _state(receipt, rules, before, inbox, after):
    same = pilot_record._same
    require(pilot_record._inbox(inbox), "Ambiguous inbox")
    record = inbox["works"][0]
    require(record.get("allowed", False) is False and record.get("isError", False) is False
            and "error" not in record and record.get("release") is None, "Invalid work")
    for key in (*pilot_record.METADATA, "counts"):
        if key != "stage":
            require(same(record[key], receipt[key]), "Different application")
    # The earlier rehearsal epoch is never evidence of the actual panel's release.
    binding = replace(PILOT, revision=receipt["revision"], attempt=receipt["attempt"],
                      active_count=receipt["counts"]["active"], epoch="")
    result = panel._compare(binding, before, inbox, after, observation=True)
    if result["state"] == "observed":
        _approved(record, before, after)
    for row in (before, after):
        require(same(row["ruleVersion"], rules), "Different rule version")
        scope = dict(attempt=receipt["attempt"], revision=receipt["revision"], production=PILOT.production,
                     active=receipt["counts"]["active"], excluded=receipt["counts"]["excluded"],
                     scene=PILOT.scene, plans=[dict(scene=PILOT.scene, plan=PLAN)])
        for key, expected in scope.items():
            require(key not in row or same(row[key], expected), "Conflicting status scope")
        for key in ("epoch", "decision"):
            require(key not in record or same(record[key], row.get(key)), "Conflicting inbox")
        require(row.get("isError", False) is False and "error" not in row
                and row["allowed"] is False and row["project"] == "film-agency"
                and row["work"] == PILOT.remote_work and row["edition"] == PILOT.edition
                and same(row["total"], receipt["counts"]["total"]), "Invalid panel response")
        if result["state"] == "no_release":
            require(pilot_record._reply(row, "BLOCKED") and row["epoch"] == "0"
                    and row.get("decision") is None and record["stage"] == receipt["stage"]
                    and record.get("active_release") is None, "Contradictory release")
        else:
            require(result["state"] == "observed" and row.get("reason") is None
                    and row["decision"] == record["stage"] == "APPROVED"
                    and row.get("active_release", row["release"]) == row["release"], "Unverified release")
            for value in (row["epoch"], row["release"]):
                require(type(value) is str and value.strip() == value and value.isprintable()
                        and value not in ("", "0") and not value.startswith("demo-"), "Invalid identifier")
    return "no_release" if result["state"] == "no_release" else "release_observed"


def _exchange(call, checked):
    mapping, receipt, rules = _documents()

    def read(name, **arguments):
        try:
            row = call("film_agency_" + name, dict(work=PILOT.remote_work, **arguments))
            # Freeze the response even if the client reuses its own mutable dictionary.
            return json.loads(draft_pilot.request_bytes(row))
        except Exception:
            raise ValueError("Panel evidence unavailable") from None

    before = read("status")
    inbox = read("inbox", view="works")
    after = read("status")
    state = _state(receipt, rules, before, inbox, after)
    require(pilot_record._same(mapping, _documents()[0]), "Changed submission")
    require(pilot_decision._instant(checked, provider_access._now()) >= datetime.fromisoformat(receipt["sent"]),
            "Stale application")
    return state, after


def current_release(call):
    """Only a verified current release may supply a live binding. Never cache it."""
    state, after = _exchange(call, provider_access._now().isoformat())
    require(state == "release_observed", "Current release required")
    return after


def observe(source, checked_at):
    def ask(tool, arguments):
        print(json.dumps(dict(tool=tool, arguments=arguments)), flush=True)
        return pilot_decision._read(source)

    return _exchange(ask, checked_at)[0]


def main(source, args):
    result = dict(version=1, revision=pilot_scope.REVISION, attempt=pilot_scope.ATTEMPT,
                  checked_at=provider_access._now().isoformat(), release="unverified", allowed=False,
                  requires_director=True, submissions=0, max_live_spend_usd="0")
    try:
        require(args == ["--stdio"], "Explicit read required")
        result["release"] = observe(source, result["checked_at"])
    except pilot_snapshot.INVALID:
        print(json.dumps(result))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.stdin.buffer, sys.argv[1:]))
