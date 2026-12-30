"""Offline image evidence for a front-facing flight of steps."""

import numpy as np


def _flights(rows, profile):
    """Find expanding runs of narrow highlights separated by darker faces."""
    gaps = np.diff(rows)
    middles = (rows[:-1] + rows[1:]) // 2
    dimmer_edge = np.minimum(profile[rows[:-1]], profile[rows[1:]])
    dark = profile[middles] <= 0.9 * dimmer_edge
    breaks = (gaps < 4) | (gaps > 18) | ~dark
    for run in np.split(rows, np.flatnonzero(breaks) + 1):
        # A small accidental sequence inside a cluttered line field is weak
        # evidence. Allow one unrelated highlight per four matched edges.
        if len(run) < 5 or len(run) < 0.8 * len(rows):
            continue
        spacing = np.diff(run)
        change = np.diff(spacing)
        # Allow a pixel of rounding, but reject reversals, large jumps and
        # evenly spaced slats. Compare pairs to avoid a single wide last gap.
        if (
            change.min() >= -1
            and change.max() <= 3
            and np.count_nonzero(change > 0) >= 2
            and spacing[-2:].sum() >= 1.35 * spacing[:2].sum()
        ):
            yield run


def risers(gray, starts):
    """Return inclusive frame bounds and peak ridge count, or None.

    Expects 90 x 160 grayscale frames on a 0–255 scale and zero-based view
    starts. This detects an appearance cue, not actual depth or geometry.
    """
    if len(gray) < 3:
        return None

    # Average disjoint eight-column strips. A narrow bright nosing must
    # stand out on both sides and continue into the next strip within 1 px.
    profiles = gray.reshape(len(gray), 90, 20, 8).mean(axis=3).transpose(0, 2, 1)
    center = profiles[..., 2:-2]
    flank = np.maximum(profiles[..., :-4], profiles[..., 4:])
    peaks = (
        (center > profiles[..., 1:-3])
        & (center >= profiles[..., 3:-1])
        & (flank <= 110)
        & (center - flank >= np.maximum(5, 0.22 * flank))
    )
    nearby = peaks.copy()
    nearby[..., 1:] |= peaks[..., :-1]
    nearby[..., :-1] |= peaks[..., 1:]
    supported = peaks[:, :-1] & nearby[:, 1:]

    best = None
    for start, stop in zip(starts, [*starts[1:], len(gray)]):
        previous = {}
        for frame in range(start, stop):
            current = {}
            for strip in np.flatnonzero(supported[frame].sum(axis=1) >= 5):
                rows = np.flatnonzero(supported[frame, strip]) + 2
                for run in _flights(rows, profiles[frame, strip]):
                    first, count = frame, len(run)
                    for old, since, peak in previous.get(strip, ()):
                        distances = np.abs(run[:, None] - old)
                        if np.count_nonzero(distances.min(axis=1) <= 1) >= 5:
                            first, count = since, max(count, peak)
                            break
                    current.setdefault(strip, []).append((run, first, count))
                    if frame - first >= 2:
                        score = (count, frame - first)
                        if best is None or score > best[0]:
                            best = score, (first, frame, count)
            previous = current
    return best[1] if best else None
