"""Local budget decision tied to the reviewed, price-free proposal. Never a production grant."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import re
import stat
import sys
from tempfile import NamedTemporaryFile

from araclar import brioi_policy, pilot_approval, pilot_brief
from backend import draft_pilot, pilot_record, pilot_snapshot, provider_access
from m3.contract import require


def _file(pilot):
    return pilot_approval._folder() / (pilot["pilot_id"] + ".amendment.json")


def proposal_packet(first, pilot, display):
    """Build the original v2 policy view without prices or a subsequent amendment decision."""
    decision = pilot_approval._decision(pilot, display)
    require(decision is not None, "No approved creative scope")
    scope = {key: display[key] for key in ("work", "plan", "revision")}
    scope["items"] = [dict(provider=v["provider"], model=v["model"]) for v in pilot["variants"]]
    brief = dict(version=2, purpose="review_only", review=display, preparation=scope,
                 director={k: decision[k] for k in ("recorded_at", "brief_sha256", "approved_caps_usd")},
                 checked_at=first.isoformat(), expires_at=(first+provider_access.LIFETIME).isoformat(),
                 pricing="recheck_required", live_rate_approved=False, allowed=False, requires_director=True,
                 release="no_release", submissions=0, max_live_spend_usd="0")
    brioi_policy.annotate(brief, pilot, display)
    return brief


def _source(digest):
    require(type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest), "Invalid brief ID")
    path = pilot_approval._folder() / (digest + ".html")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077 and info.st_size <= 262144,
                "Private brief required")
        raw = stream.read(262145)
    require(len(raw) == info.st_size, "Brief changed")
    return raw


def _expected(pilot, display, digest, recorded, *, compare_html=False):
    html = _source(digest)
    # The historical sheet identifies the budget being accepted. Its timestamp is
    # never used to refresh the panel, prices, availability or account observations.
    match = re.search(rb"Checked \(UTC\) <time>([^<]{25})</time>", html)
    require(match is not None, "Missing review date")
    first = datetime.fromisoformat(match[1].decode("ascii"))
    stamp = datetime.fromisoformat(recorded)
    policy = brioi_policy.read(pilot, display)
    require(policy and first.tzinfo == stamp.tzinfo == timezone.utc
            and stamp.isoformat(timespec="seconds") == recorded
            and datetime.fromisoformat(policy["recorded_at"]) <= first <= stamp <= provider_access._now(),
            "Invalid budget decision scope or date")
    packet = proposal_packet(first, pilot, display)
    require(pilot_approval._digest(packet) == digest, "Different pilot proposal")
    if compare_html:
        require(pilot_brief.render(dict(packet, brief_sha256=digest)).encode() == html, "Different review sheet")
    proposal = packet["review_proposal"]
    return dict(version=1, source="director_message", recorded_at=recorded, budget_approved=True,
                brief_sha256=digest, html_sha256=sha256(html).hexdigest(), proposal_sha256=pilot_approval._digest(proposal),
                policy_sha256=pilot_approval._digest(policy), combined_cap_usd=proposal["combined_cap_usd"],
                **{key: policy[key] for key in ("pilot_id", "creative_sha256", "work", "attempt", "revision", "plan")},
                requires_new_review=True, requires_director=True, release="no_release", submitted=False,
                allowed=False, max_live_spend_usd="0")


def read(pilot, display):
    try:
        saved = pilot_snapshot._read(_file(pilot))
    except FileNotFoundError:
        return None
    row = _expected(pilot, display, saved["brief_sha256"], saved["recorded_at"])
    require(pilot_record._same(saved, row), "Changed budget approval")
    return row


def record(source):
    raw = source.readline(1025)
    require(len(raw) <= 1024 and raw.endswith(b"\n") and not source.read(1), "One bounded line required")
    data = json.loads(raw.decode(), object_pairs_hook=provider_access._unique)
    pilot, display = draft_pilot.build_pilot(), pilot_snapshot.report()
    row = _expected(pilot, display, data["brief_sha256"], data["recorded_at"], compare_html=True)
    fields = ("budget_approved", "brief_sha256", "combined_cap_usd", "recorded_at")
    require(pilot_record._same(data, {k: row[k] for k in fields}), "Different budget decision")
    path = _file(pilot)
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(draft_pilot.request_bytes(row))
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
    require(pilot_record._same(read(pilot, display), row), "Conflicting budget decision")


def annotate(brief, pilot, display):
    row = read(pilot, display)
    if row:
        require(pilot_approval._digest(brief["review_proposal"]) == row["proposal_sha256"], "Changed proposal")
        brief["budget_amendment"] = row


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.argv[1:] == ["--record"] and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1", "Host only")
        record(sys.stdin.buffer)
    except pilot_snapshot.INVALID:
        raise SystemExit("Unverified budget decision. No release.") from None
