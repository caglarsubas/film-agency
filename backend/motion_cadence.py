"""Find additional near-repeats around locally measured motion stalls.

The input detector is unchanged. Its events establish a cadence within a view.
No frame is inferred from spacing alone. Returned cues need visual review.
"""

from numbers import Integral, Real

import numpy as np

from .motion_stutter import _regions, _shift


def _fast_motion(frames):
    """A near-copy during fast movement can resume without accelerating.

    Require two textured regions with substantial co-directional movement
    on all three active steps, so a slow staircase pan cannot qualify here.
    """
    support = 0
    for box in _regions((0, 0, 160, 90)):
        x, y, r, s = box
        patch = frames[:, y:s, x:r]
        if np.abs(patch[3] - patch[2]).mean() < 4:
            continue
        vectors = [_shift(a, b, box) for a, b in zip(frames, frames[1:])]
        if any(v is None for v in vectors):
            continue
        incoming, hold, resumed, outgoing = vectors
        length = np.linalg.norm(resumed)
        if length < 1.25 or np.linalg.norm(hold) > 0.2:
            continue
        if all(
            np.linalg.norm(v) >= 1.25
            and v @ resumed >= 0.7 * np.linalg.norm(v) * length
            for v in (incoming, outgoing)
        ):
            support += 1
            if support >= 2:
                return True
    return False


def _progression(frames, anchor):
    # Cancel uniform exposure changes. Discount the first three gray levels
    # of residual codec noise and retain the sign of moving edges.
    frames = frames.astype(np.float32)
    steps = np.diff(frames, axis=0)
    steps -= steps.mean(axis=(1, 2), keepdims=True)
    incoming, hold, resumed, outgoing = np.maximum(np.abs(steps) - 3, 0).mean(
        axis=(1, 2)
    )
    if (
        min(incoming, resumed, outgoing) < 0.01
        or resumed < 0.15
        or hold > 0.02
        or hold > 0.08 * min(incoming, resumed)
    ):
        return None
    rms = np.sqrt((steps**2).mean(axis=(1, 2)))
    if rms[1] > min(0.4 * rms[0], 0.3 * rms[2]):
        return None
    # Large displacements need not correlate in image space. For the
    # original local anchors their existing motion vectors supply evidence.
    if anchor:
        return True
    alignment = [
        float((steps[k] * steps[2]).mean() / (rms[k] * rms[2])) for k in (0, 3)
    ]
    if min(alignment) < 0.05:
        return None
    stronger = resumed >= 1.35 * (incoming + outgoing) / 2
    if not stronger and not (rms[1] < 0.1 * rms[2] and _fast_motion(frames)):
        return None
    return dict(
        reason="stronger_change" if stronger else "fast_motion",
        progression=[round(float(x), 4) for x in (incoming, hold, resumed, outgoing)],
        alignment=[round(x, 3) for x in alignment],
    )


def analyze_cadence(gray, fps, starts, stutter):
    """Return sorted candidate windows beyond analyze_stutter's own hits.

    Pass the same 160×90 uint8 sequence, fps, view starts and the unmodified
    stutter result. Frame indices are zero-based. Two distinct corroborated
    anchors must occur within a quarter second. Look up to two seconds away,
    in the same view, for another pair with that observed frame spacing.
    Progression contains mean change above the noise floor for four steps
    spanning hold-2 through hold+2. Alignment compares signed frame changes
    on either side of the near-repeat to the resumed step. Neither proves
    artistic intent. An empty result provides no clearance.
    """
    if (
        not isinstance(gray, np.ndarray)
        or gray.dtype != np.uint8
        or gray.ndim != 3
        or gray.shape[1:] != (90, 160)
    ):
        raise ValueError("Expected uint8 grayscale frames at 160 by 90")
    if (
        not isinstance(fps, Real)
        or isinstance(fps, bool)
        or not np.isfinite(fps)
        or fps <= 0
    ):
        raise ValueError("Expected a positive frame rate")
    starts = list(starts)
    if (
        not starts
        or starts[0] != 0
        or any(not isinstance(i, Integral) or isinstance(i, bool) for i in starts)
        or any(a >= b for a, b in zip(starts, starts[1:] + [len(gray)]))
    ):
        raise ValueError("Invalid view boundaries")
    if stutter["coverage"]["frames"] != len(gray):
        raise ValueError("Detector result covers a different sequence length")
    detected = {e["hold"] for e in stutter["events"]}
    strong = {
        int(e["hold"])
        for e in stutter["events"]
        if e["support"] >= 2 and e["jump_px"] >= 0.85 and e["hold_px"] <= 0.2
    }
    output = []
    starts = list(map(int, starts))
    for first, stop in zip(starts, starts[1:] + [len(gray)]):
        anchors = sorted(
            i
            for i in strong
            if first + 2 <= i < stop - 2 and _progression(gray[i - 2 : i + 3], True)
        )
        pairs = [(a, b) for a, b in zip(anchors, anchors[1:]) if 3 <= b - a <= fps / 4]
        if not pairs:
            continue
        radius = round(2 * fps)
        # Scan the union of anchor neighborhoods once. Only retain frames
        # with their own image evidence. A new cue cannot seed another scan.
        cursor = first + 2
        evidence = {}
        for a, b in pairs:
            end = min(stop - 2, b + radius + 1)
            for i in range(max(cursor, a - radius), end):
                if i not in detected and (
                    item := _progression(gray[i - 2 : i + 3], False)
                ):
                    evidence[i] = item
            cursor = end
        observed = set(evidence).union(anchors)
        left = right = 0
        for i, item in evidence.items():
            while left < len(pairs) and pairs[left][1] + radius < i:
                left += 1
            while right < len(pairs) and pairs[right][0] - radius <= i:
                right += 1
            for a, b in sorted(
                pairs[left:right], key=lambda pair: min(abs(i - x) for x in pair)
            ):
                lag = b - a
                peers = {
                    j
                    for j in (i - lag, i + lag)
                    if j in observed and a - radius <= j <= b + radius
                }
                if peers:
                    output.append(
                        dict(
                            before=i - 1,
                            hold=i,
                            after=i + 1,
                            anchors=[a, b],
                            peer=min(peers),
                            **item,
                        )
                    )
                    break
    return output
