"""Frontal, parked two-door action. Measurements refer to projected edges, never latch or hand contact."""
from math import isfinite
from typing import Literal

from pydantic import model_validator

from araclar.agent_checks import Region, _motion, _pixels, clock, result, unknown
from backend import library
from backend.agent_evidence import Signal

_PAD = 32  # Driver tracking margin, including the eight-pixel template search.


class DoorView(library.Record):
    """Use the opening frame. Each door strip runs from the closed flank line
    past the open outer panel edge, below the mirror and above the lower trim.
    The driver box encloses head and shoulders, the anchor a rigid front detail.
    Left and right always refer to screen space.
    """

    kind: Literal["doors"]
    left: Region
    right: Region
    driver_side: Literal["left", "right"]
    driver: Region
    anchor: Region

    @model_validator(mode="after")
    def separate(self):
        if (self.left.right >= self.right.left or self.anchor.overlaps(self.driver)
                or any(not self.left.right <= r.left < r.right <= self.right.left
                       for r in (self.anchor, self.driver))):
            raise ValueError("Use two separate outer sweeps and two interior landmarks")
        return self


def _box(region):
    return tuple(round(v) for v in (region.left*800, region.top*450, region.right*800, region.bottom*450))


def _register(frames, spec):
    """Match the fixed landmark against frame zero, avoiding cumulative rounding drift."""
    import numpy as np

    boxes = [_box(r) for r in (spec.left, spec.right, spec.driver, spec.anchor)]
    dx = dy = 0
    for frame in frames:
        offset = _motion(frames[0], np.roll(frame, (-dy, -dx), axis=(0, 1)), spec.anchor)
        if offset is None:
            return
        dx, dy = dx+offset[0], dy+offset[1]
        if any(min(x+dx, y+dy, 800-r-dx, 450-b-dy) < 8 for x, y, r, b in boxes):
            return
        left, right, driver, _ = boxes
        # Include two pixels inside each flank so zero projection has a measurable edge.
        x, y, r, b = left
        a = frame[y+dy:b+dy, x+dx:r+dx+2][:, ::-1]
        x, y, r, b = right
        c = frame[y+dy:b+dy, x+dx-2:r+dx]
        x, y, r, b = driver
        if min(x+dx, y+dy, 800-r-dx, 450-b-dy) < _PAD:
            return
        yield a, c, frame[y+dy-_PAD:b+dy+_PAD, x+dx-_PAD:r+dx+_PAD]


def _projection(strip, fps):
    """Track a continuous signed outer contour. A lost contour is not a closed door."""
    import numpy as np

    _, height, width = strip.shape
    if width < 40 or height < 16:
        return None
    difference = strip[:, :, :-4] - strip[:, :, 4:]
    outer = width//3
    candidates = [np.clip(sign*difference, 0, 32).mean(axis=1) for sign in (-1, 1)]
    edge = max(candidates, key=lambda a: a[0, outer:].max())
    initial = int(edge[0, outer:].argmax())+outer
    if edge[0, initial] < 10:
        return None
    extent = [initial]
    velocity = 0.
    radius = max(6, round(2*width/fps))
    for scores in edge[1:]:
        distance = np.abs(np.arange(len(scores))-extent[-1]-velocity)
        # Saturate strong edges so a stationary, dark body seam cannot steal
        # a moving contour just because the paint becomes less contrasted.
        rank = np.minimum(scores, 12) - .75*distance
        pos = int(np.argmax(np.where(distance <= radius, rank, -np.inf)))
        if scores[pos] < 6 or distance[pos] > radius:
            return None
        velocity = .5*(velocity+pos-extent[-1])
        extent.append(pos)
    values = np.asarray(extent)
    travel = int(values[0]-values[-1])
    if travel < max(16, .3*initial) or np.abs(np.diff(values)).sum() > 1.5*travel:
        return None
    return values


def _gap(traces, start, end):
    measurements, flags, closed = [], [], []
    for side, edge in traces.items():
        if edge is None:
            measurements.append(f"{side} untracked")
            continue
        measurements.append(f"{side} {edge[0]} to {edge[-1]} px")
        if min(edge[-3:]) > max(6, .08*edge[0]):
            flags.append(side)
        elif max(edge[-3:]) <= 3:
            closed.append(side)
    if all(t is None for t in traces.values()):
        return unknown("door_gap", "No reliable closing contours. Check both door edges by eye.")
    state = "flag" if flags else "supported" if len(closed) == 2 else "uncertain"
    cue = f"Inspect residual projection on screen {' and '.join(flags)}. " if flags else ""
    return result("door_gap", state, [start, end-3, end-2, end-1],
                  "Projected width beyond the declared flank at 800 px image width, " +
                  ", ".join(measurements) + ". " + cue + "A frontal silhouette cannot verify latching.")


def _displacements(tiles):
    """Two rows of three independent landmarks inside the driver box, in vehicle coordinates."""
    import numpy as np

    h, w = (v-2*_PAD for v in tiles.shape[1:])
    if h < 48 or w < 72:
        return None
    full = Region(left=0, right=1, top=0, bottom=1)
    points = []
    for y, b in ((0, h//2), (h//2, h)):
        for i in range(3):
            x, r = i*w//3, (i+1)*w//3
            patch = tiles[:, y:b+2*_PAD, x:r+2*_PAD]
            margin = _PAD-8
            reference = patch[0, margin:-margin, margin:-margin]
            dx, dy = 0, 0
            track = []
            for image in patch:
                row, col = margin+dy, margin+dx
                view = image[row:row+reference.shape[0], col:col+reference.shape[1]]
                off = _motion(reference, view, full)
                if off is None:
                    track.append(np.nan)
                    continue
                dx, dy = dx+off[0], dy+off[1]
                if max(abs(dx), abs(dy)) > margin:
                    return None
                track.append(np.hypot(dx, dy))
            points.append(track)
    # Tolerate isolated rejected matches. Keep their times missing.
    values = np.asarray(points)
    missing = np.isnan(values).any(axis=0)
    if missing[0] or missing[-1] or missing.mean() > .05 or (missing[1:] & missing[:-1]).any():
        return None
    return values


def _pull(driver, edge, start, fps):
    import numpy as np

    if edge is None:
        return unknown("pull", "Could not time the driver-side door sweep.")
    progress = (edge[0]-edge)/(edge[0]-edge[-1])
    first = max(0, int(np.argmax(progress >= .05))-round(.15*fps))
    last = int(np.argmax(progress >= .95))
    if last-first < max(5, .25*fps):
        return unknown("pull", "Too few frames of visible closing motion.")
    tracks = _displacements(driver[first:last+1])
    if tracks is None:
        return unknown("pull", "The driver region lost texture or changed too far to track a visible pull.")
    width = driver.shape[2]-2*_PAD
    upper, lower = tracks[:3], tracks[3:]
    peak = np.nanpercentile(lower, 95, axis=1).max()
    held = np.nanpercentile(upper, 95, axis=1).max()
    state = "uncertain"
    if peak <= .03*width and held <= .05*width:
        state = "flag"
    elif np.count_nonzero(np.median(lower, axis=0) >= .05*width) >= max(3, .12*fps):
        state = "supported"
    strongest = int(np.nanargmax(lower.max(axis=0)))
    cue = "Little visible body response. Check the pull. " if state == "flag" else ""
    return result("pull", state, [start+first, start+first+strongest, start+last],
                  f"Driver-side edge moved {edge[first]-edge[last]} px relative to the car. "
                  f"Largest 95th-percentile driver shift in a {width} px box, upper {held:.1f} px, "
                  f"lower {peak:.1f} px. " + cue + "Motion alone cannot establish hand contact.")


def measure(frames, start, fps, spec):
    import numpy as np

    if len(frames) >= 11 and frames.shape[1:] == (450, 800):
        samples = list(_register(frames, spec))
        if len(samples) == len(frames):
            left, right, driver = (np.stack(group) for group in zip(*samples, strict=True))
            traces = {"left": _projection(left, fps), "right": _projection(right, fps)}
            return [_gap(traces, start, start+len(frames)), _pull(driver, traces[spec.driver_side], start, fps)]
    return [unknown(kind, "Need a continuous view with a trackable rigid reference and visible margins.")
            for kind in ("door_gap", "pull")]


def examine(path, start, end, fps, spec: DoorView) -> list[Signal]:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid door view window or rate")
    return measure(_pixels(path, start, end), start, fps, spec)
