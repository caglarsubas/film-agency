"""Private director policy for one Budget take. No provider, preflight or grant calls."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
import sys
from tempfile import NamedTemporaryFile

from araclar import pilot_approval
from backend import draft_pilot, pilot_record, pilot_snapshot, provider_access
from backend.pilot_mapping import PILOT, PLAN
from m3.contract import require


def _file(pilot):
    return pilot_approval._folder() / (pilot["pilot_id"] + ".brioi-policy.json")


def _expected(pilot, display, recorded):
    decision = pilot_approval._decision(pilot, display)
    item = pilot["variants"][1]
    require(decision and item["provider"] == "brioi" and item["model_id"] == "happywan"
            and item["take"] == 2 and display["work"] == PILOT.remote_work
            and display["plan"] == PLAN and display["revision"] == PILOT.revision,
            "No approved pilot scope")
    stamp = datetime.fromisoformat(recorded)
    require(stamp.tzinfo == timezone.utc and stamp.isoformat(timespec="seconds") == recorded
            and datetime.fromisoformat(decision["recorded_at"]) <= stamp <= provider_access._now(),
            "Invalid policy time")
    return dict(version=1, source="director_message", recorded_at=recorded,
                pilot_id=pilot["pilot_id"], creative_sha256=pilot_approval._digest(decision),
                work=PILOT.remote_work, plan=PLAN, attempt=PILOT.attempt, revision=PILOT.revision,
                take="T02", request_sha256=item["request_sha256"], provider="brioi", model="happywan",
                group="HappyWan | Budget", count=1, accept_live_rate=True,
                cap_usd=decision["approved_caps_usd"]["brioi"], fallback=False, retry=False,
                allowed=False, requires_director=True, max_live_spend_usd="0")


def read(pilot, display):
    path = _file(pilot)
    try:
        saved = pilot_snapshot._read(path)
    except FileNotFoundError:
        return None
    expected = _expected(pilot, display, saved["recorded_at"])
    require(pilot_record._same(saved, expected), "Changed policy")
    return expected


def record(source):
    """Create once from a trusted local transcription. Never replace a conflicting decision."""
    raw = source.readline(2049)
    require(len(raw) <= 2048 and raw.endswith(b"\n") and not source.read(1), "One bounded line required")
    decision = json.loads(raw.decode(), object_pairs_hook=provider_access._unique)
    pilot, display = draft_pilot.build_pilot(), pilot_snapshot.report()
    row = _expected(pilot, display, decision["recorded_at"])
    require(pilot_record._same(row, decision), "Unmatched pricing decision")
    path = _file(pilot)
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(draft_pilot.request_bytes(row))
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
    require(pilot_record._same(read(pilot, display), row), "Conflicting policy")


def annotate(brief, pilot, display):
    policy = read(pilot, display)
    if policy is None:
        return
    # The v2 mapping has zero production authority. This proposal is for human review only.
    caps = brief["director"]["approved_caps_usd"]
    brief["review_proposal"] = dict(
        version=1, source_revision=policy["revision"], criteria=["12.3", "13.2", "16.2", "16.5"],
        requests=[dict(take=f"T{v['take']:02d}", provider=v["provider"], settings_sha256=v["payload_sha256"],
                       transport="rest" if v["provider"] == "brioi" else "mcp",
                       count=1, cap_usd="0" if v["provider"] == "higgsfield" else caps[v["provider"]])
                  for v in pilot["variants"]],
        combined_cap_usd=str(sum(Decimal(x) for x in caps.values())), fallback=False, retry=False,
        submitted=False, allowed=False, requires_new_review=True, max_live_spend_usd="0")
    brief.update(live_rate_approved=True, brioi_policy={
        k: policy[k] for k in ("recorded_at", "take", "request_sha256", "cap_usd", "count")
    })


def check(request, limit):
    """Only restrict an explicitly selected Budget route. Never supply a worker grant."""
    pilot = draft_pilot.build_pilot()
    policy = read(pilot, pilot_snapshot.report())
    require(policy and request.scope.take == policy["take"] and request.provider == policy["provider"]
            and request.wire == pilot["variants"][1]["request"]
            and Decimal(policy["cap_usd"]) == limit, "No matching Budget policy")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] == ["--record"] and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1",
                "Host only")
        record(sys.stdin.buffer)
    except pilot_snapshot.INVALID:
        raise SystemExit("Unverified pricing policy. No release.") from None
