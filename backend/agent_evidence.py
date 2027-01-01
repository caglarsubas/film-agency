"""Frame-local measurements are review evidence. They can request a hold, never authorize work."""
from typing import Literal

from pydantic import Field, model_validator

from backend import library
from backend.repair_coverage import Frame, Note

Attribute = Literal["eyeline", "reaction", "lift", "stability", "preservation"]


class Signal(library.Record):
    kind: Attribute
    state: Literal["flag", "supported", "uncertain"]
    frames: list[Frame] = Field(max_length=6)
    note: Note

    @model_validator(mode="after")
    def grounded(self):
        if self.frames != sorted(set(self.frames)) or (not self.frames and self.state != "uncertain"):
            raise ValueError("Expected ordered evidence frames")
        return self

    def check_window(self, start, end):
        if any(not start <= f < end for f in self.frames):
            raise ValueError("Evidence outside source window")
