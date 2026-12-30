"""Compare scoped director constraints with frame observations. No approvals or writes."""

from collections import Counter
from itertools import pairwise
from statistics import median
from math import dist
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.continuity import ReviewKey
from backend.cut_review import Frame
from backend.semantic_regions import Reading
from backend.semantic_scan import CLASSES, sample_indexes

Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Unit = Annotated[float, Field(ge=0, le=1)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Point(Record):
    frame: Frame
    expected: Value
    actual: Value | None
    visibility: Literal["clear", "ambiguous", "offscreen", "occluded", "version_gap"]

    @model_validator(mode="after")
    def visibility_check(self):
        if (self.visibility == "clear") != (self.actual is not None):
            raise ValueError("Only readable observations have a value")
        return self

    def result(self):
        if self.visibility != "clear":
            return "version_gap" if self.visibility == "version_gap" else "review"
        if self.actual.casefold() != self.expected.casefold():
            return "conflict"
        return "consistent"


class Target(Record):
    mode: Literal["establish", "full_width"]
    label: Value
    minimum: int = Field(default=1, ge=1, le=40)

    @model_validator(mode="after")
    def supported(self):
        if self.label not in CLASSES.values() or self.mode == "full_width" and self.minimum != 1:
            raise ValueError("Unsupported detector target")
        return self


class Rule(Record):
    target: Target | None = None
    subject: Value
    kind: Literal[
        "presence",
        "identity",
        "wardrobe",
        "position",
        "direction",
        "gaze",
        "contact",
        "ownership",
        "action",
        "count",
    ]
    source: Note
    feedback: Note
    points: list[Point] = Field(min_length=2, max_length=24)
    observed: Note
    next: Note

    @model_validator(mode="after")
    def ordered(self):
        if any(a.frame >= b.frame for a, b in pairwise(self.points)):
            raise ValueError("Frame observations must be strictly increasing")
        return self

    def compare(self, private):
        # Compare against the expectation at EACH beat. A handoff or a camera
        # reverse may deliberately change a value. Never inherit across cuts.
        outcomes = [p.result() for p in self.points]
        status = next(s for s in ("version_gap", "conflict", "review", "consistent") if s in outcomes)
        points = [
            dict(
                frame=p.frame,
                visibility=p.visibility,
                result=r,
                **(dict(expected=p.expected, actual=p.actual) if private else {}),
            )
            for p, r in zip(self.points, outcomes, strict=True)
        ]
        result = dict(status=status, kind=self.kind, points=points)
        if private:
            result.update(self.model_dump(exclude={"kind", "points", "target"}))
        return result


class Detection(Record):
    label: Value
    score: float = Field(ge=0.25, le=1)
    box: list[Unit] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def coordinates(self):
        x, y, r, b = self.box
        if self.label not in CLASSES.values() or not (x < r and y < b):
            raise ValueError("Invalid detection")
        return self


class Sample(Record):
    frame: Frame
    detections: list[Detection] = Field(max_length=40)


class View(Record):
    frame: Frame
    textured: int = Field(ge=0, le=144)
    matching: int = Field(ge=0, le=144)

    def stable(self):
        return self.matching >= 12 and self.matching >= self.textured * 0.4


class Evidence(Record):
    version: Literal[1]
    review_key: ReviewKey
    frames: int = Field(gt=0)
    detector: ReviewKey
    starts: list[Frame] = Field(min_length=1, max_length=5000)
    views: list[View] = Field(max_length=5000)
    samples: list[Sample] = Field(max_length=35000)
    cases: list[Rule] = Field(max_length=500)
    traces: list[Reading] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def coverage(self):
        if (
            self.starts[0] != 0
            or self.starts != sorted(set(self.starts))
            or self.starts[-1] >= self.frames
            or [v.frame for v in self.views] != self.starts[1:]
            or any(v.matching > v.textured for v in self.views)
            or [s.frame for s in self.samples] != sample_indexes(self.starts, self.frames)
            or any(r.points[-1].frame >= self.frames for r in self.cases)
            or any(t.probe.right.stop > self.frames for t in self.traces)
        ):
            raise ValueError("Incomplete or unbound observations")
        return self


def stable(window):
    """Require repeated detections before suggesting a change in visible count."""
    if len(window) < 3:
        return {}
    counts = []
    for sample in window:
        counts.append(Counter(d.label for d in sample.detections if d.score >= 0.6))
    return {label: int(median(row[label] for row in counts)) for label in CLASSES.values()}


def aligned(left, right):
    """Find a shared screen landmark. Geometry alone cannot identify a person."""

    def reliable(sample):
        return [
            o
            for o in sample.detections
            if o.score >= 0.75 and (o.box[2] - o.box[0]) * (o.box[3] - o.box[1]) > 0.015
        ]

    return any(
        a.label == b.label and dist(a.box, b.box) < 0.09 for a in reliable(left) for b in reliable(right)
    )


def target_cue(rule, windows):
    """Geometry can corroborate a constraint, never override annotated visibility."""
    target = rule.target
    if not target or any(p.visibility == "version_gap" for p in rule.points):
        return None
    first, last = rule.points[0].frame, rule.points[-1].frame
    if first not in windows:
        raise ValueError("Start the target on a sampled shot boundary")
    head = windows[first][:3]
    if target.mode == "establish":
        last = max(n for n in windows if n <= last)
        if last <= first:
            raise ValueError("Establishing checks need distinct ranges")
        tail = windows[last][:3]
        if len(head) < 3 or len(tail) < 3:
            return dict(kind="insufficient", label=target.label, previous=first, frame=last)
        a, b = stable(head)[target.label], stable(tail)[target.label]
        if min(a, b) < target.minimum:
            return dict(
                kind="unverified_count",
                label=target.label,
                previous=first,
                frame=last,
                before=a,
                after=b,
                minimum=target.minimum,
            )
        return None

    # Only compare single, prominent boxes within one uninterrupted view.
    if last > windows[first][-1].frame:
        raise ValueError("Use one range for horizontal framing")
    span = [s for s in windows[first] if s.frame <= last]

    def edge(sample):
        boxes = [
            d.box
            for d in sample.detections
            if d.label == target.label and d.score >= 0.6 and d.box[2] - d.box[0] >= 0.15
        ]
        if len(boxes) != 1:
            return None
        x, _, r, _ = boxes[0]
        return min(x, 1 - r)

    if len(span) < 4:
        return dict(kind="insufficient", label=target.label, previous=first, frame=last)
    margins = [(s.frame, edge(s)) for s in span]
    clipped = [(n, m) for n, m in margins[:3] if m is not None and m <= 0.01]
    recovered = [(n, m) for n, m in margins[3:] if m is not None and m >= 0.03]
    if len(clipped) >= 2:
        return dict(
            kind="edge_crop",
            label=target.label,
            previous=clipped[0][0],
            frame=recovered[0][0] if recovered else clipped[-1][0],
        )
    if sum(m is not None for _, m in margins[:3]) < 2:
        return dict(kind="insufficient", label=target.label, previous=first, frame=last)


def candidates(evidence):
    # Windows end at the next cut, even on a very short insert. Never treat
    # weak or intermittent evidence on the low side as proof of disappearance.
    samples = {s.frame: s for s in evidence.samples}
    cues = []
    shared = {v.frame for v in evidence.views if v.stable()}
    tested = 0
    raw = 0
    for a, cut, b in zip(evidence.starts, evidence.starts[1:], evidence.starts[2:] + [evidence.frames]):
        if min(cut - a, b - cut) < 10:
            continue
        left = [samples[cut - i] for i in (10, 5, 1)]
        right = [samples[cut + i] for i in (0, 4, 9)]
        tested += 1
        before, after = stable(left), stable(right)
        anchored = cut in shared and aligned(left[-1], right[0])
        for label, old in before.items():
            new = after[label]
            if old == new:
                continue
            raw += 1
            if not anchored:
                continue
            low = left if old < new else right
            # Even one plausible counterexample is reason to abstain.
            if any(sum(d.label == label for d in row.detections) > min(old, new) for row in low):
                continue
            cues.append(
                dict(
                    kind="look_back" if new > old else "look_ahead",
                    frame=cut,
                    label=label,
                    before=old,
                    after=new,
                )
            )
    windows = {}
    shared_starts = set(evidence.starts)
    for sample in evidence.samples:
        if sample.frame in shared_starts:
            current = windows[sample.frame] = []
        current.append(sample)
    for i, rule in enumerate(evidence.cases):
        if cue := target_cue(rule, windows):
            cues.append(dict(cue, rule=i))
    for i, trace in enumerate(evidence.traces):
        if cue := trace.cue():
            cues.append(dict(cue, probe=i + 1))
    return sorted(cues, key=lambda c: (c["frame"], c["kind"])), tested, raw


def evaluate(evidence, *, private=False):
    cases = [r.compare(private) for r in evidence.cases]
    cues, tested, raw = candidates(evidence)
    count = Counter(r["status"] for r in cases)
    summary = dict(
        samples=len(evidence.samples),
        boundaries=len(evidence.starts) - 1,
        tested=tested,
        changes=raw,
        probes=len(evidence.traces),
        targets=sum(r.target is not None for r in evidence.cases),
        candidates=len(cues),
        rules=len(cases),
        **{s: count[s] for s in ("conflict", "review", "version_gap", "consistent")},
    )
    return dict(state="measured", version=1, summary=summary, cases=cases, cues=cues)


def read_semantic(root, key, edit, *, private=False):
    path = root / "reviews" / "semantic" / (key + ".json")
    try:
        if not path.exists() and not path.is_symlink():
            return None
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError
        data = Evidence.model_validate_json(path.read_bytes())
        if (
            data.review_key != key
            or data.frames != edit.frames
            or not {m.frame for m in edit.markers}.issubset(data.starts)
        ):
            raise ValueError
        for t in data.traces:
            if not all(r.fits(edit) for r in (t.probe.left, t.probe.right, t.probe.background) if r):
                raise ValueError
        return evaluate(data, private=private)
    except (ValueError, OSError, RuntimeError):
        return dict(state="unavailable")
