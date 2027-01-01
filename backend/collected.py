"""Read-only projection of verified provider results onto the current local catalog."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, model_validator

from backend import library
from backend.collected_continuity import Continuity

router = APIRouter(prefix="/api/collected")
PROVIDERS = ("higgsfield", "brioi", "loopling")
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Status = Literal["complete", "partial", "known_only", "not_configured", "unauthorized", "unavailable", "unsupported"]


class Scan(library.Record):
    provider: library.Provider
    status: Status
    seen: int = Field(ge=0)
    failed: int = Field(ge=0)


class Shot(library.Record):
    project: library.Slug
    work: library.Slug
    revision: str
    plan: library.ShotCode
    take: library.ShotCode | None

    def suggestion(self):
        return self.model_dump(include={"project", "work", "plan"})


class Result(library.Record):
    provider: library.Provider
    job_key: Digest
    prompt_sha256: Digest | None
    model: library.ModelName
    created: int = Field(ge=0, le=253402300799)
    source: library.Source
    width: int = Field(gt=0, le=8192)
    height: int = Field(gt=0, le=8192)
    frames: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)

    @property
    def id(self):
        return "result-" + sha256((self.job_key + self.source.sha256).encode()).hexdigest()[:24]

    @model_validator(mode="after")
    def location(self):
        if self.source.path == f"collected/{self.source.sha256}.mp4":
            return self
        name = Path(self.source.path).stem
        if (self.provider != "higgsfield" or self.source.path != f"incoming/{UUID(name)}.mp4"
                or job_key(self.provider, name) != self.job_key):
            raise ValueError
        return self


def job_key(provider, job):
    return sha256(f"pictal-result-v1/{provider}/{job}".encode()).hexdigest()


class Window(library.Record):
    """One observed sequence in a pinned historical cut. Frame out is exclusive."""
    edit: library.Slug
    start: int = Field(ge=0)
    stop: int = Field(gt=0)
    frames: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)
    sha256: Digest
    size: int = Field(gt=0)

    @model_validator(mode="after")
    def bounds(self):
        if not self.start < self.stop <= self.frames:
            raise ValueError("Invalid edit interval")
        return self

    def media(self):
        return library.Source(path=f"collected/guide-{self.sha256}.mp4", size=self.size, sha256=self.sha256)


# Only short, translatable findings cross the private evidence boundary.
NOTE_KINDS = {
    "layer": ("alternate", "historical"),
    "photo_insert": ("alternate", "historical"),
    "derived": ("historical",),
    "discarded": ("rehearsal", "historical"),
    "changes_requested": ("rehearsal",),
    "count_mismatch": ("rehearsal",),
    "action_mismatch": ("project_only",),
    "failed_rehearsal": ("rehearsal",),
}


class Resolution(library.Record):
    """A private, versioned review of one immutable result. Never an approval."""
    job_key: Digest
    provider: library.Provider
    model: library.ModelName
    sha256: Digest
    prompt_sha256: Digest | None
    evidence_sha256: Digest
    window: Window | None = None
    archive_scope: library.ShotCode | None = None
    match_note: library.ShotCode | None = None
    kind: Literal["archive_record", "historical", "rehearsal", "voice_test", "shared", "edit_source", "alternate",
                  "visual_candidate", "project_only", "other_project"]
    project: library.Slug | None
    work: library.Slug | None
    revision: str | None
    plans: list[library.ShotCode] = Field(max_length=32)

    @property
    def links(self):
        return self.kind in ("shared", "edit_source", "alternate")

    @model_validator(mode="after")
    def scope(self):
        scoped = self.kind in ("shared", "edit_source", "alternate", "visual_candidate")
        earlier = self.kind in ("rehearsal", "voice_test", "archive_record")
        if ((self.kind == "historical") != bool(self.window)
                or (self.window and (self.work or self.model == "unknown" or self.sha256 == self.window.sha256))
                or bool(self.project) != (self.kind not in ("other_project", "archive_record"))
                or (self.match_note and self.kind not in NOTE_KINDS.get(self.match_note, ()))
                or (self.match_note == "failed_rehearsal" and not self.archive_scope)
                or (self.archive_scope and not earlier)
                or (self.kind == "archive_record" and not self.archive_scope)
                or bool(self.work) != bool(self.revision) or (self.work and not self.project)
                or (earlier and (self.work or self.model == "unknown" or not self.prompt_sha256))
                or (scoped and not self.work) or bool(self.plans) != (scoped or earlier)
                or len(set(self.plans)) != len(self.plans)
                or (self.kind == "shared" and len(self.plans) < 2)
                or (self.links and self.model == "unknown")):
            raise ValueError("Invalid review scope")
        return self

    def matches(self, entry):
        return (self.job_key == entry.job_key and self.provider == entry.provider
                and self.model == entry.model and self.sha256 == entry.source.sha256
                and self.prompt_sha256 == entry.prompt_sha256)

    def targets(self):
        if not self.work:
            return []
        return [Shot(project=self.project, work=self.work, revision=self.revision, plan=p, take=None)
                for p in self.plans]


class Entry(Result):
    continuity: Continuity | None = None
    resolution: Resolution | None = None
    shots: list[Shot]
    conflict: bool
    disputed: bool = False
    damaged: bool = False
    daily_only: bool = False
    suggestions: list[Shot]


class Index(library.Record):
    version: Literal[1]
    checked_at: int = Field(gt=0)
    providers: list[Scan]
    items: list[Entry] = Field(max_length=50000)

    @model_validator(mode="after")
    def integrity(self):
        if (tuple(p.provider for p in self.providers) != PROVIDERS
                or len({v.job_key for v in self.items}) != len(self.items)):
            raise ValueError
        library.unique(self.items)
        return self


def read(root):
    if root is None:
        return None
    path = root / "collected" / "collection.json"
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError
    return Index.model_validate_json(path.read_bytes())


def _display_model(model):
    return {"seedance_2_5": "Seedance 2.5", "seedance_2_5_flash": "Seedance 2.5 Flash",
            "happywan": "HappyWan", "kling-4.5": "Kling 4.5"}.get(model, model)


def _new_take(entry, plan, take, label):
    title = " · ".join(x for x in (label, take, entry.provider.capitalize(), entry.id[-6:]) if x)
    return library.Clip(
        id=entry.id, group="take", title=library.Text(en=title, tr=title),
        description=library.Text(en="Linked from the local result archive.", tr="Yerel sonuç arşivinden eşlendi."),
        provider=entry.provider, model=_display_model(entry.model), plan=plan, take=take,
        source=entry.source, width=entry.width, height=entry.height, fps=entry.fps, frames=entry.frames)


def _associate(entry, works, catalog, repeated, playable, guide_ok):
    """An existing project attachment alone cannot identify a shot."""
    matches = catalog.get((entry.source.sha256, entry.source.size), [])
    original = matches[0] if len(matches) == 1 else None
    project, work, clip = original or (None, None, None)
    reason = "missing_shot" if original else "no_match"
    conflict = bool(entry.conflict or entry.disputed or len(matches) > 1 or repeated or not playable or not guide_ok)
    shots = list(entry.shots)
    if original:
        if (clip.provider != entry.provider or (clip.model and clip.model not in
                (entry.model, _display_model(entry.model)))):
            conflict = True
        if clip.plan:
            shots.append(Shot(project=project, work=work.id, revision=work.revision, plan=clip.plan, take=clip.take))
        if any((s.project, s.work) != (project, work.id) or (s.take and clip.take and s.take != clip.take)
               for s in shots):
            conflict = True
    decision = entry.resolution
    # A shared source needs the complete original, unnumbered set of assignments.
    # An alternate cannot replace an explicit assignment, even in a later revision.
    if decision:
        targets = decision.targets()
        scope = (decision.project, decision.work, decision.revision)
        if (not decision.matches(entry) or entry.disputed
                or (decision.work and scope not in works)
                or (decision.project and not any(k[0] == decision.project for k in works))
                or (original and (decision.project != project or
                                  (decision.work and scope != (project, work.id, work.revision))))
                or (decision.kind == "shared" and (len(entry.shots) != len(targets)
                    or any(s not in entry.shots for s in targets) or (clip and (clip.plan or clip.take))))
                or (decision.kind != "shared" and shots)
                or (decision.kind in ("historical", "rehearsal", "voice_test") and clip and clip.take)):
            conflict = True
        elif decision.links:
            shots = targets
        elif not conflict:
            project = decision.project
            if decision.work:
                work = works[scope]
            elif decision.kind in ("historical", "rehearsal", "voice_test"):
                # An unnumbered same-project file can have an earlier use.
                # Keep the library clip and its pin intact, outside this link.
                work = clip = None
            reason = decision.kind
    scopes = {(s.project, s.work, s.revision, s.plan) for s in shots}
    if ((len(scopes) > 1 and not (decision and decision.links))
            or len({s.take for s in shots if s.take}) > 1
            or any((s.project, s.work, s.revision) not in works for s in shots)):
        conflict = True
    plan, take = None, None
    extra = {}
    if conflict:
        reason = "conflict"
    elif shots:
        shot = next((s for s in shots if s.take), shots[0])
        project = shot.project
        work = works[project, shot.work, shot.revision]
        plan, take = shot.plan, shot.take
        reason = "exact_job" if entry.shots else "catalog"
        label = plan
        if decision:
            reason = decision.kind
            extra["plans"] = decision.plans
            label = " / ".join(decision.plans)
            if len(decision.plans) > 1:
                plan = take = None
        if clip is None:
            if any(c.id == entry.id for c in work.clips):
                raise ValueError
            clip = _new_take(entry, plan, take, label)
            work.clips.append(clip)
        else:
            # Keep reference pins stable even if an unlabeled clip now has a target.
            clip._linked_plan, clip._linked_take = plan, take
            if not clip.plan:
                clip.title = library.Text(en=f"{label} · {clip.title.en}"[:2000],
                                          tr=f"{label} · {clip.title.tr}"[:2000])
    if reason == "historical":
        extra["window"] = decision.window.model_dump(include={"edit", "start", "stop", "fps"})
    if reason in ("rehearsal", "voice_test", "archive_record"):
        extra["archive_plans"] = decision.plans
        if decision.archive_scope:
            extra["archive_scope"] = decision.archive_scope
    linked = bool((shots or extra) and not conflict)
    # A note never creates a link and must disappear with disputed evidence.
    if not conflict and decision and decision.match_note:
        extra["match_note"] = decision.match_note
        if linked and entry.continuity and entry.continuity.bound(entry, decision):
            extra["continuity"] = entry.continuity.model_dump(exclude_none=True)
    candidates = []
    if not linked:
        hints = decision.targets() if decision and not conflict else shots + entry.suggestions
        for s in hints:
            if (s.project, s.work, s.revision) in works and s.suggestion() not in candidates:
                candidates.append(s.suggestion())
        if candidates and not conflict and not decision:
            reason = "prompt_only"
    return dict(id=entry.id, provider=entry.provider, model=_display_model(entry.model), created=entry.created,
                status="linked" if linked else "review", reason=reason, project=project,
                work=work.id if work else None, clip=clip.id if clip else None, plan=plan, take=take,
                candidates=candidates, playable=playable, **extra)


def _playable(root, entry):
    if entry.damaged:
        return False
    try:
        library.verified_media(root, entry.source)
        return True
    except HTTPException:
        return False


def _slot(provider, shot):
    return provider, shot.project, shot.work, shot.revision, shot.plan, shot.take


def project(root, projects, index, *, attach_only=False):
    works = {(p.id, w.id, w.revision): w for p in projects for w in p.works}
    catalog = defaultdict(list)
    for (p, _, _), w in works.items():
        for clip in w.clips:
            if clip.group == "take":
                catalog[clip.source.sha256, clip.source.size].append((p, w, clip))
    copies = Counter(e.source.sha256 for e in index.items)
    slots = defaultdict(set)
    for (digest, _), bindings in catalog.items():
        for p, work, clip in bindings:
            if clip.plan and clip.take:
                slots[clip.provider, p, work.id, work.revision, clip.plan, clip.take].add(digest)
    for e in index.items:
        for shot in e.shots:
            if shot.take:
                slots[_slot(e.provider, shot)].add(e.source.sha256)
    archived = Counter()
    items = []
    for entry in index.items:
        has_target = entry.shots or (entry.resolution and entry.resolution.links)
        if attach_only and (not has_target or entry.conflict or entry.damaged):
            continue
        playable = _playable(root, entry)
        if playable:
            archived[entry.provider] += 1
        collision = copies[entry.source.sha256] > 1 or any(
            shot.take and len(slots[_slot(entry.provider, shot)]) > 1 for shot in entry.shots)
        guide_ok = True
        if entry.resolution and entry.resolution.window:
            try:
                library.verified_media(root, entry.resolution.window.media())
            except HTTPException:
                guide_ok = False
        items.append(_associate(entry, works, catalog, collision, playable, guide_ok))
    return dict(allowed=False, checked_at=index.checked_at, items=items,
                providers=[dict(**p.model_dump(), archived=archived[p.provider]) for p in index.providers])


@router.get("")
def listing(session: library.Session):
    root, projects = library.snapshot(with_collection=False)
    try:
        index = read(root)
        if index is None:
            return dict(allowed=False, checked_at=0, items=[], providers=[])
        from backend import director

        report = project(root, projects, index)
        director.project_decisions(root, index, report)
        return report
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(503, "Local results unavailable.") from None


def archive_key(root, index, entry):
    """Pin the local source clock and its earlier use without creating a shot assignment."""
    decision = entry.resolution
    if (not decision or decision.kind not in ("historical", "rehearsal") or not decision.matches(entry)
            or entry.damaged or entry.conflict or entry.disputed or entry.shots
            or sum(e.source.sha256 == entry.source.sha256 for e in index.items) != 1):
        raise ValueError
    if decision.window:
        library.verified_media(root, decision.window.media())
    elif not decision.archive_scope:
        raise ValueError
    return archive_digest(entry)


def archive_digest(entry):
    """Reproduce the media binding on the host after the server verified the archive assignment."""
    decision = entry.resolution
    fields = [entry.id, entry.source.size, entry.width, entry.height, entry.frames, entry.fps, decision.model_dump()]
    return sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@router.get("/clips/{clip}")
@router.head("/clips/{clip}")
def play(request: Request, clip: str, coverage_key: Digest | None = None):
    try:
        root = library.library_root()
        index = read(root)
        entry = library.select(index.items if index else [], clip)
        if entry.damaged:
            raise HTTPException(409, "Archived result needs verification.")
        if coverage_key is not None and (len(request.query_params.multi_items()) != 1 or
                                         coverage_key != archive_key(root, index, entry)):
            raise HTTPException(409, "Archive evidence changed.")
        return library.serve(root, entry.source, request)
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(503, "Local results unavailable.") from None


@router.get("/clips/{clip}/guide")
@router.head("/clips/{clip}/guide")
def guide(request: Request, clip: str):
    try:
        root, projects = library.snapshot(with_collection=False)
        index = read(root)
        entry = library.select(index.items if index else [], clip)
        decision = entry.resolution
        if not decision or not decision.window:
            raise HTTPException(404, "No edit reference.")
        listing = project(root, projects, index)
        if not any(r["id"] == clip and r["reason"] == "historical" for r in listing["items"]):
            raise HTTPException(409, "Edit reference needs verification.")
        return library.serve(root, decision.window.media(), request)
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(503, "Local results unavailable.") from None
