"""Extra temporal evidence for a requested shot, independent of the base scan."""

from collections import deque
from itertools import pairwise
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
    # A reviewer may mark a strip of visible road below the bodywork.
    road_y: Unit | None = None
    # Only a completely visible portion of a forbidden pane may be marked.
    exclude_left: Unit | None = None
    exclude_right: Unit | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.right - self.left < 0.05 or self.sill - self.top < 0.04:
            raise ValueError("Empty side view")
        if self.road_y is not None and not self.sill + 0.15 < self.road_y < 0.97:
            raise ValueError("Road must be visibly below the window")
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
            if not self.left < cx < self.right or not self.top - 0.15 * band <= y < self.sill:
                continue
            if (
                y >= self.top
                and d.score >= 0.65
                and 0.035 <= b - y <= 1.3 * band
                and b <= self.sill + 0.04
            ):
                heads.append((x, y, r, b))
            if b - self.sill < 0.2 or b >= 0.99 or not poses:
                continue
            for p in poses.people:
                if not all(k in p and p[k][2] >= 0.35 for k in ("neck", "left", "right")):
                    continue
                nx, ny, _ = p["neck"]
                if not (x <= nx <= r and max(y, self.top) < ny <= self.sill + 0.04):
                    continue
                if all(
                    x - 0.02 <= p[k][0] <= r + 0.02
                    and b - 0.12 <= p[k][1] <= b + 0.02
                    and p[k][1] > self.sill + 0.15
                    for k in ("left", "right")
                ):
                    standing.append((p, d))
        # Projected head position cannot establish seating. Require a continuous
        # person box, a visible face and two ankles on the marked ground.
        if self.road_y is not None and len(standing) == 1 and len(heads) <= 1:
            p, subject = standing[0]
            x, y, r, b = subject.box
            nx, ny, _ = p["neck"]
            face = p.get("nose")
            if (
                face
                and face[2] >= 0.5
                and (subject.score >= 0.65 or heads)
                and x <= face[0] <= r
                and self.left <= face[0] <= self.right
                and max(y, self.top) <= face[1] < ny
                and all(
                    p[k][2] >= 0.4
                    and p[k][1] >= self.road_y + 0.01
                    and self.left - 0.01 <= p[k][0] <= self.right + 0.01
                    for k in ("left", "right")
                )
                and abs(p["left"][1] - p["right"][1]) <= 0.06
                and cars[0][3] > self.road_y
            ):
                if heads:
                    hx, hy, hr, hb = heads[0]
                    if not (
                        hx <= face[0] <= hr
                        and hx <= nx <= hr
                        and hy <= face[1] < ny <= hb
                        and abs(hy - y) <= 0.03
                        and x - 0.02 <= hx
                        and hr <= r + 0.02
                    ):
                        return None
                return "passenger_outside", nx, cars[0]
        # A separate seated figure may legitimately appear beside someone standing.
        if len(heads) > 1:
            return None
        if heads:
            x, y, r, b = heads[0]
            if not any(x <= p["neck"][0] <= r for p, _ in standing):
                if self.exclude_left is None or x < self.exclude_left or r > self.exclude_right:
                    return None
                return "window_mismatch", (x + r) / 2, cars[0]
        if len(standing) == 1:
            return "feet_below_window", standing[0][0]["neck"][0], cars[0]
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
                # A weaker projection of the same standing track must not
                # outweigh corroborated road contact, in either time order.
                if {result[0], kind} != {"feet_below_window", "passenger_outside"} or abs(
                    result[2] - x
                ) > 0.04:
                    return None
                if kind == "passenger_outside":
                    result = None
            result = result or (kind, (candidates[0][0], row.frame), round(x, 4))
        return result


def border_contrast(image, x, right, side):
    """Contrast of a narrow patch at the edge against the surrounding border."""
    import numpy as np

    line = image[0 if side == 0 else -1]
    lo, hi = round(x * len(line)), round(right * len(line))
    if hi - lo < 4:
        return 0.0
    background = np.median(line[max(0, lo - 6) : hi + 6])
    # Average before taking absolute contrast to reduce single pixel noise.
    local = line[lo:hi].astype(float) - background
    return float(np.max(np.abs(np.convolve(local, [0.25] * 4, mode="valid"))))


GROUND_CONTRAST = 20


def changing_ground(rows, bottom):
    """Reject static stripes and isolated pixel spikes within the selected view."""
    import numpy as np

    # Bound the colour range by levels reached on consecutive frames.
    # Working memory scales with row width, independent of the view length.
    low = np.full_like(bottom[0], 255)
    high = np.zeros_like(bottom[0])
    for a, b in pairwise(rows):
        if b.frame == a.frame + 1:
            left, right = bottom[a.frame], bottom[b.frame]
            np.minimum(low, np.maximum(left, right), out=low)
            np.maximum(high, np.minimum(left, right), out=high)
    return (high.astype(float) - low).mean(axis=1) >= GROUND_CONTRAST


def ground_contrast(line, x, right, moving=None):
    """Strongest contiguous colour patch under the person on the native edge."""
    import numpy as np

    width = len(line)
    lo, hi = round(x * width), round(right * width)
    patch = max(4, width // 100)
    if hi - lo < patch:
        return 0.0
    margin = 4 * patch
    background = np.median(line[max(0, lo - margin) : hi + margin], axis=0)
    local = line[lo:hi] - background

    def peak():
        cumulative = np.cumsum(local, axis=0)
        sums = cumulative[patch - 1 :].copy()
        sums[1:] -= cumulative[:-patch]
        return float(np.abs(sums / patch).mean(axis=1).max())

    contrast = peak()
    # Keep the clearest location for weak evidence sent to review.
    # Strong evidence must persist after removing static floor markings.
    if moving is not None and contrast >= GROUND_CONTRAST:
        local[~moving[lo:hi]] = 0
        return peak()
    return contrast


def edge_run(rows, count, gray, bottom):
    """A brief crop needs a consistent foreground track and contact with the same edge."""
    moving = changing_ground(rows, bottom) if bottom is not None else None
    best = None
    best_rank = None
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
        if (
            len(boxes) < count
            or len(boxes) > count
            and area(boxes[count - 1]) < 1.2 * area(boxes[count])
        ):
            tracks = []
            continue
        updated = []
        for x, y, r, b in boxes[:count]:
            for side, gap in [(0, y), (1, 1 - b)]:
                if gap > 0.011:
                    continue
                cx = (x + r) / 2
                previous = [
                    t
                    for t in tracks
                    if t[0] == side and t[1] == row.frame - 1 and abs(t[2] - cx) <= 0.05
                ]
                # Keep one preceding sample to distinguish the onset from
                # stronger contrast much later in a sustained crop.
                history = previous[0][3][-3:] if len(previous) == 1 else []
                native = side == 1 and bottom is not None
                contrast = (
                    ground_contrast(bottom[row.frame], x, r, moving)
                    if native
                    else border_contrast(gray[row.frame], x, r, side)
                )
                history = history + [(gap, contrast)]
                gaps, contrast = zip(*history[-3:])
                if len(gaps) >= 3 and min(gaps) <= 0.005 and median(gaps) <= 0.0095:
                    # Rank sustained edge evidence across the track. A single
                    # high-contrast frame cannot override a visible gap.
                    # On the bottom edge a box alone is insufficient. Weak
                    # evidence stays open for review, even with no visible gap.
                    supported = not native or min(contrast) >= GROUND_CONTRAST
                    # Only a sharp transition from background to sustained
                    # detail should outrank the clearest three-frame window.
                    onset = (
                        native
                        and len(history) == 4
                        and history[0][1] < GROUND_CONTRAST
                        and min(contrast) >= 2 * GROUND_CONTRAST
                    )
                    rank = (
                        supported, median(gaps) <= 0.005, onset,
                        -row.frame if onset else 0, min(contrast), median(contrast),
                    )
                    if best_rank is None or rank > best_rank:
                        best_rank = rank
                        best = (row.frame - len(gaps) + 1, row.frame), supported
                updated.append((side, row.frame, cx, history))
        tracks = updated
    return best


def late_step(data, deadline, stop, left, right):
    """Follow both ankles near a deadline. Never bridge occluded or ambiguous frames."""
    actor = Motion(action="walk", left=left, right=right)
    start = deadline + 3
    trace = deque(maxlen=16)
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
        if any(
            abs(b[5] - a[5]) > 0.045 or abs(b[6] - a[6]) > 0.045
            for a, b in zip(trace, list(trace)[1:])
        ):
            continue
        axes = list(zip(*trace))
        # A slow horizontal step should move the hips in the same direction.
        if len(trace) >= 9:
            root = median(axes[5][-3:]) - median(axes[5][:3])
            for axis in (axes[1], axes[3]):
                travel = median(axis[-3:]) - median(axis[:3])
                if abs(travel) >= 0.04 and abs(root) >= 0.015 and travel * root > 0:
                    if all(abs(b - a) < 0.025 for a, b in zip(axis, axis[1:])):
                        return (trace[0][0], row.frame), round(abs(travel), 4)
        for axis in axes[1:5]:
            axis = axis[-7:]
            # Require two supported positions and an ordered transition, not one bad joint.
            change = median(axis[-2:]) - median(axis[:2])
            if abs(change) < 0.045:
                continue
            if max(abs(axis[0] - axis[1]), abs(axis[-1] - axis[-2])) > 0.03:
                continue
            if any((b - a) * (1 if change > 0 else -1) < -0.012 for a, b in zip(axis, axis[1:])):
                continue
            # Two anomalous detections with no intermediate position can mimic a step.
            if max(abs(b - a) for a, b in zip(axis, axis[1:])) > 0.8 * abs(change):
                if row.frame - len(axis) + 1 > start and abs(axis[2] - axis[0]) > 0.015:
                    continue
                if len(axis) < 6 or abs(axis[-3] - axis[-1]) > 0.015:
                    continue
            return (row.frame - len(axis) + 1, row.frame), round(abs(change), 4)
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


def cut_candidates(gray, cuts):
    """For timing only, separate a single hard edit from lighting changes."""
    import numpy as np

    if len(cuts) < 2:
        return cuts
    dominant = []
    for n in cuts:
        a, b = (gray[i].astype(float) for i in (n - 1, n))
        if min(a.std(), b.std()) < 12:
            return cuts
        similarity = np.corrcoef(a.ravel(), b.ravel())[0, 1]
        delta = b - a
        distance = np.abs(delta).mean()
        if similarity < 0.5 and distance > 30:
            dominant.append(n)
            continue
        # Preserve ambiguous transitions, including pans, inserts and texture loss.
        if similarity < 0.8 or distance < 4 or abs(delta.mean()) < 0.6 * distance:
            return cuts
        if min((delta > 10).mean(), (delta < -10).mean()) > 0.1:
            return cuts
    return dominant if len(dominant) == 1 else cuts


def lead_uncertain(boxes):
    """Do not certify a different foreground figure or a brief edge touch."""
    previous = None
    for box in boxes:
        if box is None:
            return True
        x, y, r, b = box
        if y <= 0.01 or b >= 0.99:
            return True
        if previous:
            left, top, right, bottom = previous
            if r < left or x > right or min(b - y, bottom - top) < 0.65 * max(b - y, bottom - top):
                return True
        previous = box
    return previous is None


def unstable_pair(data, deadline, stop, left, right):
    """Two shifted frames may be invisible after three-frame subsampling."""
    actor = Motion(action="walk", left=left, right=right)
    trace = deque(maxlen=4)
    for row in data.rows[deadline + 3 : stop]:
        p = actor.actor(row)
        if not p:
            trace.clear()
            continue
        a, b = sorted((p["left"][:2], p["right"][:2]))
        trace.append((*a, *b))
        if len(trace) == 4:
            for start, x, y, end in zip(*trace):
                if abs(start - end) < 0.015 and abs(x - y) < 0.015 and abs(x - start) > 0.035:
                    return True
    return False
