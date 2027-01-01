"""Offline replay of selected shot windows. Keep expected answers out of the input entirely."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from pydantic import Field, TypeAdapter

from araclar import agent_actions, agent_approach, agent_checks, agent_doors, agent_entry, agent_timing, agent_vision
from araclar.agent_regions import Source, compare, preservation
from araclar.review_agents import _private_directory, targeted
from backend import agent_evidence, library, repair_agents
from backend.continuity import ReviewKey
from backend.repair_coverage import Note

__all__ = ["Example", "Source", "preservation", "replay"]


class Patch(library.Record):
    reference: Source
    box: list[int] = Field(min_length=4, max_length=4)


class Example(Source):
    id: library.Slug
    brief: Note
    targets: list[agent_checks.Target] = Field(default_factory=list, max_length=4)
    patch: Patch | None = None
    actions: list[agent_actions.Action] = Field(default_factory=list, max_length=6)
    approach: agent_approach.ApproachView | None = None
    timing: agent_timing.TimingView | None = None
    boarding: agent_entry.EntryView | None = None
    doors: agent_doors.DoorView | None = None
    follow_motion: bool = False


def check_batch(cases, exclude):
    library.unique(cases)
    if not cases:
        raise ValueError("No windows")
    if exclude is not None:
        seen = set(TypeAdapter(list[ReviewKey]).validate_python(exclude))
        if not seen:
            raise ValueError("Supply previous source digests")
        for item in cases:
            if item.sha256 in seen or item.patch:
                raise ValueError("A fresh batch requires distinct unseen sources without historical references")
            seen.add(item.sha256)


def replay(cases, output, cache, exclude=None):
    _private_directory(output)
    _private_directory(cache)
    check_batch(cases, exclude)
    pins = agent_vision.local_models()
    for item in cases:
        dest = output/(item.id+".prediction.json")
        if dest.exists() or dest.is_symlink():
            raise ValueError("Use a fresh directory for a new benchmark")
        path = item.verified()
        if agent_checks.clock(path, item.fps) < item.end_exclusive:
            raise ValueError("Incomplete clip")
        signals, actions = targeted(path, item.start, item.end_exclusive, item.fps, item, cache)
        if item.patch:
            signals.append(compare(item.patch.reference, item, item.patch.box))
        args = path, item.brief, item.start, item.end_exclusive, pins, cache
        first = agent_vision.inspect_frames(*args)
        anchors = agent_checks.focus(signals)
        if item.follow_motion and not anchors:
            anchors = agent_checks.motion_pins(path, item.start, item.end_exclusive)
        second = agent_vision.inspect_frames(*args, first, anchors)
        ballots = [[repair_agents.Critic.model_validate(c) for c in r["critics"]] for r in (first, second)]
        visual = repair_agents.consensus(ballots)
        result = repair_agents.finding(visual, signals)
        item.verified()
        if agent_vision.local_models() != pins:
            raise ValueError("Weights changed")
        with dest.open("x") as fp:
            json.dump(dict(id=item.id, sha256=item.sha256, pins=pins, guide=first, challenge=second,
                           spec=sha256(item.model_dump_json().encode()).hexdigest(), visual=visual, finding=result,
                           anchors=anchors, actions=actions, recheck=agent_evidence.reservation(ballots),
                           signals=[s.model_dump() for s in signals], requires_director=True, allowed=False), fp)
        print("Reviewed one window", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--exclude", type=Path, help="Prior SHA-256 list. Reject repeated sources as well.")
    args = parser.parse_args()
    try:
        replay([Example.model_validate(d) for d in json.loads(args.inputs.read_bytes())], args.output, args.cache,
               TypeAdapter(list[ReviewKey]).validate_json(args.exclude.read_bytes()) if args.exclude else None)
    except Exception as exc:
        raise SystemExit(f"Evaluation stopped ({type(exc).__name__}).") from None
