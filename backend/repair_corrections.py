"""Local shot directions and checks. Reference frames never enter a provider request."""
from hashlib import sha256
import re
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from backend import draft_pilot, library
from backend.repair_coverage import Frame, Note
from backend.continuity import ReviewKey

Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]+$")]
CheckKind = Literal["action", "continuity", "timing", "joins"]
# A deterministic handoff. A review role describes a responsibility, never a signature.
OWNERS = {"action": "direction", "continuity": "continuity", "timing": "editing", "joins": "qc"}


class Reference(library.Record):
    card: library.Slug
    clip: library.Slug
    frame: Frame
    purpose: Literal["keep", "avoid", "context"]
    note: Note


class Check(library.Record):
    kind: CheckKind
    observation: Note
    test: Note


class Direction(library.Record):
    card: library.Slug
    context_key: ReviewKey
    shot: library.ShotCode
    mode: Literal["study", "decision", "preserve"]
    prompt: Prompt
    probe: Prompt | None
    rationale: Note
    references: list[Reference] = Field(min_length=2, max_length=12)
    checks: list[Check] = Field(min_length=4, max_length=12)

    @model_validator(mode="after")
    def separate(self):
        if (self.mode == "study") != bool(self.probe) or self.probe == self.prompt:
            raise ValueError
        if self.probe and re.search(r"://|\b(?:file|data|https?):", self.probe, re.I):
            raise ValueError
        if (len({(r.clip, r.frame) for r in self.references}) != len(self.references)
                or len({c.test for c in self.checks}) != len(self.checks)
                or {c.kind for c in self.checks} != OWNERS.keys()):
            raise ValueError
        return self


class Scene(library.Record):
    project: library.Slug
    work: library.Slug
    review_key: ReviewKey
    directions: list[Direction] = Field(min_length=1, max_length=200)


class Pack(library.Record):
    version: Literal[1]
    works: list[Scene] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if len({(s.project, s.work) for s in self.works}) != len(self.works):
            raise ValueError
        for scene in self.works:
            n = len(scene.directions)
            if len({d.card for d in scene.directions}) != n or len({d.shot for d in scene.directions}) != n:
                raise ValueError
        return self


def _digest(data):
    return sha256(draft_pilot.request_bytes(data)).hexdigest()


def context_key(report, card, references):
    """Bind only the guide and participating cards, including earlier decisions and source pins."""
    plans = {p["id"]: p for p in report["plans"]}
    edit, = report["works"]
    evidence = []
    guide = False
    for ref in references:
        if ref.clip == edit["clip"]:
            if ref.card != card or ref.frame >= edit["frames"]:
                raise ValueError
            guide = True
        else:
            excerpt = next((c for c in plans[ref.card].get("coverage", []) if c["id"] == ref.clip), None)
            if (not excerpt or not excerpt["start"] <= ref.frame < excerpt["end_exclusive"]
                    or ref.purpose == "keep" and excerpt["use"] in ("exclude", "timing")):
                raise ValueError
    if not guide or report.get("coverage_unavailable"):
        raise ValueError
    for name in sorted({card, *(ref.card for ref in references)}):
        plan = plans[name]
        if plan["state"] == "stale" or not plan.get("brief") or not plan["lesson_ids"]:
            raise ValueError
        evidence.append([name, plan["key"], plan["brief"]["key"], plan["events"], plan.get("coverage")])
    return _digest([edit, card, evidence])


def _variants(probe, routes):
    if not probe:
        return []
    # Use the exact text adapters. Only the short study enters these in-memory envelopes.
    variants = []
    for target in routes:
        selection = {k: target[k] for k in ("provider", "model", "mode", "height")}
        request = draft_pilot.text_request(selection, target["model_id"], probe)
        variants.append(dict(provider=target["provider"], model=target["model"], request_sha256=_digest(request)))
    if ([(v["provider"], v["model"]) for v in variants] != [t[:2] for t in draft_pilot.TARGETS]
            or len({v["request_sha256"] for v in variants}) != 3):
        raise ValueError
    return variants


def attach(report, pack):
    """Expose one local review per shot. No feedback changes, approvals, pricing or job creation."""
    edit, = report["works"]
    scene = next((s for s in pack.works if (s.project, s.work) == (edit["project"], edit["work"])), None)
    if not scene:
        return
    if scene.review_key != edit["review_key"]:
        raise ValueError
    plans = {p["id"]: p for p in report["plans"]}
    routes = draft_pilot.build_pilot()["variants"] if any(d.probe for d in scene.directions) else []
    ready = {}
    for d in scene.directions:
        if d.context_key != context_key(report, d.card, d.references):
            raise ValueError
        brief = plans[d.card]["brief"]
        assessment = brief["assessment"]
        if (d.shot not in {s["code"] for s in brief["shots"]}
                or assessment and assessment["result"] == "decision" and d.mode != "decision"
                or assessment and assessment["result"] == "aligned" and d.mode == "study"):
            raise ValueError
        data = d.model_dump(exclude={"card", "context_key", "checks"})
        data["checks"] = [dict(c.model_dump(), owner=OWNERS[c.kind], status="unchecked") for c in d.checks]
        data["variants"] = _variants(d.probe, routes)
        ready[d.card] = dict(data, key=_digest([d.context_key, data]))
    for card, item in ready.items():
        plans[card]["correction"] = item
