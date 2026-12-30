"""Offline head orientation cues, never identity, exact pupil position or eye contact.

Windows are zero-based, stop exclusive. Choose one person's face per ROI, and
split on every cut. The operator must establish camera geometry independently.
Only sampling needs macOS Vision. Analysis also accepts saved sample() rows.
"""

import json
from math import isfinite
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory


# Rectangles revision 3 exposes continuous yaw and pitch in radians. Landmark
# detection alone can return quantized yaw and no pitch. Keep only scalar cues.
_VISION = r"""
import Vision
import Foundation
let w = Int(CommandLine.arguments[1])!
let h = Int(CommandLine.arguments[2])!
let stream = FileHandle.standardInput
let detector = VNDetectFaceRectanglesRequest()
detector.revision = VNDetectFaceRectanglesRequestRevision3
func read() throws -> Data? {
    var data = Data()
    while data.count < w*h*3 {
        guard let b = try stream.read(upToCount:w*h*3-data.count), !b.isEmpty else { return nil }
        data.append(b)
    }
    return data
}
func tones(_ rgb:Data, _ box:CGRect, _ region:VNFaceLandmarkRegion2D?) -> [Int] {
    guard let pts = region?.normalizedPoints, pts.count >= 6 else { return [] }
    let xs = pts.map { Int(((box.minX + $0.x * box.width) * Double(w)).rounded()) }
    let ys = pts.map { Int(((1-box.minY - $0.y * box.height) * Double(h)).rounded()) }
    let l = xs.min()!, r = xs.max()!, t = ys.min()!, b = ys.max()!
    guard l >= 0, r < w, t >= 0, b < h, r-l >= 12, b-t >= 4 else { return [] }
    var result = [Int]()
    for x in l...r {
        var sum = 0
        for y in t...b { sum += Int(rgb[3*(y*w+x)+1]) }
        result.append(sum / (b-t+1))
    }
    return result
}
while let rgb = try read() {
    try autoreleasepool {
        let provider = CGDataProvider(data:rgb as CFData)!
        let image = CGImage(width:w, height:h, bitsPerComponent:8, bitsPerPixel:24, bytesPerRow:w*3,
            space:CGColorSpaceCreateDeviceRGB(), bitmapInfo:CGBitmapInfo(rawValue:0), provider:provider,
            decode:nil, shouldInterpolate:false, intent:.defaultIntent)!
        let handler = VNImageRequestHandler(cgImage:image)
        try handler.perform([detector])
        let lm = VNDetectFaceLandmarksRequest()
        lm.inputFaceObservations = detector.results
        try handler.perform([lm])
        let faces = (lm.results ?? []).compactMap { face -> [String:Any]? in
            guard let yaw = face.yaw, let pitch = face.pitch, let roll = face.roll,
                  let pts = face.landmarks else { return nil }
            let b = face.boundingBox
            return ["x":b.midX, "y":1-b.midY, "fraction":b.width, "confidence":face.confidence,
                    "yaw":yaw, "pitch":pitch, "roll":roll, "eyes":[tones(rgb,b,pts.leftEye),tones(rgb,b,pts.rightEye)]]
        }
        let line = try JSONSerialization.data(withJSONObject:faces)
        FileHandle.standardOutput.write(line + Data([10]))
    }
}
"""


def _bias(tones):
    """Normalized dark-region centroid. Reject flat fields and edge shadows."""
    if len(tones) < 12 or max(tones) - min(tones) < 25:
        return None
    peak = max(tones)
    weights = [peak - t for t in tones]
    if max(weights[0], weights[-1]) > 0.8 * max(weights):
        return None
    return 2 * sum(i * w for i, w in enumerate(weights)) / ((len(weights) - 1) * sum(weights)) - 1


def sample(path, first, stop, *, stride=3, roi=(0.0, 0.0, 1.0, 1.0)):
    """Read a local upright MP4. ROI uses normalized left/top/right/bottom in encoded pixels."""
    left, top, right, bottom = roi
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("Invalid face region")
    if not all(type(i) is int for i in (first, stop, stride)) or not (0 <= first < stop and stride > 0):
        raise ValueError("Invalid frame interval")
    frames = range(first, stop, stride)
    source = Path(path).resolve(strict=True)
    if not source.is_file() or source.suffix.lower() not in (".mp4", ".mov") or len(frames) > 1200:
        raise ValueError("Use a local video and a short window")
    opts = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0"]
    probe = [
        "ffprobe",
        *opts,
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=p=0",
        str(source),
    ]
    width, height = map(int, subprocess.check_output(probe, timeout=15).split(b","))
    # More detector samples do not increase the original face resolution.
    if not (1 <= width <= 8192 and 1 <= height <= 8192):
        raise ValueError("Unsupported video dimensions")
    scale = min(2.0, 1920 / max(width, height))
    w, h = round(width * scale), round(height * scale)
    if min(w, h) < 24:
        raise ValueError("Frame too small")
    filters = rf"trim=start_frame={first}:end_frame={stop},select=not(mod(n\,{stride})),scale={w}:{h}"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-xerror",
        *opts,
        "-threads",
        "1",
        "-filter_threads",
        "1",
        "-noautorotate",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        filters,
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    with TemporaryDirectory() as folder:
        helper = Path(folder) / "face.swift"
        helper.write_text(_VISION)
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
            try:
                lines = subprocess.check_output(
                    ["/usr/bin/swift", str(helper), str(w), str(h)], stdin=decoder.stdout, timeout=180
                ).splitlines()
            except BaseException:
                decoder.kill()
                raise
    if decoder.returncode or len(lines) != len(frames):
        raise ValueError("Incomplete face scan")
    result = []
    for n, line in zip(frames, lines, strict=True):
        faces = [f for f in json.loads(line) if left <= f["x"] < right and top <= f["y"] < bottom]
        row = {"frame": n}
        if len(faces) == 1:
            face = faces[0]
            face["width"] = face.pop("fraction") * min(w, width)
            face["bias"] = [_bias(v) for v in face.pop("eyes")]
            row.update(face)
        result.append(row)
    return result


def _track(rows):
    if any(type(r["frame"]) is not int or r["frame"] < 0 for r in rows):
        raise ValueError("Invalid frame")
    steps = [b["frame"] - a["frame"] for a, b in zip(rows, rows[1:])]
    if steps and min(steps) <= 0:
        raise ValueError("Use chronological frames")
    visible = [
        r
        for r in rows
        if r.get("width", 0) >= 24
        and 0.58 <= r["confidence"] <= 1
        and 0 <= r["x"] <= 1
        and 0 <= r["y"] <= 1
        and abs(r["roll"]) <= 0.45
        and abs(r["yaw"]) <= 1.4
        and abs(r["pitch"]) <= 0.7
        and isfinite(r["width"])
    ]
    if len(visible) < max(4, 0.55 * len(rows)):
        return [], "insufficient_visibility"
    stride = median(steps)
    if (
        visible[0]["frame"] - rows[0]["frame"] > 2 * stride
        or rows[-1]["frame"] - visible[-1]["frame"] > 2 * stride
    ):
        return [], "occluded_boundary"
    for a, b in zip(visible, visible[1:]):
        if max(abs(a[c] - b[c]) for c in ("x", "y")) > 0.12 or not 0.7 < a["width"] / b["width"] < 1.43:
            return [], "view_change"
        if b["frame"] - a["frame"] > 3 * stride:
            return [], "tracking_gap"
    return visible, None


def _direction(rows):
    track, reason = _track(rows)
    if reason:
        return dict(direction=None, reason=reason)
    votes = []
    for row in track:
        yaw = row["yaw"]
        if abs(yaw) >= 0.28:
            votes.append((row["frame"], yaw, "head"))
        elif abs(yaw) <= 0.15 and row["width"] >= 64 and abs(row["pitch"]) < 0.25:
            # Only paired, sustained contrast in a nearly frontal face can
            # suggest a side. Lids, lighting and glasses can confound it.
            a, b = row.get("bias", (None, None))
            if (
                a is not None
                and b is not None
                and a * b > 0
                and min(abs(a), abs(b)) >= 0.09
                and max(abs(a), abs(b)) <= 0.55
                and abs(a + b) >= 0.32
            ):
                votes.append((row["frame"], a + b, "eye_contrast"))
    if len(votes) < max(4, 0.65 * len(track)) or len({v > 0 for _, v, _ in votes}) != 1:
        return dict(direction=None, reason="weak_or_changing_direction")
    contrast = any(method == "eye_contrast" for _, _, method in votes)
    return dict(
        direction="right" if votes[0][1] > 0 else "left",
        frames=[f for f, _, _ in votes],
        method="eye_contrast" if contrast else "head",
        confidence="low" if contrast else "moderate",
    )


def directions(left_rows, right_rows, *, same_axis=False):
    """Report coarse screen directions. Agreement is a review cue, never a verdict."""
    a, b = _direction(left_rows), _direction(right_rows)
    reason = (a.get("reason") or b.get("reason")) if same_axis else "axis_unverified"
    state = "uncertain" if reason else "same_direction" if a["direction"] == b["direction"] else "opposed"
    return dict(state=state, reason=reason, left=a, right=b)


def head_lift(rows, *, deadline, stable_view=False):
    """Find a sustained upward change in pitch, not a turn toward another person."""
    if type(deadline) is not int or deadline < 0:
        raise ValueError("Expected a zero-based deadline")
    track, reason = _track(rows)
    result = dict(state="uncertain", reason=reason, onset=None)
    if not stable_view:
        return dict(result, reason="view_unverified")
    if reason:
        return result
    if len(track) < 6 or deadline < track[3]["frame"] or deadline > rows[-1]["frame"]:
        return dict(result, reason="insufficient_window")
    stride = median(b["frame"] - a["frame"] for a, b in zip(rows, rows[1:]))
    baseline = median(r["pitch"] for r in track[:3])
    result.update(baseline=round(baseline, 3), frames=[r["frame"] for r in track])
    before = [r for r in track if r["frame"] <= deadline]
    if deadline - before[-1]["frame"] >= stride:
        return dict(result, reason="occluded_at_deadline")
    result.update(deadline_pitch=round(median(r["pitch"] for r in before[-3:]), 3))
    if baseline < 0.09:
        return dict(result, reason="no_downward_baseline")
    for i in range(3, len(track) - 2):
        run = track[i : i + 3]
        if all(r["pitch"] <= min(0.04, baseline - 0.14) for r in run):
            if run[-1]["frame"] - run[0]["frame"] > 2 * stride:
                continue
            if abs(median(r["yaw"] for r in run) - median(r["yaw"] for r in track[:3])) > 0.5:
                return dict(result, reason="turn_confounds_pitch")
            onset = run[0]["frame"]
            if track[i - 1]["frame"] < deadline < onset and onset - track[i - 1]["frame"] > stride:
                return dict(result, reason="ambiguous_onset")
            return dict(
                result, state="lift" if onset <= deadline else "late_lift", onset=onset, confidence="moderate"
            )
    if any(r["pitch"] <= min(0.04, baseline - 0.14) for r in track[-2:]):
        return dict(result, reason="incomplete_lift")
    # A rise from a deep bow can be substantial even if the chin never
    # reaches level. Keep it separate from a full lift or eye contact.
    if baseline >= 0.35:
        for i in range(3, len(track) - 2):
            run = track[i:i+3]
            if not all(0.04 < r["pitch"] <= baseline - 0.20 for r in run):
                continue
            if run[-1]["frame"] - track[i-1]["frame"] > 3 * stride:
                continue
            if max(abs(r["yaw"] - track[0]["yaw"]) for r in run) > 0.35:
                return dict(result, reason="turn_confounds_pitch")
            onset = run[0]["frame"]
            return dict(result, state="partial_lift", onset=onset, by_deadline=onset <= deadline,
                        confidence="low")
    return dict(result, state="no_clear_lift", confidence="low")
