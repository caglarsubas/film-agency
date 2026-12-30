"""Read-only, edition-bound measurements. No diagnoses, approvals or note writes."""
from collections.abc import Iterable
from math import ceil, floor, isfinite
from statistics import median
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend import library
from backend.after_cut import PIXELS, WIDTH, _distance
from backend.continuity import ReviewKey

Frame = Annotated[int, Field(ge=0)]
Kind = Literal["change", "one_frame", "border", "caption_speed", "caption_width",
               "caption_overlap", "caption_overrun", "caption_inset", "voice_margin", "late_ramp", "speech_trim", "speech_span",
               "audio_drop", "audio_rise", "audio_unclear", "guide_length", "source_scale", "voice_lead", "action_trim"]


class Cue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Kind
    frame: Frame
    through: Frame
    value: float
    take_id: library.Slug | None = None
    take_key: ReviewKey | None = None

    @model_validator(mode="after")
    def validate_range(self):
        linked = self.kind in ("speech_trim", "speech_span", "guide_length", "action_trim")
        if self.through < self.frame or linked != bool(self.take_id) or linked != bool(self.take_key):
            raise ValueError("Invalid cue or reference.")
        return self


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_min_length=1, str_max_length=1000)
    frame: Frame
    source: str
    feedback: str
    observed: str
    status: Literal["present", "review", "version_gap", "resolved"]
    next: str


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[2]
    review_key: ReviewKey
    frames: int = Field(gt=0)
    captions: Frame | None
    speech_windows: Frame | None
    audio_windows: Frame | None
    source_frames: Frame | None
    voice_windows: Frame | None
    comparisons: list[Comparison] = Field(default_factory=list, max_length=250)
    cues: list[Cue] = Field(max_length=10000)


def read_analysis(root, scope, edit, resolve, *, private=False):
    """An absent optional report differs from a present report that cannot bind."""
    key = scope[3]
    path = root / "reviews" / "analysis" / (key + ".json")
    try:
        if not path.exists() and not path.is_symlink():
            return None
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 4*1024*1024:
            raise ValueError
        report = Analysis.model_validate_json(path.read_bytes())
        if report.review_key != key or report.frames != edit.frames:
            raise ValueError
        if any(row.frame >= edit.frames for row in report.comparisons):
            raise ValueError
        known = {}
        for cue in report.cues:
            if cue.through >= edit.frames:
                raise ValueError
            if cue.take_id:
                if cue.take_id not in known:
                    known[cue.take_id] = resolve(cue.take_id)[1]
                if known[cue.take_id] != cue.take_key:
                    raise ValueError
        return dict(state="measured", **report.model_dump(exclude={"review_key", "cues", "comparisons"}),
                    comparisons=[x.model_dump() if private else dict(frame=x.frame,status=x.status)
                                 for x in report.comparisons],
                    cues=[cue.model_dump(exclude={"take_key"}, exclude_none=True) for cue in report.cues])
    except (ValueError, OSError, RuntimeError):
        return dict(state="unavailable")


def picture(frames: Iterable[bytes], edit: library.Clip) -> list[Cue]:
    """Look for isolated changes above motion on *both* sides, including at markers."""
    steps, means, margins = [], [], []
    previous = None
    for frame in frames:
        if len(frame) != PIXELS or len(steps) >= edit.frames:
            raise ValueError("Invalid decode.")
        sample = frame[::11]
        steps.append(_distance(previous, sample) if previous else 0)
        means.append(sum(sample)/len(sample))
        # A full-height matte has narrow, stable bilateral margins. Wide masks
        # and naturally dark sets remain in the baseline view.
        widths = []
        for side in (range(12), range(WIDTH-1, WIDTH-13, -1)):
            widths.append(next((n for n, i in enumerate(side) if max(frame[i::WIDTH]) > 10), 12))
        left, right = widths
        margins.append(1 if 2 <= min(widths) and max(widths) <= 6 and abs(left-right) <= 1
                       else 0 if max(widths) < 2 and max(sample) > 50 else None)
        previous = sample
    if len(steps) != edit.frames:
        raise ValueError("Incomplete decode.")

    cues = []
    for n in range(1, len(steps)):
        if n >= 10 and n + 10 <= len(steps):
            before, after = margins[n-10:n], margins[n:n+10]
            if (before[-1] is not None and after[0] is not None and before[-1] != after[0]
                    and before.count(before[-1]) >= 9 and after.count(after[0]) >= 9):
                cues.append(Cue(kind="border", frame=n, through=n, value=after[0]))
        # Independently flag a brief brightness excursion, including an
        # intentional single-frame wipe between *different* views.
        if n > 1:
            a, b = means[n-2]-means[n-1], means[n]-means[n-1]
            if a*b > 0 and min(abs(a),abs(b)) >= 16:
                cues.append(Cue(kind="one_frame", frame=n-1, through=n-1, value=round(min(abs(a),abs(b)),1)))
        left = steps[max(1,n-4):n]
        right = steps[n+1:n+5]
        floor_motion = max(median(left or [0]), median(right or [0]))
        if steps[n] >= max(8, 2.5*floor_motion):
            cues.append(Cue(kind="change", frame=n, through=n, value=round(steps[n],2)))
    return cues


def captions(items, edit: library.Clip, *, cps=17, width=42) -> list[Cue]:
    """Check local editorial limits. Never return caption text."""
    cues = []
    last_end = 0
    for item in items:
        start, end = item["start"], item["end"]
        if not (isfinite(start) and isfinite(end) and 0 <= start < end and item["text"].strip()):
            raise ValueError("Invalid caption.")
        lines = item["text"].strip().splitlines()
        a = min(edit.frames-1, floor(start*edit.fps))
        b = min(edit.frames-1, ceil(end*edit.fps)-1)
        rate = len(" ".join(lines))/(end-start)
        longest = max(map(len,lines))
        for kind, value in (("caption_speed", rate if rate > cps else 0),
                            ("caption_width", longest if longest > width else 0),
                            ("caption_overlap", last_end-start),
                            ("caption_overrun", end-edit.frames/edit.fps)):
            if value > 0.0005:
                cues.append(Cue(kind=kind, frame=a, through=b, value=round(value,3)))
        last_end = max(last_end,end)
    return cues


def rehearsal(edit, take, key, *, frame, guide_frames, speech_in=None, speech_out=None, action_out=None):
    """Separate a start-aligned trim from a line that cannot fit at any offset."""
    if (take.group != "take" or take.fps != edit.fps or frame < 0 or guide_frames <= 0
            or frame+guide_frames > edit.frames or (speech_in is None) != (speech_out is None)):
        raise ValueError("Invalid guide or take timing.")
    events = []
    def add(kind, value):
        events.append(Cue(kind=kind, value=value, frame=frame, through=frame+guide_frames-1,
                          take_id=take.id, take_key=key))
    if take.frames < guide_frames:
        add("guide_length", guide_frames-take.frames)
    if action_out is not None:
        if not 0 < action_out <= take.frames:
            raise ValueError("Invalid action end.")
        if action_out > guide_frames:
            add("action_trim", action_out-guide_frames)
    if speech_in is not None:
        if not 0 <= speech_in < speech_out <= take.frames:
            raise ValueError("Invalid spoken interval.")
        if speech_out-speech_in > guide_frames:
            add("speech_span", speech_out-speech_in-guide_frames)
        elif speech_out > guide_frames:
            add("speech_trim", speech_out-guide_frames)
    return events


def audio_step(db_by_frame, edit, frame, *, seconds=0.25, threshold=3):
    """Compare median levels around a *supplied* action. Mixed audio is not an isolated stem."""
    radius = max(2,round(seconds*edit.fps))
    if not radius <= frame <= edit.frames-radius or len(db_by_frame) < frame+radius:
        raise ValueError("Insufficient audio coverage.")
    window = db_by_frame[frame-radius:frame+radius]
    if not all(map(isfinite, window)):
        raise ValueError("Invalid audio measurement.")
    delta = median(window[radius:])-median(window[:radius])
    kind = "audio_drop" if delta <= -threshold else "audio_rise" if delta >= threshold else "audio_unclear"
    return Cue(kind=kind, frame=frame, through=frame, value=round(delta,2))


def plate_sizes(spans, edit):
    """Source plate height comes from the ledger, never from a sharpness guess."""
    cues = []
    end = covered = 0
    for span in spans:
        first, stop, height = span["frame"], span["end_exclusive"], span["height"]
        if not end <= first < stop <= edit.frames:
            raise ValueError("Overlapping or out-of-range source span.")
        end = stop
        if height is None:
            continue
        if type(height) is not int or height <= 0:
            raise ValueError("Invalid native dimensions.")
        covered += stop-first
        if height < edit.height:
            cues.append(Cue(kind="source_scale", frame=first, through=stop-1, value=height))
    return covered, cues
