"""One local archive scan. No fetch, generation, model requests or project writes."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import NamedTemporaryFile

from pydantic import Field

from araclar import agent_checks, agent_novelty, agent_watch_cases as cases
from backend import collected, inbox, library


class Policy(library.Record):
    banks: dict[library.Slug, collected.Digest] = Field(min_length=1)
    sources: list[collected.Digest] = Field(min_length=1)
    jobs: list[collected.Digest]
    prompts: list[collected.Digest]
    templates: list[cases.Rule]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(path, limit=65536):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Expected local metadata")
    return path.read_bytes()


def _json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, indent=2)


def _atomic(path, text):
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


def _timing_summary(trial):
    if trial["signal"]["kind"] != "timing":
        return "—", ""
    cues = [trial.get(k) for k in ("low_aperture", "closure", "shape_rest", "rise")]
    frames = " / ".join("—" if v is None else f"F{v}" for v in cues)
    reason = trial.get("mouth_reason")
    if not reason:
        # Preserve the semantics of predictions sealed before shape measurement.
        return frames, "Earlier aperture review" if trial.get("cross_check") == "review" else ""
    messages = {
        "motion_after_narrowing": "Motion continued after narrowing",
        "resumed_motion": "Reopening confirmed",
        "resumed_width": "Lip width changed after rest",
        "resumed_position": "Lip position changed after rest",
        "short_hold": "Review · brief hold between movements",
        "aligned": "Motion and rest within 3 frames",
        "held_open": "Review · mouth remains open",
        "slight_opening": "Review · possible small opening",
        "separate_movements": "Review · pause between movements",
        "opening_still_visible": "Review · opening narrows later",
        "motion_disagreement": "Review · movement estimates differ",
        "delay_boundary": "Review · timing depends on endpoint",
        "unconfirmed_rest": "Review · stable shape unconfirmed",
        "missing_motion": "Timing unresolved",
        "missing_aperture": "Opening unavailable",
    }
    note = messages.get(reason, "Review timing")
    if trial.get("pause"):
        first, resume = trial["pause"]
        note += f" · pause F{first}–{resume-1} · restart F{resume}"
    if reason == "slight_opening" and trial.get("opening_check"):
        check = trial["opening_check"]
        a, b = check["reference"]
        c, d = check["ending"]
        note += f" · compare F{a}–{b-1} with F{c}–{d-1}"
    if trial.get("rise_gap_frames"):
        lo, hi = trial["rise_gap_frames"]
        span = str(lo) if lo == hi else f"{lo} to {hi}"
        note += f" · rise offset {span} frames"
    return frames, note


def _page(report):
    rows = []
    for trial in report["trials"]:
        frames, observation = _timing_summary(trial)
        score = trial.get("score", {}) if trial["status"] == "scored" else {}
        result = score.get("outcome", trial["status"]).replace("_", " ")
        if "timing" in score:
            result += " · " + score["timing"].replace("_", " ")
        if observation:
            result += " · " + observation
        fields = [trial["sha256"][:12], trial["provider"], trial["signal"]["kind"],
                  trial["signal"]["state"], frames, result]
        rows.append("<tr>"+"".join(f"<td>{escape(k)}</td>" for k in fields)+"</tr>")
    if not rows:
        rows.append('<tr><td colspan="6">No independent new takes recorded yet.</td></tr>')
    reasons = " · ".join(f"{n} {reason.replace('_', ' ')}" for reason, n in report["reasons"].items())
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="120">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Pictal Studio · Take validation</title>
<style>
body{{background:#101216;color:#f3f3f3;font:16px/1.6 system-ui;margin:7vh auto;padding:0 5vw;max-width:1050px}}
small,th{{color:#c0c4cc}} b{{color:#a0ebc9}} h1{{font-size:clamp(29px,4vw,48px);margin:1rem 0}}
div{{overflow:auto}} table{{width:100%;white-space:nowrap;border-collapse:collapse;text-align:left}}
td,th{{padding:16px 15px 16px 0;border-bottom:1px solid #41434a}} p{{max-width:78ch}}
td:last-child{{white-space:normal;min-width:15em}}
</style><header><b>PICTAL STUDIO</b> &nbsp; / &nbsp; Local review</header>
<h1>Take validation</h1><small>Last archive check &nbsp; {report["checked_at"]} · {report["archive_errors"]} errors</small>
<p><b>{report["indexed"]}</b> indexed &nbsp; · &nbsp; <b>{len(report["trials"])}</b> new reviews
 &nbsp; · &nbsp; <b>{report["scored"]}</b> independently scored</p>
<div><table><thead><tr><th>Source</th><th>Provider</th><th>Check</th><th>Signal</th>
<th>Narrow / motion / rest / rise</th><th>Validation</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p>{escape(reasons) or "No additional arrivals awaiting verification."}</p>
<p>Frame numbers start at zero. An independent annotation is required for scoring.
The lips can still move after the opening narrows. Motion marks the last clear change.
Rest marks a stable lip shape. Neither confirms the end of speech.</p>
<small>Director approval required · Submissions disabled · Local archive only</small></html>"""


def inventory(root):
    """Use Studio's typed result index. Detect arrivals between collection updates too."""
    index = root/"collected/view/collection.json"
    items = collected.Index.model_validate_json(_read(index, 32 << 20)).items
    rows = {row.job_key: row for row in items}
    conflicts = set()
    pending = set()
    receipts = set()
    errors = 0
    for folder in ("collected/receipts", "drafts/receipts"):
        base = root/folder
        if base.resolve() != base or not base.is_dir():
            raise ValueError("Missing archive")
        for p in base.glob("*.json"):
            try:
                if folder == "drafts/receipts":
                    r = inbox._receipt(p)
                    key, h = collected.job_key("higgsfield", str(r.id)), r.sha256
                else:
                    r = collected.Result.model_validate_json(_read(p))
                    key, h = r.job_key, r.source.sha256
                    if p.stem != key:
                        raise ValueError("Mismatched receipt")
                if key not in rows:
                    pending.add(h)
                    continue
                item = rows[key]
                receipts.add(key)
                if (item.source.sha256 != h or (item.frames, item.fps) != (r.frames, r.fps)
                        or (folder == "collected/receipts"
                            and (r.prompt_sha256 != item.prompt_sha256 or r.source != item.source))):
                    conflicts.update((h, item.source.sha256))
            except (OSError, ValueError):
                errors += 1
                key = collected.job_key("higgsfield", p.stem) if folder == "drafts/receipts" else p.stem
                if key in rows:
                    conflicts.add(rows[key].source.sha256)
    conflicts.update(item.source.sha256 for item in items
                     if item.job_key not in receipts or item.source.sha256 in pending)
    return items, pending, conflicts, errors


def scope(row):
    if row.conflict or row.disputed or row.damaged or row.daily_only or row.continuity:
        return None
    if len(row.shots) > 1 or (row.shots and row.resolution):
        return None
    points = {(s.project, s.work, s.plan) for s in row.shots}
    r = row.resolution
    if r:
        if not r.matches(row) or r.match_note or r.kind not in ("rehearsal", "alternate"):
            return None
        points.update((r.project, r.work, plan) for plan in r.plans)
    return next(iter(points)) if len(points) == 1 else None


def select(state, row, policy):
    target = scope(row)
    if target is None:
        return None
    project, work, plan = target
    manual = state/"scopes"/(row.source.sha256+".json")
    rules = policy.templates
    if manual.exists() or manual.is_symlink():
        rule = cases.Rule.model_validate_json(_read(manual))
        if rule.sha256 != row.source.sha256:
            raise ValueError("Unrelated view")
        rules = [rule]
    choices = [r for r in rules if (r.project, r.plan) == (project, plan)
               and r.work == work]
    return choices[0] if len(choices) == 1 else None


def _banks(state, policy, db):
    import numpy as np

    result = []
    for name, expected in policy.banks.items():
        path = state/(name+".npz")
        if cases.digest(path) != expected:
            raise ValueError("Exclusion bank changed")
        result.append(agent_novelty.Bank(path))
    if db is None:
        return result
    for raw, key in db.execute("SELECT features, signature FROM trials"):
        if sha256(raw).hexdigest() != key:
            raise ValueError("Previous signature changed")
        result[0].add(np.frombuffer(raw, np.float32).reshape(-1, 576))
    return result


def _ruleset():
    folder = Path(__file__).resolve().parent
    files = [folder/("agent_"+name+".py") for name in
             ("watch", "watch_cases", "timing", "approach", "checks", "novelty", "faces", "lip_rest")]
    files.extend([folder/"agent_faces.swift", folder.parent/"backend/take_overlap.py"])
    return sha256("".join(cases.digest(p) for p in files).encode()).hexdigest()


def _trial(db, banks, root, row, rule, by_hash, policy):
    path = cases.verified(root, row)
    if not 4 <= row.frames <= 600:
        return "duration_review"
    features = agent_novelty.signature(path)
    if len(features) != row.frames:
        raise ValueError("Frame count changed")
    for bank in banks:
        reason = bank.match(features)
        if reason:
            return reason
    view = rule.view
    if rule.sha256 != row.source.sha256:
        sample = cases.verified(root, by_hash[rule.sha256][0])
        view = cases.align(agent_checks._pixels(path, 0, 1)[0], agent_checks._pixels(sample, 0, 1)[0], view)
        if view is None:
            return "layout_review"
    result = cases.predict(path, row, view)
    if cases.verified(root, row) != path:
        raise ValueError("Changed during analysis")
    raw = features.tobytes()
    result.update(sha256=row.source.sha256, job_key=row.job_key, prompt=row.prompt_sha256,
                  binding=_binding(row),
                  provider=row.provider, target=scope(row), frames=row.frames, fps=row.fps,
                  rule=rule.model_dump(), ruleset=_ruleset(), recorded_at=_now(),
                  requires_director=True, allowed=False)
    text = _json(result)
    # Do not commit an assessment across a changed archive assignment.
    items, _, conflicts, _ = inventory(root)
    if row.source.sha256 in conflicts or [i for i in items if i.source.sha256 == row.source.sha256] != [row]:
        raise ValueError("Archive changed during review")
    if select(root/"validation-watch", row, policy) != rule:
        raise ValueError("Scope changed during review")
    # Commit once, including the full-source signature, before opening any label.
    with db:
        db.execute("INSERT INTO trials VALUES(?,?,?,?,?,?,?)",
                   (row.source.sha256, row.job_key, row.prompt_sha256, text, sha256(text.encode()).hexdigest(),
                    raw, sha256(raw).hexdigest()))
    banks[0].add(features)
    return "recorded"


def _binding(row):
    return sha256(row.model_dump_json(exclude={"suggestions"}).encode()).hexdigest()


def _report(db, state, by_hash, conflicts):
    trials = []
    for key, text, pin in db.execute("SELECT source, prediction, seal FROM trials ORDER BY rowid"):
        if sha256(text.encode()).hexdigest() != pin:
            raise ValueError("Changed prediction")
        data = json.loads(text)
        label = state/"labels"/(key+".json")
        prior = db.execute("SELECT pin, score, annotation FROM scores WHERE source=?", (key,)).fetchone()
        status = "awaiting_label"
        rows = by_hash[key]
        if key in conflicts or len(rows) != 1 or data["binding"] != _binding(rows[0]):
            status = "assignment_review"
        elif prior:
            if prior[0] != pin:
                raise ValueError("Changed prediction")
            status = "scored"
            data["score"] = json.loads(prior[1])
            if label.is_symlink() or (label.exists() and cases.digest(label) != prior[2]):
                status = "changed_label"
        elif label.exists() or label.is_symlink():
            try:
                cases.verified(state.parent, rows[0])
                raw = _read(label)
                mark = cases.Label.model_validate_json(raw)
                score = cases.compare(data, mark)
            except (OSError, ValueError):
                status = "label_review"
            else:
                with db:
                    db.execute("INSERT INTO scores VALUES(?,?,?,?)",
                               (key, pin, _json(score), sha256(raw).hexdigest()))
                data["score"] = score
                status = "scored"
        if status == "scored" and data["score"]["expected"] == "unclear":
            status = "inconclusive"
        trials.append(dict(data, seal=pin, status=status))
    return trials


def _run(root, state, db, policy):
    items, pending, conflicts, errors = inventory(root)
    by_hash = defaultdict(list)
    for item in items:
        by_hash[item.source.sha256].append(item)
    sources, jobs, prompts = set(policy.sources), set(policy.jobs), set(policy.prompts)
    for h, job, prompt in db.execute("SELECT source, job, prompt FROM trials"):
        sources.add(h)
        jobs.add(job)
        prompts.add(prompt)
    queue = {h: "awaiting_index" for h in pending-sources}
    excluded = dict(db.execute("SELECT source, reason FROM excluded"))
    banks = None
    for row in sorted(items, key=lambda r: (r.created, r.job_key)):
        h = row.source.sha256
        if h in sources:
            continue
        if h in conflicts or len(by_hash[h]) != 1:
            queue[h] = "conflict"
        elif h in excluded:
            queue[h] = excluded[h]
        elif row.job_key in jobs or row.prompt_sha256 in prompts:
            queue[h] = "related"
        elif not row.prompt_sha256 or scope(row) is None:
            queue[h] = "awaiting_match"
        else:
            try:
                rule = select(state, row, policy)
                if rule is None:
                    queue[h] = "awaiting_scope"
                    continue
                if banks is None:
                    banks = _banks(state, policy, db)
                reason = _trial(db, banks, root, row, rule, by_hash, policy)
            except (OSError, ValueError, IndexError, KeyError, subprocess.SubprocessError):
                queue[h] = "verification_failed"
                continue
            if reason == "recorded":
                sources.add(h)
                jobs.add(row.job_key)
                prompts.add(row.prompt_sha256)
            else:
                queue[h] = reason
                if reason in ("overlap", "ambiguous"):
                    with db:
                        db.execute("INSERT INTO excluded VALUES(?,?)", (h, reason))
    trials = _report(db, state, by_hash, conflicts)
    return dict(checked_at=_now(), indexed=len(items), archive_errors=errors,
                baseline=len(policy.sources), templates=len(policy.templates), ruleset=_ruleset(),
                queue=queue, reasons=dict(Counter(queue.values())), trials=trials,
                scored=sum(t["status"] == "scored" for t in trials), requires_director=True,
                allowed=False, submissions=0)


def scan(root, pin, *, initialize=False):
    state = root/"validation-watch"
    if not root.is_absolute() or state.resolve() != state or state.stat().st_mode & 0o077:
        raise ValueError("Private local directory required")
    raw = _read(state/"policy.json", 16 << 20)
    if sha256(raw).hexdigest() != pin:
        raise ValueError("Unpinned baseline")
    policy = Policy.model_validate_json(raw)
    if any(r.sha256 not in policy.sources for r in policy.templates):
        raise ValueError("Unprotected template")
    ledger = state/"ledger.sqlite"
    if ledger.is_symlink():
        raise ValueError("Invalid ledger")
    with (state/"policy.json").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if initialize == ledger.exists():
            raise ValueError("Refusing to reset or recreate the ledger")
        if initialize:
            _banks(state, policy, None)
            items, pending, conflicts, errors = inventory(root)
            if (errors or conflicts or pending or not {i.source.sha256 for i in items} <= set(policy.sources)
                    or not {i.job_key for i in items} <= set(policy.jobs)
                    or not {i.prompt_sha256 for i in items if i.prompt_sha256} <= set(policy.prompts)):
                raise ValueError("Incomplete baseline")
        with closing(sqlite3.connect(ledger)) as db:
            if initialize:
                db.executescript("""
                  CREATE TABLE config(pin TEXT PRIMARY KEY);
                  CREATE TABLE trials(source TEXT PRIMARY KEY, job TEXT UNIQUE,
                    prompt TEXT UNIQUE, prediction TEXT, seal TEXT, features BLOB, signature TEXT);
                  CREATE TABLE scores(source TEXT PRIMARY KEY, pin TEXT, score TEXT, annotation TEXT);
                  CREATE TABLE excluded(source TEXT PRIMARY KEY, reason TEXT);
                """)
                with db:
                    db.execute("INSERT INTO config VALUES(?)", (pin,))
            if db.execute("SELECT pin FROM config").fetchall() != [(pin,)]:
                raise ValueError("Changed baseline")
            report = _run(root, state, db, policy)
        _atomic(state/"status.json", _json(report))
        _atomic(state/"Status.html", _page(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        status = scan(args.root, args.pin, initialize=args.initialize)
    except BlockingIOError:
        return 0
    except Exception:
        print("Local validation unavailable. Check archive, policy and ledger.", file=sys.stderr)
        return 1
    return int(bool(status["archive_errors"] or "verification_failed" in status["reasons"]))


if __name__ == "__main__":
    raise SystemExit(main())
