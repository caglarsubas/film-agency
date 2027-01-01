"""Evidence for an explicitly locked viewpoint, from distributed image motion only."""

import numpy as np

from araclar.agent_checks import Region, _motion, result, unknown
from backend.agent_evidence import Signal


# Keep the central action clear. Each side contributes at multiple heights.
_POINTS = [(x, y) for x in (90, 710) for y in (55, 165, 285, 395)]
_POINTS += [(x, y) for x in (270, 530) for y in (55, 395)]
_WINDOWS = [
    Region(left=(x-18)/800, right=(x+18)/800, top=(y-18)/450, bottom=(y+18)/450)
    for x, y in _POINTS
]


def _estimate(first, last):
    """Fit translation plus uniform scaling. Require support across the frame."""
    tracks = [(x-400, y-225, *v) for (x, y), box in zip(_POINTS, _WINDOWS, strict=True)
              if (v := _motion(first, last, box)) is not None]
    if len(tracks) < 7:
        return None
    rows = np.asarray(tracks, dtype=float)
    xy, motion = rows[:, :2], rows[:, 2:]
    spans = xy[:, None] - xy
    wide = np.abs(spans) >= [350, 240]
    if not np.any(wide):
        return None
    # Opposite-side differences cancel translation. A moving object in a few
    # perimeter windows cannot determine the median scale or the final vote.
    scale = np.median((motion[:, None] - motion)[wide] / spans[wide])
    shift = np.median(motion-scale*xy, axis=0)
    residuals = np.linalg.norm(motion-scale*xy-shift, axis=1)
    good = xy[residuals <= 1.15]
    if (len(good) < 7 or np.ptp(good[:, 0]) < 540 or np.ptp(good[:, 1]) < 300
            or len(set(map(tuple, good > 0))) < 4):
        return None
    # Express scale as horizontal displacement at the outer landmarks.
    return np.array([*shift, scale*310])


def locked_view(frames, start) -> Signal:
    """A sustained multi-window change warrants review. No camera intent is inferred."""
    if frames.ndim != 3 or frames.shape[1:] != (450, 800) or len(frames) < 11:
        return unknown("stability", "Need at least eleven frames from one continuous 800 × 450 view.")
    changes = np.abs(np.diff(frames[:, ::8, ::8], axis=0)).mean(axis=(1, 2))
    if changes.max() > max(30, 5*np.median(changes)):
        return unknown("stability", "Possible cut or exposure step. Inspect each view separately.")

    # Short baselines retain fast pans inside the search area. Longer ones
    # expose slow drift that rounds to zero between neighboring frames.
    count = len(frames)
    quiet = False
    moving = False
    for lag in sorted({1, 3, 8, count//6, count//2}):
        pairs = [(int(i), int(i)+lag) for i in np.linspace(0, count-1-lag, min(count-lag, 12), dtype=int)]
        votes = [(i, j, v) for i, j in pairs if (v := _estimate(frames[i], frames[j])) is not None]
        if len(votes) < .65*len(pairs):
            continue
        quiet |= lag == count//2
        for axis in (2, 0, 1):
            for sign in (-1, 1):
                match = [(i, j) for i, j, v in votes if sign*v[axis] >= 1.5]
                if not match:
                    continue
                moving = True
                if len(match) >= max(3, .5*len(pairs)):
                    kind = ("expansion" if sign > 0 else "contraction") if axis == 2 else "translation"
                    pins = [k+start for pair in (match[0], match[len(match)//2], match[-1]) for k in pair]
                    return result("stability", "flag", pins,
                                  f"Locked view requested. Coherent image {kind} across at least seven "
                                  "perimeter regions. Check camera movement, crop and foreground coverage.")
    if moving or not quiet:
        return unknown("stability", "Inconclusive background motion or insufficient texture for a locked view.")
    return result("stability", "supported", [start, start+count-1],
                  "No sustained pan or scale change measured at the sampled perimeter. Inspect subtle drift by eye.")
