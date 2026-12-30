"""Attach local macOS Vision landmarks to a pinned take scan request on stdin."""

import json
from pathlib import Path
import subprocess
import sys

from fastapi import HTTPException

from backend import library
from backend.semantic_scan import digest
from backend.take_motion import FrameLandmarks, Landmarks
from backend.take_scan import Brief


def attach(spec):
    brief = Brief.model_validate(spec["brief"])
    if not brief.needs_pose or "landmarks" in spec:
        raise ValueError("Expected pose-based check without existing landmarks")
    catalog = library.Catalog.model_validate_json(Path(spec["catalog"]).read_bytes())
    project = library.select(catalog.projects, spec["project"])
    work = library.select(project.works, spec["work"])
    clip = library.select(work.clips, spec["clip"])
    key = library.reference_key(project.id, work, clip)
    path = Path(spec["video"]).resolve(strict=True)
    if (
        clip.group != "take"
        or (brief.motion and clip.fps != 24)
        or spec["take_key"] != key
        or path.suffix.lower() != ".mp4"
        or path.stat().st_size != clip.source.size
        or digest(path) != clip.source.sha256
    ):
        raise ValueError("Expected the pinned take and supported frame rate")
    scale = 640 / max(clip.width, clip.height)
    width, height = round(clip.width * scale), round(clip.height * scale)
    helper = Path(__file__).resolve().parents[1] / "araclar" / "pose.swift"
    schema = FrameLandmarks if brief.shot and brief.shot.dense_pose else Landmarks
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "1",
        "-filter_threads",
        "1",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        f"scale={width}:{height}:flags=area,format=rgb24",
        "-fps_mode",
        "passthrough",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "-",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
        lines = subprocess.check_output(
            ["/usr/bin/swift", str(helper), str(width), str(height), str(schema.stride)],
            stdin=decoder.stdout,
            stderr=subprocess.DEVNULL,
        ).splitlines()
    if decoder.returncode or not lines or int(lines[-1]) != clip.frames or digest(path) != clip.source.sha256:
        raise ValueError("Incomplete pose scan")
    data = schema(take_key=key, frames=clip.frames, rows=[json.loads(line) for line in lines[:-1]])
    return dict(spec, landmarks=data.model_dump())


if __name__ == "__main__":
    try:
        print(json.dumps(attach(json.load(sys.stdin))))
    except (
        KeyError,
        ValueError,
        TypeError,
        RuntimeError,
        OSError,
        HTTPException,
        subprocess.SubprocessError,
    ):
        sys.exit("No landmarks. Check the local source, motion time base and macOS Vision tools.")
