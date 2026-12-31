"""Read the previously matched synthetic submission, without panel access or authority."""
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

from backend import db, draft_pilot, pilot_record
from backend.pilot_mapping import PILOT, PLAN


MAX_BYTES = 65536
MOUNT = Path("/run/pictal-pilot.json")
INVALID = (OSError, AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, RecursionError)


def _require(valid):
    if not valid:
        raise ValueError("Invalid pilot snapshot")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077 and info.st_size <= MAX_BYTES)
        raw = stream.read(MAX_BYTES + 1)
    _require(len(raw) == info.st_size)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


def _mapping():
    scope = dict(project=PILOT.project, episode=PILOT.episode, work=PILOT.local_work,
                 panel_code=PILOT.remote_work, scene=PILOT.scene, plan=PLAN, revision="v2",
                 attempt=2, edition=db.EDITION)
    return dict(pilot_id=draft_pilot.build_pilot()["pilot_id"], application_matched=True,
                release_state="no_release", allowed=False, max_live_spend_usd="0",
                state="application_matched", scope=scope, counts=dict(total=85, active=70, excluded=15))


def _project(data):
    _require(set(data) == {"mapping", "sent", "checks", "prompt"})
    _require(pilot_record._same(data["mapping"], _mapping()) and data["prompt"] == draft_pilot.PROMPT)
    sent = data["sent"]
    _require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z", sent))
    datetime.fromisoformat(sent[:-1] + "+00:00")
    checks = data["checks"]
    rules = [r for r in db.RULES if r["when"] == "*" or r["when"] in pilot_record.FLAGS]
    _require(len(db.RULES) == 85 and len(rules) == len(checks) == 70
             and set(checks) == {r["id"] for r in rules})
    decisions = []
    for rule in rules:
        item = checks[rule["id"]]
        _require(set(item) == {"answer", "ref", "ok"} and item["ok"] is False)
        answer, ref = item["answer"], item["ref"]
        _require(re.fullmatch(r"[A-Za-zÇÖÜâçöüğİıŞş0-9 %–:.,-]{8,512}", answer) and answer.strip())
        _require(len(ref) <= 160 and re.fullmatch(r"PILOT480 v2(?: · [A-Za-z0-9.]+)+", ref))
        decisions.append(dict(id=rule["id"], title=rule["title"], answer=answer, ref=ref))
    return dict(state="available", allowed=False, work=PILOT.remote_work, plan=PLAN, revision="v2",
                submitted_at=sent, verdict="GEÇER", stage="AWAITING_HUMAN_REVIEW", release_state="no_release",
                active=70, excluded=15, issues=0, prompt=data["prompt"], decisions=decisions)


def pattern_fixture():
    """Only for the three local timing patterns. Never derive this from a real panel."""
    checks = {row["id"]: dict(answer="Synthetic offline rehearsal", ref=f"PILOT480 v2 · {i}", ok=False)
              for i, row in enumerate(db.RULES) if row["when"] == "*" or row["when"] in pilot_record.FLAGS}
    return dict(mapping=_mapping(), checks=checks, prompt=draft_pilot.PROMPT, sent="2026-01-01T00:00:00.000Z")


def export():
    """Only the explicit offline export reads the three source files."""
    root = db.data_root() / "pilot" / "record-prep"
    mapped = _read(root / "mapped-v2.json")
    receipt = _read(root / "receipt-v2.json")
    pilot = _read(root / "pilot-v2.json")
    _require(pilot_record._unsigned(pilot) and pilot["c"]["v"]["revision"] == "v2")
    counts = dict(total=85, active=70, excluded=15, unresolved=0, proposed=70, missing_rules=0,
                  inputs=0, plans=0, risks=0, issues=0)
    expected = dict(allowed=False, status="EVALUATED", work=PILOT.remote_work, attempt=2,
                    sent=receipt["sent"], source="Pictal-M1-pilot-v2.json", edition=db.EDITION,
                    verdict="GEÇER", stage="AWAITING_HUMAN_REVIEW", counts=counts, title=PILOT.production,
                    revision="v2", scenes=[PILOT.scene], plans=1, total=0, next_offset=None, duplicate=False)
    _require(pilot_record._same(receipt, expected))
    data = dict(mapping=mapped, sent=receipt["sent"], checks=pilot["t"]["checks"], prompt=pilot["c"]["v"]["source"])
    _project(data)
    # Detect file corruption. The digest grants no authorization or panel freshness.
    return dict(data=data, sha256=sha256(draft_pilot.request_bytes(data)).hexdigest())


def report():
    try:
        path = MOUNT if os.getenv("PICTAL_PILOT_SNAPSHOT") == "1" else db.data_root() / "pilot" / "studio-pilot.json"
        snapshot = _read(path)
        _require(set(snapshot) == {"data", "sha256"})
        _require(snapshot["sha256"] == sha256(draft_pilot.request_bytes(snapshot["data"])).hexdigest())
        return _project(snapshot["data"])
    except INVALID:
        return dict(state="unavailable", allowed=False)


if __name__ == "__main__":
    if sys.argv[1:] != ["--export"]:
        sys.exit(2)
    try:
        print(draft_pilot.request_bytes(export()).decode("utf-8"))
    except INVALID:
        sys.exit(2)
