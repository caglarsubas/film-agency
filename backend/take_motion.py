"""Offline motion cues. A pose is useful only in its declared screen region and view."""

from statistics import median
from typing import Annotated, ClassVar, Literal

from pydantic import Field, model_validator

from backend.continuity import ReviewKey
from backend.cut_review import Frame
from backend.semantic import Record, Unit
from backend.take_review import Signal

Point = Annotated[list[Unit], Field(min_length=3, max_length=3)]
Person = dict[Literal["root", "neck", "nose", "left", "right"], Point]


class PoseRow(Record):
    frame: Frame
    people: list[Person] = Field(max_length=16)


class Landmarks(Record):
    stride: ClassVar[int] = 3
    take_key: ReviewKey
    frames: int = Field(gt=0)
    rows: list[PoseRow]

    @model_validator(mode="after")
    def complete(self):
        if [s.frame for s in self.rows] != list(range(0, self.frames, self.stride)):
            raise ValueError("Incomplete landmarks")
        return self


class FrameLandmarks(Landmarks):
    """A separate schema prevents treating a sparse pose scan as a full track."""

    stride: ClassVar[int] = 1


class Motion(Record):
    action: Literal["walk", "head"]
    left: Unit
    right: Unit

    @model_validator(mode="after")
    def region(self):
        if self.left >= self.right:
            raise ValueError("Empty tracking region")
        return self

    def actor(self, row):
        required = {"root", "neck", "left", "right"}
        if self.action == "head":
            required.add("nose")
        actors = [
            p
            for p in row.people
            if required <= p.keys()
            and all(p[k][2] >= 0.35 for k in required)
            and self.left <= p["root"][0] <= self.right
            and p["root"][1] - p["neck"][1] > 0.12
            and max(p["left"][1], p["right"][1]) < 0.98
        ]
        return actors[0] if len(actors) == 1 else None


def pose_cues(raw, motion, starts):
    """Compare torso-normalized distances. Restrict to 24 fps until calibrated at other rates."""
    data = Landmarks.model_validate(raw["landmarks"])
    if data.take_key != raw["key"] or data.frames != raw["frames"] or raw["fps"] != 24:
        raise ValueError("Unmatched pose timeline")
    track = [motion.actor(s) for s in data.rows]
    usable = 0
    for i in range(len(track) - 3):
        window = track[i : i + 4]
        first = i * 3
        if None in window or any(first < cut <= first + 9 for cut in starts):
            continue
        torso = median(p["root"][1] - p["neck"][1] for p in window)

        def spread(key, axis=1):
            points = [p[key][axis] for p in window]
            return (max(points) - min(points)) / torso

        if spread("root", 0) > 0.3 or spread("root") > 0.25 or spread("neck") > 0.25:
            continue
        usable += 1
        if motion.action == "walk":
            gap = [(p["left"][1] - p["right"][1]) / torso for p in window]
            for side, support in ((1, "left"), (-1, "right")):
                low = min(side * d for d in gap)
                if low > 0.48 and spread(support) < 0.16:
                    return [Signal(kind="high_step", before=first, after=first + 9, value=round(low, 3))]
        else:
            lift = [(p["neck"][1] - p["nose"][1]) / torso for p in window]
            change = lift[-1] - lift[0]
            if (
                change > 0.38
                and all(b - a >= -0.03 for a, b in zip(lift, lift[1:]))
                and max(spread("left"), spread("right")) < 0.12
            ):
                return [Signal(kind="head_lift", before=first, after=first + 9, value=round(change, 3))]
    if not usable and data.frames > 1:
        return [Signal(kind="blocked_view", before=0, after=data.frames - 1, value=0)]
    return []


def texture_cues(gray, offset):
    """Flag temporary local detail loss in a locked, empty background plate."""
    import numpy as np

    if len(gray) < 43:
        return []
    a = np.asarray(gray, dtype=np.int16)
    gradient = np.abs(np.diff(a, axis=2, prepend=a[:, :, :1])) + np.abs(np.diff(a, axis=1, prepend=a[:, :1]))
    tiles = gradient.reshape(-1, 6, 15, 8, 20).mean((2, 4))
    smooth = (tiles[:-2] + tiles[1:-1] + tiles[2:]) / 3
    flank = np.minimum(smooth[:-40], smooth[40:])
    center = smooth[20:-20]
    ratio = flank / (center + 1)
    # At least three neighboring textured tiles lose detail and recover while the rest stays fixed.
    changed = (flank >= 12) & (ratio > 1.15)
    connected = (
        changed[:, :-1, :-1].astype(int) + changed[:, 1:, :-1] + changed[:, :-1, 1:] + changed[:, 1:, 1:]
    ) >= 3
    stable = np.median(np.abs(center - flank) / (flank + 1), axis=(1, 2)) < 0.08
    candidates = np.flatnonzero(connected.any((1, 2)) & stable)
    if not candidates.size:
        return []
    rank = np.sort(np.where(flank >= 12, ratio, 0).reshape(len(center), -1), axis=1)[:, -3]
    peak = int(candidates[rank[candidates].argmax()])
    return [
        Signal(
            kind="texture_loss",
            before=offset + peak + 1,
            after=offset + peak + 21,
            value=round(float(rank[peak]), 2),
        )
    ]


def edge_reveal(frames):
    """Test whether change at both outer edges precedes interior change during a pullback."""
    import numpy as np

    if len(frames) < 6:
        return False
    changes = np.abs(frames.astype(np.int16) - frames[0].astype(np.int16))

    def onset(band):
        score = band[:, 14:60].mean(axis=(1, 2))
        seen = np.flatnonzero((score[:-1] >= 15) & (score[1:] >= 15))
        return int(seen[0]) if seen.size else None

    for half in (changes, changes[:, :, ::-1]):
        outside = onset(half[:, :, :6])
        inside = onset(half[:, :, 12:22])
        if outside is None or inside is None or outside + 2 > inside:
            return False
    return True


class PullArea(Record):
    """Lower, nearer pull at left, upper, farther pull at right. Mirror for the opposite direction."""

    x: int = Field(ge=0, le=96)
    y: int = Field(ge=0, le=50)
    mirror: bool = False


def paired_highlights(gray, offset, area):
    """Look for two separated narrow vertical highlights. Shape alone cannot identify a handle."""
    import numpy as np

    region = gray[:, area.y : area.y + 40, area.x : area.x + 64].astype(np.int16)
    if area.mirror:
        region = region[:, :, ::-1]
    ridges = region[:, :, 2:-2] - np.maximum(region[:, :, :-4], region[:, :, 4:]) > 22
    counts = ridges.sum(1)
    mean_y = (ridges * np.arange(40)[None, :, None]).sum(1) / np.maximum(counts, 1)
    near = (counts >= 5) & (mean_y > 29)
    far = (counts >= 9) & (mean_y < 27)
    previous = None
    duration = 0
    for n, (lower, upper) in enumerate(zip(near, far)):
        pairs = [
            (int(x), int(y)) for x in np.flatnonzero(lower) for y in np.flatnonzero(upper) if y - x >= 12
        ]
        matched = next(
            (pair for pair in pairs if previous and max(abs(i - j) for i, j in zip(pair, previous)) <= 3),
            None,
        )
        duration = duration + 1 if matched else int(bool(pairs))
        previous = matched or (pairs[0] if pairs else None)
        if duration == 5:
            return [
                Signal(
                    kind="paired_highlights", before=offset + max(0, n - 9), after=offset + n, value=duration
                )
            ]
    return []
