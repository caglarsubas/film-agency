"""Independent, on-demand checks of mounted local sources. Aggregate results only."""
from hashlib import file_digest
import os
from stat import S_ISREG
from threading import Lock
from time import time
from typing import Literal, get_args

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend import inbox, library

router = APIRouter(prefix="/api/archive-health")
SourceName = Literal["catalog", "drafts", "takes"]
_checks = {name: Lock() for name in get_args(SourceName)}


def _files(source):
    root = library.library_root()
    if root is None:
        raise ValueError
    if source == "catalog":
        entries = [(c.provider or "other", c.source)
                   for p in library.base_catalog(root) for w in p.works for c in w.clips]
        return root, entries, 0, 0

    # Never substitute a linked catalog file for its expected archive copy.
    drafts = source == "drafts"
    receipts = root / ("receipts" if drafts else "takes")
    videos = root / ("incoming" if drafts else "takes")
    for directory in (receipts, videos):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError

    entries = []
    invalid = 0
    stems = set()
    for path in receipts.iterdir():
        if path.suffix != ".json" or (not drafts and not path.name.startswith("local-")):
            continue
        stems.add(path.stem)
        try:
            if drafts:
                row = inbox._receipt(path)
                item = library.Source(path=f"incoming/{row.id}.mp4", size=row.bytes, sha256=row.sha256)
                entries.append(("higgsfield", item))
            else:
                # Older revisions remain in the archive, even after the UI
                # has stopped offering those takes to the current scene.
                row = library.take_receipt(path)
                entries.append((row.provider, row.clip().source))
        except (OSError, ValueError, RuntimeError):
            invalid += 1
    untracked = sum(1 for path in videos.iterdir()
                    if path.suffix.lower() == ".mp4" and path.stem not in stems)
    return root, entries, invalid, untracked


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _verify(root, item):
    # Source validation restricts each relative path to a directory and a file.
    # Do not rely on the playback cache or follow either part through a symlink.
    folder, name = item.path.split("/")
    try:
        directory = os.open(root / folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if not S_ISREG(info.st_mode):
                    return "unreadable"
                if info.st_size != item.size or file_digest(stream, "sha256").hexdigest() != item.sha256:
                    return "changed"
                if _identity(os.stat(name, dir_fd=directory, follow_symlinks=False)) != _identity(info):
                    return "changed"
                return "verified"
        finally:
            os.close(directory)
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError, RuntimeError):
        return "unreadable"


@router.get("/{source}")
async def check(source: SourceName, request: Request, session: library.Session):
    if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        raise HTTPException(403, "Local checks only.")
    lock = _checks[source]
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "Local check already running.")
    try:
        root, files, invalid, untracked = await run_in_threadpool(_files, source)
        providers = {key: dict(verified=0, verified_bytes=0, missing=0, changed=0, unreadable=0)
                     for key in (*get_args(library.Provider), "other")}
        for provider, item in files:
            if await request.is_disconnected():
                raise HTTPException(499, "Local check stopped.")
            state = await run_in_threadpool(_verify, root, item)
            providers[provider][state] += 1
            if state == "verified":
                providers[provider]["verified_bytes"] += item.size
        return dict(source=source, checked_at=int(time()), allowed=False, providers=providers,
                    invalid_receipts=invalid, untracked=untracked)
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(503, "Local archive source unavailable.") from None
    finally:
        lock.release()
