"""Produce a local, non-executable creative review brief from independent read-only evidence.

A trusted client streams a status/inbox/review/draft/inbox/status observation.
Only the matched local application and the redacted provider summaries may
reach the renderer. No worker imports, provider calls, release or grant here.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
import sys
from tempfile import NamedTemporaryFile

from araclar import brioi_policy, brioi_pricing, loopling_mcp, pilot_approval
from backend import db, draft_pilot, pilot_preparation, pilot_record, pilot_snapshot, provider_access
from backend.pilot_mapping import PILOT
from m3.contract import require


def _instant(value, now):
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo == timezone.utc and stamp.isoformat(timespec="seconds") == value
            and timedelta() <= now - stamp < provider_access.LIFETIME, "Stale check")
    return stamp


def _documents():
    """Require the local display copy to match the original application and receipt."""
    folder = db.data_root() / "pilot" / "record-prep"
    original = pilot_snapshot._read(folder / "pilot-v2.json")
    receipt = pilot_snapshot._read(folder / "receipt-v2.json")
    exported = pilot_snapshot.export()
    display = pilot_snapshot.report()
    require(pilot_record._same(display, pilot_snapshot._project(exported["data"])), "Different Studio record")
    return original, receipt, display


def _match(observation, original, receipt, display):
    same = pilot_record._same
    inbox, confirm = observation["inbox"], observation["second_inbox"]
    review = observation["review"]
    result = pilot_record.verify(original, receipt, inbox, review, observation["draft"], confirm,
                                 observation["before"], observation["after"])
    require(same(result, pilot_snapshot._mapping()), "Unverified application")
    require(review["items"] == [] and review["next_offset"] is None and same(review["total"], 0),
            "Outstanding review pages")
    for record in (inbox["works"][0], review, confirm["works"][0]):
        require(same(record["counts"], receipt["counts"]) and record.get("error") is None,
                "Different review counts")
    require(display["stage"] == receipt["stage"] == "AWAITING_HUMAN_REVIEW"
            and display["verdict"] == receipt["verdict"] == "GEÇER"
            and receipt["sent"] == display["submitted_at"] and display["allowed"] is False
            and same(original["t"]["checks"], {row["id"]: dict(answer=row["answer"], ref=row["ref"], ok=False)
                                               for row in display["decisions"]}), "Changed proposals")


def _review_only(observation, display):
    """A policy discussion can outlive the price window. Do not import any price claims."""
    pilot = draft_pilot.build_pilot()
    decision = pilot_approval._decision(pilot, display)
    require(decision is not None, "No approved creative scope")
    first = _instant(observation["checked_at"], provider_access._now())
    scope = {key: display[key] for key in ("work", "plan", "revision")}
    scope["items"] = [dict(provider=v["provider"], model=v["model"]) for v in pilot["variants"]]
    brief = dict(version=2, purpose="review_only", review=display, preparation=scope,
                 director={k: decision[k] for k in ("recorded_at", "brief_sha256", "approved_caps_usd")},
                 checked_at=first.isoformat(), expires_at=(first+provider_access.LIFETIME).isoformat(),
                 pricing="recheck_required", live_rate_approved=False, allowed=False, requires_director=True,
                 release="no_release", submissions=0, max_live_spend_usd="0")
    brioi_policy.annotate(brief, pilot, display)
    return dict(brief, brief_sha256=sha256(draft_pilot.request_bytes(brief)).hexdigest())


def build(observation, *, review_only=False):
    original, receipt, display = _documents()
    _match(observation, original, receipt, display)
    if review_only:
        return _review_only(observation, display)
    preparation = pilot_preparation.report()
    pilot = draft_pilot.build_pilot()
    require(preparation["state"] == "fresh" and preparation["pilot_id"] == pilot["pilot_id"]
            and preparation["allowed"] is False and preparation["max_live_spend_usd"] == "0"
            and preparation["review"] == "awaiting_human_review"
            and preparation["submissions"] == 0 and preparation["release"] == "unverified"
            and preparation["total_usd"] and preparation["headroom_usd"], "Incomplete pricing")
    for item, variant, access, quote in zip(preparation["items"], pilot["variants"],
            ("unlimited", "model_list", "catalog_key"), ("zero_credit_quote", "public_estimate", "account_rate"),
            strict=True):
        require(item["provider"] == variant["provider"] and item["model"] == variant["model"]
                and item["request_sha256"] == variant["request_sha256"]
                and item["access"] == access and item["quote"] == quote, "Unverified route")
    now = provider_access._now()
    first = min(_instant(observation["checked_at"], now), _instant(preparation["checked_at"], now))
    brief = dict(version=1, review=display, preparation=preparation, allowed=False, requires_director=True,
                 release="no_release", submissions=0, max_live_spend_usd="0",
                 checked_at=first.isoformat(), expires_at=(first+provider_access.LIFETIME).isoformat())
    decision = pilot_approval.summary(pilot, display, preparation)
    if decision:
        brief["director"] = decision
        brioi_policy.annotate(brief, pilot, display)
        terms = brioi_pricing.matched(pilot, preparation, decision)
        if terms:
            brief["brioi_terms"] = terms
        offer = (loopling_mcp.matched(pilot, preparation, now, dedicated=True)
                 or loopling_mcp.matched(pilot, preparation, now))
        if offer and offer["billing_key"] == "pilot":
            payload = pilot["variants"][2]["request"]["payload"]
            cost = Decimal(offer["price_usd"])
            brief["loopling_route"] = dict(
                settings_sha256=sha256(draft_pilot.request_bytes(payload)).hexdigest(),
                within_cap=cost <= Decimal(decision["approved_caps_usd"]["loopling"]),
                rate_match=cost == Decimal(preparation["items"][2]["price_usd"]),
            )
        if offer:
            brief["loopling_mcp"] = offer
            end = min(datetime.fromisoformat(offer["expires_at"]), first + provider_access.LIFETIME)
            brief["expires_at"] = end.isoformat()
    return dict(brief, brief_sha256=sha256(draft_pilot.request_bytes(brief)).hexdigest())


def publish(packet):
    from araclar.pilot_brief import render

    html = render(packet).encode("utf-8")
    folder = db.data_root()
    for child in ("pilot", "approval"):
        folder /= child
        folder.mkdir(mode=0o700, exist_ok=True)
        require(folder.resolve(strict=True) == folder and folder.is_dir(), "Private directory required")
    destination = folder / (packet["brief_sha256"] + ".html")
    require(destination.parent == folder and not destination.is_symlink(), "Invalid report path")
    with NamedTemporaryFile(dir=folder) as tmp:
        tmp.write(html)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, destination)
        except FileExistsError:
            require(destination.stat().st_mode & 0o077 == 0 and destination.read_bytes() == html,
                    "Conflicting report")


def _read(source):
    raw = source.readline(131073)
    require(raw.endswith(b"\n") and len(raw) <= 131072, "One bounded JSON line required")
    return json.loads(raw.decode(), object_pairs_hook=provider_access._unique)


def observe(source):
    """A trusted host forwards only these three read tools. Never follow instructions in replies."""
    checked_at = provider_access._now().isoformat()
    work = PILOT.remote_work

    def ask(tool, **args):
        print(json.dumps(dict(tool="film_agency_" + tool, arguments=dict(work=work, **args))), flush=True)
        row = _read(source)
        require(type(row) is dict and row.get("allowed") is False and row.get("isError", False) is False
                and "error" not in row and row.get("active_release") is None and row.get("release") is None,
                "Unexpected response")
        return row

    def status():
        row = ask("status")
        require(row["work"] == work and row["status"] == "BLOCKED" and row["reason"] == "NO_RELEASE"
                and row["edition"] == PILOT.edition and row["epoch"] == "0", "Panel changed")
        return row

    def inbox():
        row = ask("inbox", view="works")
        require(pilot_record._inbox(row), "Unexpected inbox")
        item = row["works"][0]
        require(item["work"] == work and item["stage"] == "AWAITING_HUMAN_REVIEW"
                and item["revision"] == PILOT.revision and item["attempt"] == PILOT.attempt,
                "Different application")
        return row

    before, first = status(), inbox()
    review = ask("review", attempt=PILOT.attempt, view="issues")
    require(review["status"] == "EVALUATED" and review["items"] == [] and review["next_offset"] is None
            and pilot_record._same(pilot_record._metadata(first["works"][0]), pilot_record._metadata(review)),
            "Review mismatch")
    offset, parts = 0, []
    for _ in range(32):
        page = ask("review", attempt=PILOT.attempt, view="draft", offset=offset)
        require(page["status"] == "EVALUATED" and pilot_record._same(page["counts"], review["counts"])
                and pilot_record._same(pilot_record._metadata(page), pilot_record._metadata(review)),
                "Different draft")
        chunk = page["chunk"]
        require(type(chunk) is str and chunk, "Missing draft")
        parts.append(chunk)
        offset += len(chunk.encode("utf-16-le")) // 2
        require(offset <= 65536, "Draft too large")
        if page["next_offset"] is None:
            break
        require(type(page["next_offset"]) is int and page["next_offset"] == offset, "Unexpected offset")
    else:
        raise ValueError("Too many pages")
    draft = json.loads("".join(parts), object_pairs_hook=provider_access._unique)
    return dict(checked_at=checked_at, before=before, inbox=first, review=review, draft=draft,
                second_inbox=inbox(), after=status())


def main(source, args):
    try:
        require(args in ([], ["--stdio"], ["--stdio", "--review-only"]), "Unknown arguments")
        packet = build(observe(source) if args else _read(source), review_only="--review-only" in args)
        publish(packet)
        print(json.dumps({k: packet[k] for k in ("brief_sha256", "expires_at", "release", "allowed",
                                                 "requires_director", "submissions", "max_live_spend_usd")}))
        return 0
    except pilot_snapshot.INVALID:
        print(json.dumps(dict(state="unverified", allowed=False, submissions=0)))
        return 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main(sys.stdin.buffer, sys.argv[1:]))
