"""Geometry for a locked camera. All coordinates are fractions of the source frame."""

from statistics import median
from typing import Literal

from pydantic import model_validator

from backend.semantic import Record, Unit
from backend.take_motion import Motion


class Windows(Record):
    """Mark both side windows in screen order. Only the opening is observable."""

    left: Unit
    pillar: Unit
    right: Unit
    top: Unit
    bottom: Unit
    nose: Literal["left", "right"]
    expected: Literal["front", "rear"]

    @model_validator(mode="after")
    def geometry(self):
        if (
            min(
                self.pillar - self.left,
                self.right - self.pillar,
                self.bottom - self.top,
            )
            < 0.04
        ):
            raise ValueError("Separate both side windows and mark their vertical extent")
        return self

    def locate(self, row):
        cars = [d.box for d in row.detections if d.label in {"car", "truck", "bus"} and d.score >= 0.65]
        if len(cars) != 1:
            return None
        x, y, r, b = cars[0]
        if not (x < self.left < self.right < r and y <= self.top < self.bottom <= b):
            return None
        occupants = []
        for d in row.detections:
            if d.label != "person":
                continue
            px, t, u, v = d.box
            cx, cy = (px + u) / 2, (t + v) / 2
            if self.left < cx < self.right and self.top < cy < self.bottom:
                if d.score < 0.65 or v - t < 0.04 or v - t > 1.3 * (self.bottom - self.top):
                    return None
                occupants.append((cx, cy, u - px))
        if len(occupants) != 1:
            return None
        cx, cy, width = occupants[0]
        if abs(cx - self.pillar) < max(0.015, width * 0.35):
            return None
        front = (cx < self.pillar) == (self.nose == "left")
        return front == (self.expected == "front"), cx, cy, x, y, r, b

    def measure(self, rows):
        points = [self.locate(row) for row in rows]
        # Reject camera/vehicle drift or inconsistent occupant location.
        visible = [point for point in points if point]
        if not visible or any(max(axis) - min(axis) > 0.04 for axis in zip(*visible)):
            return None
        for i in range(len(rows) - 2):
            if None in points[i : i + 3]:
                continue
            a, m, b = (row.frame for row in rows[i : i + 3])
            if b - a >= 8 and max(m - a, b - m) <= 15:
                return (
                    (a, b),
                    visible[0][0],
                    round(median(p[1] for p in visible) - self.pillar, 4),
                )
        return None


def exterior(row, side):
    """Opposite adult stays in frame while the specified side becomes vacant."""
    sign = 1 if side == "right" else -1
    here, opposite = [], []
    for d in row.detections:
        if d.label != "person":
            continue
        x, y, r, b = d.box
        offset = sign * ((x + r) / 2 - 0.5)
        if offset > 0.1:
            if d.score < 0.65 or b - y < 0.19:
                return None
            here.append(d)
        elif offset < -0.1 and d.score >= 0.65 and b - y >= 0.25:
            opposite.append((x, y, r, b))
        elif abs(offset) <= 0.1:
            return None
    if len(here) <= 1 and len(opposite) == 1:
        return bool(here), opposite[0]
    return None


def side_hold(rows, side, stop):
    """Compare sustained presence with the last three samples and a fixed companion."""
    points = [exterior(row, side) for row in rows]
    if len(rows) < 6 or stop - rows[-1].frame > 5:
        return None
    end = points[-3:]
    if None in end or len({p[0] for p in end}) != 1 or rows[-1].frame - rows[-3].frame < 8:
        return None
    for i in range(len(rows) - 5):
        start = points[i : i + 3]
        if not all(p and p[0] for p in start) or rows[i + 2].frame - rows[i].frame < 8:
            continue
        if any(max(axis) - min(axis) > 0.05 for axis in zip(*(p[1] for p in start + end))):
            continue
        last = max(row.frame for row, p in zip(rows, points) if p and p[0])
        return (rows[i].frame if end[0][0] else last, rows[-1].frame), end[0][0]
    return None


def principal(boxes):
    """Require one clearly largest person. Avoid switching to a second similar subject."""

    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    ranked = sorted(boxes, key=area, reverse=True)
    if not ranked:
        return None
    if len(ranked) > 1 and area(ranked[0]) < 1.5 * area(ranked[1]):
        return None
    return ranked[0]


def settling(data, deadline, stop, left, right):
    """Measure persistent ankle travel after a three-frame grace period at 24 fps."""
    actor = Motion(action="walk", left=left, right=right)
    points = []
    for row in data.rows:
        if not deadline + 3 <= row.frame < stop:
            continue
        p = actor.actor(row)
        if not p:
            continue
        # Sort by position so a left/right landmark swap cannot create movement.
        feet = sorted([p["left"][:2], p["right"][:2]])
        points.append((row.frame, *feet[0], *feet[1], p["root"][0]))
    if len(points) < 5 or points[0][0] > deadline + 8 or stop - points[-1][0] > 7:
        return None
    if any(b[0] - a[0] > 6 or abs(a[-1] - b[-1]) > 0.09 for a, b in zip(points, points[1:])):
        return None
    axes = list(zip(*points))[1:5]

    def extent(axis):
        smooth = [median(axis[i : i + 3]) for i in range(len(axis) - 2)]
        return max(smooth) - min(smooth)

    span = max(map(extent, axes))
    return (points[0][0], points[-1][0]), round(span, 4)


def terminal_crossing(rows, line, deadline):
    """One dominant figure in a marked lane beyond a fixed boundary at the end."""
    run = []
    for row in rows:
        if row.frame < deadline:
            continue
        boxes = [
            d.box
            for d in row.detections
            if d.label == "person"
            and d.score >= 0.7
            and line.left <= (d.box[0] + d.box[2]) / 2 <= line.right
            and d.box[3] - d.box[1] > 0.35
            and d.box[3] >= line.limit - 0.1
        ]
        box = principal(boxes)
        if not box or box[3] >= 0.99 or box[3] <= line.limit + 0.015:
            run.clear()
            continue
        x = (box[0] + box[2]) / 2
        if run and (row.frame - run[-1][0] > 15 or abs(x - run[-1][1]) > 0.06):
            run.clear()
        run.append((row.frame, x, box[3]))
    if len(run) >= 3 and run[-1][0] - run[0][0] >= 8:
        return run[0][0], run[-1][0], round(median(b for _, _, b in run) - line.limit, 3)
    return None
