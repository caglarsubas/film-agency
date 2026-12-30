"""Small, typed projection of a human-reviewed source or cut comparison.

Archive identity, use in a cut and technical quality are independent. Never
infer a defect from a rejection or a hold, or an approval from a match.
"""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from backend.library import Record

Frame = Annotated[int, Field(ge=0)]
Count = Annotated[int, Field(ge=0, le=512)]


class Inventory(Record):
    """One planned pickup. Only compare stable, unobstructed slots."""
    expected: Count
    opening: Count
    closing: Count

    @model_validator(mode="after")
    def measured(self):
        if (not self.expected or not self.opening or self.closing > self.opening
                or (self.opening == self.expected and self.closing == self.expected - 1)):
            raise ValueError("No supported inventory discrepancy")
        return self


class Continuity(Record):
    scope: Literal["source", "proposed", "edit", "limited", "review"]
    check: Literal[
        "set_change", "coverage", "action", "inventory", "blocking", "set_marking", "handoff",
        "occlusion", "timing", "wardrobe", "cut_pose", "expression", "eyeline", "duration",
        "framing", "gesture", "release", "reflection", "reaction", "contact",
    ]
    frames: list[Frame] = Field(min_length=2, max_length=6)
    length: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)
    guide_frames: list[Frame] | None = Field(default=None, min_length=2, max_length=6)
    inventory: Inventory | None = None
    target_frames: int | None = Field(default=None, gt=0, le=10_000_000)

    @model_validator(mode="after")
    def evidence(self):
        for marks in (self.frames, self.guide_frames):
            if marks and sorted(set(marks)) != marks:
                raise ValueError("Order distinct evidence frames")
        if self.frames[-1] >= self.length or (self.scope == "edit" and not self.guide_frames):
            raise ValueError("Incomplete comparison")
        if ((self.inventory is not None) != (self.check == "inventory")
                or (self.target_frames is not None) != (self.check == "duration")
                or (self.target_frames and self.target_frames <= self.length)
                or ((self.inventory or self.target_frames) and self.scope != "source")):
            raise ValueError("Invalid source measurement")
        return self

    def bound(self, entry, decision):
        # Allow adjacent guide shots as context. The matched interval remains
        # unchanged, and must actually be represented among the guide marks.
        window = decision.window
        return (bool(decision.match_note) and self.length == entry.frames and self.fps == entry.fps
                and (not self.guide_frames or bool(window and self.guide_frames[-1] < window.frames
                     and any(window.start <= f < window.stop for f in self.guide_frames))))
