"""Offline image-space interaction cues for operator-annotated, constant-fps views.

Use uint8 (T,H,W) grayscale previews and zero-based, half-open frame intervals.
Mark small, distinct textured details at the first frame of *each* angle, using
normalized [left, top, right, bottom] boxes. These tracks cannot infer depth,
physical contact, story intent or defects. Inspect the actual frames before use.
"""

import math
from numbers import Real

import numpy as np


def _validate(gray, fps, first, stop):
    if (
        not isinstance(gray, np.ndarray)
        or gray.ndim != 3
        or gray.dtype != np.uint8
        or not isinstance(fps, Real)
        or isinstance(fps, bool)
        or not math.isfinite(fps)
        or fps <= 0
        or type(first) is not int
        or type(stop) is not int
        or not 0 <= first < stop <= len(gray)
    ):
        raise ValueError(
            "Expected uint8 grayscale frames, positive fps and a valid frame interval"
        )


def _box(frame, roi):
    h, w = frame.shape
    box = np.asarray(roi, float)
    if box.shape != (4,) or not np.all((box >= 0) & (box <= 1)):
        raise ValueError("Expected normalized ROI")
    x, y, right, bottom = np.rint(box * [w, h, w, h]).astype(int).tolist()
    if min(right - x, bottom - y) < 6:
        raise ValueError("Select a feature at least six pixels across")
    return x, y, right - x, bottom - y


def _track(frames, roi):
    """Local normalized correlation against the original patch. Stop on loss."""
    h, w = frames.shape[1:]
    x, y, bw, bh = _box(frames[0], roi)
    step = max(1, math.ceil(max(bw, bh) / 20))
    patch = frames[0, y : y + bh : step, x : x + bw : step].astype(np.float32)
    patch -= patch.mean()
    trace = []
    if patch.std() < 6:
        return trace
    patch /= np.linalg.norm(patch)
    radius = min(32, max(5, round(0.08 * min(w, h))))
    trace.append([x + bw / 2, y + bh / 2, 1.0])
    for im in frames[1:]:
        left, top = max(x - radius, 0), max(y - radius, 0)
        crop = im[top : y + bh + radius, left : x + bw + radius]
        patches = np.lib.stride_tricks.sliding_window_view(crop, (bh, bw))[
            :, :, ::step, ::step
        ].astype(np.float32)
        patches -= patches.mean(axis=(2, 3), keepdims=True)
        norms = np.linalg.norm(patches, axis=(2, 3))
        score = (patches * patch).sum(axis=(2, 3)) / np.maximum(norms, 1)
        j, i = np.unravel_index(score.argmax(), score.shape)
        if score[j, i] < 0.65 or norms[j, i] < 4 * math.sqrt(patch.size):
            break
        # Repeated texture can send the tracker to another edge with
        # equally good correlation. Abstain on a competing distant peak.
        candidates = np.argwhere(score >= score[j, i] - 0.015)
        if np.any(np.abs(candidates - [j, i]) > [max(2, bh // 4), max(2, bw // 4)]):
            break
        x, y = int(left + i), int(top + j)
        trace.append([x + bw / 2, y + bh / 2, round(float(score[j, i]), 3)])
    return trace


def _result(reason, views, cue=None, **details):
    return dict(
        status="measured" if cue else "unverified",
        cue=cue,
        reason=reason,
        coverage=[
            dict(
                first=v["first"],
                stop=v["stop"],
                tracked_stop=v["first"] + min(map(len, v["tracks"].values())),
            )
            for v in views
        ],
        views=views,
        **details,
    )


def _view(gray, fps, first, stop, hand, prop, background=None):
    _validate(gray, fps, first, stop)
    images = gray[first:stop]
    rois = {"hand": hand, "prop": prop}
    if background is not None:
        rois["background"] = background
    boxes = [_box(images[0], roi) for roi in rois.values()]
    for i, (x, y, w, h) in enumerate(boxes):
        for a, b, c, d in boxes[:i]:
            if min(x + w, a + c) > max(x, a) and min(y + h, b + d) > max(y, b):
                raise ValueError("Select disjoint feature boxes")
    tracks = {key: _track(images, box) for key, box in rois.items()}
    return {"first": first, "stop": stop, "tracks": tracks}


def analyze_reach(gray, fps, *, first, stop, hand, prop, background=None):
    """Measure the hand relative to a moving prop in one continuous view.

    For a translating camera mark a stationary background detail too. Without
    that reference only use locked cameras. Tracks are [x_px, y_px, correlation].
    """
    view = _view(gray, fps, first, stop, hand, prop, background)
    tracks = view["tracks"]
    if stop - first < 5 or min(map(len, tracks.values())) != stop - first:
        return _result("insufficient_track", [view])
    paths = {
        key: np.array(trace)[:, :2] - trace[0][:2] for key, trace in tracks.items()
    }
    p = paths["prop"] - paths.get("background", 0)
    h = paths["hand"] - paths.get("background", 0)
    distance = np.linalg.norm(p[-1])
    if distance < max(5, 0.06 * min(gray.shape[1:])):
        return _result("little_prop_travel", [view])
    along = float(h[-1] @ p[-1] / distance**2)
    drift = float(np.linalg.norm(h - p, axis=1).max() / distance)
    metrics = dict(
        hand_px=h[-1].tolist(),
        prop_px=p[-1].tolist(),
        along_ratio=round(along, 3),
        max_drift_ratio=round(drift, 3),
    )
    if drift <= 0.25:
        return _result("tracks_move_together", [view], "co_motion", **metrics)
    if along <= 0.4 and drift >= 0.6:
        return _result("prop_outpaces_hand", [view], "separated_motion", **metrics)
    return _result("ambiguous_motion", [view], **metrics)


def analyze_release(gray, fps, *, placed, views, pace_seconds=None):
    """Locate sustained rapid withdrawal from an operator-marked placement.

    Supply consecutive {first,stop,hand,prop} segments starting at placement.
    Re-mark both features at each cut or change in appearance. The hand marker
    should be on the withdrawing finger, the prop marker on a stable detail
    further inside the object. No motion is inferred across a re-anchor.
    The cue estimates visible separation, not the instant of physical release.
    pace_seconds is an optional editorial target and never a defect threshold.
    """
    if type(placed) is not int or not views:
        raise ValueError("Start views at the marked placement frame")
    if pace_seconds is not None and (
        not isinstance(pace_seconds, Real)
        or isinstance(pace_seconds, bool)
        or not math.isfinite(pace_seconds)
        or pace_seconds <= 0
    ):
        raise ValueError("Pacing target must be positive")
    previous = placed
    for segment in views:
        if not isinstance(segment, dict) or set(segment) != {
            "first",
            "stop",
            "hand",
            "prop",
        }:
            raise ValueError("Each view needs first, stop, hand, and prop")
        if segment["first"] != previous:
            raise ValueError("Supply contiguous views")
        _validate(gray, fps, segment["first"], segment["stop"])
        previous = segment["stop"]
    # Roughly 80 ms of motion, measured against the short axis, keeps
    # the trigger comparable across preview sizes and normal frame rates.
    window = max(2, round(fps / 12))
    threshold = max(3, 0.05 * min(gray.shape[1:]))
    measured = []
    for segment in views:
        view = _view(gray, fps, **segment)
        measured.append(view)
        tracks = view["tracks"]
        n = min(map(len, tracks.values()))
        if n < window + 2:
            return _result("insufficient_track", measured)
        h, p = (np.array(tracks[k][:n])[:, :2] for k in ("hand", "prop"))
        separation = np.linalg.norm(h - p, axis=1)
        for i in range(window, n - 1):
            # Require two sightings above the same baseline. Motion of the
            # object alone, or a single-frame glitch, is insufficient.
            k = i - window
            growth = separation[i : i + 2].min() - separation[k]
            travel = np.linalg.norm(h[i] - h[k])
            if (
                growth >= threshold
                and travel >= threshold
                and travel > np.linalg.norm(p[i] - p[k])
            ):
                frame = view["first"] + i
                seconds = (frame - placed) / float(fps)
                pacing = (
                    None
                    if pace_seconds is None
                    else ("above_target" if seconds > pace_seconds else "within_target")
                )
                return _result(
                    "sustained_separation",
                    measured,
                    "release",
                    frame=frame,
                    seconds=round(seconds, 4),
                    pacing=pacing,
                    growth_px=round(float(growth), 2),
                )
        if n < view["stop"] - view["first"]:
            return _result("insufficient_track", measured)
    return _result("no_clear_withdrawal", measured)


def stable_release(gray, fps, *, placed, views, pace_seconds=None):
    """Require six of eight small re-markings to support a visible withdrawal.

    Never promote a missing cue. Test both tracks independently with a two
    pixel shift in each cardinal direction. A boundary or overlap counts
    against support. Never vote across a re-anchor or a pacing threshold.
    """
    def measure(anchors):
        return analyze_release(gray, fps, placed=placed, views=anchors, pace_seconds=pace_seconds)

    baseline = measure(views)
    if not baseline.get("cue"):
        return baseline
    h, w = gray.shape[1:]
    frame = baseline["frame"]
    last = baseline["coverage"][-1]
    support = 0
    for key in ("hand", "prop"):
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            delta = np.array([dx / w, dy / h] * 2)
            try:
                trial = measure([v | {key: np.asarray(v[key]) + delta} for v in views])
            except ValueError:
                continue
            other = trial.get("frame")
            if (other is not None and last["first"] <= other < last["stop"]
                    and abs(other - frame) <= 1 and trial["pacing"] == baseline["pacing"]):
                support += 1
    if support < 6:
        baseline = _result("unstable_anchors", baseline["views"])
    baseline["stability"] = dict(supported=support, trials=8)
    return baseline
