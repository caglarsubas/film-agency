"""Bind local agent evidence, arbitrate a bounded review and prepare text-only proposals."""
import re
from typing import Annotated, Literal, get_args

from pydantic import Field, model_validator

from backend import draft_pilot, library, repair_corrections
from backend.agent_evidence import ActionKind, Signal, reservation
from backend.continuity import ReviewKey
from backend.repair_coverage import Frame, Note

MODELS = {"direction": "qwen3-vl:8b-instruct", "continuity": "gemma3:4b"}
Difference = Annotated[float, Field(ge=0, le=255)]


class Critic(library.Record):
    role: Literal["direction", "continuity"]
    model: str
    verdict: Literal["issue", "consistent", "uncertain"]
    frame: Frame
    observation: Note
    fix: Note

    @property
    def assessment(self):
        # Keep raw ballots in the private report. A quoted visibility limit can
        # only lower confidence, never assert an issue or grant acceptance.
        if self.verdict == "consistent" and re.search(
                r"\b(obscured|unreadable|unclear|hidden|ambiguous|missing|not visible|"
                r"cannot (?:see|verify|confirm)|no [^.]{0,45} visible)\b", self.observation, re.I):
            return "uncertain"
        return self.verdict


class Round(library.Record):
    kind: Literal["guide", "challenge", "alternate"]
    clip: library.Slug
    start: Frame
    end_exclusive: Frame
    samples: list[Frame] = Field(min_length=2, max_length=8)
    critics: list[Critic] = Field(min_length=2, max_length=2)
    peak: Frame
    delta: Difference
    before: Difference | None
    after: Difference | None
    sound: Note
    light: Note
    red_cue: Frame | None
    cadence: Frame | None
    signals: list[Signal] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def supported(self):
        if len({s.kind for s in self.signals}) != len(self.signals) or (self.signals and self.kind == "alternate"):
            raise ValueError("Duplicate or misplaced measurement")
        for signal in self.signals:
            signal.check_window(self.start, self.end_exclusive)
        if (self.samples != sorted(set(self.samples)) or self.samples[0] < self.start
                or self.samples[-1] >= self.end_exclusive or not self.start < self.peak < self.end_exclusive
                or any(f is not None and not self.start <= f < self.end_exclusive for f in (self.red_cue, self.cadence))
                or [(c.role, c.model) for c in self.critics] != list(MODELS.items())
                or any(c.frame not in self.samples for c in self.critics)):
            raise ValueError
        return self

    def public(self, source, brief, shot, checks):
        if ((self.before is None) != (self.start == 0)
                or (self.after is None) != (self.end_exclusive == source["frames"])):
            raise ValueError
        elapsed = (self.end_exclusive-self.start)/source["fps"]
        target = (shot["end_exclusive"]-shot["start"])/brief["fps"]
        editing = (f"Window {self.start}–{self.end_exclusive-1} at {source['fps']:g} fps ({elapsed:.2f} s). "
                   f"Script beat {target:.2f} s. Check action boundaries before trimming.")
        joins = [f"{v:.1f}" if v is not None else "unavailable" for v in (self.before, self.after)]
        qc = (f"Decoded {source['frames']} frames. Mean green-channel change at entry / exit {' / '.join(joins)}. "
              f"Largest internal step {self.delta:.1f}/255 at F{self.peak}. Check both sides at full size.")
        if self.cadence is not None:
            qc += f" Inspect repeated pauses and jumps near F{self.cadence}. Check camera motion too."
        output = self.model_dump(exclude={"peak", "delta", "before", "after", "cadence"})
        if not self.signals:
            output.pop("signals")
        for result, critic in zip(output["critics"], self.critics, strict=True):
            result["verdict"] = critic.assessment
            # Model suggestions can contradict the intended action even when the model
            # describes an object correctly. Only expose the pinned role-specific test.
            result["fix"] = next(c["test"] for c in checks if c["owner"] == critic.role)
        return dict(output, editing=editing, qc=qc)


class Card(library.Record):
    id: library.Slug
    correction_key: ReviewKey
    rounds: list[Round] = Field(min_length=2, max_length=3)
    defer_red: bool
    action_key: ReviewKey | None = None

    @model_validator(mode="after")
    def bound_actions(self):
        count = sum(s.kind in get_args(ActionKind) for s in self.rounds[0].signals)
        if count > 6 or bool(count) != (self.action_key is not None):
            raise ValueError("Action observations require a source-bound record")
        return self

    def present(self, plan, edit):
        guide, challenge, *others = self.rounds
        direction = plan["correction"]
        if (self.correction_key != direction["key"] or plan["state"] == "stale"
                or guide.kind != "guide" or challenge.kind != "challenge" or guide.clip != edit["clip"]
                or guide.start >= plan["end_exclusive"] or guide.end_exclusive <= plan["start"]
                or guide.end_exclusive > edit["frames"] or set(guide.samples).intersection(challenge.samples)
                or guide.model_dump(exclude={"kind", "samples", "critics"}) !=
                challenge.model_dump(exclude={"kind", "samples", "critics"})):
            raise ValueError
        brief = plan["brief"]
        shot = next(s for s in brief["shots"] if s["code"] == direction["shot"])
        sources = [edit, edit]
        if others:
            alt, = others
            source = next((c for c in plan.get("coverage", []) if c["id"] == alt.clip), None)
            if (not source or alt.kind != "alternate" or source["shot"] != shot["code"]
                    or source["use"] == "exclude" or source["start"] != alt.start
                    or source["end_exclusive"] != alt.end_exclusive):
                raise ValueError
            sources.append(source)
        return [r.public(s, brief, shot, direction["checks"]) for r, s in zip(self.rounds, sources, strict=True)]


class Scene(library.Record):
    project: library.Slug
    work: library.Slug
    review_key: ReviewKey
    cards: list[Card] = Field(min_length=1, max_length=200)


class Pack(library.Record):
    version: Literal[1]
    weights: dict[str, ReviewKey]
    works: list[Scene] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if (set(self.weights) != set(MODELS.values()) or len(set(self.weights.values())) != len(MODELS)
                or len({(w.project, w.work) for w in self.works}) != len(self.works)):
            raise ValueError
        for work in self.works:
            library.unique(work.cards)
        return self


def visual_verdict(rounds):
    """Require support on both passes and no contrary finding. Uncertainty is never a pass."""
    return consensus([r.critics for r in rounds[:2]])


def finding(visual, signals):
    """An explicit violation warrants inspection. Missing evidence cannot support consistency."""
    states = {s.state for s in signals}
    if "flag" in states or visual == "issue":
        return "issue"
    return "uncertain" if "uncertain" in states else visual


def consensus(critics):
    if len(critics) != 2 or any([(c.role, c.model) for c in row] != list(MODELS.items()) for row in critics):
        raise ValueError("Incomplete ballots")
    ballots = [{c.assessment for c in row} for row in critics]
    if reservation(critics):
        return "uncertain"
    if all("issue" in votes and "consistent" not in votes for votes in ballots):
        return "issue"
    # An unresolved reservation survived the second look in historical false clears.
    if all(votes == {"consistent"} for votes in ballots):
        return "consistent"
    return "uncertain"


# These instructions are deliberately generic. Private notes, other scripts and
# untrusted model prose are not interpolated into a provider draft.
RULES = {
    "anchor": "Keep fixed landmarks in the same world positions as the camera moves.",
    "geography": "Maintain each person's position and gaze target across the reverse angle.",
    "reaction": "Let the listener respond only after the cue, without synchronized reactions.",
    "lead": "Establish the initiating motion before the change of angle.",
    "restore": "Preserve unaffected faces, background movement and original timing.",
    "release": "Show the grip, shared contact and release in order without a jump.",
    "residue": "Keep edges, shadows and reflections attached to their source without duplicates.",
    "print": "Preserve both faces of the paper and the original crease and orientation.",
    "timing": "Finish the existing action with enough room for the next cut.",
    "interruption": "Hold the interruption before the next gesture begins.",
}


def produce(card, plan, tags):
    """Only controlled instructions and the scoped study text can enter a rehearsal."""
    guide, challenge, *other = card.rounds
    direction = plan["correction"]
    mode = direction["mode"]
    verdict = visual_verdict(card.rounds)
    if mode == "decision":
        return "director", "Two interpretations are open. Choose the intended action before a rewrite.", None
    if mode == "preserve":
        return "protect", "Protect the existing beat. Recheck any visible disagreement against its neighbours.", None
    if any(s.state != "supported" for s in guide.signals):
        return "inspect", "Check the measured action and its limits before considering a change.", None
    if plan["review_only"] or plan["state"] in ("improved", "inconclusive", "regressed"):
        return "inspect", "An existing review hold takes precedence. Resolve the missing view or decision first.", None
    if other and all(c.assessment == "consistent" for c in other[0].critics):
        return "inspect", "Both critics favour the excerpt. Check its full action and both joins before a rewrite.", None
    expected = (plan["brief"].get("assessment") or {}).get("expected", "").lower()
    if card.defer_red and "red" not in expected.split():
        raise ValueError("Missing color constraint")
    red = card.defer_red and guide.red_cue is not None
    if red:
        reason = (f"The shot defers red. A sustained red area appears near F{guide.red_cue}. "
                  "Verify its source against the clean reference before considering a change.")
        constraint = ("Keep the set and reflections free of red throughout this beat. Preserve the original "
                      "hand positions and neutral light. Hold the last pose for the next cut.")
    elif conflict := reservation([guide.critics, challenge.critics]):
        return "inspect", conflict, None
    elif verdict == "issue":
        roles = {c.role for r in (guide, challenge) for c in r.critics if c.verdict == "issue"}
        reason = ("Both samples raised concerns. Confirm that they describe the same defect. "
                  "Recheck the protected details on a different take.")
        constraint = ("Keep the initiating movement and response separate. Hold the eyeline through the reaction."
                      if "direction" in roles else "")
        if "continuity" in roles:
            constraint += " Show continuous contact and release. Keep every fixed object anchored through the action."
    else:
        reason = ("The sampled views did not establish a repeated defect. Check the full action before any change."
                  if verdict == "consistent" else
                  "The views are inconclusive or disagree. Review the cited frames and both joins before a change.")
        return "inspect", reason, None
    if other:
        reason += " Compare the archive excerpt first. Its timing alone cannot establish a fix."
    protections = [RULES[t] for t in tags if t in RULES]
    revision = " ".join([direction["probe"], constraint.strip(), *protections])
    if len(revision) > 2000:
        return "inspect", "The proposed change exceeds the study length. Review it manually.", None
    return "revise", reason, revision


def attach(report, pack, lesson_tags):
    """Attach atomically to a fresh read. An agent report never records a director event."""
    edit, = report["works"]
    scene = next((s for s in pack.works if (s.project, s.work) == (edit["project"], edit["work"])), None)
    if not scene:
        return
    plans = {p["id"]: p for p in report["plans"] if "correction" in p}
    if scene.review_key != edit["review_key"] or set(plans) != {r.id for r in scene.cards}:
        raise ValueError
    ready = {}
    for card in scene.cards:
        plan = plans[card.id]
        rounds = card.present(plan, edit)
        tags = [lesson_tags[key] for key in plan["lesson_ids"]]
        route, reason, revision = produce(card, plan, tags)
        pending = [s for s in card.rounds[0].signals if s.state != "supported"]
        if pending:
            reason += " Review " + ", ".join(s.kind.replace("_", " ") for s in pending) + "."
        if route != "revise":
            questions = [RULES[t] for t in tags if t in RULES]
            if questions:
                reason += " " + " ".join(questions[-2:])
            disputed = [c.frame for r in card.rounds[:2] for c in r.critics if c.assessment == "issue"]
            if disputed:
                reason += f" Inspect F{disputed[0]} before deciding."
        if len(card.rounds) == 3:
            source = card.rounds[2]
            if source.red_cue is None and card.defer_red:
                reason += " The comparison has no sustained red signal. Verify the action by eye."
            elif source.red_cue is not None and card.defer_red:
                reason += f" The comparison also contains sustained red at F{source.red_cue}."
        variants = repair_corrections._variants(revision, draft_pilot.build_pilot()["variants"]) if revision else []
        data = dict(correction_key=card.correction_key, route=route, reason=reason, rounds=rounds, revision=revision,
                    variants=variants, requires_director=True, allowed=False)
        ready[card.id] = dict(data, key=repair_corrections._digest([pack.weights, card.model_dump(exclude_defaults=True), data]))
    for name, data in ready.items():
        plans[name]["agent_review"] = data
