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


def _offset(first, frame, region, previous=(0, 0)):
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
    px, py = previous
    if min(x+px, y+py, w-r-px, h-b-py) < margin:
        return None
    area = frame[y+py-margin:b+py+margin, x+px-margin:r+px+margin]
    windows = np.lib.stride_tricks.sliding_window_view(area, (b-y, r-x))
    error = np.abs(windows[:, :, ::step, ::step]-tile).clip(max=45).mean(axis=(2, 3))
    i, j = np.unravel_index(np.argmin(error), error.shape)
    dx, dy = int(j)-margin, int(i)-margin
    if max(abs(dx), abs(dy)) == margin or error[i, j] > 15 or np.count_nonzero(error == error[i, j]) != 1:
        return None
    return px+dx, py+dy


def _trajectory(frames, region):
    """Move the search window, not the template. Each frame must match the original landmark."""
    import numpy as np

    last = (0, 0)
    track = []
    for frame in frames:
        last = _offset(frames[0], frame, region, last)
        if last is None:
            return None
        track.append(last)
    return np.asarray(track)


def measure(frames, start, spec):
    """Measure substantial closing travel. Never conclude physical contact or who moved the prop."""
    import numpy as np

    fallback = unknown("approach", "Check the approach by eye. Both landmarks must remain visible and distinct.")
    if len(frames) < 12:
        return fallback
    h, w = frames[0].shape
    a, b = spec.tip, spec.target
    initial = np.array([w*(a.left+a.right-b.left-b.right)/2, h*(a.top+a.bottom-b.top-b.bottom)/2])
    separation = np.linalg.norm(initial)
    widths = [hypot(w*(v.right-v.left), h*(v.bottom-v.top)) for v in (a, b)]
    if separation <= max(40, .65*sum(widths)):
        return unknown("approach", "The starting regions are too close to establish an approach.")
    tip = _trajectory(frames, a)
    target = _trajectory(frames, b)
    if tip is None or target is None:
        return fallback
    relative = tip-target
    distances = np.linalg.norm(relative+initial, axis=1)
    closest = int(distances.argmin())
    travel = np.linalg.norm(relative, axis=1)
    peak = int(travel.argmax())
    closing = separation-distances
    # A fixed tip and an advancing target can have the same separation curve as a true approach.
    # Require the tip to account for at least half the closing travel along the initial axis.
    axis = -initial/separation
    directed = tip @ axis
    approaching = (closing >= .35*separation) & (directed >= .5*closing)
    sustained = np.flatnonzero(np.convolve(approaching.astype(int), np.ones(3), mode="valid") == 3)
    pins = [start, start+closest, start+peak, start+len(frames)-1]
    note = (f"Region centers {separation:.1f} px apart initially, minimum {distances[closest]:.1f} px "
            f"at F{start+closest}. Maximum relative shift {travel[peak]:.1f} px over {len(frames)} frames. ")
    if len(sustained):
        first = int(sustained[0])
        return result("approach", "supported", [*pins, start+first, start+first+2],
                      note+"Sustained closing travel includes tip movement. Check contact separately.")
    if closing[closest] <= max(3, .05*separation):
        return result("approach", "flag", [*pins, start+len(frames)//2],
                      note+"No substantial approach. Check initial placement and direction. Contact unverified.")
    return result("approach", "uncertain", pins,
                  note+"Motion is partial, brief or attributable to the target. Check the approach manually.")


def examine(path, start, end, fps, spec: ApproachView) -> Signal:
    if not isfinite(fps) or fps <= 0 or not 0 <= start < end <= clock(path, fps):
        raise ValueError("Invalid approach window")
    return measure(_pixels(path, start, end), start, spec)
