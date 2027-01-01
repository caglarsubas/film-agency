"""Cross-check the end of visible articulation against a sustained lip shape.

This shares registration with the timing check. It does not use the predicted
endpoint, lagged activity, eye movement, audio, labels or an approval decision.
"""
from dataclasses import dataclass
from math import isfinite


def opening_evidence(rows, fps, mouth):
    """Return low-opening onset and whether a measurable gap persists at the end."""
    import numpy as np

    values = []
    x, y = (mouth.left+mouth.right)/2, (mouth.top+mouth.bottom)/2
    for frame in range(len(rows)):
        faces = [f for f in rows.get(frame, ()) if f["x"] < x < f["x"]+f["w"]
                 and f["y"]+.45*f["h"] < y < f["y"]+f["h"]]
        if len(faces) != 1 or faces[0]["mouth"] is None or not 0 <= faces[0]["mouth"] <= 1:
            return None, False
        values.append(faces[0]["mouth"])
    hold = max(4, round(.25*fps))
    if len(values) < 4*hold:
        return None, False
    # The same minimum signal required to measure aperture change is a
    # conservative veto when it persists throughout the final hold. A low
    # percentile relative to a wide opening can still be visibly open.
    minimum = .025  # fraction of face width, not pixels
    held = bool(np.percentile(values[-hold:], 10) >= minimum)
    low, high = np.percentile(values, [10, 95])
    if high-low < minimum:
        return None, held
    opened = np.flatnonzero(values > low+.4*(high-low))
    if not len(opened) or len(values)-opened[-1]-1 < hold:
        return None, held
    return int(opened[-1])+1, held


def aperture(rows, fps, mouth):
    """Compatibility accessor for the original low-aperture timestamp."""
    return opening_evidence(rows, fps, mouth)[0]


@dataclass(frozen=True)
class ShapeRest:
    frame: int
    changing: tuple[int, ...]
    hold: int


def _similarity(patch, future):
    """Spatial correlation with a future median, plus localized thin-edge disagreement."""
    import numpy as np

    def normalized(image):
        contrast = image.std()
        if contrast < 5:
            return None
        return (image-image.mean())/contrast

    a = normalized(patch)
    b = normalized(np.median(future, axis=0))
    if a is None or b is None:
        return None
    edge = np.abs(a-b) > 1.5
    return float((a*b).mean()), float(edge.mean()), float(edge.any(axis=0).mean())


def _changing(lips, face):
    correlation, area, width = lips
    rigid, noise, _ = face
    # Compare against a fixed facial detail so global movement cannot establish a lip event.
    return (correlation < .90 and rigid-correlation > .07) or (width >= .20 and area-noise >= .005)


def estimate(frames, fps, view, align):
    """Locate the transition into the final stable appearance, on the receiving frame."""
    if not isfinite(fps) or not 1 <= fps <= 240:
        return None
    hold = max(4, round(.25*fps))
    if not 4*hold <= len(frames) <= 600 or frames.shape[1:] != (450, 800):
        return None
    samples = [(lip, mid) for _, _, lip, mid in align(frames, view)]
    if len(samples) != len(frames):
        return None

    # A frame still in motion differs from the appearance in the following quarter second.
    # Each window is bounded. Avoid a temporary tensor of every frame times every offset.
    changes = []
    for i in range(len(samples)-hold):
        following = samples[i+1:i+1+hold]
        lips = _similarity(samples[i][0], [p for p, _ in following])
        rigid = _similarity(samples[i][1], [p for _, p in following])
        if lips is None or rigid is None:
            return None
        if _changing(lips, rigid):
            changes.append(i)
    if len(changes) < hold or changes[-1]-changes[0] < hold:
        return None
    start = changes[-1]+1

    # Require a sustained, visible resting shape. A partial tail, occlusion or late
    # restart must not silently confirm an earlier quiet interval.
    def stable(segment, *, strict):
        if len(segment) != hold:
            return False
        for patch, mid in segment:
            lips = _similarity(patch, [p for p, _ in segment])
            rigid = _similarity(mid, [p for _, p in segment])
            if (lips is None or rigid is None or rigid[0] < .85 or lips[0] < .85
                    or _changing(lips, rigid)):
                return False
            # The broad transition may still be followed by finer lip motion.
            # Require high correlation throughout the hold, with no more than
            # one percentage point of additional loss relative to the midface.
            if strict and (lips[0] < .95 or rigid[0]-lips[0] > .01):
                return False
        return True

    if not stable(samples[-hold:], strict=False):
        return None
    for frame in range(start, min(start+hold, len(samples)-hold+1)):
        if stable(samples[frame:frame+hold], strict=True):
            return ShapeRest(frame, tuple(changes), hold)
    return None


def reconcile(closure, aperture, shape):
    """Keep the low-opening marker and the two movement estimates independently auditable."""
    rest = shape.frame if shape else None
    gap = closure-aperture if closure is not None and aperture is not None else None
    delta = closure-rest if closure is not None and rest is not None else None
    # sensor_delta is the original raw opening-to-motion interval, retained for replay.
    info = dict(low_aperture=aperture, sensor_delta=gap, shape_rest=rest, shape_delta=delta)
    status = "review"
    if closure is None or aperture is None:
        status, reason = "unavailable", "missing_motion" if closure is None else "missing_aperture"
    elif rest is None:
        reason = "unconfirmed_rest"
    elif abs(delta) > 3:
        reason = "motion_disagreement"
    elif gap < -3:
        reason = "opening_still_visible"
    elif gap > 3:
        # An early small opening explains the gap only if visible change continues
        # through the interval. Do not bridge a long pause to a later expression.
        active = [i for i in shape.changing if i >= aperture]
        times = [aperture-1, *active, shape.changing[-1]+1]
        if len(active) < 2 or any(b-a > shape.hold for a, b in zip(times, times[1:])):
            reason = "separate_movements"
        else:
            status, reason = "within_3", "motion_after_narrowing"
    else:
        status, reason = "within_3", "aligned"
    return dict(info, cross_check=status, mouth_reason=reason)
