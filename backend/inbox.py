"""Read-only view of explicitly archived local video drafts."""
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
import os
import re
from stat import S_ISREG
from time import monotonic, time
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from backend import library

router = APIRouter(prefix="/api/inbox")


class LocalCheck(library.Record):
    checked_at: int = Field(gt=0)
    receipts: int = Field(ge=0)
    verified: int = Field(ge=0)
    verified_bytes: int = Field(ge=0)
    errors: int = Field(ge=0)


def _report(root):
    if root is None:
        return {}
    path = root / "receipts" / "last-check"
    try:
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 1024:
            return {}
        report = LocalCheck.model_validate_json(path.read_bytes())
        if (report.checked_at > time() + 60 or report.receipts < report.verified
                or report.verified_bytes < report.verified or (report.verified == 0 and report.verified_bytes)):
            return {}
        return {"check": report.model_dump()}
    except (OSError, ValueError, RuntimeError):
        return {}


class Receipt(library.Record):
    id: UUID
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    bytes: int = Field(gt=0)
    frames: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    created: float = Field(ge=0)
    model: str = Field(max_length=120)


def _receipt(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError
    row = Receipt.model_validate_json(path.read_bytes())
    if not row.id.int or path.name != f"{row.id}.json":
        raise ValueError
    # Reject identifiers, URLs and private paths even when the model will be hidden.
    if (not re.fullmatch(r"[\w.()+ /-]+", row.model)
            or any(part.strip() in ("", ".", "..") for part in row.model.split("/"))
            or re.search(r"[a-f0-9]{12}|[a-f0-9]{8}-[a-f0-9]{4}|www\.|\.[a-z]{2,}\b", row.model, re.I)):
        raise ValueError
    return row


def _available(root, source):
    """Listing checks location and size only. Playback verifies the content hash."""
    path = root / source.path
    try:
        if path.resolve(strict=True) != path:
            return False
        info = path.stat()
        return S_ISREG(info.st_mode) and info.st_size == source.size
    except (OSError, RuntimeError):
        return False


def _clip(root, row):
    source = library.Source(path=f"incoming/{row.id}.mp4", size=row.bytes, sha256=row.sha256)
    if not _available(root, source):
        raise ValueError
    # A local display key stays stable without exposing job IDs or content hashes.
    token = sha256(b"pictal-inbox-v1" + row.id.bytes + bytes.fromhex(row.sha256)).hexdigest()[:24]
    stamp = datetime.fromtimestamp(row.created, timezone.utc).strftime("%Y-%m-%d · %H:%M:%S UTC")
    label = token[:6].upper()
    model_en, model_tr = "Video draft", "Video taslağı"
    if re.fullmatch(r"(?:[\w-]+/)?[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,63}", row.model):
        model_en = model_tr = row.model.rsplit("/", 1)[-1]
    return library.Clip(
        id=f"draft-{token}", group="take", source=source,
        title=library.Text(en=f"Draft {label} · {stamp}", tr=f"Taslak {label} · {stamp}"),
        description=library.Text(en=f"{model_en} · Awaiting assignment to a production and scene.",
                                 tr=f"{model_tr} · Yapım ve sahne eşleştirmesi bekleniyor."),
        frames=row.frames, fps=row.fps, width=row.width, height=row.height,
    )


@lru_cache(maxsize=2)
def _index(folder, generation):
    root, projects = library.snapshot()
    if root is None:
        return None, 0, 0, []
    if str(root) != folder:
        raise HTTPException(503, "Local archive unavailable.")
    linked_sources = {(c.source.sha256, c.source.size)
                      for project in projects for work in project.works for c in work.clips
                      if _available(root, c.source)}
    linked = unavailable = 0
    pending = []
    receipts = root / "receipts"
    if receipts.is_symlink() or (receipts.exists() and not receipts.is_dir()):
        raise HTTPException(503, "Local archive unavailable.")
    if receipts.is_dir():
        for path in receipts.glob("*.json"):
            try:
                row = _receipt(path)
                if (row.sha256, row.bytes) in linked_sources:
                    linked += 1
                    continue
                pending.append((row.created, _clip(root, row)))
            except (OSError, RuntimeError, ValueError, OverflowError):
                unavailable += 1
    pending.sort(key=lambda item: (item[0], item[1].id), reverse=True)
    return root, linked, unavailable, [clip for _, clip in pending]


def _read():
    # Native players request many byte ranges. Reuse one short-lived index while
    # library.serve independently rechecks the selected file on every request.
    try:
        return _index(os.getenv("PICTAL_LIBRARY", ""), int(monotonic() // 10))
    except OSError:
        raise HTTPException(503, "Local archive unavailable.") from None


@router.get("")
def listing(session: library.Session):
    _index.cache_clear()  # An explicit list refresh sees newly archived files immediately.
    root, linked, unavailable, clips = _read()
    return dict(**_report(root), allowed=False, linked=linked, pending=len(clips), unavailable=unavailable,
                clips=[clip.model_dump() for clip in clips])


@router.api_route("/clips/{clip}", methods=["GET", "HEAD"])
def play(request: Request, clip: str):
    root, _, _, clips = _read()
    return library.serve(root, library.select(clips, clip).source, request)
