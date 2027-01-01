"""Frontal boarding order. Detect a visible crown still above the roof as a door sweep finishes."""
from math import isfinite
import subprocess
from typing import Literal

from pydantic import Field, model_validator

from araclar.agent_checks import Region, _motion, _pixels, clock, result, unknown
from backend import library
from backend.agent_evidence import Signal


class EntryView(library.Record):
    """Opening-frame crown patch, roof height, flank-to-open-edge strip and paired rigid landmarks."""
    kind: Literal["boarding"]
    side: Literal["left", "right"]
    anchors: list[Region] = Field(min_length=2, max_length=2)
    crown: Region
    door: Region
    roof_y: float = Field(gt=0, lt=1)
    # Optional opening-frame reference. The diagonal runs from the top
    # inboard corner to the lower outboard corner of the pillar box.
    pillar: Region | None = None
    arm_sample: Region | None = None

    @model_validator(mode="after")
    def layout(self):
        a, b = self.anchors
        if (a.right >= b.left or self.crown.bottom > self.roof_y or self.door.top <= self.roof_y
                or any(self.door.overlaps(r) or self.crown.overlaps(r) for r in self.anchors)):
            raise ValueError("Use separate left/right anchors and a crown above the roof")
        if (self.pillar is None) != (self.arm_sample is None):
            raise ValueError("Pair the bright pillar with an arm color reference")
        if self.pillar and (self.pillar.overlaps(self.arm_sample) or self.pillar.top < self.roof_y
                            or self.pillar.bottom > self.door.top):
            raise ValueError("Separate the reference patch and the windshield pillar")
        return self


def _box(r):
    return tuple(round(n) for n in (r.left*800, r.top*450, r.right*800, r.bottom*450))


def _follow(prev, frame, box, crown=False):
    import numpy as np

    x, y, r, b = box
    if min(r-x, b-y) < 24:
        return None
    if crown:
        # Preserve tracks approaching the upper crop during a camera move.
        ox, oy = max(x-12, 0), max(y-12, 0)
        ref = prev[y:b, x:r]
        if ref.std() < 6:
            return None
        area = frame[oy:b+12, ox:r+12]
        views = np.lib.stride_tricks.sliding_window_view(area, ref.shape)[:, :, ::3, ::3]
        loss = np.abs(views-ref[::3, ::3]).clip(max=45).mean(axis=(2, 3))
        j, i = np.unravel_index(np.argmin(loss), loss.shape)
        dx, dy = int(i)+ox-x, int(j)+oy-y
        if loss[j, i] > 18 or np.count_nonzero(loss == loss[j, i]) > 1 or max(abs(dx), abs(dy)) >= 12:
            return None
    else:
        if min(x, y, 800-r, 450-b) < 8:
            return None
        area = (slice(y-8, b+8), slice(x-8, r+8))
        shift = _motion(prev[area], frame[area], Region(left=0, top=0, right=1, bottom=1))
        if shift is None:
            return None
        dx, dy = shift
    return x+dx, y+dy, r+dx, b+dy


def _edge(frame, flank, top, height, width, last, fps):
    import numpy as np

    if flank < 16 or top < 0 or top+height > 450:
        return None
    strip = frame[top:top+height, flank-16:flank+width]
    if strip.shape[1] < 48 or height < 16:
        return None
    # Signed distance beyond the flank. Keep the same contrast polarity throughout.
    d = strip[:, :-4]-strip[:, 4:]
    positions = np.arange(d.shape[1])-14
    if last is None:
        outer = positions >= width/3
        if not outer.any():
            return None
        sign = max((-1, 1), key=lambda s: np.clip(s*d[:, outer], 0, 32).mean(axis=0).max())
        score = np.where(outer, np.clip(sign*d, 0, 32).mean(axis=0), 0)
        i = int(score.argmax())
    else:
        old, sign = last
        distance = np.abs(positions-old)
        score = np.clip(sign*d, 0, 32).mean(axis=0)
        i = int(np.argmax(np.minimum(score, 18)-.6*distance))
        if distance[i] > max(8, 3*width/fps):
            return None
    if score[i] < 9 or i in (0, len(score)-1):
        return None
    return int(positions[i]), sign


def _order(frames, start, fps, spec) -> Signal:
    import numpy as np

    missing = unknown("boarding", "No reliable overlap of an exposed crown and a completed door sweep. Inspect manually.")
    if len(frames) < 10 or frames.shape[1:] != (450, 800):
        return missing
    original = [_box(r) for r in spec.anchors]
    anchors = original
    head = _box(spec.crown)
    x, y, r, b = _box(spec.door)
    span = original[1][0]-original[0][0]
    if span < 120 or r-x < 48:
        return missing
    side = int(spec.side == "right")
    ref = original[side]
    cx, cy = (ref[0]+ref[2])/2, (ref[1]+ref[3])/2
    edge = None
    history, overlap = [], []
    for i, frame in enumerate(frames):
        if i:
            anchors = [_follow(frames[i-1], frame, box) for box in anchors]
            head = _follow(frames[i-1], frame, head, True)
            if None in anchors or head is None:
                break
        scale = (anchors[1][0]-anchors[0][0])/span
        dy = [a[1]-o[1] for a, o in zip(anchors, original, strict=True)]
        if not .75 <= scale <= 1.5 or abs(dy[0]-dy[1]) > 6:
            break
        # Scaling around each projected front landmark allows a push-in.
        dx = anchors[side][0]-ref[0]
        flank = round(cx+dx+((x if side else r)-cx)*scale)
        top = round(cy+dy[side]+(y-cy)*scale)
        roof = cy+dy[side]+(450*spec.roof_y-cy)*scale
        edge = _edge(frame if side else frame[:, ::-1], flank if side else 800-flank,
                     top, b-y, r-x, edge, fps)
        if edge is None:
            break
        history.append(edge[0]/scale)
        clearance = roof-(head[1]+head[3])/2
        if (abs(history[-1]) <= max(5, .08*history[0]) and clearance >= max(5, .2*(head[3]-head[1]))
                and i >= max(6, .25*fps)):
            overlap.append((i, clearance))
        else:
            overlap.clear()
        if len(overlap) >= max(3, round(.1*fps)):
            if np.abs(np.diff(history)).sum() > 1.6*history[0]:
                break
            first, gap = overlap[0]
            return result("boarding", "flag", [start, start+first-1, start+first, start+i],
                          f"Screen {spec.side} door projection fell from {history[0]:.0f} to "
                          f"{abs(history[first]):.0f} px in opening-frame coordinates. At F{start+first} "
                          f"the tracked crown center was still {gap:.0f} px above the estimated roofline. "
                          "Inspect boarding order. Projection cannot establish latching or physical intersection.")
    return missing


def _color_box(spec):
    x, y, r, b = _box(spec.pillar)
    a, t, c, d = _box(spec.arm_sample)
    return max(0, min(x-96, a)), min(y, t), min(800, max(r+96, c)), max(b, d)


def _colors(path, start, end, spec):
    """Only decode the local region needed for the optional second witness."""
    import numpy as np

    x, y, r, b = _color_box(spec)
    filters = (f"trim=start_frame={start}:end_frame={end},scale=800:450,"
               f"format=rgb24,crop={r-x}:{b-y}:{x}:{y}")
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-threads", "2",
                                    "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0", "-i", str(path),
                                    "-an", "-map", "0:v:0", "-vf", filters, "-pix_fmt", "rgb24",
                                    "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                                   stderr=subprocess.DEVNULL, timeout=180)
    return np.frombuffer(data, dtype=np.uint8).reshape(end-start, b-y, r-x, 3)


def _rail_trace(frames, colors, spec):
    """Look for a narrow color band at a bright rail while the lower half remains visible."""
    import numpy as np

    x, y, r, b = _box(spec.pillar)
    a, t, c, d = _box(spec.arm_sample)
    if b-y < 40 or min(c-a, d-t) < 5:
        return
    ox, oy, right, _ = _color_box(spec)
    reference = np.median(colors[0, t-oy:d-oy, a-ox:c-ox], axis=(0, 1))
    reference -= reference.mean()
    magnitude = np.linalg.norm(reference)
    if magnitude < 15:
        return
    if spec.side == "left":
        frames, colors = frames[:, :, ::-1], colors[:, :, ::-1]
        x, r, ox, right = 800-r, 800-x, 800-right, 800-ox
    rows = np.arange(y, b)[:, None]
    line = np.rint(np.linspace(x, r, b-y)).astype(int)[:, None]
    offset = 0
    across = np.arange(-30, 31)
    for frame, rgb in zip(frames, colors, strict=True):
        if x+offset-36 < ox or r+offset+36 >= right:
            return
        # Search for a bright ridge next to the dark glass. Register on the
        # lower half only so an interruption above cannot steer the search.
        shifts = offset+np.arange(-5, 6)
        core = frame[rows, line+shifts][len(rows)//2:]
        inside = frame[rows, line+shifts-6][len(rows)//2:]
        score = np.median(core+np.clip(core-inside, 0, 80), axis=0)
        j = int(score.argmax())
        if j in (0, len(shifts)-1) or np.median(core[:, j]) < 150 or np.median(core[:, j]-inside[:, j]) < 35:
            return
        offset = int(shifts[j])
        upper = slice(0, len(rows)//3)
        cols = line[upper]+offset+across
        row = rows[upper]
        bright = float(np.median(frame[row, cols][:, 27:34].max(axis=1)))
        color = rgb[row-oy, cols-ox].astype(float)
        color -= color.mean(axis=-1, keepdims=True)
        size = np.linalg.norm(color, axis=-1)
        matches = ((size >= .48*magnitude) & (size <= 2.2*magnitude)
                   & ((color @ reference) > .85*size*magnitude))
        width = matches.sum(axis=1)
        good = (width >= 6) & (width < 30)
        center = float(np.median((matches[good] @ across)/width[good])) if good.mean() >= .55 else None
        yield bright, center, float(matches[:, 27:34].mean())


def _crossing(trace, fps):
    """Require an inward traverse with the line clear before and after, never disappearance alone."""
    import numpy as np

    if not trace or trace[0][0] < 165 or trace[0][2] > .15:
        return None
    baseline = trace[0][0]
    hold = max(2, round(.07*fps))
    outside = middle = None
    for i in range(hold-1, len(trace)):
        batch = trace[i-hold+1:i+1]
        if any(center is None for _, center, _ in batch):
            outside = middle = None
        elif all(light >= .8*baseline and center >= 8 and match < .2 for light, center, match in batch):
            outside, middle = i, None
        elif outside is not None and all(light <= .65*baseline and abs(center) <= 5 and match >= .65
                                         for light, center, match in batch):
            middle = i-hold+1
        elif middle is not None and all(light >= .8*baseline and center <= -8 and match < .2
                                        for light, center, match in batch):
            travel = np.diff([c for _, c, _ in trace[outside:i+1]])
            if i-outside <= .6*fps and travel.min() >= -11 and travel.max() <= 3:
                return outside, middle, i
    return None


def _corroborate(order, frames, start, fps, spec, colors):
    # Evidence acquired after the boarding window cannot explain an earlier event.
    stop = order.frames[-1]-start+1
    trace = list(_rail_trace(frames[:stop], colors[:stop], spec)) if colors is not None else []
    event = _crossing(trace, fps)
    if event is None:
        return result("boarding", order.state, order.frames, order.note+" Pillar crossing unverified.")
    before, at, after = (start+n for n in event)
    note = (order.note + f" From F{before} to F{after}, a band matching the arm sample moved inward "
            f"across the projected pillar. Its upper edge faded near F{at} and returned. Check for occlusion.")
    return result("boarding", order.state, [start, before, at, after, *order.frames[-2:]], note)


def measure(frames, start, fps, spec, colors=None) -> Signal:
    order = _order(frames, start, fps, spec)
    if order.state == "flag" and spec.pillar:
        return _corroborate(order, frames, start, fps, spec, colors)
    return order


def examine(path, start, end, fps, spec: EntryView) -> Signal:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid entry view window or rate")
    frames = _pixels(path, start, end)
    order = _order(frames, start, fps, spec)
    if order.state == "flag" and spec.pillar:
        colors = _colors(path, start, order.frames[-1]+1, spec)
        return _corroborate(order, frames, start, fps, spec, colors)
    return order
