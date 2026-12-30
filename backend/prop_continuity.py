"""Offline measurement of light, isolated rectangular props on a dark locked set.

Opt in only for an unobstructed overhead grid. Counts describe visible slots,
never hand identity, performance quality or permission to use a take.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Inventory:
    opening: tuple[int, ...]
    closing: tuple[int, ...]
    # First frame of each sustained vacancy, ordered by source time.
    vacancies: tuple[int, ...]
    issues: tuple[str, ...]


def _runs(mask):
    import numpy as np

    change = np.diff(np.r_[0, mask.astype("int8"), 0])
    return zip(np.flatnonzero(change == 1), np.flatnonzero(change == -1), strict=True)


def _grid(mask):
    h, w = mask.shape
    rows, boxes = [], []
    for top, bottom in _runs(mask.sum(axis=1) > w * 0.042):
        if bottom - top < h * 0.064:
            continue
        row = []
        for left, right in _runs(mask[top:bottom].mean(axis=0) > 0.68):
            if right - left < w * 0.054:
                continue
            if (
                left == 0
                or right == w
                or top == 0
                or bottom == h
                or right - left > w * 0.22
                or mask[top:bottom, left:right].mean() < 0.84
            ):
                return None
            row.append((top, bottom, left, right))
        if row:
            rows.append(len(row))
            boxes.extend(row)
    # Need neighboring props of comparable size to establish stable scale.
    if len(boxes) < 2:
        return None
    for sizes in ([b - a for a, b, _, _ in boxes], [r - left for _, _, left, r in boxes]):
        if max(sizes) > 1.25 * min(sizes):
            return None
    return tuple(rows), boxes


def _near(a, b):
    return all(abs(v - u) <= (a[1] - a[0]) * 0.12 for u, v in zip(a, b, strict=True))


def _stable(grids):
    first = grids[0]
    if first is None:
        return False
    return all(
        g and g[0] == first[0] and all(_near(a, b) for a, b in zip(first[1], g[1], strict=True))
        for g in grids[1:]
    )


def inspect_grid(frames, *, expected_rows, pickups=1, settle=4):
    """Check a right-to-left bottom-row pickup. Return None for insufficient coverage.

    Repositioning is ambiguous. Preserve absolute counts separately from the
    action delta, and never treat a transient occlusion as another pickup.
    """
    import numpy as np

    if (
        not expected_rows
        or any(type(n) is not int or n < 1 for n in expected_rows)
        or type(pickups) is not int
        or not 0 <= pickups <= expected_rows[-1]
        or type(settle) is not int
        or settle < 2
    ):
        raise ValueError("Invalid prop brief")
    shape = None
    opening, closing, traces = [], [], []
    for n, frame in enumerate(frames):
        if (
            frame.ndim not in (2, 3)
            or (frame.ndim == 3 and frame.shape[2] != 3)
            or frame.dtype != np.uint8
            or (shape and frame.shape != shape)
        ):
            raise ValueError("Expected fixed-size gray or RGB8 frames")
        shape = frame.shape
        mask = (
            frame > 152
            if frame.ndim == 2
            else (frame[:, :, 0] > 167) & (frame[:, :, 1] > 151) & (frame[:, :, 2] > 117)
        )
        grid = _grid(mask) if n < settle else None
        if n < settle:
            opening.append(grid)
            if not opening[-1]:
                return None
        closing.append(mask)
        if len(closing) > settle:
            closing.pop(0)
        traces.append([float(mask[t:b, left:r].mean()) for t, b, left, r in opening[0][1]])
    closing = [_grid(m) for m in closing]
    if len(traces) < settle * 2 or not _stable(opening) or not _stable(closing):
        return None

    start, boxes = opening[0]
    end, remaining = closing[-1]
    slots = [i for i, a in enumerate(boxes) if not any(_near(a, b) for b in remaining)]
    if len(remaining) + len(slots) != len(boxes):
        return None  # New or displaced slots, camera drift or a different setup.
    vacancies = []
    for i in slots:
        last = max(n for n, row in enumerate(traces) if row[i] > 0.15)
        if last + settle >= len(traces):
            return None
        vacancies.append(last + 1)
    issues = []
    if sum(start) != sum(expected_rows):
        issues.append("inventory")
    if start != tuple(expected_rows):
        issues.append("layout")
    if len(slots) != pickups:
        issues.append("quantity")
    # A surplus row can make the last observed object the wrong one.
    # Compare against the scripted row and column, even on a single pickup.
    coordinates = [(row, col) for row, size in enumerate(start) for col in range(size)]
    targets = {(len(expected_rows) - 1, expected_rows[-1] - i - 1) for i in range(pickups)}
    if any(coordinates[i] not in targets for i in slots):
        issues.append("position")
    return Inventory(start, end, tuple(sorted(vacancies)), tuple(issues))
