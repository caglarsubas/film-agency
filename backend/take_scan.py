"""Offline pre-cut screening on an unmarked take. No inference from titles or notes."""

import json
from pathlib import Path
from statistics import median
import subprocess
import sys

from fastapi import HTTPException
from pydantic import Field, model_validator

from backend import library
from backend.after_cut import scan as scan_gray
from backend.continuity import ReviewKey
from backend.cut_review import picture
from backend.semantic import Evidence, Record, Sample, Unit, evaluate
from backend.semantic_scan import detector, digest, sample, sample_indexes, view_matches
from backend.take_review import Signal, TakeReport


class FloorLine(Record):
    left: Unit
    right: Unit
    limit: Unit

    @model_validator(mode="after")
    def ordered(self):
        if self.left >= self.right or not 0 < self.limit < 1:
            raise ValueError("Invalid floor boundary")
        return self


class Detail(Record):
    """Previously reviewed problem area on the 160 by 90 grayscale plane."""

    reference: ReviewKey
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(ge=8)
    height: int = Field(ge=8)
    pixels: list[int] = Field(max_length=14400)

    @model_validator(mode="after")
    def valid_region(self):
        if (
            self.x + self.width > 160
            or self.y + self.height > 90
            or len(self.pixels) != self.width * self.height
            or not all(0 <= v <= 255 for v in self.pixels)
        ):
            raise ValueError("Invalid region")
        return self


class Brief(Record):
    seated_reveal: bool = False
    track_passage: bool = False
    luggage: bool = False
    whole_vehicle: bool = False
    floor: FloorLine | None = None
    detail: Detail | None = None


def indexes(starts, frames):
    return sorted(set(sample_indexes(starts, frames)) | set(range(0, frames, 15)))


def localized_jump(gray, starts):
    """Compare two-frame changes to both flanks of the same tile, away from cuts."""
    import numpy as np

    if len(gray) < 9:
        return []
    gray = np.asarray(gray, dtype=np.int16)
    steps = np.abs(np.diff(gray, axis=0)).mean(axis=(1, 2))
    changes = np.abs(gray[2:] - gray[:-2]).reshape(-1, 9, 10, 16, 10).mean(axis=(2, 4))
    # Require a short event, local contrast and a fairly stable rest of frame.
    middle = changes[3:-3]
    flank = np.maximum.reduce([changes[:-6], changes[1:-5], changes[5:-1], changes[6:]])
    ratio = middle / (flank + 3)
    keep = (middle >= 45) & (ratio >= 2.5)
    eligible = (middle.mean(axis=(1, 2)) < 16) & (np.sum(middle >= 45, axis=(1, 2)) <= 18)
    strength = np.where(keep, ratio, 0).max(axis=(1, 2))
    candidates = []
    for index in np.argsort(-strength):
        center = int(index) + 4
        if strength[index] == 0:
            break
        if (
            not eligible[index]
            or any(abs(center - cut) <= 3 for cut in starts[1:])
            or any(abs(center - s.before) <= 6 for s in candidates)
        ):
            continue
        control = max(
            np.median(steps[center - 4 : center - 1]), np.median(steps[center + 1 : center + 4]), 0.5
        )
        if max(steps[center - 1 : center + 1]) < 1.3 * control:
            continue
        candidates.append(
            Signal(
                kind="local_jump", before=center - 1, after=center + 1, value=round(float(strength[index]), 2)
            )
        )
        if len(candidates) == 4:
            break
    return candidates


def people(s):
    return [
        d.box for d in s.detections if d.label == "person" and d.score >= 0.6 and d.box[3] - d.box[1] > 0.35
    ]


def track(rows, brief):
    """Compare stable detections within one camera view only."""
    if len(rows) < 4:
        return []
    signals = []
    first, last = rows[0].frame, rows[-1].frame
    subjects = [people(row) for row in rows]
    widths = [max((r - x for x, y, r, b in group), default=0) for group in subjects]
    if brief.seated_reveal:
        for i in range(2, len(rows) - 1):
            if (
                max(map(len, subjects[i - 2 : i])) == 1
                and min(map(len, subjects[i : i + 2])) >= 3
                and min(widths[i - 2 : i]) > 0.55
            ):
                signals.append(
                    Signal(
                        kind="crowd_reveal",
                        before=rows[i - 1].frame,
                        after=rows[i].frame,
                        value=len(subjects[i]) - 1,
                    )
                )
                break
    if brief.track_passage:
        for i in range(1, len(rows) - 1):
            if (
                widths[i - 1] > 0.45
                and 0.12 < widths[i] < widths[i - 1] * 0.55
                and 0 < widths[i + 1] < widths[i - 1] * 0.65
                and rows[i].frame - rows[i - 1].frame <= 15
            ):
                signals.append(
                    Signal(
                        kind="scale_reset",
                        before=rows[i - 1].frame,
                        after=rows[i].frame,
                        value=round(widths[i] / widths[i - 1], 3),
                    )
                )
                break
    if brief.floor:
        line = brief.floor

        def foot(group):
            valid = [
                b for x, y, r, b in group if line.left <= (x + r) / 2 <= line.right and b < 0.985 and y > 0.01
            ]
            return valid[0] if len(valid) == 1 else None

        bottom = [foot(g) for g in subjects]
        if all(n is not None and n < line.limit - 0.02 for n in bottom[:2]):
            for i in range(2, len(rows) - 1):
                if all(n is not None and n > line.limit + 0.02 for n in bottom[i : i + 2]):
                    signals.append(
                        Signal(
                            kind="floor_crossing",
                            before=first,
                            after=rows[i + 1].frame,
                            value=round(bottom[i + 1] - line.limit, 3),
                        )
                    )
                    break
    if brief.whole_vehicle:

        def margin(s):
            boxes = [
                d.box
                for d in s.detections
                if d.label in {"boat", "car", "truck", "bus"} and d.score >= 0.6 and d.box[2] - d.box[0] > 0.2
            ]
            if len(boxes) == 1:
                x, _, r, _ = boxes[0]
                return min(x, 1 - r)

        edges = [margin(r) for r in rows]
        if sum(v is not None and v <= 0.01 for v in edges[:3]) >= 2:
            recovery = next(
                (r.frame for r, v in zip(rows[3:], edges[3:]) if v is not None and v >= 0.03), last
            )
            signals.append(Signal(kind="edge_crop", before=first, after=recovery, value=0))
        elif sum(v is not None for v in edges[:3]) < 2:
            signals.append(Signal(kind="blocked_view", before=first, after=last, value=0))
    return signals


def evaluate_take(raw, gray, brief):
    import numpy as np

    length = raw["frames"]
    starts = raw["starts"]
    rows = [Sample.model_validate(s) for s in raw["samples"]]
    if [s.frame for s in rows] != indexes(starts, length) or len(gray) != length * 160 * 90:
        raise ValueError("Incomplete scan")
    old = set(sample_indexes(starts, length))
    evidence = Evidence(
        version=1,
        review_key=raw["key"],
        frames=length,
        detector=raw["model"],
        starts=starts,
        views=raw["views"],
        samples=[r for r in rows if r.frame in old],
        cases=[],
    )
    prior = evaluate(evidence)["cues"]
    found = [
        Signal(
            kind="entry" if s["kind"] == "look_back" else "exit",
            before=s["frame"] - 1,
            after=s["frame"],
            value=s["after"] - s["before"],
        )
        for s in prior
    ]
    a = np.frombuffer(gray, np.uint8).reshape(length, 90, 160).astype(np.int16)
    found.extend(localized_jump(a, starts))
    for lo, hi in zip(starts, starts[1:] + [length], strict=True):
        if hi - lo >= 10:
            found.extend(track([s for s in rows if lo <= s.frame < hi], brief))
        elif hi - lo > 1:
            found.append(Signal(kind="short_sample", before=lo, after=hi - 1, value=hi - lo))
    if brief.luggage and length >= 2:
        seen = sum(
            any(d.label in {"suitcase", "handbag", "backpack"} and d.score >= 0.4 for d in s.detections)
            for s in rows
        )
        if seen < 2:
            found.append(Signal(kind="missing_prop", before=0, after=length - 1, value=seen))
    if (d := brief.detail) and length >= 2:
        if d.reference == raw["key"]:
            raise ValueError("A reference cannot validate itself")
        template = np.array(d.pixels).reshape(d.height, d.width)
        patch = a[:, d.y : d.y + d.height, d.x : d.x + d.width]
        distance = np.abs(patch - template).mean(axis=(1, 2))
        if template.std() >= 15 and np.count_nonzero(distance < 6) >= 0.9 * length:
            found.append(
                Signal(kind="set_detail", before=0, after=length - 1, value=round(float(median(distance)), 2))
            )
    return TakeReport(
        version=1,
        take_key=raw["key"],
        frames=length,
        detector=raw["model"],
        samples=len(rows),
        cuts=starts[1:],
        baseline=len(prior),
        signals=sorted(found, key=lambda s: (s.before, s.kind)),
    )


def scan_take(spec):
    catalog = library.Catalog.model_validate_json(Path(spec["catalog"]).read_bytes())
    project = library.select(catalog.projects, spec["project"])
    work = library.select(project.works, spec["work"])
    clip = library.select(work.clips, spec["clip"])
    key = library.reference_key(project.id, work, clip)
    if clip.group != "take" or spec["take_key"] != key:
        raise ValueError("Take changed")
    brief = Brief.model_validate(spec.get("brief", {}))
    model = Path(spec["model"]).resolve(strict=True)
    if model.suffix != ".onnx" or digest(model) != spec["model_sha256"]:
        raise ValueError("Wrong model")
    path = Path(spec["video"]).resolve(strict=True)

    def analyze(it, edit):
        frames = list(it)
        if len(frames) != edit.frames or any(len(f) != 160 * 90 for f in frames):
            raise ValueError("Invalid decode")
        return b"".join(frames), picture(frames, edit)

    gray, changes = scan_gray(path, clip, observer=analyze)
    starts = sorted({0} | {c.frame for c in changes if c.kind == "change"})
    samples = sample(path, clip, indexes(starts, clip.frames), detector(model))
    views = view_matches(path, clip, starts) if len(starts) > 1 else []
    raw = dict(
        key=key, model=spec["model_sha256"], frames=clip.frames, starts=starts, samples=samples, views=views
    )
    return evaluate_take(raw, gray, brief)


if __name__ == "__main__":
    try:
        print(scan_take(json.load(sys.stdin)).model_dump_json())
    except (
        ImportError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        RuntimeError,
        HTTPException,
        subprocess.SubprocessError,
    ):
        sys.exit("No report. Check take, model and local inputs.")
