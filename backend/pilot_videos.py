"""Read-only local pilot clips and offline result matches. Never a provider receipt or approval."""
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import stat

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator

from backend import db, draft_pilot, library, pilot_snapshot, result_links
from backend.pilot_mapping import PILOT, PLAN

MOUNT = Path("/run/pictal-pilot-videos")


def no_input(request: Request):
    if (request.query_params or "transfer-encoding" in request.headers
            or request.headers.get("content-length", "0") != "0"):
        raise HTTPException(422, "Pilot görüntüleri ek girdi kabul etmez.")


router = APIRouter(prefix="/api/pilot/videos", dependencies=[Depends(no_input)])


class Media(library.Record):
    size: int = Field(gt=0, le=1024**3)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    width: int = Field(ge=848, le=860)
    height: int = Field(ge=480, le=480)
    fps: float = Field(ge=1, le=240)
    frames: int = Field(gt=0, le=1201)

    @model_validator(mode="after")
    def matches_duration(self):
        # 480p encoders pad the width. Allow at most one frame or 50 ms of drift.
        if abs(self.frames - 5 * self.fps) > min(1, 0.05 * self.fps):
            raise ValueError("Unexpected pilot duration")
        return self


def digest(value):
    return sha256(draft_pilot.request_bytes(value)).hexdigest()


def record(pilot, submission, variant, media, *, evidence=None):
    """Pin the full reviewed document, provider settings and measured bytes together."""
    if submission["state"] != "available":
        raise ValueError("Missing submission")
    data = dict(version=1, source="manual", pilot_id=pilot["pilot_id"], submission=digest(submission),
                provider=variant["provider"], model=variant["model"], take=variant["take"],
                request_sha256=variant["request_sha256"], media=media.model_dump())
    if evidence is not None:
        if evidence["bytes"] != media.size or evidence["sha256"] != media.sha256:
            raise ValueError("Unexpected pilot bytes")
        data.update(source="offline_result", evidence=digest(evidence))
    return dict(data=data, key=digest(data))


def storage():
    root = MOUNT if os.getenv("PICTAL_PILOT_SNAPSHOT") == "1" else db.data_root() / "pilot" / "videos"
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or root.resolve(strict=True) != root
            or info.st_mode & 0o077 or info.st_uid != os.getuid()):
        raise ValueError("Unsafe storage")
    return root


def paths(root, provider, *, linked=False):
    prefix = "result" if linked else "manual"
    return root / f"{prefix}-pilot-{provider}.json", root / f"{provider}.mp4"


def _read(root, pilot, submission, variant):
    receipt, video = paths(root, variant["provider"])
    linked, _ = paths(root, variant["provider"], linked=True)
    evidence = None
    if os.path.lexists(linked):
        if os.path.lexists(receipt):
            raise ValueError("Conflicting video records")
        receipt = linked
        evidence = result_links.evidence(root, submission, variant)
    elif not os.path.lexists(receipt) and not os.path.lexists(video):
        return None
    info = video.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise ValueError("Invalid file")
    saved = pilot_snapshot._read(receipt)
    media = Media.model_validate(saved["data"]["media"])
    expected = record(pilot, submission, variant, media, evidence=evidence)
    if draft_pilot.request_bytes(saved) != draft_pilot.request_bytes(expected):
        raise ValueError("Stale binding")
    source = library.Source(path=f"{root.name}/{video.name}", size=media.size, sha256=media.sha256)
    library.verified_media(root.parent, source)
    public = dict(key=expected["key"], **media.model_dump(exclude={"size", "sha256"}))
    if evidence is not None:
        public["link"] = result_links.public_link(variant)
    return source, public


def _catalog():
    submission = pilot_snapshot.report()
    try:
        root = storage() if submission["state"] == "available" else None
    except (OSError, ValueError, RuntimeError):
        root = None
    return _project(root, submission)


def _project(root, submission):
    pilot = draft_pilot.build_pilot()
    result = dict(view="videos", version=1, pilot_id=pilot["pilot_id"], allowed=False,
                  work=PILOT.remote_work, plan=PLAN, revision="v2", seconds=pilot["seconds"],
                  height=pilot["height"], aspect=pilot["aspect"], submission=submission["state"], items=[])
    sources = {}
    for variant in pilot["variants"]:
        provider = variant["provider"]
        item = dict(provider=provider, model=variant["model"], take=f"T{variant['take']:02d}",
                    state="unavailable", media=None)
        result["items"].append(item)
        if root is None:
            continue
        try:
            clip = _read(root, pilot, submission, variant)
            if clip is None:
                if os.path.lexists(result_links.path(root, provider, "request")):
                    result_links.request(root, submission, variant)
                    item["state"] = "pending"
                else:
                    item["state"] = "empty"
                continue
        except (*pilot_snapshot.INVALID, HTTPException):
            item["state"] = "invalid"
            continue
        sources[provider], item["media"] = clip
        item["state"] = "ready"

    # A copied file under two labels must not count as two independent takes.
    counts = Counter(source.sha256 for source in sources.values())
    for item in result["items"]:
        source = sources.get(item["provider"])
        if source and counts[source.sha256] > 1:
            item.update(state="invalid", media=None)
    return result, root, sources


@router.get("")
def videos(session: library.Session):
    return _catalog()[0]


@router.get("/{provider}/{key}")
@router.head("/{provider}/{key}")
def play(request: Request, provider: str, key: str):
    # Browser players cannot set a session header. Only a current opaque key
    # can select a verified file, and neither URL segment becomes a file path.
    return _play(_catalog(), request, provider, key)


def _play(bundle, request, provider, key):
    catalog, root, sources = bundle
    for item in catalog["items"]:
        if item["provider"] == provider and item["state"] == "ready" and item["media"]["key"] == key:
            return library.serve(root.parent, sources[provider], request)
    raise HTTPException(404, "Pilot görüntüsü bulunamadı.")


# Keep test patterns outside manual and collected slots, including on every range read.
rehearsal_router = APIRouter(prefix="/api/pilot/rehearsal", dependencies=[Depends(no_input)])


def rehearsal_path(root):
    return root / ("rehearsal-v1-" + draft_pilot.build_pilot()["pilot_id"])


def pattern_catalog(root):
    info = root.lstat()
    if (root.resolve(strict=True) != root or not stat.S_ISDIR(info.st_mode)
            or info.st_mode & 0o077 or info.st_uid != os.getuid()):
        raise ValueError("Invalid rehearsal directory")
    submission = pilot_snapshot._project(pilot_snapshot.pattern_fixture())
    report, _, sources = _project(root, submission)
    identities = []
    for item in report["items"]:
        provider, media = item["provider"], item["media"]
        if (item["state"] != "ready" or not media.get("link")
                or (media["width"], media["height"], media["frames"], media["fps"]) != (854, 480, 120, 24)):
            raise ValueError("Incomplete rehearsal")
        identities.append((provider, media["key"]))
    marker = pilot_snapshot._read(root / "patterns.json")
    if marker != dict(version=1, digest=digest(identities), source="synthetic_patterns"):
        raise ValueError("Unverified rehearsal")
    report.update(view="rehearsal", synthetic=True, network=False, submissions=0)
    return report, root, sources


def _rehearsal():
    try:
        return pattern_catalog(rehearsal_path(storage()))
    except (*pilot_snapshot.INVALID, RuntimeError, HTTPException):
        raise HTTPException(404, "Offline rehearsal unavailable.") from None


@rehearsal_router.get("")
def patterns(session: library.Session):
    return _rehearsal()[0]


@rehearsal_router.get("/{provider}/{key}")
@rehearsal_router.head("/{provider}/{key}")
def pattern_video(request: Request, provider: str, key: str):
    return _play(_rehearsal(), request, provider, key)
