"""Frame-local measurements are review evidence. They can request a hold, never authorize work."""
from typing import Literal

from pydantic import Field, model_validator

from backend import library
from backend.repair_coverage import Frame, Note

ActionKind = Literal["entry", "recipient", "contact", "order", "object", "reach", "gesture", "handoff", "position"]
Attribute = Literal["eyeline", "reaction", "lift", "stability", "preservation", "door_gap", "pull", "boarding", "approach", "timing", ActionKind]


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


# A conflict between accounts may be a real transition, a different subject or a
# mistaken description. Its only effect is to send both citations for inspection.
_CONTRASTS = (
    ("movement", r"moves?|moving|advances?|glides?|travels?", r"stationary|motionless|immobile"),
    ("a closure", r"open|ajar|unlatched", r"closed|shut|latched"),
    ("the direction of a look", r"(?:gaze|look|looks|eyeline) (?:is |directed )?(?:to the )?left",
     r"(?:gaze|look|looks|eyeline) (?:is |directed )?(?:to the )?right"),
    ("hand contact", r"touches|touching|holds|grips", r"no (?:visible )?(?:contact|grip|touch)"),
    ("speech visibility", r"speaks|speaking|talking|mid-speech", r"no (?:visible )?(?:speech|articulation)"),
)


def reservation(ballots):
    """English observation cues only. Never turn prose into a defect, a rewrite or an approval."""
    import re
    rows = [c for group in ballots for c in group]
    for topic, positive, negative in _CONTRASTS:
        for left in rows:
            if not re.search(r"\b(?:"+positive+r")\b", left.observation, re.I):
                continue
            for right in rows:
                if left is not right and re.search(r"\b(?:"+negative+r")\b", right.observation, re.I):
                    return _recheck(topic, left.frame, right.frame)
    # A critic may explicitly deny reaching a target despite assigning a positive vote.
    # Never copy free-form nouns from a model answer into Studio's suggested instructions.
    for left in rows:
        for token in re.findall(r"(?:\bnot (?:the |a |an )|, not )([a-z]{4,})\b", left.observation.lower()):
            if token in {"visible", "clear", "present", "seen", "shown", "enough", "moving", "sure"}:
                continue
            for right in rows:
                if (left is not right and re.search(r"\b"+token+r"\b", right.observation.lower())
                        and not re.search(r"\bnot (?:the |an? )?"+token+r"\b", right.observation.lower())):
                    return _recheck("the described target", left.frame, right.frame)
    return None


def _recheck(topic, a, b):
    positions = " and ".join(f"F{x}" for x in sorted({a, b}))
    return f"Compare accounts of {topic} at {positions}. Check for different subjects or a change over time."
