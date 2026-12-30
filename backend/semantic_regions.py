"""Optional native-pixel tests. The operator marks comparable regions, never a verdict."""

from statistics import median
import subprocess
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.cut_review import Frame


class Crop(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    x: Frame
    y: Frame
    w: int = Field(gt=0)
    h: int = Field(gt=0)

    def fits(self, edit):
        return self.x + self.w <= edit.width and self.y + self.h <= edit.height


class Span(Crop):
    start: Frame
    stop: Frame

    def fits(self, edit):
        return super().fits(edit) and 1 <= self.stop - self.start <= 240 and self.stop <= edit.frames


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["anchor_shift", "span_motion", "bright_detail"]
    left: Span
    right: Span
    background: Crop | None = None
    channel: Literal["red", "green", "blue"] | None = None

    @model_validator(mode="after")
    def comparable(self):
        a, b = self.left, self.right
        if a.stop > b.start:
            raise ValueError("Windows overlap")
        if self.kind == "anchor_shift":
            ref = self.background
            if (
                not self.channel
                or not ref
                or a.stop != b.start
                or a.model_dump(exclude={"start", "stop"}) != b.model_dump(exclude={"start", "stop"})
                or max(a.x, ref.x) < min(a.x + a.w, ref.x + ref.w)
                and max(a.y, ref.y) < min(a.y + a.h, ref.y + ref.h)
            ):
                raise ValueError("Use the same canvas and an independent fixed landmark")
        elif (
            self.background
            or self.channel
            or min(a.stop - a.start, b.stop - b.start) < (12 if self.kind == "span_motion" else 2)
        ):
            raise ValueError("Invalid comparison windows")
        return self


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    probe: Probe
    # Normalized fractions in each window, or normalized x/y centroids for an anchor.
    left: list[float] = Field(min_length=1, max_length=240)
    right: list[float] = Field(min_length=1, max_length=240)
    support: list[int] = Field(default_factory=list, max_length=2)
    background_mae: float | None = Field(default=None, ge=0, le=255)
    texture: float | None = Field(default=None, ge=0, le=255)
    spread: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def complete(self):
        anchor = self.probe.kind == "anchor_shift"
        for side, values in ((self.probe.left, self.left), (self.probe.right, self.right)):
            if len(values) != (2 if anchor else side.stop - side.start) or any(
                not 0 <= x <= 1 for x in values
            ):
                raise ValueError("Wrong measurement range")
        metrics = (self.background_mae, self.texture, self.spread)
        if anchor:
            if len(self.support) != 2 or min(self.support) < 0 or None in metrics:
                raise ValueError("Missing control")
        elif self.support or any(v is not None for v in metrics):
            raise ValueError("Unexpected control")
        return self

    def cue(self):
        p = self.probe
        result = dict(frame=p.right.start, previous=p.left.stop - 1, kind=p.kind)
        a, b = self.left, self.right
        if p.kind == "anchor_shift":
            area = min(self.support)
            dx, dy = (round(y - x, 4) for x, y in zip(a, b, strict=True))
            if (
                area >= 50
                and max(self.support) <= 3 * area
                and self.texture >= 10
                and self.background_mae <= 6
                and self.spread < 0.09
                and max(abs(dx), abs(dy)) >= 0.08
            ):
                return dict(result, label=p.channel, dx=dx, dy=dy, background_mae=self.background_mae)
        elif p.kind == "span_motion":
            # Reject an empty or clipped mask before comparing motion across scales.
            u, v = max(a) - min(a), max(b) - min(b)
            if min(a + b) > 0.02 and max(a + b) < 0.98 and min(u, v) < 0.04 and max(u, v) > 0.2:
                return dict(result, before=round(u, 4), after=round(v, 4))
        else:
            u, v = median(a), median(b)
            if abs(u - v) >= 0.035 and max(u, v) >= 2.5 * min(u, v):
                return dict(result, before=round(u, 4), after=round(v, 4))


def crop_frames(path, span, gray):
    """Count from decoded frame zero. Passthrough prevents synthetic duplicates."""
    import numpy as np

    fmt = "gray" if gray else "rgb24"
    shape = (span.h, span.w) if gray else (span.h, span.w, 3)
    filters = (
        f"trim=start_frame={span.start}:end_frame={span.stop},format={fmt},"
        f"crop={span.w}:{span.h}:{span.x}:{span.y}:exact=1"
    )
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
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
        filters,
        "-fps_mode",
        "passthrough",
        "-frames:v",
        str(span.stop - span.start),
        "-f",
        "rawvideo",
        "-",
    ]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            for _ in range(span.start, span.stop):
                yield np.frombuffer(proc.stdout.read(int(np.prod(shape))), np.uint8).reshape(shape)
            if proc.stdout.read(1):
                raise ValueError("Extra crop")
        finally:
            proc.stdout.close()
    if proc.returncode:
        raise ValueError("Invalid crop")


def measure(path, edit, probe):
    import numpy as np

    a, b, ref = probe.left, probe.right, probe.background
    if not a.fits(edit) or not b.fits(edit) or ref and not ref.fits(edit):
        raise ValueError("Out of frame")
    if probe.kind != "anchor_shift":

        def values(span):
            for img in crop_frames(path, span, probe.kind == "span_motion"):
                if probe.kind == "bright_detail":
                    yield round(float((img.mean(2) > 180).mean()), 6)
                else:
                    columns = np.where((img > 160).any(axis=0))[0]
                    yield round(float(columns[-1] - columns[0] + 1) / span.w, 6) if columns.size else 0.0

        return Reading(probe=probe, left=list(values(a)), right=list(values(b)))
    edge = b.start
    window = dict(start=edge - 1, stop=edge + 1)
    anchor = Span(**ref.model_dump(), **window)
    pair = a.model_copy(update=window)
    u, v = [img.mean(2) for img in crop_frames(path, anchor, False)]
    centers, support, spread = [], [], []
    for img in crop_frames(path, pair, False):
        main, second, third = np.roll(
            img.astype(np.int16), -("red", "green", "blue").index(probe.channel), axis=2
        ).transpose(2, 0, 1)
        y, x = np.where((main > 44) & (main - second > 22) & (main - third > 16))
        support.append(int(x.size))
        centers.append(
            [round(float((x.mean() + a.x) / edit.width), 6), round(float((y.mean() + a.y) / edit.height), 6)]
            if x.size
            else [0.0, 0.0]
        )
        spread.append(float(max(x.std() / edit.width, y.std() / edit.height)) if x.size else 1.0)
    return Reading(
        probe=probe,
        left=centers[0],
        right=centers[1],
        support=support,
        background_mae=round(float(np.abs(u - v).mean()), 3),
        texture=round(float(min(u.std(), v.std())), 3),
        spread=round(max(spread), 5),
    )
