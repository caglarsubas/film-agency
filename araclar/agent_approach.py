"""Check for a missing approach when both the prop and the target are visible from the start."""
from math import hypot, isfinite
from typing import Literal

from pydantic import model_validator

from araclar.agent_checks import Region, _pixels, clock, result, unknown
from backend import library
from backend.agent_evidence import Signal


class ApproachView(library.Record):
    kind: Literal["approach"]
    tip: Region
    target: Region

    @model_validator(mode="after")
    def separate(self):
        if self.tip.overlaps(self.target):
            raise ValueError("Choose distinct starting positions for tip and target")
        return self


def _offset(first, frame, region):
    import numpy as np

    h, w = first.shape
    x, y, r, b = [round(v) for v in (w*region.left, h*region.top, w*region.right, h*region.bottom)]
    margin = 16
    if min(b-y, r-x) < 24 or min(x, y, w-r, h-b) < margin:
        return None
    step = max(2, max(b-y, r-x)//24)
    tile = first[y:b:step, x:r:step]
    if tile.std() < 12:
        return None
    area = frame[y-margin:b+margin, x-margin:r+margin]
    windows = np.lib.stride_tricks.sliding_window_view(area, (b-y, r-x))
    error = np.abs(windows[:, :, ::step, ::step]-tile).clip(max=45).mean(axis=(2, 3))
    i, j = np.unravel_index(np.argmin(error), error.shape)
    dx, dy = int(j)-margin, int(i)-margin
    if max(abs(dx), abs(dy)) == margin or error[i, j] > 15 or np.count_nonzero(error == error[i, j]) != 1:
        return None
    return dx, dy


def measure(frames, start, spec):
    """Test for lack of a substantial approach. Lost tracking or motion cannot establish contact."""
    fallback = unknown("approach", "Check the approach by eye. Both landmarks must remain visible and distinct.")
    if len(frames) < 12:
        return fallback
    h, w = frames[0].shape
    a, b = spec.tip, spec.target
    separation = hypot(w*(a.left+a.right-b.left-b.right)/2, h*(a.top+a.bottom-b.top-b.bottom)/2)
    if separation < 40:
        return fallback
    peak, peak_frame = 0., 0
    closest = separation
    for i, frame in enumerate(frames):
        # Compare directly to the opening view. Accumulated frame-to-frame drift can hide a slow approach.
        tip = _offset(frames[0], frame, a)
        goal = _offset(frames[0], frame, b)
        if tip is None or goal is None:
            return fallback
        displacement = hypot(tip[0]-goal[0], tip[1]-goal[1])
        distance = hypot(w*(a.left+a.right-b.left-b.right)/2+tip[0]-goal[0],
                         h*(a.top+a.bottom-b.top-b.bottom)/2+tip[1]-goal[1])
        closest = min(closest, distance)
        if displacement > separation*.2 or distance < separation*.9:
            return unknown("approach", "Relative motion detected. Inspect its direction and the contact separately.")
        if displacement > peak:
            peak, peak_frame = displacement, i
    return result("approach", "flag", [start, start+peak_frame, start+len(frames)//2, start+len(frames)-1],
                  f"Two regions initially {separation:.0f} px apart at 800 px width. "
                  f"Closest spacing {closest:.1f} px. Maximum relative shift {peak:.1f} px over {len(frames)} frames. "
                  "Check the absent approach and initial placement. Other movement cannot prove contact.")


def examine(path, start, end, fps, spec: ApproachView) -> Signal:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid approach window")
    return measure(_pixels(path, start, end), start, spec)
