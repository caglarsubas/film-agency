"""Offline visual timing in an explicitly selected, stable close-up. No speech detection."""
from math import isfinite
from typing import Literal

from pydantic import model_validator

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
    lag = max(1, round(.08*fps))

    def change(region):
        return np.abs(region[lag:]-region[:-lag]).mean(axis=(1, 2))

    # Suppress residual face movement and illumination shared with the reference.
    activity = change(mouth)-change(anchor)
    active = np.flatnonzero(activity > 4)
    if len(active) < hold or active[-1]-active[0] < hold or len(activity)-active[-1] <= hold:
        return None
    offset = int(active[-1])+lag//2
    return offset, max(lstart, rstart), lift, hold


def measure(frames, start, fps, spec) -> Signal:
    cues = _timing(frames, fps, spec)
    if cues is None:
        return unknown("timing", "Need a steady face, clear mouth motion followed by rest and a sustained bilateral eye shift.")
    offset, onset, lift, hold = cues
    gap = (onset-offset)/fps
    coincident = onset-.15*fps <= offset <= lift+.15*fps
    state = "flag" if gap >= .5 else "supported" if coincident else "uncertain"
    return result("timing", state, [start+offset-1, start+offset, start+onset-1, start+onset,
                                    start+lift, start+lift+hold-1],
                  f"Last clear mouth-region movement near F{start+offset}. Both eye bands began rising "
                  f"near F{start+onset} ({gap:+.2f} s), sustained from F{start+lift}. Lids and "
                  "head angle can affect the signal. No speech or gaze target is inferred.")


def examine(path, start, end, fps, spec: TimingView) -> Signal:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid timing window or rate")
    return measure(_pixels(path, start, end), start, fps, spec)
