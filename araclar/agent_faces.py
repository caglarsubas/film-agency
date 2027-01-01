"""Transient on-device pose and gesture measurements on a previously verified MP4.

These cues do not establish identity, gaze targets, emotion or approval. Callers
supply an upright local source already bound to the project and source digest.
"""
import atexit
from functools import lru_cache
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


_INPUT = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0"]
_LIMITS = {"pitch": (-0.7, 0.7), "yaw": (-1.4, 1.4), "iris_left": (-0.5, 0.5),
           "iris_right": (-0.5, 0.5), "mouth": (0, 1)}


@lru_cache(maxsize=1)
def _helper():
    # Compile once per worker. Only the binary is cached, never media or observations.
    # The swiftc shim can open an installation prompt on an unconfigured Mac.
    subprocess.run(["/usr/bin/xcode-select", "-p"], check=True, timeout=10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    folder = TemporaryDirectory(prefix="review-vision-")
    try:
        binary = Path(folder.name)/"measure"
        subprocess.run(["/usr/bin/swiftc", str(Path(__file__).with_suffix(".swift")), "-o", str(binary)],
                       check=True, timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except BaseException:
        folder.cleanup()
        raise
    atexit.register(folder.cleanup)
    return str(binary)


def _number(value, lower, upper):
    return type(value) in (int, float) and isfinite(value) and lower <= value <= upper


def _detections(line, native_width):
    rows = json.loads(line)
    if not isinstance(rows, list):
        raise ValueError("Invalid sensor data")
    valid = []
    for row in rows:
        if not isinstance(row, dict) or not all(_number(row.get(k), 0, 1) for k in ("x", "y", "w", "h")):
            continue
        if (row["w"]*native_width < 24 or row["h"] <= 0 or
                row["x"]+row["w"] > 1 or row["y"]+row["h"] > 1):
            continue
        box = {key: row[key] for key in ("x", "y", "w", "h")}
        for name, bounds in _LIMITS.items():
            value = row.get(name)
            box[name] = value if _number(value, *bounds) else None
        valid.append(box)
    return sorted(valid, key=lambda r: r["x"]+r["w"]/2)


def _scan(path, start, end):
    probe = ["ffprobe", *_INPUT, "-select_streams", "v:0", "-show_entries",
             "stream=width,height:stream_side_data=rotation", "-of", "json", str(path)]
    data = subprocess.run(probe, check=True, capture_output=True, timeout=30)
    stream, = json.loads(data.stdout)["streams"]
    if any(float(info.get("rotation", 0)) % 360 for info in stream.get("side_data_list", [])):
        raise ValueError("Unsupported orientation")
    width, height = stream["width"], stream["height"]
    if not (24 <= width <= 8192 and 24 <= height <= 8192):
        raise ValueError("Unsupported dimensions")
    scale = min(2.0, 1920/max(width, height))
    w, h = round(width*scale), round(height*scale)
    # Preserve presentation-frame indices, including repeated images.
    filters = f"trim=start_frame={start}:end_frame={end},scale={w}:{h}"
    cmd = ["ffmpeg", "-nostdin", "-xerror", *_INPUT, "-threads", "2", "-filter_threads", "1",
           "-noautorotate", "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn",
           "-vf", filters, "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    helper = _helper()
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
        try:
            result = subprocess.run([helper, str(w), str(h)], stdin=decoder.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
                                    timeout=180+(end-start)//5)
            decoder.stdout.close()
            decoder.wait(timeout=5)
        except BaseException:
            decoder.kill()
            raise
    if decoder.returncode:
        raise ValueError("Incomplete decode")
    # strict=True rejects short reads. No partial row may shift onto a different frame.
    return {i: _detections(line, min(width, w))
            for i, line in zip(range(start, end), result.stdout.splitlines(), strict=True)}


def faces(path: Path, start: int, end: int) -> dict[int, list[dict]]:
    """Measure every frame in [start, end). Empty lists mean no usable evidence.

    x,y are the top-left corner. w,h are fractions of image dimensions. Pitch
    (up positive) and yaw (screen right positive) are radians. Iris offsets use
    eye widths from the midpoint. Mouth aperture uses face widths. Unavailable
    measurements are None. Row order is spatial and must not be treated as a track.
    """
    if type(start) is not int or type(end) is not int or not (0 <= start < end and end-start <= 3600):
        raise ValueError("Expected a bounded source window")
    try:
        source = Path(path)
        if (sys.platform == "darwin" and source.suffix.lower() in (".mp4", ".mov", ".m4v")
                and not source.is_symlink() and source.is_file()):
            return _scan(source.resolve(strict=True), start, end)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, subprocess.SubprocessError):
        pass
    return {n: [] for n in range(start, end)}
