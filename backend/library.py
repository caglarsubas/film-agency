"""Read-only, opt-in local screenings. No provider, queue, release or file import."""
from functools import lru_cache
from hashlib import file_digest
import os
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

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

    @model_validator(mode="after")
    def check_cut(self):
        if not self.source.path.lower().endswith(".mp4"):
            raise ValueError("Expected MP4")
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


def snapshot():
    folder = os.getenv("PICTAL_LIBRARY")
    if not folder:
        return None, []
    root = Path(folder)
    try:
        path = root / "catalog.json"
        if (not root.is_absolute() or root.resolve(strict=True) != root or path.is_symlink()
                or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024):
            raise ValueError
        return root, Catalog.model_validate_json(path.read_bytes()).projects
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


def serve(root, source, request):
    if source is None:
        raise HTTPException(404, "No poster.")
    if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        raise HTTPException(403, "Local playback only.")
    if "," in request.headers.get("range", ""):
        raise HTTPException(416, "One range per request.")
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
    return FileResponse(path, stat_result=info, headers={"Cross-Origin-Resource-Policy": "same-origin"})


@router.get("")
def library(session: Session):
    _, projects = snapshot()
    return {"allowed": False, "projects": [
        dict(p.model_dump(), has_poster=p.poster is not None) for p in projects
    ]}


@router.api_route("/{project}/poster", methods=["GET", "HEAD"])
def poster(request: Request, project: str):
    root, projects = snapshot()
    return serve(root, select(projects, project).poster, request)


@router.api_route("/{project}/{work}/clips/{clip}", methods=["GET", "HEAD"])
def play(request: Request, project: str, work: str, clip: str):
    root, projects = snapshot()
    selected = select(select(projects, project).works, work)
    return serve(root, select(selected.clips, clip).source, request)
