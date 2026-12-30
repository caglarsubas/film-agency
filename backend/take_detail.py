"""Extra temporal evidence for a requested shot, independent of the base scan."""

from collections import deque
from statistics import median

from pydantic import model_validator

from backend.semantic import Record, Unit
from backend.take_motion import Motion


class Passenger(Record):
    """One expected seated figure in a marked side view of a stationary vehicle."""

    left: Unit
    right: Unit
    top: Unit
    sill: Unit
    # Only a completely visible portion of a forbidden pane may be marked.
    exclude_left: Unit | None = None
    exclude_right: Unit | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.right - self.left < 0.05 or self.sill - self.top < 0.04:
            raise ValueError("Empty side view")
        if self.exclude_left is not None or self.exclude_right is not None:
            if (
                self.exclude_left is None
                or self.exclude_right is None
                or not self.left <= self.exclude_left < self.exclude_right <= self.right
            ):
                raise ValueError("Mark both edges of the excluded opening within the side view")
        return self

    def locate(self, row, poses):
        cars = [
            d.box
            for d in row.detections
            if d.label in {"car", "truck", "bus"}
            and d.score >= 0.65
            and d.box[0] <= self.left
            and d.box[2] >= self.right
            and d.box[1] <= self.top
            and d.box[3] > self.sill
        ]
        if len(cars) != 1:
            return None
        band = self.sill - self.top
        heads, standing = [], []
        for d in row.detections:
            if d.label != "person" or d.score < 0.5:
                continue
            x, y, r, b = d.box
            cx = (x + r) / 2
            if not self.left < cx < self.right or not self.top <= y < self.sill:
                continue
            if d.score >= 0.65 and 0.035 <= b - y <= 1.3 * band and b <= self.sill + 0.04:
                heads.append((x, y, r, b))
            if b - self.sill < 0.2 or b >= 0.99 or not poses:
                continue
            for p in poses.people:
                if not all(k in p and p[k][2] >= 0.35 for k in ("neck", "left", "right")):
                    continue
                nx, ny, _ = p["neck"]
                if not (x <= nx <= r and y < ny <= self.sill + 0.04):
                    continue
                if all(
                    x - 0.02 <= p[k][0] <= r + 0.02
                    and b - 0.12 <= p[k][1] <= b + 0.02
                    and p[k][1] > self.sill + 0.15
                    for k in ("left", "right")
                ):
                    standing.append(nx)
        # A separate seated figure may legitimately appear beside someone standing.
        if len(heads) > 1:
            return None
        if heads:
            x, y, r, b = heads[0]
            if not any(x <= vx <= r for vx in standing):
                if self.exclude_left is None or x < self.exclude_left or r > self.exclude_right:
                    return None
                return "window_mismatch", (x + r) / 2, cars[0]
        if len(standing) == 1:
            return "feet_below_window", standing[0], cars[0]
        return None

    def measure(self, rows, poses):
        by_frame = {r.frame: r for r in poses.rows}
        candidates = deque(maxlen=3)
        result = None
        for row in rows:
            point = self.locate(row, by_frame.get(row.frame))
            if point is None:
                candidates.clear()
                continue
            kind, x, car = point
            if candidates and (row.frame - candidates[-1][0] > 15 or candidates[-1][1] != kind):
                candidates.clear()
            candidates.append((row.frame, kind, x, *car))
            if len(candidates) < 3 or row.frame - candidates[0][0] < 8:
                continue
            if any(max(axis) - min(axis) > 0.04 for axis in list(zip(*candidates))[2:]):
                continue
            if result and result[0] != kind:
                return None
            result = result or (kind, (candidates[0][0], row.frame), round(x, 4))
        return result


def edge_run(rows, count):
    """A brief crop needs a consistent foreground track and contact with the same edge."""
    tracks = []
    for row in rows:
        boxes = [
            d.box
            for d in row.detections
            if d.label == "person" and d.score >= 0.7 and d.box[3] - d.box[1] >= 0.25
        ]

        def area(b):
            return (b[2] - b[0]) * (b[3] - b[1])

        boxes.sort(key=area, reverse=True)
        if len(boxes) < count or len(boxes) > count and area(boxes[count - 1]) < 1.2 * area(boxes[count]):
            tracks = []
            continue
        updated = []
        for x, y, r, b in boxes[:count]:
            for side, gap in [(0, y), (1, 1 - b)]:
                if gap > 0.011:
                    continue
                cx = (x + r) / 2
                previous = [
                    t for t in tracks if t[0] == side and t[1] == row.frame - 1 and abs(t[2] - cx) <= 0.05
                ]
                gaps = previous[0][3][-3:] if len(previous) == 1 else []
                gaps = gaps + [gap]
                if len(gaps) >= 3 and min(gaps) <= 0.005 and median(gaps) <= 0.0095:
                    return row.frame - len(gaps) + 1, row.frame
                updated.append((side, row.frame, cx, gaps))
        tracks = updated
    return None


def late_step(data, deadline, stop, left, right):
    """Follow both ankles near a deadline. Never bridge occluded or ambiguous frames."""
    actor = Motion(action="walk", left=left, right=right)
    start = deadline + 3
    trace = deque(maxlen=7)
    for row in data.rows:
        if not start <= row.frame < stop:
            continue
        person = actor.actor(row)
        if person is None:
            trace.clear()
            continue
        feet = sorted([person["left"][:2], person["right"][:2]])
        trace.append((row.frame, *feet[0], *feet[1], *person["root"][:2]))
        if len(trace) < 5:
            continue
        if any(abs(b[5] - a[5]) > 0.045 or abs(b[6] - a[6]) > 0.045 for a, b in zip(trace, list(trace)[1:])):
            continue
        for axis in list(zip(*trace))[1:5]:
            # Require two supported positions and an ordered transition, not one bad joint.
            change = median(axis[-2:]) - median(axis[:2])
            if abs(change) < 0.045:
                continue
            if max(abs(axis[0] - axis[1]), abs(axis[-1] - axis[-2])) > 0.03:
                continue
            if any((b - a) * (1 if change > 0 else -1) < -0.012 for a, b in zip(axis, axis[1:])):
                continue
            return (trace[0][0], row.frame), round(abs(change), 4)
    return None


def boundary_motion(data, deadline, stop, left, right):
    """A small residual at a stop needs a close look, even if the later hold is steady."""
    actor = Motion(action="walk", left=left, right=right)
    end = deadline + 6
    if end >= stop:
        return None
    feet = []
    for row in data.rows[deadline : end + 1]:
        person = actor.actor(row)
        if not person:
            return None
        feet.append(sorted([person["left"][:2], person["right"][:2]]))
    for foot in (0, 1):
        x, y = zip(*(pair[foot] for pair in feet))
        if max(x) - min(x) > 0.04 or any(b < a - 0.002 for a, b in zip(y, y[1:])):
            continue
        if y[3] - y[0] >= 0.025 and y[6] - y[3] >= 0.005:
            return (deadline, end), round(y[6] - y[3], 4)
    return None
