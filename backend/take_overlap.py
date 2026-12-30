"""Offline comparison of holdouts against named reference clips, with no model or I/O."""

from dataclasses import dataclass, field

_PIXELS = 18 * 32
_QUERY_BATCH = 160
_REFERENCE_BATCH = 8192


@dataclass(frozen=True)
class Overlap:
    """A matching frame pair, indexed from zero in each original clip."""

    name: str
    mirrored: bool
    reason: str
    candidate: int
    reference: int


@dataclass
class _Evidence:
    first: tuple[int, int] | None = None
    candidates: set[int] = field(default_factory=set)
    references: set[int] = field(default_factory=set)

    def add(self, pairs, candidates, references):
        import numpy as np

        rows = np.flatnonzero(pairs.any(axis=1))
        if not rows.size:
            return
        first = int(candidates[rows[0]]), int(references[pairs[rows[0]].argmax()])
        if self.first is None or first < self.first:
            self.first = first
        if len(self.candidates) < 4:
            self.candidates.update(candidates[rows[:4]])
        if len(self.references) < 4:
            self.references.update(references[np.flatnonzero(pairs.any(axis=0))[:4]])


def _features(frames):
    import numpy as np

    if not isinstance(frames, np.ndarray) or np.ma.isMaskedArray(frames) or not frames.size:
        raise ValueError("Expected a nonempty frame array")
    if frames.shape[1:] == (90, 160) and frames.dtype == np.uint8:
        x = frames.reshape(-1, 18, 5, 32, 5).mean(axis=(2, 4)).reshape(-1, _PIXELS)
    elif frames.shape[1:] == (_PIXELS,) and frames.dtype.kind == "f":
        if not np.isfinite(frames).all() or frames.min() < 0 or frames.max() > 255:
            raise ValueError("Expected finite pooled intensity values in [0, 255]")
        x = np.array(frames, dtype=np.float64, order="C", copy=True)
    else:
        raise ValueError("Expected uint8 (n,90,160) or floating point (n,576) frames")

    x -= x.mean(axis=1, keepdims=True)
    energy = np.einsum("ij,ij->i", x, x)
    detailed = np.flatnonzero(energy > 8**2 * _PIXELS)
    return x[detailed], energy[detailed], detailed


def _threshold(a, b, rms, correlation):
    """For centered vectors either test is a lower bound on their dot product."""
    import numpy as np

    return np.minimum((a + b - _PIXELS * rms**2) / 2, correlation * np.sqrt(a * b))


class ReferenceBank:
    """Compare full-frame luma in both orientations without assuming a common frame rate.

    Keys must be unique before building the dict. Pooled inputs are row-major
    18-by-32 grids of 5-by-5 pixel means on the original 0–255 scale.
    """

    def __init__(self, references: dict):
        import numpy as np

        if not isinstance(references, dict) or not references:
            raise ValueError("Expected a nonempty reference bank")
        clips = {}
        for name, frames in references.items():
            if not isinstance(name, str) or not name.strip() or name != name.strip() or name in clips:
                raise ValueError("Expected distinct nonblank reference IDs")
            clips[name] = _features(frames)
        self._names = tuple(clips)
        self._ends = np.cumsum([len(index) for _, _, index in clips.values()])
        self._frames, self._energy, self._index = map(np.concatenate, zip(*clips.values()))

    def match(self, frames) -> Overlap | None:
        """Return a strong pair or evidence from four distinct indices on each side."""
        import numpy as np

        x, energy, index = _features(frames)
        # Keep separate evidence per source and orientation across batch boundaries.
        evidence = {}
        for start in range(0, len(x), _QUERY_BATCH):
            block = slice(start, start + _QUERY_BATCH)
            query = x[block]
            flipped = query.reshape(-1, 18, 32)[:, :, ::-1].reshape(-1, _PIXELS)
            both = np.concatenate((query, flipped))
            a = np.tile(energy[block], 2)
            strong_pair = None
            for lo in range(0, len(self._frames), _REFERENCE_BATCH):
                span = slice(lo, lo + _REFERENCE_BATCH)
                b = self._energy[span]
                dots = both @ self._frames[span].T
                pairs = dots > _threshold(a[:, None], b, 7, 0.978)
                if not pairs.any():
                    continue
                q, r = np.nonzero(pairs)
                strong = dots[q, r] > _threshold(a[q], b[r], 2.5, 0.997)
                if strong.any():
                    q, r = q[strong], r[strong]
                    i = (q % len(query)).argmin()
                    pair = int(index[start + q[i] % len(query)]), bool(q[i] >= len(query)), int(lo + r[i])
                    if strong_pair is None or pair < strong_pair:
                        strong_pair = pair
                    if pair[:2] == (index[start], False):
                        break
                    continue
                if strong_pair is not None:
                    continue

                # Each source owns a contiguous range in the packed bank.
                for source in np.unique(self._ends.searchsorted(lo + r, side="right")):
                    name = self._names[source]
                    left = max(lo, self._ends[source - 1] if source else 0)
                    right = min(lo + len(b), self._ends[source])
                    hits = pairs[:, left - lo : right - lo]
                    for mirrored, mask in enumerate(np.split(hits, 2)):
                        group = evidence.setdefault((name, bool(mirrored)), _Evidence())
                        group.add(mask, index[block], self._index[left:right])

            if strong_pair is not None:
                candidate, mirrored, position = strong_pair
                name = self._names[self._ends.searchsorted(position, side="right")]
                return Overlap(name, mirrored, "frame", candidate, int(self._index[position]))
            for (name, mirrored), group in evidence.items():
                if len(group.candidates) >= 4 and len(group.references) >= 4:
                    return Overlap(name, mirrored, "sequence", *group.first)
        return None
