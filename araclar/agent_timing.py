"""Offline visual timing in an explicitly selected, stable close-up. No speech detection."""
from math import isfinite
from typing import Literal

from pydantic import model_validator

from araclar import agent_faces, agent_lip_rest
from araclar.agent_checks import Region, _pixels, clock, result, unknown
from backend import library
from backend.agent_evidence import Signal


class TimingView(library.Record):
    """Opening-frame eye crops, a rigid midface detail and a lip crop, all in screen coordinates."""
    kind: Literal["timing"]
    left: Region
    right: Region
    mouth: Region
    anchor: Region

    @model_validator(mode="after")
    def layout(self):
        if (self.left.right >= self.right.left or max(self.left.bottom, self.right.bottom) > self.anchor.top
                or self.anchor.bottom > self.mouth.top):
            raise ValueError("Separate eyes, midface reference and lips")
        return self


def _box(region):
    return tuple(round(n) for n in (region.left*800, region.top*450, region.right*800, region.bottom*450))


def _aligned(frames, spec):
    """Track translation relative to the first midface patch. Reject large motion or ambiguous matches."""
    import numpy as np

    x, y, r, b = _box(spec.anchor)
    reference = frames[0, y:b, x:r]
    if min(reference.shape) < 20 or reference.std() < 10:
        return
    boxes = [_box(k) for k in (spec.left, spec.right, spec.mouth)]
    if any(rr-xx < 14 or bb-yy < 12 for xx, yy, rr, bb in boxes):
        return
    dx = dy = 0
    for frame in frames:
        if min(x+dx, y+dy, 800-r-dx, 450-b-dy) < 6:
            return
        area = frame[y+dy-6:b+dy+6, x+dx-6:r+dx+6]
        views = np.lib.stride_tricks.sliding_window_view(area, reference.shape)[:, :, ::2, ::2]
        losses = np.abs(views-reference[::2, ::2]).mean(axis=(2, 3))
        j, i = np.unravel_index(losses.argmin(), losses.shape)
        ties = np.argwhere(losses <= losses[j, i]+.1)
        if losses[j, i] > 14 or np.ptp(ties, axis=0).max() > 2 or max(abs(i-6), abs(j-6)) >= 6:
            return
        dx, dy = dx+int(i)-6, dy+int(j)-6
        if max(abs(dx), abs(dy)) > min(reference.shape)*.5:
            return
        if any(min(xx+dx, yy+dy, 800-rr-dx, 450-bb-dy) < 0 for xx, yy, rr, bb in boxes):
            return
        yield tuple(frame[yy+dy:bb+dy, xx+dx:rr+dx] for xx, yy, rr, bb in boxes+[(x, y, r, b)])


def _compact_feature(eye, hold):
    """A dark crop border can beat the mean of a row containing bright eye whites.
    Accept a compact, isolated dark feature only if it remains spatially resolved.
    """
    import numpy as np

    _, height, width = eye.shape
    low, high = np.percentile(eye[:hold], [2, 90])
    if high-low < 40:
        return None
    dark = eye <= low+.15*(high-low)

    def bounds(counts, size):
        active = counts >= max(3, round(.05*size))
        return active.argmax(axis=1), active.shape[1]-1-active[:, ::-1].argmax(axis=1)

    top, bottom = bounds(dark.sum(axis=2), width)
    left, right = bounds(dark.sum(axis=1), height)
    h, w = bottom-top+1, right-left+1
    valid = ((top > 0) & (bottom < height-1) & (left > 0) & (right < width-1)
             & (h >= 4) & (w >= 4) & (h <= .5*height) & (w <= .5*width)
             & (h <= 2*w) & (w <= 2*h) & (dark.sum(axis=(1, 2)) >= .45*h*w))
    if not valid.all():
        return None
    return (top+bottom)/2


def _rise(eye, hold):
    """Vertical location of the central dark band, which can include lids and lashes."""
    import numpy as np

    _, h, w = eye.shape
    margin = round(.28*w)
    line = eye[:, :, margin:-margin].mean(axis=2)
    profile = (line[:, :-2]+2*line[:, 1:-1]+line[:, 2:])/4
    row = profile.argmin(axis=1)+1
    baseline = np.median(row[:hold])
    visible = np.ptp(profile, axis=1) >= 12
    compact = _compact_feature(eye, hold)
    border = baseline < .15*h or baseline > .85*h
    if border and compact is None:
        return None
    # Texture can leave the darkest row unchanged on the first pixel of
    # travel. Prefer the center of a consistently isolated moving feature.
    if compact is not None:
        center = np.median(compact[:hold])
        if border or (abs(center-baseline) <= 2 and np.ptp(compact) >= max(3, .16*h)):
            row, baseline = compact, center
    if not .3*h <= baseline <= .8*h or np.ptp(row[:hold]) > 3 or not visible[:hold].all():
        return None
    return (baseline-row >= max(3, .16*h)) & visible, row, visible


def _departure(row, visible, lift, hold):
    """Backtrack from a confirmed movement to the first visible change above the local noise."""
    import numpy as np

    start = max(0, lift-3*hold)
    if start+hold > lift or not visible[start:lift].all():
        return None
    rest = row[start:start+hold]
    if np.ptp(rest) > 3:
        return None
    level = np.median(rest)
    noise = max(1., np.median(np.abs(rest-level))*2)
    frame = lift
    while frame > start+hold and level-row[frame-1] >= noise:
        frame -= 1
    return frame


def _held_open(mouth, offset, hold):
    """Abstain if a resolved central aperture settles near its open extreme.
    Ignore unbounded dark areas such as shadow or facial hair at either crop edge.
    """
    import numpy as np

    _, h, w = mouth.shape
    profile = mouth[:offset+hold+1, :, w//3:2*w//3].mean(axis=2)
    low, high = np.percentile(profile, [5, 95])
    if high-low < 30:
        return False
    dark = profile <= low+.25*(high-low)
    above = (~dark[:, h//2::-1]).argmax(axis=1)
    below = (~dark[:, h//2:]).argmax(axis=1)
    span = np.where((above > 0) & (below > 0), above+below-1, 0)
    small, large = np.percentile(span, [10, 90])
    final = np.median(span[offset:])
    # A consistently open mouth can set its own (misleadingly high) baseline.
    # A large bounded aperture even at the narrowest point is inconclusive.
    sustained = min(small, final) >= .18*h
    return large-small >= .12*h and (final >= small+.75*(large-small) or sustained)


def _mouth_endpoint(mouth, anchor, fps, hold):
    """Locate the last visible transition into rest, dated on the receiving frame."""
    import numpy as np

    def change(region, step):
        return np.abs(region[step:]-region[:-step]).mean(axis=(1, 2))

    # A lagged comparison establishes a motion bout, not its endpoint.
    # Also check adjacent steps so a periodic aperture cannot alias the lag.
    lag = max(1, round(.08*fps))
    active = change(mouth, lag)-change(anchor, lag) > 4
    if lag > 1:
        adjacent = change(mouth, 1)-change(anchor, 1) > 4
        active |= adjacent[:len(active)]
    indices = np.flatnonzero(active)
    if len(indices) < hold or indices[-1]-indices[0] < hold:
        return None

    def residual(region, n):
        delta = region[n]-region[n-1]
        return np.abs(delta-np.median(delta))

    # A thin moving lip edge can cover too few pixels to cross a whole-box
    # mean threshold. Require lateral extent and excess over common motion.
    # Compare each frame only to its predecessor, then confirm a quiet hold.
    last = int(indices[-1])
    contrast = np.ptp(np.percentile(mouth[last-hold:last+1], [5, 95]))
    threshold = np.clip(.5*contrast, 10, 20)
    offset = None
    for n in range(last+1, len(mouth)):
        lips = residual(mouth, n)
        face = residual(anchor, n)
        edge = lips >= threshold
        broad = edge.any(axis=0).mean() >= .2
        if (broad and edge.mean()-(face >= threshold).mean() >= .005) or lips.mean()-face.mean() > 4:
            offset = n
        if offset is None and n >= last+lag:
            return None
    # A quiet interval may separate two quieter lip movements. Inspect the
    # entire shot before deciding which change is followed by final rest.
    if offset is None or len(mouth)-1-offset < hold or _held_open(mouth, offset, hold):
        return None
    return agent_lip_rest.lateral_end(mouth, anchor, offset, hold)


def _timing(frames, fps, spec):
    import numpy as np

    hold = max(4, round(.25*fps))
    if len(frames) < 4*hold or frames.shape[1:] != (450, 800):
        return None
    samples = list(_aligned(frames, spec))
    if len(samples) != len(frames):
        return None
    left, right, mouth, anchor = (np.stack(group) for group in zip(*samples, strict=True))
    a, b = _rise(left, hold), _rise(right, hold)
    if a is None or b is None or mouth.std(axis=(1, 2)).min() < 5:
        return None
    # Require sustained, nearly simultaneous onsets. One eye moving first
    # and staying there until the second moves is ambiguous.
    def onset(eye):
        times = np.flatnonzero(np.convolve(eye.astype(int), np.ones(hold), mode="valid") == hold)
        return int(times[0]) if len(times) else None

    (a, ay, av), (b, by, bv) = a, b
    first, second, lift = onset(a), onset(b), onset(a & b)
    if None in (first, second, lift) or abs(first-second) > max(1, round(.1*fps)):
        return None
    if (a & b)[lift:].mean() < .8:
        return None
    lstart, rstart = _departure(ay, av, lift, hold), _departure(by, bv, lift, hold)
    if None in (lstart, rstart) or abs(lstart-rstart) > max(2, round(.13*fps)):
        return None
    offset = _mouth_endpoint(mouth, anchor, fps, hold)
    if offset is None:
        return None
    return offset, max(lstart, rstart), lift, hold


def measurement(frames, start, fps, spec) -> tuple[Signal, tuple[int, int, int, int] | None]:
    """Return a signal on the source clock and optional local timing indices in one pass."""
    cues = _timing(frames, fps, spec)
    if cues is None:
        return unknown("timing", "Need a steady face, a visible mouth movement ending and a sustained bilateral eye shift."), None
    offset, onset, lift, hold = cues
    gap = (onset-offset)/fps
    coincident = onset-.15*fps <= offset <= lift+.15*fps
    state = "flag" if gap >= .5 else "supported" if coincident else "uncertain"
    return result("timing", state, [start+offset-1, start+offset, start+onset-1, start+onset,
                                    start+lift, start+lift+hold-1],
                  f"Last clear mouth-region movement near F{start+offset}. Both eye bands began rising "
                  f"near F{start+onset} ({gap:+.2f} s), sustained from F{start+lift}. Lids and "
                  "head angle can affect the signal. No speech or gaze target is inferred."), cues


def measure(frames, start, fps, spec) -> Signal:
    return measurement(frames, start, fps, spec)[0]


def review(frames, start, fps, spec, rows):
    """Share one review path. All published frames use the original source clock."""
    signal, cues = measurement(frames, start, fps, spec)
    local = {n-start: row for n, row in rows.items()}
    evidence = agent_lip_rest.measure_opening(local if len(rows) == len(frames) else {}, fps, spec.mouth)
    opening = evidence.low
    shape = agent_lip_rest.estimate(frames, fps, spec, _aligned)
    if evidence.reason:
        # A still shape does not establish closure. Neither opening check
        # can supply a timing judgment or promote an uncertain measurement.
        cues = None
        signal = unknown("timing", "An opening remains visible at the end. Inspect the original take.")
    data = agent_lip_rest.reconcile(cues[0] if cues else None, opening, shape, evidence.track)
    if evidence.reason:
        data.update(cross_check="review", mouth_reason=evidence.reason)
    if evidence.reason == "slight_opening":
        ref, end = start+evidence.reference, start+evidence.end
        last = end+evidence.hold-1
        data["opening_check"] = dict(reference=[ref, ref+evidence.hold], ending=[end, last+1],
                                     reference_high=evidence.reference_high, ending_low=evidence.end_low,
                                     margin=evidence.margin)
        signal = result("timing", "uncertain", [ref, ref+evidence.hold-1, end, last],
                        f"The mouth stays more open at F{end}–{last} than at F{ref}–{ref+evidence.hold-1}. "
                        "Compare both intervals before judging the timing of the look.")
    for key in ("low_aperture", "shape_rest"):
        if data[key] is not None:
            data[key] += start
    for i, key in enumerate(("closure", "rise", "sustained")):
        data[key] = start+cues[i] if cues else None
    if not cues:
        return signal, data

    note = signal.note
    if opening is not None:
        note += f" Low opening from F{start+opening}."
    if shape:
        lo, hi = sorted((cues[0], shape.frame))
        data["settling"] = [start+lo, start+hi]
        data["rise_gap_frames"] = [cues[1]-hi, cues[1]-lo]
        note += f" Stable lip shape from F{start+shape.frame}."
        if cues[1]-hi < .5*fps <= cues[1]-lo:
            data.update(cross_check="review", mouth_reason="delay_boundary")
    if "pause" in data:
        first, resume = data["pause"] = [start+i for i in data["pause"]]
        note += (f" Resting shape at F{first}–{resume-1}. Motion resumes at F{resume}. "
                 "Timing uses the last movement.")
    state = signal.state
    if data["cross_check"] == "review":
        note += " Inspect the timing before deciding."
        if data["mouth_reason"] in ("motion_disagreement", "delay_boundary", "opening_still_visible"):
            state = "uncertain"
    return result("timing", state, signal.frames, note), data


def examine(path, start, end, fps, spec: TimingView) -> Signal:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid timing window or rate")
    frames = _pixels(path, start, end)
    return review(frames, start, fps, spec, agent_faces.faces(path, start, end))[0]
