"""Frontal, parked two-door action. Measurements refer to projected edges, never latch or hand contact."""
from math import isfinite
from typing import Literal

from pydantic import model_validator

from araclar.agent_checks import Region, _motion, _pixels, clock, result, unknown
from backend import library
from backend.agent_evidence import Signal

_PAD = 32  # Driver tracking margin, including the eight-pixel template search.


class WindowPair(library.Record):
    """Two strips across the upper door rails. Each starts at the outer edge, clear of the mirror."""
    left: Region
    right: Region


class PullPoints(library.Record):
    """Opening-frame patches. Track these independently of the whole driver region."""
    driver_shoulder: Region
    passenger_shoulder: Region
    wheel_hand: Region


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
    windows: WindowPair | None = None
    points: PullPoints | None = None

    @model_validator(mode="after")
    def separate(self):
        if (self.left.right >= self.right.left or self.anchor.overlaps(self.driver)
                or any(not self.left.right <= r.left < r.right <= self.right.left
                       for r in (self.anchor, self.driver))):
            raise ValueError("Use two separate outer sweeps and two interior landmarks")
        if self.windows and (self.windows.left.right >= self.windows.right.left
                             or self.windows.left.bottom > self.left.top
                             or self.windows.right.bottom > self.right.top):
            raise ValueError("Keep window strips separate and above their panels")
        if self.points:
            a, b, c = self.points.driver_shoulder, self.points.passenger_shoulder, self.points.wheel_hand
            if (a.overlaps(b) or a.overlaps(c) or b.overlaps(c)
                    or not self.driver.overlaps(a) or not self.driver.overlaps(c) or self.driver.overlaps(b)
                    or any(p.overlaps(self.anchor) for p in (a, b, c))):
                raise ValueError("Use separate driver, passenger and wheel details")
        return self


def _box(region):
    return tuple(round(v) for v in (region.left*800, region.top*450, region.right*800, region.bottom*450))


def _register(frames, spec):
    """Match the fixed landmark against frame zero, avoiding cumulative rounding drift."""
    import numpy as np

    boxes = [_box(r) for r in (spec.left, spec.right, spec.driver, spec.anchor)]
    limits = []
    if spec.windows:
        limits.extend((_box(p), 0) for p in (spec.windows.left, spec.windows.right))
    if spec.points:
        points = spec.points
        limits.extend((_box(p), 16) for p in (points.driver_shoulder, points.passenger_shoulder, points.wheel_hand))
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
        for (x0, y0, x1, y1), margin in limits:
            if min(x0+dx, y0+dy, 800-x1-dx, 450-y1-dy) < margin:
                return
        yield a, c, frame[y+dy-_PAD:b+dy+_PAD, x+dx-_PAD:r+dx+_PAD], (dy, dx)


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


def _upper_motion(frames, region, lower, side, tail):
    """Check whether a dark upper rail follows the lower panel all the way into the cut."""
    import numpy as np

    if lower is None or len(frames) < tail+1:
        return None
    x, y, r, b = _box(region)
    if b-y < 16 or r-x < 40:
        return None
    strip = frames[:, y:b, x:r]
    if side == "right":
        strip = strip[:, :, ::-1]
    # Track the outside-to-inside light-to-dark edge without using the lower trace as a guide.
    scores = (strip[:, :, :-4]-strip[:, :, 4:]).clip(-45, 45).mean(axis=1)
    pos = int(scores[0, :strip.shape[2]//4].argmax())
    if scores[0, pos] < 20:
        return None
    track = [pos]
    velocity = 0.
    columns = np.arange(scores.shape[1])
    for row in scores[1:]:
        distance = np.abs(columns-track[-1]-velocity)
        best = int((np.minimum(row, 32)-2*distance).argmax())
        if distance[best] > 9 or row[best] < 12:
            return None
        velocity = .6*(best-track[-1])+.4*velocity
        track.append(best)
    travel = track[-1]-track[0]
    if (travel < 16 or np.abs(np.diff(track)).sum() > 1.5*travel
            or np.corrcoef(track, -lower)[0, 1] < .95):
        return None
    # Both edges must still be converging at the cut, with no final stationary interval.
    upper_steps = np.diff(track[-tail-1:])
    lower_steps = -np.diff(lower[-tail-1:])
    if any(np.min(step) < 1 or step.sum() < 2*tail for step in (upper_steps, lower_steps)):
        return None
    return int(upper_steps.sum()), int(lower_steps.sum())


def _at_cut(traces, frames, start, fps, windows):
    """Separate an unfinished on-screen swing from estimating residual width."""
    base = _gap(traces, start, start+len(frames))
    tail = max(3, round(.125*fps))
    end = start+len(frames)-1
    findings = []
    if windows:
        for side, edge in traces.items():
            motion = _upper_motion(frames, getattr(windows, side), edge, side, tail)
            if motion:
                findings.append(f"{side} {motion[0]}/{motion[1]} px")
    if findings:
        note = (f"Upper rail / lower panel travel through F{end-tail}–{end}, "
                + ", ".join(findings) + ". No settled pose on those sides. " + base.note)
        return result("door_gap", "flag", [*base.frames, end-tail], note)
    if base.state == "supported" and any(
            len(edge) <= tail or max(edge[-tail-1:]) > 3 for edge in traces.values()):
        return result("door_gap", "uncertain", base.frames, "Too little visible time at rest. "+base.note)
    return base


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


def _pull_detail(signal, frames, points, start):
    """A static hand at the wheel is evidence about that hand alone. Never infer hidden contact."""
    from araclar.agent_approach import _offset
    import numpy as np

    if not points or not signal.frames:
        return signal
    first, last = signal.frames[0]-start, signal.frames[-1]-start
    summary = []
    peaks = []
    for name, region in (("driver shoulder", points.driver_shoulder),
                         ("passenger shoulder", points.passenger_shoulder),
                         ("wheel hand", points.wheel_hand)):
        offsets = [_offset(frames[0], frame, region) for frame in frames[first:last+1]]
        if None in offsets:
            summary.append(name+" untracked")
            continue
        magnitude = np.hypot(*np.asarray(offsets).T)
        peak = int(np.argmax(magnitude))
        peaks.append((float(magnitude[peak]), start+first+peak))
        summary.append(f"{name} {magnitude[peak]:.1f} px")
    # An apparent lack of motion in the driver box can be contradicted by a moving hand.
    # Do not convert any of these measurements to proof that someone pulled the handle.
    state = signal.state
    if len(peaks) != 3 or (state == "flag" and max(peaks)[0] > 3):
        state = "uncertain"
    note = (f"F{start+first}–{start+last} maximum shift relative to car, "+", ".join(summary)+". ")
    if state == "uncertain" and signal.state != state:
        note += "Landmarks incomplete or inconsistent. Inspect the pull manually. Hidden hands unverified."
    else:
        note += signal.note
    return result("pull", state, [*signal.frames, *(p[1] for p in peaks)], note)


def measure(frames, start, fps, spec):
    import numpy as np

    if len(frames) >= 11 and frames.shape[1:] == (450, 800):
        samples = list(_register(frames, spec))
        if len(samples) == len(frames):
            panels = list(zip(*samples, strict=True))
            left, right, driver = map(np.stack, panels[:3])
            aligned = frames
            if spec.windows or spec.points:
                aligned = np.empty_like(frames)
                for i, (dy, dx) in enumerate(panels[3]):
                    aligned[i] = np.roll(frames[i], (-dy, -dx), axis=(0, 1))
            traces = {"left": _projection(left, fps), "right": _projection(right, fps)}
            pull = _pull(driver, traces[spec.driver_side], start, fps)
            return [_at_cut(traces, aligned, start, fps, spec.windows),
                    _pull_detail(pull, aligned, spec.points, start)]
    return [unknown(kind, "Need a continuous view with a trackable rigid reference and visible margins.")
            for kind in ("door_gap", "pull")]


def examine(path, start, end, fps, spec: DoorView) -> list[Signal]:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid door view window or rate")
    return measure(_pixels(path, start, end), start, fps, spec)
