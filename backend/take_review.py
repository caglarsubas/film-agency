"""Read-only, take-scoped continuity evidence. No model or media paths in reports."""

from typing import Literal

from fastapi import HTTPException
from pydantic import Field, model_validator

from backend import library
from backend.continuity import ReviewKey
from backend.cut_review import Frame
from backend.semantic import Note, Record, Value


class Measurement(Record):
    before: Frame
    after: Frame
    value: float

    @model_validator(mode="after")
    def ordered(self):
        if self.after <= self.before:
            raise ValueError("Order the comparison frames")
        return self


class Observation(Measurement):
    """Affirmative frame evidence, independent of concerns and human decisions."""

    kind: Literal[
        "flash_seen",
        "continuous_view",
        "portrait_visible",
        "body_visible",
        "steady_feet",
        "cabin_figure",
        "window_aligned",
        "side_held",
        "cut_on_time",
        "subjects_visible",
        "subject_side",
        "bend_return",
    ]


class Signal(Measurement):
    kind: Literal[
        "bay_shortfall",
        "tight_opening",
        "late_flash",
        "late_stop",
        "stop_boundary",
        "lead_crop",
        "window_mismatch",
        "feet_below_window",
        "passenger_outside",
        "side_loss",
        "cut_count",
        "cut_timing",
        "body_crop",
        "foot_shift",
        "subject_missing",
        "extra_subject",
        "portrait_scale",
        "wrong_side",
        "window_unverified",
        "hold_unverified",
        "flash_unverified",
        "body_unverified",
        "pose_unverified",
        "bend_unverified",
        "framing_unverified",
        "side_unverified",
        "arrival_shortfall",
        "cast_shortfall",
        "cast_unverified",
        "rail_gap",
        "rail_unverified",
        "riser_pattern",
        "stairs_unverified",
        "view_break",
        "entry",
        "exit",
        "local_jump",
        "crowd_reveal",
        "scale_reset",
        "edge_crop",
        "floor_crossing",
        "floor_start",
        "screen_side",
        "grid_inventory",
        "grid_layout",
        "grid_position",
        "grid_quantity",
        "grid_unverified",
        "paired_highlights",
        "unverified_pair",
        "head_lift",
        "high_step",
        "interrupted_pullback",
        "texture_loss",
        "approach_stop",
        "missing_prop",
        "set_detail",
        "blocked_view",
        "short_sample",
    ]

    @property
    def uncertain(self):
        return self.kind in {
            "grid_unverified",
            "stop_boundary",
            "window_unverified",
            "hold_unverified",
            "flash_unverified",
            "body_unverified",
            "pose_unverified",
            "bend_unverified",
            "framing_unverified",
            "side_unverified",
            "cast_unverified",
            "rail_unverified",
            "stairs_unverified",
            "missing_prop",
            "blocked_view",
            "short_sample",
            "unverified_pair",
        }


class Assessment(Record):
    """A separate evidence layer. Never fed into signal extraction."""

    status: Literal["issue", "clear", "uncertain"]
    kind: Value
    frames: list[Frame] = Field(min_length=2, max_length=12)
    feedback: Note
    source: Note
    observed: Note
    next: Note

    @model_validator(mode="after")
    def ordered(self):
        if self.frames != sorted(set(self.frames)):
            raise ValueError("Duplicate or unordered frames")
        return self


class TakeReport(Record):
    version: Literal[1]
    take_key: ReviewKey
    frames: int = Field(gt=0)
    detector: ReviewKey
    samples: int = Field(gt=0)
    cuts: list[Frame] = Field(max_length=2000)
    baseline: int = Field(ge=0)
    signals: list[Signal] = Field(max_length=500)
    observations: list[Observation] = Field(default_factory=list, max_length=20)
    assessment: Assessment | None = None

    @model_validator(mode="after")
    def coverage(self):
        if (
            self.samples > self.frames
            or self.cuts != sorted(set(self.cuts))
            or any(not 0 < n < self.frames for n in self.cuts)
            or any(s.after >= self.frames for s in [*self.signals, *self.observations])
            or self.assessment
            and self.assessment.frames[-1] >= self.frames
        ):
            raise ValueError("Unbound frame")
        return self

    def public(self, *, private=False):
        check = self.assessment
        return dict(
            state="measured",
            version=self.version,
            samples=self.samples,
            cuts=self.cuts,
            baseline=self.baseline,
            signals=[dict(**s.model_dump(), uncertain=s.uncertain) for s in self.signals],
            **({"observations": [m.model_dump() for m in self.observations]} if self.observations else {}),
            assessment=(check.model_dump() if private else dict(status=check.status, frames=check.frames))
            if check
            else None,
        )


def read_report(root, key, clip, *, private=False):
    path = root / "reviews" / "takes" / (key + ".json")
    try:
        if not path.exists() and not path.is_symlink():
            return None
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 512 * 1024:
            raise ValueError
        data = TakeReport.model_validate_json(path.read_bytes())
        if clip.group != "take" or data.take_key != key or data.frames != clip.frames:
            raise ValueError
        library.verified_media(root, clip.source)
        return data.public(private=private)
    except (ValueError, OSError, RuntimeError, HTTPException):
        return dict(state="unavailable")
