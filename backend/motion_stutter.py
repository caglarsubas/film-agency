"""Find local one-frame motion stalls followed by a catch-up in a continuous view."""

from numbers import Integral, Real

import numpy as np


def _regions(roi):
    x, y, right, bottom = roi
    side = min(14, right - x, bottom - y)
    if side < 8:
        return []

    # Half-stride overlap lets an edge fall inside a patch rather than on a seam.
    def positions(start, end):
        return sorted({*range(start, end - side, side // 2), end - side})

    return [
        (a, b, a + side, b + side)
        for b in positions(y, bottom)
        for a in positions(x, right)
    ]


def _shift(a, b, roi):
    """Match a textured patch between frames, with a subpixel minimum estimate."""
    x, y, r, s = roi
    radius = 4
    x0, y0 = max(0, x - radius), max(0, y - radius)
    search = b[y0 : s + radius, x0 : r + radius]
    template = a[y:s, x:r]
    windows = np.lib.stride_tricks.sliding_window_view(search, template.shape)
    error = np.mean((windows - template) ** 2, axis=(-2, -1))
    i, j = np.unravel_index(error.argmin(), error.shape)
    if template.var() < 4**2 or error[i, j] > 0.55 * template.var():
        return None

    def refine(cost, k):
        if k == 0 or k == len(cost) - 1:
            return k
        left, center, right = cost[k - 1 : k + 2]
        return k + (left - right) / max(2 * (left + right - 2 * center), 1e-6)

    return np.array([refine(error[i], j) + x0 - x, refine(error[:, j], i) + y0 - y])


def _stall(frames, roi):
    """Motion must carry on in the same direction before and after a brief hold."""
    shifts = [_shift(a, b, roi) for a, b in zip(frames, frames[1:])]
    if any(v is None for v in shifts):
        return None
    incoming, hold, jump, outgoing = shifts
    speed = float(np.linalg.norm(jump))
    pause = float(np.linalg.norm(hold))
    if speed < 0.85 or pause > min(0.2, 0.18 * speed):
        return None
    for adjacent in (incoming, outgoing):
        length = np.linalg.norm(adjacent)
        if not 0.12 <= length <= speed or adjacent @ jump < 0.7 * length * speed:
            return None
    if speed < 1.35 * (np.linalg.norm(incoming) + np.linalg.norm(outgoing)) / 2:
        return None
    return pause, speed


def _clusters(hits, boxes):
    """Group overlapping patches without combining distant areas of the frame."""
    pending = set(hits)
    x, y, r, s = boxes.T
    while pending:
        stack = [min(pending)]
        pending.remove(stack[0])
        group = []
        while stack:
            i = stack.pop()
            group.append(i)
            overlap = (x < r[i]) & (r > x[i]) & (y < s[i]) & (s > y[i])
            near = pending.intersection(np.flatnonzero(overlap))
            stack.extend(near)
            pending.difference_update(near)
        if len(group) < min(2, len(boxes)):
            continue
        left, top = boxes[group, :2].min(axis=0)
        right, bottom = boxes[group, 2:].max(axis=0)
        limits = list(map(int, [left, top, right, bottom]))
        pause, jump = np.median([hits[k] for k in group], axis=0)
        yield dict(
            roi=limits,
            support=len(group),
            jump_px=round(float(jump), 3),
            hold_px=round(float(pause), 3),
        )


def _scan(frames, regions, offset):
    """Screen a view by local intensity change before estimating translations."""
    boxes = np.array(regions)
    x, y, right, bottom = boxes.T
    area = (right - x) * (bottom - y)

    def means(image):
        sums = np.pad(image, ((1, 0), (1, 0))).cumsum(0, dtype=float).cumsum(1)
        return (
            sums[bottom, right] - sums[bottom, x] - sums[y, right] + sums[y, x]
        ) / area

    texture = np.array([means(f * f) - means(f) ** 2 for f in frames])
    change = np.array([means(np.abs(a - b)) for a, b in zip(frames, frames[1:])])
    checked = 0
    events = []
    for i in range(2, len(frames) - 2):
        usable = texture[i] >= 8**2
        checked += int(usable.any())
        previous, hold, jump, following = change[i - 2 : i + 2]
        candidates = np.flatnonzero(
            usable
            & (hold < np.minimum(1.5, 0.2 * jump))
            & (jump >= 4)
            & (np.minimum(previous, following) >= 1.0)
        )
        hits = {}
        for k in candidates:
            if result := _stall(frames[i - 2 : i + 3], regions[k]):
                hits[k] = result
        for item in _clusters(hits, boxes):
            frame = i + offset
            events.append(dict(before=frame - 1, hold=frame, after=frame + 1, **item))
    events.sort(key=lambda event: (event["hold"], event["roi"]))
    return events, checked


def analyze_stutter(gray, fps, starts, *, roi=None):
    """Screen 160×90 uint8 frames in display order for one-frame hold/jump cues.

    starts lists the first frame of each view. The optional pixel ROI uses
    [left, top, right, bottom) bounds. Frame indices are zero-based. Coverage
    counts possible five-frame centers and those with at least one textured
    patch. Patches inside the ROI may search four pixels beyond it for motion.
    The frame rate must be valid. This scan measures frame cadence, so every
    event covers the same three consecutive frames at any rate. The estimated
    jump and hold are median displacements in thumbnail pixels. Multiple
    disconnected areas can report the same frame. Group by hold for timing.
    A clear status means no supported event within the checked windows.
    This scan does not determine artistic intent or certify the whole shot.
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
    roi = (0, 0, 160, 90) if roi is None else tuple(roi)
    if (
        len(roi) != 4
        or not all(isinstance(n, Integral) and not isinstance(n, bool) for n in roi)
        or not (0 <= roi[0] < roi[2] <= 160 and 0 <= roi[1] < roi[3] <= 90)
    ):
        raise ValueError("Invalid search region")
    regions = _regions(tuple(map(int, roi)))
    events = []
    eligible = checked = 0
    starts = list(map(int, starts))
    for start, stop in zip(starts, starts[1:] + [len(gray)]):
        eligible += max(0, stop - start - 4)
        if not regions or stop - start < 5:
            continue
        # Include two neighboring frames on each side. Keep memory bounded
        # for long takes without crossing a cut or counting a center twice.
        for first in range(start, stop - 4, 128):
            chunk = gray[first : min(first + 132, stop)].astype(np.float32)
            found, count = _scan(chunk, regions, first)
            events.extend(found)
            checked += count
    return dict(
        events=events,
        coverage=dict(
            frames=len(gray), eligible=eligible, checked=checked, regions=len(regions)
        ),
        status="issue"
        if events
        else "clear"
        if checked and checked >= 0.8 * eligible
        else "unverified",
    )
