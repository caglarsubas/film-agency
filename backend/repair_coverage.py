"""Read-only comparisons against pinned archive excerpts on independent frame clocks."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from backend import collected, library

Frame = Annotated[int, Field(ge=0, le=2147483647)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600, pattern=r"^[^\x00]+$")]


class Excerpt(library.Record):
    id: library.Slug
    source: Literal["cut", "take", "historical", "rehearsal"]
    source_key: collected.Digest
    title: Note
    shot: library.ShotCode
    guide_frame: Frame
    start: Frame
    cue: Frame
    end_exclusive: Frame
    use: Literal["timing", "partial", "reference", "exclude"]
    finding: Note
    next_step: Note

    def project(self, plan, clip):
        script = plan["brief"]
        shot = next((s for s in script["shots"] if s["code"] == self.shot), None)
        if (not shot or not script["assessment"] or self.guide_frame not in script["assessment"]["points"]
                or not plan["start"] <= self.guide_frame < plan["end_exclusive"]
                or not self.start <= self.cue < self.end_exclusive <= clip.frames):
            raise ValueError
        # Compare durations only. No action judgement or suggested speed change follows from a fit.
        have = (self.end_exclusive - self.start) * script["fps"]
        need = (shot["end_exclusive"] - shot["start"]) * clip.fps
        return dict(self.model_dump(), frames=clip.frames, fps=clip.fps,
                    fit="short" if have < need else "long" if have > need else "exact")


class Comparison(library.Record):
    id: library.Slug
    key: collected.Digest
    brief_key: collected.Digest
    items: list[Excerpt] = Field(min_length=1, max_length=16)


class Scene(library.Record):
    project: library.Slug
    work: library.Slug
    review_key: collected.Digest
    plans: list[Comparison] = Field(min_length=1, max_length=200)


class Pack(library.Record):
    version: Literal[1]
    works: list[Scene] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if len({(w.project, w.work) for w in self.works}) != len(self.works):
            raise ValueError
        for work in self.works:
            library.unique(work.plans)
            for plan in work.plans:
                library.unique(plan.items)
        return self


def _archive(root, index, project, work, item):
    if index is None:
        raise ValueError
    clip = library.select(index.items, item.id)
    if item.source_key != collected.archive_key(root, index, clip):
        raise ValueError
    d = clip.resolution
    scope = (d.window.edit if d.window else d.archive_scope).lower()
    # Earlier edits have no current work assignment. Require explicit, unambiguous
    # work provenance in addition to the reviewer's binding. Never guess from text.
    matches = [w.id for w in project.works if scope == w.id or scope.startswith(w.id + "-")]
    if d.project != project.id or d.kind != item.source or matches != [work.id]:
        raise ValueError
    return clip


def _library(project, work, plan, item):
    clip = library.select(work.clips, item.id)
    if item.source == "take":
        if (clip.group != "take" or library.reference_key(project.id, work, clip) != item.source_key
                or not any(e["kind"] == "recheck" and e["take_id"] == clip.id for e in plan["events"])):
            raise ValueError
    elif clip.group not in ("cut", "mix") or library.review_key(project.id, work, clip) != item.source_key:
        raise ValueError
    return clip


def attach(root, projects, project, work, guide, report, pack):
    """Publish the scene atomically. A stale comparison cannot silently shrink the review set."""
    scene = next((s for s in pack.works if (s.project, s.work) == (project.id, work.id)), None)
    if not scene:
        return
    if scene.review_key != report["works"][0]["review_key"]:
        raise ValueError
    catalog = {c.source.sha256 for p in projects for w in p.works for c in w.clips}
    plans = {p["id"]: p for p in report["plans"]}
    index = None
    ready = {}
    for comparison in scene.plans:
        plan = plans[comparison.id]
        if (comparison.key != plan["key"] or comparison.brief_key != plan["brief"]["key"]
                or plan["state"] == "stale"):
            raise ValueError
        excerpts = []
        seen = {guide.source.sha256}
        for item in comparison.items:
            if item.source in ("cut", "take"):
                clip = _library(project, work, plan, item)
            else:
                if index is None:
                    index = collected.read(root)
                clip = _archive(root, index, project, work, item)
                if clip.source.sha256 in catalog or any(c.id == item.id for c in work.clips):
                    raise ValueError
            if clip.source.sha256 in seen:
                raise ValueError
            seen.add(clip.source.sha256)
            library.verified_media(root, clip.source)
            excerpts.append(item.project(plan, clip))
        ready[comparison.id] = excerpts
    for name, excerpts in ready.items():
        plans[name]["coverage"] = excerpts
