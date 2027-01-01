"""Compare only explicitly locked, time-aligned regions of two locally verified sources."""
from fractions import Fraction
from hashlib import file_digest
import json
from pathlib import Path
import subprocess

from pydantic import Field, model_validator

from backend import library
from backend.agent_evidence import Signal
from backend.continuity import ReviewKey
from backend.repair_coverage import Frame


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


def crop_digests(source, box):
    """Exact per-frame matches are appropriate only for regions explicitly required to remain unchanged."""
    x, y, width, height = box
    if any(type(n) is not int or n < 0 or n % 2 for n in box) or not width or not height:
        raise ValueError("Expected an even aligned rectangle")
    path = source.verified()
    video = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0",
                            "-select_streams", "v:0",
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


def compare(reference, take, box):
    stats = preservation(reference, take, box)
    n, total = stats["changed"], stats["compared"]
    pins = [stats["first_change"]] if n else [take.start, take.end_exclusive-1]
    return Signal(kind="preservation", state="flag" if n else "supported", frames=pins,
                  note=f"{n} of {total} aligned frames differ in the protected region. "
                       f"Rectangle {box[0]},{box[1]} ({box[2]} × {box[3]}). "
                  "Decoded 4:2:0 only. Check for re-encoding before attributing a visible change.")
