"""Local-only visual exclusion for independent review. A negative match never grants approval."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
from typing import TYPE_CHECKING
from zipfile import BadZipFile, ZipFile

from backend.take_overlap import ReferenceBank

if TYPE_CHECKING:
    import numpy as np


_MAX_FRAMES = 7200
_PIXELS = 18 * 32
_MAX_BANK_FRAMES = 300_000
_INPUT = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0"]


def _local(path, suffixes, limit):
    if (not isinstance(path, Path) or not path.is_absolute() or path.suffix.lower() not in suffixes
            or path.is_symlink() or not path.is_file() or path.resolve(strict=True) != path):
        raise ValueError("Expected a regular local file")
    info = path.stat()
    if (not 0 < info.st_size <= limit or getattr(info, "st_flags", 0) & 0x40000000
            or not getattr(info, "st_blocks", 1)):
        raise ValueError("Unavailable or oversized local file")
    return info


def _run(args, stream, timeout):
    stream.seek(0)
    try:
        proc = subprocess.run(args, stdin=stream, capture_output=True, timeout=timeout,
                              env={"PATH": os.environ["PATH"]})
    except (subprocess.TimeoutExpired, OSError):
        raise ValueError("Local video decoder unavailable") from None
    if proc.returncode or proc.stderr:
        raise ValueError("Cannot verify local video")
    return proc.stdout


def signature(path: Path) -> np.ndarray:
    """Decode all frames, including handles. Return float32 (N, 576) pooled luma."""
    import numpy as np

    before = _local(path, {".mov", ".mp4", ".m4v"}, 2 << 30)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        current = os.fstat(stream.fileno())
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(before, current):
            raise ValueError("Media changed before decode")
        probe = _run(["ffprobe", *_INPUT, "-select_streams", "V:0", "-show_entries",
                      "stream=width,height,nb_frames", "-of", "json", "/dev/fd/0"], stream, 30)
        try:
            video, = json.loads(probe)["streams"]
            width, height, count = (int(video[key]) for key in ("width", "height", "nb_frames"))
        except (TypeError, KeyError, ValueError):
            raise ValueError("Missing video dimensions or frame count") from None
        if not (0 < width <= 8192 and 0 < height <= 8192 and 0 < count <= _MAX_FRAMES):
            raise ValueError("Unsupported media dimensions or length")
        raw = _run(["ffmpeg", "-nostdin", "-xerror", "-threads", "2", "-filter_threads", "1",
                    *_INPUT, "-i", "/dev/fd/0", "-map", "0:V:0", "-an", "-sn", "-dn",
                    "-vf", "scale=160:90:flags=area,format=gray", "-fps_mode", "passthrough",
                    "-frames:v", str(count + 1), "-f", "rawvideo", "pipe:1"], stream, 180)
        after = path.lstat()
        if (len(raw) != count * 90 * 160 or not os.path.samestat(before, after)
                or before.st_ctime_ns != after.st_ctime_ns or before.st_size != after.st_size):
            raise ValueError("Incomplete or changed local video")
    frames = np.frombuffer(raw, np.uint8).reshape(count, 18, 5, 32, 5)
    return frames.mean((2, 4), dtype=np.float32).reshape(count, _PIXELS)


def _validated(features, limit):
    import numpy as np

    if (not isinstance(features, np.ndarray) or np.ma.isMaskedArray(features)
            or features.shape[1:] != (_PIXELS,) or not 0 < len(features) <= limit
            or features.dtype.kind != "f" or not np.isfinite(features).all()
            or features.min() < 0 or features.max() > 255):
        raise ValueError("Invalid pooled luma")
    return np.asarray(features, dtype=np.float32, order="C")


def _load(path):
    import numpy as np

    size = _MAX_BANK_FRAMES * (_PIXELS * 4 + 8) + 4096
    _local(path, {".npz"}, size)
    try:
        with ZipFile(path) as archive:
            if (sorted(archive.namelist()) != ["ends.npy", "features.npy"]
                    or sum(item.file_size for item in archive.infolist()) > size):
                raise ValueError("Invalid bank layout")
        with np.load(path, allow_pickle=False) as data:
            frames, ends = data["features"], data["ends"]
    except (BadZipFile, EOFError, OSError, ValueError):
        raise ValueError("Unreadable exclusion bank") from None
    frames = _validated(frames, _MAX_BANK_FRAMES)
    if (ends.ndim != 1 or not ends.size or ends.dtype != np.int64 or ends[0] <= 0
            or ends[-1] != len(frames) or np.any(ends[1:] <= ends[:-1])):
        raise ValueError("Invalid exclusion bank clip boundaries")
    return frames, ends


def _coarse(x):
    """Small, centered unit vectors for finding possible partially patched frames."""
    import numpy as np

    y = x.reshape(-1, 6, 3, 8, 4).mean((2, 4)).reshape(-1, 48)
    y -= y.mean(axis=1, keepdims=True)
    return y / np.maximum(1, np.linalg.norm(y, axis=1, keepdims=True))


def _uncertain(frames, coarse, candidate):
    """Hold borderline pairs for review without upgrading them to confirmed matches."""
    import numpy as np

    for pos in range(0, len(candidate), 64):
        block = candidate[pos:pos+64]
        flipped = block.reshape(-1, 18, 32)[:, :, ::-1].reshape(-1, _PIXELS)
        query = np.concatenate((block, flipped))
        small = _coarse(query)
        for lo in range(0, len(coarse), 8192):
            rows, cols = np.nonzero(small @ coarse[lo:lo+8192].T > .92)
            for start in range(0, len(rows), 512):
                part = slice(start, start+512)
                delta = query[rows[part]] - frames[lo + cols[part]]
                delta -= np.median(delta, axis=1, keepdims=True)
                # A localized repair can leave most of a detailed picture unchanged.
                if (np.any(np.mean(np.abs(delta) <= 4, axis=1) >= .80)
                        or np.any(np.mean(delta * delta, axis=1) < 49)):
                    return True
    return False


class Bank:
    """Frozen NPZ of float32 features and cumulative int64 ends, plus session-local additions."""

    def __init__(self, path: Path):
        frames, ends = _load(path)
        self._parts = []
        group_start = 0
        # Keep source boundaries intact so separate clips never pool weak evidence.
        start = 0
        group = {}
        for index, stop in enumerate(ends):
            group[str(index)] = frames[start:stop]
            start = int(stop)
            if start - group_start >= 16_384 or index == len(ends) - 1:
                self._parts.append(ReferenceBank(group))
                group_start = start
                group = {}
        self._screens = [(frames, _coarse(frames))]

    def add(self, features: np.ndarray) -> None:
        """Remember an entire source for subsequent checks without modifying the frozen file."""
        x = _validated(features, _MAX_FRAMES).copy()
        self._parts.append(ReferenceBank({"added": x}))
        self._screens.append((x, _coarse(x)))

    def match(self, features: np.ndarray) -> str | None:
        """Compare every frame in either orientation and arbitrary temporal order."""
        x = _validated(features, _MAX_FRAMES)
        if any(part.match(x) is not None for part in reversed(self._parts)):
            return "overlap"
        detailed = x[x.std(axis=1) > 8]
        if len(detailed) < 4 or any(_uncertain(f, c, detailed) for f, c in reversed(self._screens)):
            return "ambiguous"
        return None
