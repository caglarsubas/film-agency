"""Apply preselected shot checks. Keep observations, independent labels and approval separate."""
from hashlib import file_digest
from pathlib import Path
from typing import Literal

from pydantic import model_validator

from araclar import agent_approach, agent_checks, agent_faces, agent_timing
from araclar.agent_lip_rest import aperture as aperture
from backend import collected, library
from backend.repair_coverage import Frame


class Rule(library.Record):
    """An explicitly targeted action, either a reusable opening layout or one pinned take."""
    project: library.Slug
    plan: library.ShotCode
    work: library.Slug | None = None
    sha256: collected.Digest
    view: agent_timing.TimingView | agent_approach.ApproachView


class Label(library.Record):
    """Independent frame annotation. No executable instruction or director decision."""
    sha256: collected.Digest
    job_key: collected.Digest
    kind: Literal["approach", "timing"]
    independent: Literal[True]
    expected: Literal["absent", "normal", "delayed", "on_time", "unclear"]
    closure: Frame | None = None
    rise: Frame | None = None

    @model_validator(mode="after")
    def check(self):
        choices = {"approach": {"absent", "normal"}, "timing": {"delayed", "on_time"}}
        if self.expected not in choices[self.kind] | {"unclear"}:
            raise ValueError("Wrong criterion")
        required = self.kind == "timing" and self.expected != "unclear"
        if any((v is not None) != required for v in (self.closure, self.rise)):
            raise ValueError("Wrong timing references")
        return self


def digest(path: Path):
    if not path.is_file() or path.resolve() != path:
        raise ValueError("Expected private local file")
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def verified(root, item):
    source = item.source
    folder = "drafts/media" if source.path.startswith("incoming/") else "collected/view"
    path = root / folder / Path(source.path).name
    if path.stat().st_size != source.size or digest(path) != source.sha256:
        raise ValueError("Unverified media")
    return path


def _translate(region, shift):
    dx, dy = shift
    return agent_checks.Region(left=region.left+dx/800, top=region.top+dy/450,
                               right=region.right+dx/800, bottom=region.bottom+dy/450)


def align(first, sample, view):
    """Transfer only distinctive nearby opening marks. Never search for a favorable score."""
    import numpy as np

    if view.kind == "approach":
        a, b = (agent_approach._offset(sample, first, mark) for mark in (view.tip, view.target))
        if a is not None and b is not None:
            return agent_approach.ApproachView(kind="approach", tip=_translate(view.tip, a),
                                               target=_translate(view.target, b))
        return None
    shift = agent_approach._offset(sample, first, view.anchor)
    if shift is None:
        return None
    regions = {}
    for name in ("anchor", "left", "right", "mouth"):
        mark = getattr(view, name)
        regions[name] = _translate(mark, shift)
        x, y, r, b = agent_timing._box(mark)
        dx, dy = shift
        ref = sample[y:b, x:r].astype(float)
        new = first[y+dy:b+dy, x+dx:r+dx].astype(float)
        if min(ref.std(), new.std()) < 6 or np.corrcoef(ref.ravel(), new.ravel())[0, 1] < .55:
            return None
    return agent_timing.TimingView(kind="timing", **regions)


def predict(path, item, view):
    if not 4 <= item.frames <= 600 or agent_checks.clock(path, item.fps) != item.frames:
        raise ValueError("Unverified clock or duration")
    frames = agent_checks._pixels(path, 0, item.frames)
    data = {}
    if view.kind == "timing":
        rows = agent_faces.faces(path, 0, item.frames)
        signal, data = agent_timing.review(frames, 0, item.fps, view, rows)
    else:
        signal = agent_approach.measure(frames, 0, view)
    signal.check_window(0, item.frames)
    return dict(data, signal=signal.model_dump(), view=view.model_dump())


def compare(prediction, label):
    if (label.sha256 != prediction["sha256"] or label.job_key != prediction["job_key"]
            or label.kind != prediction["signal"]["kind"]):
        raise ValueError("Unrelated label")
    expected = {"absent": "flag", "normal": "supported", "delayed": "flag",
                "on_time": "supported", "unclear": "uncertain"}[label.expected]
    found = prediction["signal"]["state"]
    outcome = ("match" if found == expected else "abstained" if found == "uncertain"
               else "false_alert" if found == "flag" else "miss" if expected == "flag" else "overclaim")
    if label.expected == "unclear":
        outcome = "inconclusive"
    score = {"expected": label.expected, "outcome": outcome}
    if label.closure is not None:
        delayed = label.rise-label.closure >= .5*prediction["fps"]
        if (label.expected == "delayed") != delayed:
            raise ValueError("Conflicting timing label")
        for name in ("closure", "rise"):
            reference = getattr(label, name)
            if reference >= prediction["frames"]:
                raise ValueError("Frame outside source")
            value = prediction[name]
            score[name+"_error"] = None if value is None else value-reference
        errors = [score["closure_error"], score["rise_error"]]
        score["timing"] = ("missing" if None in errors else "exact" if not any(errors)
                           else "within_3" if max(map(abs, errors)) <= 3 else "outside_3")
    return score
