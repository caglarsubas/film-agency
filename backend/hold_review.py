"""Review whole-frame hold cues on the same decoded gray thumbnails.

Use scan(path, edit, observer=partial(review_holds, signals=signals)) with
signals from the same source and edition. A local change can be camera motion,
lighting or compression. Even identical thumbnails do not establish a defect.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median_low
from typing import Literal

from backend.after_cut import HEIGHT, PIXELS, WIDTH, Signal


# Overlap tiles by half their width so a small gesture crossing a grid line
# still occupies one tile. Thresholds are in 8-bit luma at the scanner scale.
TILE = 10
LUMA_STEP = 10
MIN_CHANGED = 8


@dataclass(frozen=True)
class HoldReview:
    frame: int
    through: int
    state: Literal["identical_gray", "regional_change", "weak_signal"]
    changed_pixels: int
    sample_frame: int | None
    region: tuple[int, int, int, int] | None  # x, y, width, height


def _median_frame(samples):
    # A single noisy frame, including the first frame, cannot set the baseline.
    return bytes(sorted(pixel)[1] for pixel in zip(*samples, strict=True))


def _peak(reference, current):
    # Remove common brightness drift before looking for regional changes.
    shift = median_low(b - a for a, b in zip(reference[::11], current[::11], strict=True))
    stride = TILE // 2
    cells = [[0] * (WIDTH // stride) for _ in range(HEIGHT // stride)]
    for i, (a, b) in enumerate(zip(reference, current, strict=True)):
        if abs(b - a - shift) >= LUMA_STEP:
            cells[i // (WIDTH * stride)][i % WIDTH // stride] += 1

    best = 0
    region = None
    for y, (upper, lower) in enumerate(zip(cells, cells[1:])):
        for x in range(len(upper) - 1):
            count = upper[x] + upper[x+1] + lower[x] + lower[x+1]
            if count > best:
                best = count
                region = (x * stride, y * stride, TILE, TILE)
    return best, region


def _review(frames, signal):
    samples = deque(maxlen=3)
    first = next(frames)
    samples.append(first)
    identical = True
    peak, at, region = 0, None, None
    for n in range(signal.frame + 1, signal.through + 1):
        frame = next(frames)
        identical &= frame == first
        samples.append(frame)
        length = n - signal.frame + 1
        if length == 3:
            reference = _median_frame(samples)
        elif length >= 6 and (length % 3 == 0 or n == signal.through):
            # Compare with the opening sample, even if adjacent frames drift
            # too slowly to trigger the original whole-frame detector.
            count, box = _peak(reference, _median_frame(samples))
            if count > peak:
                peak, at, region = count, n - 1, box
    state = "identical_gray" if identical else "weak_signal"
    if peak >= MIN_CHANGED:
        state = "regional_change"
    return HoldReview(signal.frame, signal.through, state, peak, at, region)


def review_holds(frames: Iterable[bytes], edit, *, signals: Iterable[Signal]) -> list[HoldReview]:
    """Stream inclusive, ordered hold windows without modifying the scanner's signals."""
    def checked():
        count = 0
        for frame in frames:
            count += 1
            if len(frame) != PIXELS or count > edit.frames:
                raise ValueError("Unexpected frame size or count.")
            yield frame
        if count != edit.frames:
            raise ValueError("Incomplete decode.")

    stream = checked()
    position = 0
    results = []
    for signal in signals:
        if signal.kind != "hold":
            continue
        if (signal.frame < position or signal.through >= edit.frames
                or signal.through - signal.frame + 1 < 6):
            raise ValueError("Invalid hold interval.")
        for _ in range(position, signal.frame):
            next(stream)
        results.append(_review(stream, signal))
        position = signal.through + 1
    # A partial or oversized decode is invalid even after the last window.
    for _ in stream:
        pass
    return results
