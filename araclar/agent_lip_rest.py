"""Cross-check the end of visible articulation against a sustained lip shape.

This shares registration with the timing check. It does not use the predicted
endpoint, lagged activity, eye movement, audio, labels or an approval decision.
"""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Opening:
    low: int | None = None
    reason: str | None = None
    reference: int | None = None
    end: int | None = None
    hold: int = 0
    reference_high: float | None = None
    end_low: float | None = None
    margin: float | None = None
    track: tuple[float, ...] = ()


def _separation(values, hold):
    """Compare the final hold to an earlier sustained narrow interval in the same view."""
    import numpy as np

    # An isolated near-zero landmark can be noise. Use the smallest upper
    # decile across full windows, excluding the entire final measurement.
    windows = np.lib.stride_tricks.sliding_window_view(values[:-hold], hold)
    highs = np.percentile(windows, 90, axis=1)
    index = int(highs.argmin())
    reference, tail = windows[index], values[-hold:]

    def spread(window):
        return float(np.median(np.abs(window-np.median(window))))

    # Require both a minimum visible difference (in face widths) and a
    # separation larger than the fluctuation of either window.
    margin = max(.005, 3*1.4826*max(spread(reference), spread(tail)))
    return index, float(highs[index]), float(np.percentile(tail, 10)), margin


def measure_opening(rows, fps, mouth):
    """Low aperture and a possible residual opening are separate observations."""
    import numpy as np

    if not isfinite(fps) or not 1 <= fps <= 240:
        return Opening()
    hold = max(4, round(.25*fps))
    if not 4*hold <= len(rows) <= 600:
        return Opening()
    values = []
    x, y = (mouth.left+mouth.right)/2, (mouth.top+mouth.bottom)/2
    for frame in range(len(rows)):
        faces = [f for f in rows.get(frame, ()) if f["x"] < x < f["x"]+f["w"]
                 and f["y"]+.45*f["h"] < y < f["y"]+f["h"]]
        if len(faces) != 1 or faces[0]["mouth"] is None or not 0 <= faces[0]["mouth"] <= 1:
            return Opening()
        values.append(faces[0]["mouth"])

    minimum = .025
    low, high = np.percentile(values, [10, 95])
    onset = None
    if high-low >= minimum:
        opened = np.flatnonzero(values > low+.4*(high-low))
        if len(opened) and len(values)-opened[-1]-1 >= hold:
            onset = int(opened[-1])+1

    reference, earlier, final, margin = _separation(np.asarray(values), hold)
    if final >= minimum:
        return Opening(onset, "held_open")
    if final-earlier >= margin:
        return Opening(onset, "slight_opening", reference, len(values)-hold, hold, earlier, final, margin)
    return Opening(onset, track=tuple(values))


def opening_evidence(rows, fps, mouth):
    """Compatibility pair for callers that do not need the evidence windows."""
    observation = measure_opening(rows, fps, mouth)
    return observation.low, observation.reason is not None


def aperture(rows, fps, mouth):
    """Compatibility accessor for the original low-aperture timestamp."""
    return measure_opening(rows, fps, mouth).low


@dataclass(frozen=True)
class ShapeRest:
    frame: int
    changing: tuple[int, ...]
    hold: int
    pause: tuple[int, int] | None = None
    axis: str | None = None
    short: bool = False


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
    difference = a-b
    edge = np.abs(difference) > 1.5
    # A width change affects only a sliver at each side. Count same-sign
    # changes on both flanks so a single speck or translation cannot qualify.
    flank = 2*edge.shape[1]//5
    paired = False
    if edge.any():
        needed = max(3, .00035*edge.size)
        left, right = difference[:, :flank], difference[:, -flank:]
        paired = any(min((sign*left > 1.5).sum(), (sign*right > 1.5).sum()) >= needed for sign in (-1, 1))
    return float((a*b).mean()), float(edge.mean()), float(edge.any(axis=0).mean()), paired


def _changing(lips, face):
    correlation, area, width, paired = lips
    rigid, noise, _, _ = face
    # Compare against a fixed facial detail so global movement cannot establish a lip event.
    return ((correlation < .90 and rigid-correlation > .07)
            or (width >= .20 and area-noise >= .005)
            or (paired and width >= .10 and area-noise >= .001 and rigid-correlation > .002))


def _contour(mouth):
    """Bounded central dark band. Its two ends and height can move independently."""
    import numpy as np

    _, h, w = mouth.shape
    low, high = np.percentile(mouth, [.25, 80], axis=(1, 2))
    if np.any(high-low < 40):
        return None
    dark = mouth <= (low+.17*(high-low))[:, None, None]
    columns = dark.any(axis=1)
    left = columns.argmax(axis=1)
    right = w-1-columns[:, ::-1].argmax(axis=1)
    width = right-left+1
    if not ((left > 0) & (right < w-1) & (left < .4*w) & (right > .6*w)
            & (columns.sum(axis=1) >= .95*width)).all():
        return None
    core = dark[:, :, 2*w//5:3*w//5]
    if not core.any(axis=1).all() or core[:, (0, -1)].any():
        return None
    top = np.median(core.argmax(axis=1), axis=1)
    bottom = h-1-np.median(core[:, ::-1].argmax(axis=1), axis=1)
    return np.column_stack([left, right, top, bottom])


def lateral_end(mouth, anchor, offset, hold):
    """Opposing corner steps may change too little area for the broad motion check."""
    import numpy as np

    start = max(0, offset-hold)
    outline = _contour(mouth[start:])
    if outline is None:
        return offset
    steps = np.diff(outline[:, :2], axis=0)
    moves = np.flatnonzero(steps[:, 0]*steps[:, 1] < 0)
    if len(moves) < 3:
        return offset
    end = int(moves[-1])+1
    if start+end <= offset or len(outline)-end <= hold:
        return offset
    # Require coordinated travel into a stable width. A last isolated
    # contraction, single noisy corner or common camera shift is insufficient.
    a = max(0, end-hold)
    travel = outline[end, :2]-outline[a:end, :2]
    if (moves[-3] < a or np.ptp(outline[end:, :2], axis=0).max() > 1
            or not (travel[:, 0]*travel[:, 1] <= -9).any()):
        return offset
    face = anchor[start+a:start+end+1]
    if np.abs(np.diff(face, axis=0)).mean(axis=(1, 2)).max() > 5:
        return offset
    return start+end


def _return_axis(samples, start, resume, frame, hold):
    """Corroborate lateral or vertical motion even when the aperture stays narrow."""
    import numpy as np

    trace = _contour(np.stack([mouth for mouth, _ in samples[start:frame+hold]]))
    if trace is None:
        return None
    before, move, after = np.split(trace, [resume-start, frame-start])
    baseline = np.median(before, axis=0)
    for axis, pair, sign in (("width", slice(0, 2), -1), ("position", slice(2, 4), 1)):
        if max(np.abs(window[:, pair]-baseline[pair]).max() for window in (before, after)) > 1:
            continue
        delta = move[:, pair]-baseline[pair]
        shifted = (np.abs(delta).min(axis=1) >= 3) & (delta[:, 0]*delta[:, 1]*sign > 0)
        if np.count_nonzero(shifted) >= max(2, hold//2):
            return axis
    return None


def _previous_pause(samples, frame, hold, fps):
    """Locate a prior hold of the final shape, separated by a visible excursion."""
    import numpy as np

    # Comparisons with the future median start responding before motion begins.
    # Date the pause and restart against one fixed, verified resting shape.
    lips, anchor = (np.median(group, axis=0) for group in zip(*samples[frame:frame+hold], strict=True))
    start = resume = frame
    for i in range(frame-1, -1, -1):
        mouth, mid = samples[i]
        face = _similarity(mid, [anchor])
        edge = _similarity(mouth, [lips])
        if face is None or edge is None or face[0] < .95:
            break
        if _changing(edge, face):
            if resume-start-1 > .15*fps:
                break
            start = resume = i
        elif edge[0] >= .95 and face[0]-edge[0] <= .01:
            start = i
        else:
            break
    if resume-start-1 > .15*fps and frame-resume >= max(2, hold//2):
        return start, resume
    return None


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
            pause = _previous_pause(samples, frame, hold, fps)
            axis = _return_axis(samples, *pause, frame, hold) if pause else None
            short = pause is not None and pause[1]-pause[0]-1 < .40*fps
            return ShapeRest(frame, tuple(changes), hold, pause, axis, short)
    return None


def _reopening(track, shape):
    """Require a second sensor to see a sustained opening and a return to baseline."""
    import numpy as np

    start, resume = shape.pause
    end, hold = shape.frame, shape.hold
    if len(track) < end+hold:
        return False
    values = np.asarray(track)
    before = values[start:resume]
    after = values[end:end+hold]
    base, final = np.median(before), np.median(after)
    noise = max(np.median(np.abs(before-base)), np.median(np.abs(after-final)))
    # Fractions of face width. A single landmark spike cannot certify a restart.
    margin = max(.002, 3*1.4826*noise)
    if abs(final-base) >= margin:
        return False
    raised = values[resume:end] >= max(base, final)+margin
    length = max(2, hold//2)
    return len(raised) >= length and bool(np.lib.stride_tricks.sliding_window_view(raised, length).all(axis=1).any())


def reconcile(closure, aperture, shape, track=()):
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
        if shape.pause and shape.pause[0] >= aperture:
            reason = "separate_movements"
            if shape.short:
                reason = "short_hold"
            elif _reopening(track, shape):
                status, reason = "within_3", "resumed_motion"
            elif shape.axis:
                status, reason = "within_3", "resumed_"+shape.axis
            if status == "within_3":
                info["pause"] = list(shape.pause)
        elif len(active) < 2 or any(b-a > shape.hold for a, b in zip(times, times[1:])):
            reason = "separate_movements"
        else:
            status, reason = "within_3", "motion_after_narrowing"
    else:
        status, reason = "within_3", "aligned"
    return dict(info, cross_check=status, mouth_reason=reason)
