"""Read-only projection of verified provider results onto the current local catalog."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, model_validator

from backend import library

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


class Entry(Result):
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


def _new_take(entry, shot):
    title = " · ".join(x for x in (shot.plan, shot.take, entry.provider.capitalize(), entry.id[-6:]) if x)
    return library.Clip(
        id=entry.id, group="take", title=library.Text(en=title, tr=title),
        description=library.Text(en="Linked from the local result archive.", tr="Yerel sonuç arşivinden eşlendi."),
        provider=entry.provider, model=_display_model(entry.model), plan=shot.plan, take=shot.take,
        source=entry.source, width=entry.width, height=entry.height, fps=entry.fps, frames=entry.frames)


def _associate(entry, works, catalog, repeated, playable):
    """An existing project attachment alone cannot identify a shot."""
    matches = catalog.get((entry.source.sha256, entry.source.size), [])
    original = matches[0] if len(matches) == 1 else None
    project, work, clip = original or (None, None, None)
    reason = "missing_shot" if original else "no_match"
    conflict = bool(entry.conflict or len(matches) > 1 or repeated or not playable)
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
    scopes = {(s.project, s.work, s.revision, s.plan) for s in shots}
    if (len(scopes) > 1 or len({s.take for s in shots if s.take}) > 1 or
            any((s.project, s.work, s.revision) not in works for s in shots)):
        conflict = True
    plan, take = None, None
    if conflict:
        reason = "conflict"
    elif shots:
        shot = next((s for s in shots if s.take), shots[0])
        project = shot.project
        work = works[project, shot.work, shot.revision]
        plan, take = shot.plan, shot.take
        reason = "exact_job" if entry.shots else "catalog"
        if clip is None:
            if any(c.id == entry.id for c in work.clips):
                raise ValueError
            clip = _new_take(entry, shot)
            work.clips.append(clip)
        else:
            # Present the new association separately from the data in existing review pins.
            clip._linked_plan, clip._linked_take = plan, take
            if not clip.plan:
                clip.title = library.Text(en=f"{plan} · {clip.title.en}"[:2000], tr=f"{plan} · {clip.title.tr}"[:2000])
    candidates = []
    if plan is None:
        for s in shots + entry.suggestions:
            if (s.project, s.work, s.revision) in works and s.suggestion() not in candidates:
                candidates.append(s.suggestion())
        if candidates and not conflict:
            reason = "prompt_only"
    return dict(id=entry.id, provider=entry.provider, model=_display_model(entry.model), created=entry.created,
                status="linked" if plan else "review", reason=reason, project=project,
                work=work.id if work else None, clip=clip.id if clip else None, plan=plan, take=take,
                candidates=candidates, playable=playable)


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
        if attach_only and (not entry.shots or entry.conflict or entry.damaged):
            continue
        playable = _playable(root, entry)
        if playable:
            archived[entry.provider] += 1
        collision = copies[entry.source.sha256] > 1 or any(
            shot.take and len(slots[_slot(entry.provider, shot)]) > 1 for shot in entry.shots)
        items.append(_associate(entry, works, catalog, collision, playable))
    return dict(allowed=False, checked_at=index.checked_at, items=items,
                providers=[dict(**p.model_dump(), archived=archived[p.provider]) for p in index.providers])


@router.get("")
def listing(session: library.Session):
    root, projects = library.snapshot(with_collection=False)
    try:
        index = read(root)
        if index is None:
            return dict(allowed=False, checked_at=0, items=[], providers=[])
        return project(root, projects, index)
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(503, "Local results unavailable.") from None


@router.get("/clips/{clip}")
@router.head("/clips/{clip}")
def play(request: Request, clip: str):
    try:
        root = library.library_root()
        index = read(root)
        entry = library.select(index.items if index else [], clip)
        if entry.damaged:
            raise HTTPException(409, "Archived result needs verification.")
        return library.serve(root, entry.source, request)
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(503, "Local results unavailable.") from None
