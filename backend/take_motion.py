"""Offline motion cues. A pose is useful only in its declared screen region and view."""

from statistics import median
from typing import Annotated, Literal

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
    take_key: ReviewKey
    frames: int = Field(gt=0)
    rows: list[PoseRow]

    @model_validator(mode="after")
    def complete(self):
        if [s.frame for s in self.rows] != list(range(0, self.frames, 3)):
            raise ValueError("Incomplete landmarks")
        return self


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
