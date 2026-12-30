"""Optional shot requirements. Measurements are review prompts, never approvals."""

from typing import Literal

from pydantic import Field, model_validator

from backend.semantic import Record, Unit
from backend.take_motion import Landmarks
from backend.take_review import Signal


class Cast(Record):
    minimum: int = Field(ge=2, le=8)
    phase: Literal["opening", "end", "wide"]
    min_height: float = Field(gt=0, lt=1)
    # When specified, the required additional person should occupy this exposed bay.
    bay: list[Unit] | None = Field(default=None, min_length=2, max_length=2)
    with_luggage: bool = False

    @model_validator(mode="after")
    def region(self):
        if self.bay and self.phase == "wide":
            raise ValueError("Assign the exposed bay to the opening or final view")
        if self.bay and self.bay[1] - self.bay[0] < 0.1:
            raise ValueError("Expected an ordered bay at least one tenth of the picture wide")
        return self


def has_bag(row):
    return any(d.label in {"suitcase", "handbag", "backpack"} and d.score >= 0.4 for d in row.detections)


def same_count(row, poses, spec):
    """Require a distinct, visible torso landmark for each reliable box, with no unexplained figure."""
    boxes = [d for d in row.detections if d.label == "person" and d.box[3] - d.box[1] >= spec.min_height]
    if not boxes or any(d.score < 0.65 for d in boxes):
        return None
    necks = [p["neck"] for p in poses.people if "neck" in p and p["neck"][2] >= 0.35]
    if len(necks) != len(boxes):
        return None
    if any(
        sum(d.box[0] <= nx <= d.box[2] and d.box[1] <= ny <= d.box[3] for d in boxes) != 1
        for nx, ny, _ in necks
    ):
        return None
    for d in boxes:
        x, y, r, b = d.box
        inside = [p for p in necks if x <= p[0] <= r and y <= p[1] <= b]
        if len(inside) != 1 or r - x > 0.42 or y < 0.01 or x <= 0.005 or r >= 0.995:
            return None
    if spec.bay:
        left, right = spec.bay
        if not any(left <= (d.box[0] + d.box[2]) / 2 <= right for d in boxes):
            return None
    return len(boxes)


def tight_portrait(row, pose):
    """A single large, corroborated portrait cannot establish the requested group."""
    boxes = [d for d in row.detections if d.label == "person"]
    if len(boxes) != 1 or boxes[0].score < 0.8 or len(pose.people) != 1:
        return False
    x, y, r, b = boxes[0].box
    nx, ny, confidence = pose.people[0].get("nose", (0, 0, 0))
    return b - y >= 0.8 and r - x >= 0.24 and x <= nx <= r and y <= ny <= b and confidence >= 0.6


def empty_bay(row, pose, plane, bay):
    """Anchor on a corroborated person outside the bay. Bystanders cannot fill it."""
    left, right = bay
    people = [d for d in row.detections if d.label == "person"]
    if any(d.box[0] < right and d.box[2] > left for d in people):
        return False
    if any(left <= x <= right and score >= 0.35 for p in pose.people for x, _, score in p.values()):
        return False
    region = plane[18:72, round(160 * left) : round(160 * right)]
    if region.std() < 15:
        return False
    for d in people:
        x, y, r, b = d.box
        if d.score >= 0.75 and b - y >= 0.35 and 0.01 < x < r < 0.99 and r - x < 0.4:
            for p in pose.people:
                nx, ny, confidence = p.get("neck", (0, 0, 0))
                if x <= nx <= r and y <= ny <= b and confidence >= 0.5:
                    return True
    return False


def cast_cues(raw, rows, planes, spec):
    """Never pool observations across a cut or treat a missing detection as a missing actor."""
    length = raw["frames"]
    if length < 2:
        return []
    starts = raw["starts"]
    marks = Landmarks.model_validate(raw["landmarks"])
    if marks.take_key != raw["key"] or marks.frames != length:
        raise ValueError("Unmatched cast timeline")
    groups = list(zip(starts, starts[1:] + [length], strict=True))
    bounds = None
    if spec.phase != "wide":
        groups = [groups[0 if spec.phase == "opening" else -1]]
    evidence = []
    for lo, hi in groups:
        window = [r for r in rows if lo <= r.frame < hi]
        if spec.phase == "opening":
            window = window[:4]
        elif spec.phase == "end":
            window = window[-4:]
        if spec.phase != "wide" and len(window) >= 2:
            bounds = window[0].frame, window[-1].frame
        counts = []
        portraits = gaps = 0
        for r in window:
            pose = marks.rows[min(round(r.frame / 3), len(marks.rows) - 1)]
            count = None
            if lo <= pose.frame < hi and abs(pose.frame - r.frame) <= 1:
                count = same_count(r, pose, spec)
                if spec.phase == "opening" and spec.minimum >= 3 and tight_portrait(r, pose):
                    portraits += 1
                if spec.bay and empty_bay(r, pose, planes[r.frame], spec.bay):
                    gaps += 1
            counts.append(count)
        if bounds and len(window) >= 3 and bounds[1] - bounds[0] >= 8:
            start, end = bounds
            if portraits == len(window):
                return [Signal(kind="tight_opening", before=start, after=end, value=1)]
            if gaps == len(window):
                return [Signal(kind="bay_shortfall", before=start, after=end, value=0)]
        for i in range(len(window) - 2):
            start, end = window[i].frame, window[i + 2].frame
            if end - start < 8 or end - start > 30:
                continue
            if all(n is not None and n >= spec.minimum for n in counts[i : i + 3]):
                return []
        # A shortage must persist throughout the declared view, including both endpoints.
        if (
            not spec.bay
            and len(window) >= 3
            and set(counts) == {spec.minimum - 1}
            and window[-1].frame - window[0].frame >= 8
        ):
            if spec.with_luggage and any(has_bag(r) for r in rows if lo <= r.frame < hi):
                continue
            if spec.phase == "wide":
                # Demand full figures and room around them in a candidate wide.
                if any(
                    d.box[3] > 0.97 or d.box[3] - d.box[1] > 0.8
                    for row in window
                    for d in row.detections
                    if d.label == "person"
                ):
                    continue
            evidence.append((window[0].frame, window[-1].frame))
    if len(evidence) == len(groups):
        before, after = max(evidence, key=lambda span: span[1] - span[0])
        kind = "arrival_shortfall" if spec.with_luggage else "cast_shortfall"
        return [Signal(kind=kind, before=before, after=after, value=spec.minimum - 1)]
    before, after = bounds or (0, length - 1)
    return [Signal(kind="cast_unverified", before=before, after=after, value=spec.minimum)]


def rail_candidates(plane):
    """Locate dark rail ends with bright space between them and continuing vertical supports."""
    import numpy as np

    # A light patch below an intact crosspiece is a window, not a broken join.
    upper = plane[:55].astype(np.int16)
    supports = np.lib.stride_tricks.sliding_window_view(upper, 10, axis=0).mean(axis=2)
    candidates = set()
    left = np.lib.stride_tricks.sliding_window_view(upper, 6, axis=1).mean(axis=2)
    # Screen possible left ends in bulk before matching the opposite support.
    possible = (supports[:42] < 54) & (upper[:42] < 48)
    possible[5:, 6:] &= (left[5:42, :-1] <= 80) & (left[3:40, :-1] >= left[5:42, :-1] + 16)
    for y, x in zip(*np.nonzero(possible)):
        if x < 6 or x > 145 or y < 5:
            continue
        line = upper[y]
        for right in range(x + 8, min(154, x + 19)):
            if supports[y, right] >= 54 or line[right] >= 48:
                continue
            ends = max(line[x - 6 : x].mean(), line[right + 1 : right + 7].mean())
            if ends > 80 or upper[y - 2, right + 1 : right + 7].mean() < ends + 16:
                continue
            gap = upper[y - 1 : y + 1, x + 2 : right - 1]
            if (gap[-1] > ends + 30).all() and np.count_nonzero(gap[0] > ends + 25) >= 4:
                candidates.add((int(x), int(y), int(right)))
    return candidates


def rail_gap(planes, starts):
    for lo, hi in zip(starts, starts[1:] + [len(planes)], strict=True):
        last = {}
        for n in range(lo, hi, 4):
            current = {}
            for key in sorted(rail_candidates(planes[n])):
                current[key] = last.get(key, n)
                if n - current[key] >= 8:
                    return Signal(kind="rail_gap", before=current[key], after=n, value=key[2] - key[0])
            last = current
    return None
