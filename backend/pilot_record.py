"""Match a submitted pilot application to an independent panel read.

The document and its decision are separate. This observer has no transport,
does not persist inputs, and cannot authorize, release or enqueue anything.
"""
from datetime import datetime, timezone

from backend import db, draft_pilot
from backend.pilot_mapping import PILOT, PLAN


FLAGS = {"cast", "wear", "props", "dynamic", "ai", "digital"}
REVISIONS = {"v1": 1, "v2": 2}
METADATA = ("title", "source", "sent", "work", "attempt", "revision", "edition",
            "scenes", "plans", "verdict", "stage")


def _same(left, right):
    # JSON-typed comparison keeps booleans distinct from integers.
    return draft_pilot.request_bytes(left) == draft_pilot.request_bytes(right)


def _unsigned(record):
    if (set(record) != {"format", "rules", "c", "confirm", "t", "out"}
            or record["format"] != "cekim-1" or record["rules"] != "1.0" or record["confirm"] is not None
            or record["t"]["release"] is not None or record["out"]["release"] is not None):
        return False
    concept = record["c"]
    scenes, plans = concept["scenes"], record["t"]["plans"]
    flags = {r["when"]: r["when"] in FLAGS for r in db.RULES if r["when"] != "*"}
    return (concept["v"]["title"] == PILOT.production and concept["v"]["revision"] in REVISIONS
            and concept["v"]["source"] == draft_pilot.PROMPT and _same(concept["flags"], flags)
            and type(scenes) is list and len(scenes) == 1 and scenes[0]["id"] == PILOT.scene
            and type(plans) is list and len(plans) == 1
            and plans[0]["id"] == PLAN and plans[0]["scene"] == PILOT.scene)


def _reply(row, status):
    return (type(row) is dict and row.get("isError", False) is False and "error" not in row
            and row.get("allowed") is False and row.get("status") == status
            and row.get("release") is None and row.get("active_release") is None)


def _inbox(value):
    return (_reply(value, "INBOX") and value["next_works"] is None
            and type(value["works"]) is list and len(value["works"]) == 1)


def _metadata(row):
    counts = row["counts"]
    return {**{key: row[key] for key in METADATA},
            "counts": {key: counts[key] for key in ("total", "active", "excluded")}}


def verify(local, receipt, inbox, header, draft, second_inbox, before, after):
    """Compare unsigned cekim-1, its receipt, two filtered inboxes and the review draft.

    The caller obtains status before and after reading the application. Only a
    stable, blocked panel is in scope. No rehearsal epoch is copied to the panel.
    """
    pilot = draft_pilot.build_pilot()
    summary = dict(pilot_id=pilot["pilot_id"], application_matched=False, release_state="unverified",
                   allowed=False, max_live_spend_usd="0")
    try:
        status = dict(project="film-agency", work=PILOT.remote_work, epoch="0", reason="NO_RELEASE",
                      edition=db.EDITION, total=len(db.RULES))
        for row in (before, after):
            if not _reply(row, "BLOCKED") or not _same({k: row[k] for k in status}, status):
                return dict(summary, state="status_mismatch")
        summary["release_state"] = "no_release"
        if not _unsigned(local):
            return dict(summary, state="invalid_local_scope")
        if not _same(local, draft):
            return dict(summary, state="draft_mismatch")
        if not (_inbox(inbox) and _inbox(second_inbox)):
            return dict(summary, state="ambiguous_inbox")
        if not (_reply(receipt, "EVALUATED") and _reply(header, "EVALUATED")):
            return dict(summary, state="invalid_review")
        revision = local["c"]["v"]["revision"]
        attempt = REVISIONS[revision]
        # The live pilot contains a prop and has no sound. The independent
        # 68-rule rehearsal remains unchanged.
        flags = local["c"]["flags"]
        active = sum(r["when"] == "*" or flags[r["when"]] for r in db.RULES)
        counts = dict(total=len(db.RULES), active=active, excluded=len(db.RULES) - active)
        expected = dict(title=PILOT.production, work=PILOT.remote_work, attempt=attempt, revision=revision,
                        edition=db.EDITION, scenes=[PILOT.scene], plans=1, counts=counts)
        for k in ("source", "sent", "verdict", "stage"):
            if type(receipt[k]) is not str or not receipt[k].strip():
                return dict(summary, state="invalid_review")
            expected[k] = receipt[k]
        if datetime.fromisoformat(expected["sent"].replace("Z", "+00:00")).tzinfo != timezone.utc:
            return dict(summary, state="invalid_review")
        for item in (receipt, inbox["works"][0], header, second_inbox["works"][0]):
            if (item.get("active_release") is not None or item.get("release") is not None
                    or item.get("allowed", False) is not False or item.get("isError", False) is not False
                    or not _same(_metadata(item), expected)):
                return dict(summary, state="application_mismatch")
        scope = dict(project=PILOT.project, episode=PILOT.episode, work=PILOT.local_work,
                     panel_code=PILOT.remote_work, scene=PILOT.scene, plan=PLAN, revision=revision,
                     attempt=attempt, edition=db.EDITION)
        return dict(summary, state="application_matched", application_matched=True, scope=scope, counts=counts)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return dict(summary, state="invalid_evidence")
