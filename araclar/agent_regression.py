"""Offline replay of selected shot windows. Keep expected answers out of the input entirely."""
import argparse
from fractions import Fraction
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess

from pydantic import Field, model_validator

from araclar import agent_vision
from araclar.review_agents import _private_directory
from backend import library
from backend.continuity import ReviewKey
from backend.repair_coverage import Frame, Note


class Source(library.Record):
    path: str
    sha256: ReviewKey
    start: Frame
    end_exclusive: Frame
    fps: float = Field(ge=1, le=240)

    @model_validator(mode="after")
    def valid(self):
        if not 4 <= self.end_exclusive-self.start <= 3600:
            raise ValueError
        return self

    def verified(self):
        path = Path(self.path)
        if (not path.is_absolute() or not path.is_file() or path.resolve() != path
                or path.suffix.lower() not in (".mp4", ".mov", ".m4v")):
            raise ValueError("Expected local footage")
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != self.sha256:
                raise ValueError("Source changed")
        return path


class Example(Source):
    id: library.Slug
    brief: Note


def crop_digests(source, box):
    """Exact per-frame matches are appropriate only for regions explicitly required to remain unchanged."""
    x, y, width, height = box
    if any(type(n) is not int or n < 0 or n % 2 for n in box) or not width or not height:
        raise ValueError("Expected an even aligned rectangle")
    path = source.verified()
    video = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height,avg_frame_rate", "-of", "json", str(path)],
                           timeout=45, check=True, capture_output=True)
    stream, = json.loads(video.stdout)["streams"]
    if (x+width > stream["width"] or y+height > stream["height"]
            or abs(float(Fraction(stream["avg_frame_rate"]))-source.fps) > .001):
        raise ValueError("Out of bounds or inconsistent timebase")
    vf = (f"trim=start_frame={source.start}:end_frame={source.end_exclusive},"
          f"format=yuv420p,crop={width}:{height}:{x}:{y}")
    result = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
                             "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0", "-i", str(path),
                             "-map", "0:v:0", "-an", "-vf", vf, "-fps_mode", "passthrough",
                             "-f", "framehash", "-hash", "sha256", "-"],
                            timeout=240, check=True, capture_output=True)
    hashes = [line.rsplit(",", 1)[-1].strip() for line in result.stdout.decode().splitlines()
              if line and not line.startswith("#")]
    if len(hashes) != source.end_exclusive-source.start:
        raise ValueError("Incomplete comparison")
    return hashes


def preservation(reference, take, box):
    if (reference.sha256 == take.sha256 or reference.fps != take.fps
            or reference.end_exclusive-reference.start != take.end_exclusive-take.start):
        raise ValueError("Use different, aligned sources")
    expected = crop_digests(reference, box)
    actual = crop_digests(take, box)
    changed = [take.start+i for i, (x, y) in enumerate(zip(expected, actual, strict=True)) if x != y]
    return dict(compared=len(actual), changed=len(changed), first_change=changed[0] if changed else None,
                requires_director=True, allowed=False)


def replay(cases, output, cache):
    _private_directory(output)
    _private_directory(cache)
    library.unique(cases)
    pins = agent_vision.local_models()
    for item in cases:
        dest = output/(item.id+".prediction.json")
        if dest.exists():
            raise ValueError("Use a fresh directory for a new benchmark")
        args = item.verified(), item.brief, item.start, item.end_exclusive, pins, cache
        first = agent_vision.inspect_frames(*args)
        second = agent_vision.inspect_frames(*args, first)
        with dest.open("x") as fp:
            json.dump(dict(id=item.id, sha256=item.sha256, pins=pins, guide=first, challenge=second,
                           requires_director=True, allowed=False), fp)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    try:
        replay([Example.model_validate(d) for d in json.loads(args.inputs.read_bytes())], args.output, args.cache)
    except Exception as exc:
        raise SystemExit(f"Evaluation stopped ({type(exc).__name__}).") from None
