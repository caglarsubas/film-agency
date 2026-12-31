"""Local production discovery and reporting. No queue, provider or panel operations."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend import comparisons, db, library, storyboard, take_review

router = APIRouter(prefix="/api/v1")


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: library.Slug
    work: library.Slug


class TakeQuery(Scope):
    provider: library.Provider | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=25, ge=1, le=100)


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: library.Slug | None = None
    work: library.Slug | None = None
    clip: library.Slug | None = None

    @model_validator(mode="after")
    def parents(self):
        if (self.clip and not self.work) or (self.work and not self.project):
            raise ValueError("Missing project or work scope.")
        return self


def _result(**data):
    return dict(version=1, allowed=False, **data)


def _summary(report):
    shots = report["shots"]
    cuts = [s["incoming"] for s in shots if s["incoming"]]
    return dict(cuts=len(cuts),
                missing_briefs=sum(s["version"] == 0 for s in shots),
                partial_briefs=sum(bool(s["version"] and s["missing"]) for s in shots),
                missing_handoffs=sum(bool(cut["missing"]) for cut in cuts),
                verified_references=sum(s["reference"] == "verified" for s in shots),
                changed_references=sum(s["reference"] == "changed" for s in shots),
                cuts_without_findings=sum(not (c["open"] or c["rechecked"]) for c in cuts),
                open_findings=sum(c["open"] for c in cuts),
                blockers=sum(c["blockers"] for c in cuts),
                rechecked=sum(c["rechecked"] for c in cuts))


def _work(root, project, work, clip_id, conn):
    edits = []
    grids = {}
    for clip in work.clips:
        if len(clip.markers) < 2:
            continue
        # Equal timing is not evidence of identical footage or approved reuse.
        grid = (clip.frames, clip.fps, tuple(m.frame for m in clip.markers))
        group = grids.setdefault(grid, len(grids) + 1)
        if clip_id and clip_id != clip.id:
            continue
        key = library.review_key(project, work, clip)
        item = dict(id=clip.id, title=clip.title.model_dump(), group=clip.group,
                    review_key=key, frames=clip.frames, fps=clip.fps, shots=len(clip.markers),
                    timing_group=group, unmarked_frames=clip.markers[0].frame)
        if conn is not None:
            try:
                _, reference = storyboard.bind(root, project, work, clip, key)
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                item.update(state="unavailable", checks=None)
            else:
                scope = (project, work.id, clip.id, key)
                report = storyboard.read_checks(conn, scope, clip, reference, root)
                if semantic := report["semantic"]:
                    item["semantic"] = dict(state=semantic["state"], **semantic.get("summary", {}))
                if analysis := report["analysis"]:
                    item["analysis"] = dict(state=analysis["state"])
                    if analysis["state"] == "measured":
                        item["analysis"].update(version=analysis["version"], cues=len(analysis["cues"]))
                shots = report["shots"]
                origins = [s["after_cut"] for s in shots if "after_cut" in s]
                item.update(state="checked", checks=_summary(report), after_cut=dict(
                    reconstructed=len(origins), flagged_ranges=sum(bool(o["review_items"]) for o in origins),
                    measured_ranges=sum(o["signals"] is not None for o in origins),
                    signals=sum(len(o["signals"] or []) for o in origins)))
        edits.append(item)
    if clip_id and not edits:
        raise HTTPException(404, "No such marked edit in this work.")
    takes = [c for c in work.clips if c.group == "take"]
    return dict(id=work.id, title=work.title, revision=work.revision, edits=edits,
                unmarked_edits=sum(len(c.markers) < 2 and c.group != "take" for c in work.clips),
                takes=len(takes), labelled_takes=sum(bool(c.display_plan and c.display_take) for c in takes))


def _projects(filters, conn=None):
    root, projects = library.snapshot()
    if filters.project:
        projects = [library.select(projects, filters.project)]
    result = []
    for project in projects:
        works = [library.select(project.works, filters.work)] if filters.work else project.works
        result.append(dict(id=project.id, kind=project.kind, title=project.title,
                           works=[_work(root, project.id, w, filters.clip, conn) for w in works]))
    return result


@router.get("/productions")
def productions(session: library.Session):
    """Discover local projects, works and marked edits without transferring media."""
    return _result(projects=_projects(Filter()))


@router.get("/shot-checks")
def shot_checks(session: library.Session, filters: Annotated[Filter, Query()]):
    """Report each edit independently. Missing media has null checks, never a pass."""
    with db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return _result(projects=_projects(filters, conn), edition=db.EDITION, panel="unchecked",
                       basis="marker_ranges")


@router.get("/takes")
def takes(session: library.Session, filters: Annotated[TakeQuery, Query()]):
    """List scoped reference keys and review counts without paths, prompts or notes."""
    root, projects = library.snapshot()
    work = library.select(library.select(projects, filters.project).works, filters.work)
    selected = sorted((c for c in work.clips if c.group == "take" and
                       (not filters.provider or c.provider == filters.provider)), key=lambda c: c.id)
    end = filters.offset + filters.limit
    items = []
    for clip in selected[filters.offset:end]:
        key = library.reference_key(filters.project, work, clip)
        item = dict(id=clip.id, take_key=key, provider=clip.provider, model=clip.model,
                    plan=clip.display_plan, take=clip.display_take, frames=clip.frames, fps=clip.fps)
        if report := take_review.read_report(root, key, clip):
            summary = dict(state=report["state"])
            if report["state"] == "measured":
                uncertain = sum(s["uncertain"] for s in report["signals"])
                assessment = report["assessment"]
                summary.update(samples=report["samples"], cues=len(report["signals"]) - uncertain,
                               uncertain=uncertain, assessment=assessment["status"] if assessment else None)
            item["semantic"] = summary
        items.append(item)
    return _result(revision=work.revision, items=items, total=len(selected),
                   next_offset=end if end < len(selected) else None)


@router.get("/comparisons")
def comparison_settings(session: library.Session, filters: Annotated[Scope, Query()]):
    """Project offline settings only. Leave prompts, overrides and observations in Studio."""
    history = comparisons.read_history(filters.project, filters.work, include_checks=True)
    items = []
    for row in history["items"]:
        item = {k: row[k] for k in ("plan", "take", "version", "revision", "aspect", "seconds", "created_at")}
        if "text_draft" in row:
            item["text_draft"] = row["text_draft"]
        item["variants"] = [{k: v[k] for k in ("provider", "mode", "model", "height", "seed", "clip_id", "simulated")}
                            for v in row["variants"]]
        items.append(item)
    return _result(items=items)
