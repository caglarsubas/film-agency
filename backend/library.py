"""Read-only, opt-in local screenings. No provider, queue, release or file import."""
from functools import lru_cache
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PrivateAttr, computed_field, model_validator

router = APIRouter(prefix="/api/library")
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
Session = Annotated[UUID, Header(alias="X-Session-Id")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_min_length=1, str_max_length=2000,
                              allow_inf_nan=False)


class Text(Record):
    en: str
    tr: str


class Source(Record):
    path: str
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def relative_only(self):
        parts = self.path.split("/")
        if (len(parts) != 2 or any(part in ("", ".", "..") for part in parts)
                or "\\" in self.path or ":" in self.path or "\x00" in self.path):
            raise ValueError("Invalid media reference")
        return self


class Marker(Record):
    frame: int = Field(ge=0)
    title: Text


Provider = Literal["higgsfield", "brioi", "loopling"]
ShotCode = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")]


def display_name(value: str) -> str:
    if re.search(r"[0-9a-f]{12}|www\.|\.[a-z]{2,}\b", value, re.I):
        raise ValueError("Expected a display name")
    return value


ModelName = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,79}$"), AfterValidator(display_name)]


class Clip(Record):
    id: Slug
    group: Literal["cut", "mix", "take", "extra"]
    title: Text
    description: Text
    source: Source = Field(exclude=True)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    frames: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)
    markers: list[Marker] = Field(default_factory=list)
    provider: Provider | None = None
    model: ModelName | None = None
    plan: ShotCode | None = None
    take: ShotCode | None = None

    # Only the receipt reader can mark an import. A catalog ID or an
    # operator-supplied field cannot assert that a receipt was found.
    _from_receipt: bool = PrivateAttr(default=False)
    _linked_plan: str | None = PrivateAttr(default=None)
    _linked_take: str | None = PrivateAttr(default=None)

    @property
    def display_plan(self):
        return self.plan or self._linked_plan

    @property
    def display_take(self):
        return self.take or self._linked_take

    @computed_field
    @property
    def local_import(self) -> bool:
        return self._from_receipt

    @model_validator(mode="after")
    def check_cut(self):
        if not self.source.path.lower().endswith(".mp4"):
            raise ValueError("Expected MP4")
        if self.group != "take" and any((self.provider, self.model, self.plan, self.take)):
            raise ValueError("Provenance is attached to takes only")
        if self.model and not self.provider:
            raise ValueError("Model requires a provider")
        previous = -1
        for marker in self.markers:
            if not previous < marker.frame < self.frames:
                raise ValueError("Markers must be ordered, unique and in bounds")
            previous = marker.frame
        return self


def unique(items):
    if len({item.id for item in items}) != len(items):
        raise ValueError("Duplicate id in scope")


class Work(Record):
    id: Slug
    title: str
    revision: str
    stage: Literal["review", "approved", "rehearsal"]
    summary: Text
    next: Text
    notes: list[Text]
    clips: list[Clip] = Field(min_length=1)

    @model_validator(mode="after")
    def check_clips(self):
        unique(self.clips)
        return self


class Production(Record):
    id: Slug
    title: str
    subtitle: str
    kind: Literal["commercial", "film", "series"]
    poster: Source | None = Field(default=None, exclude=True)
    works: list[Work] = Field(min_length=1)

    @model_validator(mode="after")
    def check_project(self):
        unique(self.works)
        if self.poster and not self.poster.path.lower().endswith((".jpg", ".jpeg", ".png")):
            raise ValueError("Unsupported poster format")
        return self


class Catalog(Record):
    version: Literal[1]
    projects: list[Production] = Field(min_length=1)

    @model_validator(mode="after")
    def check_projects(self):
        unique(self.projects)
        return self


class TakeLabels(Record):
    """Operator labels used by the importer and the receipt reader."""
    project: Slug
    work: Slug
    revision: str = Field(max_length=120)
    provider: Provider
    model: ModelName
    plan: ShotCode
    take: ShotCode


class ArchivedTake(TakeLabels):
    """One operator-labelled local file. No external identifiers or authority."""
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    frames: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)
    width: int = Field(gt=0)
    height: int = Field(gt=0)

    @property
    def key(self):
        # A replacement in the same slot needs a new take or revision.
        scope = [self.project, self.work, self.revision, self.provider,
                 self.model, self.plan, self.take]
        return "local-" + sha256(json.dumps(scope, ensure_ascii=True).encode()).hexdigest()[:32]

    def clip(self):
        provider = self.provider.capitalize()
        name = f"{self.plan} · {self.take} · {provider}"
        return Clip(id=self.key, group="take", title=Text(en=name, tr=name),
                    description=Text(
                        en=f"{self.model} · Local import. The source label was supplied by the operator.",
                        tr=f"{self.model} · Yerel kopya. Kaynak bilgisini içe aktaran kişi girdi."),
                    source=Source(path=f"takes/{self.key}.mp4", size=self.size, sha256=self.sha256),
                    **self.model_dump(include={"provider", "model", "plan", "take", "frames",
                                               "fps", "width", "height"}))


def take_receipt(file):
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 4096:
        raise ValueError
    row = ArchivedTake.model_validate_json(file.read_bytes())
    if file.stem != row.key:
        raise ValueError
    return row


def _local_takes(root, projects):
    # The host publishes the receipt last. The app only reads this directory.
    folder = root / "takes"
    if not folder.exists() or folder.is_symlink() or not folder.is_dir():
        return
    lookup = {(p.id, w.id, w.revision): w for p in projects for w in p.works}
    for file in sorted(folder.glob("local-*.json")):
        try:
            row = take_receipt(file)
            work = lookup.get((row.project, row.work, row.revision))
            if not work or any(c.id == row.key for c in work.clips):
                continue
            clip = row.clip()
            video = root / clip.source.path
            if video.is_file() and video.resolve(strict=True) == video and video.stat().st_size == row.size:
                clip._from_receipt = True
                work.clips.append(clip)
        except (OSError, ValueError, RuntimeError):
            continue


def library_root():
    folder = os.getenv("PICTAL_LIBRARY")
    if not folder:
        return None
    root = Path(folder)
    if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError
    return root


def base_catalog(root):
    path = root / "catalog.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError
    return Catalog.model_validate_json(path.read_bytes()).projects


def snapshot(*, with_collection=True):
    try:
        root = library_root()
        if root is None:
            return None, []
        projects = base_catalog(root)
        _local_takes(root, projects)
        if with_collection:
            from backend import collected
            try:
                index = collected.read(root)
                if index:
                    collected.project(root, projects, index, attach_only=True)
            except (OSError, ValueError, RuntimeError):
                # An invalid optional report must not disable the original catalog.
                projects = base_catalog(root)
                _local_takes(root, projects)
        return root, projects
    except (OSError, RuntimeError, ValueError):
        # Validation errors may contain private text and source paths.
        raise HTTPException(503, "Local project catalog unavailable.") from None


def select(items, key):
    for item in items:
        if item.id == key:
            return item
    raise HTTPException(404, "Local item unavailable.")


@lru_cache(maxsize=1024)
def content_hash(path, identity):
    # Recheck after any replacement or edit. Range requests for the same file
    # share one verified digest, not a copy of the media.
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verified_media(root, source):
    path = root / source.path
    try:
        if not path.is_file() or path.resolve(strict=True) != path:
            raise OSError
        info = path.stat()
        identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if info.st_size != source.size or content_hash(path, identity) != source.sha256:
            raise HTTPException(409, "Local media has changed.")
    except (RuntimeError, OSError):
        raise HTTPException(404, "Local media unavailable.") from None
    return path, info


def serve(root, source, request):
    if source is None:
        raise HTTPException(404, "No poster.")
    if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        raise HTTPException(403, "Local playback only.")
    if "," in request.headers.get("range", ""):
        raise HTTPException(416, "One range per request.")
    path, info = verified_media(root, source)
    return FileResponse(path, stat_result=info, headers={"Cross-Origin-Resource-Policy": "same-origin"})


def review_key(project, work, clip):
    # Bind both the bytes and their interpretation. Never expose the source digest.
    fields = [project, work.id, work.revision, clip.id, clip.source.sha256, clip.source.size,
              clip.width, clip.height, clip.fps, clip.frames, [m.model_dump() for m in clip.markers]]
    return sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def take_pin(take):
    return dict(sha256=take.source.sha256, size=take.source.size, provider=take.provider, model=take.model,
                plan=take.plan, take=take.take, local_import=take.local_import,
                frames=take.frames, fps=take.fps, width=take.width, height=take.height)


def reference_key(project, work, take):
    fields = [project, work.id, work.revision, take.id, take_pin(take)]
    return sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _public(project):
    result = dict(project.model_dump(), has_poster=project.poster is not None)
    for work, data in zip(project.works, result["works"], strict=True):
        for clip, item in zip(work.clips, data["clips"], strict=True):
            if len(clip.markers) >= 2:
                item["review_key"] = review_key(project.id, work, clip)
            if clip.group == "take":
                item.update(plan=clip.display_plan, take=clip.display_take, take_key=reference_key(project.id, work, clip))
    return result


@router.get("")
def library(session: Session):
    _, projects = snapshot()
    return {"allowed": False, "projects": [_public(p) for p in projects]}


@router.get("/{project}/poster")
@router.head("/{project}/poster")
def poster(request: Request, project: str):
    root, projects = snapshot()
    return serve(root, select(projects, project).poster, request)


def _check_take(project, work, clip, key):
    if clip.group != "take" or key != reference_key(project, work, clip):
        raise HTTPException(409, "The reference take has changed.")


@router.get("/{project}/{work}/clips/{clip}/take-review")
def take_detail(project: str, work: str, clip: str, take_key: str, session: Session):
    """Read local review notes only for the currently pinned take."""
    from backend.take_review import read_report

    root, projects = snapshot()
    selected = select(select(projects, project).works, work)
    media = select(selected.clips, clip)
    _check_take(project, selected, media, take_key)
    return dict(allowed=False, semantic=read_report(root, take_key, media, private=True))


@router.get("/{project}/{work}/clips/{clip}")
@router.head("/{project}/{work}/clips/{clip}")
def play(request: Request, project: str, work: str, clip: str,
         version: str | None = None, take_key: str | None = None):
    root, projects = snapshot()
    selected = select(select(projects, project).works, work)
    media = select(selected.clips, clip)
    if version is not None and version != review_key(project, selected, media):
        raise HTTPException(409, "The local cut has changed.")
    if take_key is not None:
        _check_take(project, selected, media, take_key)
    return serve(root, media.source, request)
