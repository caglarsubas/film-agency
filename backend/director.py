"""Explicit local director comparisons. No raw history on the collection feed."""

from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, model_validator

from backend import collected, library

router = APIRouter(prefix="/api/collected/director")
ResultId = Annotated[str, Field(pattern=r"^result-[0-9a-f]{24}$")]


class Pin(library.Record):
    id: ResultId
    proof: collected.Digest


class Reference(library.Record):
    """An operator-pinned screening used for context only, without a shot match."""

    project: library.Slug
    edit: library.Slug
    sha256: collected.Digest
    size: int = Field(gt=0)
    fps: float = Field(gt=0, le=1000)
    frames: int = Field(gt=0)

    def media(self):
        return library.Source(path=f"collected/guide-{self.sha256}.mp4", size=self.size, sha256=self.sha256)


class Moment(library.Record):
    label: library.Text
    kind: Literal["source", "guide", "reference"]
    reference: Reference | None = None
    frame: int = Field(ge=0)
    other: Pin | None = None


class Pair(library.Record):
    title: library.Text
    left: Moment
    right: Moment


class Focus(library.Record):
    """Fractional inset for repeated comparisons in the same display geometry."""
    left: float = Field(ge=0, lt=1)
    top: float = Field(ge=0, lt=1)
    fraction: float = Field(ge=.1, le=1)

    @model_validator(mode="after")
    def bounds(self):
        if max(self.left, self.top) + self.fraction > 1:
            raise ValueError("Inset outside frame")
        return self


class Card(Pin):
    number: int = Field(gt=0, le=999999)
    project: library.Slug
    title: library.Text
    focus: Focus | None = None
    basis: Literal["director", "production", "brief"]
    history: library.Text
    observation: library.Text
    recommendation: library.Text
    pairs: list[Pair] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def comparison(self):
        for pair in self.pairs:
            left, right = pair.left, pair.right
            if ((left.other or left.reference) and (right.other or right.reference)) or any(
                m.other and m.other.id == self.id for m in (left, right)
            ):
                raise ValueError("Include the reviewed result")
            if not (left.other or right.other) and (left.kind, left.frame) == (right.kind, right.frame):
                raise ValueError("Use different frames")
        return self

    def moments(self):
        for pair in self.pairs:
            yield pair.left
            yield pair.right

    def resolve(self, entries):
        """Pin the take, source clock and guide separately for each side."""

        def checked(pin):
            item = entries.get(pin.id)
            d = item.resolution if item else None
            if (
                not d
                or d.evidence_sha256 != pin.proof
                or d.project != self.project
                or not d.matches(item)
                or item.conflict
                or item.damaged
                or item.disputed
            ):
                raise ValueError("Unverified comparison")
            return item

        target = checked(self)
        cue = target.continuity
        if not cue or cue.scope != "review" or not cue.bound(target, target.resolution):
            raise ValueError("No open review")
        frames = []
        for moment in self.moments():
            item = checked(moment.other) if moment.other else target
            if (moment.kind == "reference") != (moment.reference is not None):
                raise ValueError("Missing screening")
            if moment.reference and (moment.other or moment.reference.project != self.project):
                raise ValueError("Unrelated screening")
            clock = moment.reference or (item.resolution.window if moment.kind == "guide" else item)
            if not clock or moment.frame >= clock.frames:
                raise ValueError("Frame outside recording")
            source = item.source if moment.kind == "source" else clock.media()
            frames.append((moment, item, source, clock))
        return frames


class Image(library.Record):
    digest: collected.Digest
    size: int = Field(gt=0, le=8_000_000)

    def source(self):
        return library.Source(path=f"collected/still-{self.digest}.jpg", sha256=self.digest, size=self.size)


class Prepared(Card):
    images: list[Image] = Field(min_length=2, max_length=8)

    @property
    def key(self):
        # A replaced comparison must never reuse an earlier frame URL.
        return sha256(self.model_dump_json().encode()).hexdigest()[:24]


class Board(library.Record):
    version: Literal[1]
    cases: list[Prepared] = Field(max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        for attr in ("id", "number"):
            if len({getattr(c, attr) for c in self.cases}) != len(self.cases):
                raise ValueError("Duplicate review")
        return self


class Acceptance(library.Record):
    key: Annotated[str, Field(pattern=r"^[0-9a-f]{24}$")]
    id: ResultId
    project: library.Slug
    recommendation: library.Text
    recorded_at: int = Field(gt=0, lt=253402300800)
    status: Literal["accepted"]


class Ledger(library.Record):
    version: Literal[1]
    decisions: list[Acceptance] = Field(max_length=5000)

    @model_validator(mode="after")
    def distinct(self):
        if len({d.key for d in self.decisions}) != len(self.decisions):
            raise ValueError("Duplicate acceptance")
        return self


def ledger(view):
    path = view / "director-decisions.json"
    if path.is_symlink():
        raise ValueError
    if not path.exists():
        return Ledger(version=1, decisions=[])
    if not path.is_file() or path.resolve(strict=True) != path or path.stat().st_size > 16_000_000:
        raise ValueError
    return Ledger.model_validate_json(path.read_bytes())


def board_at(view):
    path = view / "director.json"
    if not path.is_file() or path.resolve(strict=True) != path or path.stat().st_size > 2_000_000:
        raise ValueError
    return Board.model_validate_json(path.read_bytes())


def _read():
    root = library.library_root()
    if root:
        path = root / "collected/director.json"
        if path.exists():
            board = board_at(path.parent)
            index = collected.read(root)
            if not index:
                raise ValueError
            return root, board.cases, index
    return root, [], None


def _present(case, entries, linked, root):
    frames = case.resolve(entries)
    photos = []
    for i, ((m, item, source, clock), image) in enumerate(zip(frames, case.images, strict=True)):
        if item.id not in linked:
            raise ValueError
        library.verified_media(root, source)
        library.verified_media(root, image.source())
        photos.append(
            dict(
                label=m.label,
                frame=m.frame,
                kind=m.kind,
                fps=clock.fps,
                edit=None if m.kind == "source" else clock.edit,
                id=None if m.kind == "reference" else item.id,
                url=f"/api/collected/director/{case.key}/{i}",
            )
        )
    pairs = [
        dict(title=p.title, left=photos[2 * i], right=photos[2 * i + 1]) for i, p in enumerate(case.pairs)
    ]
    return dict(case.model_dump(exclude={"proof", "images", "pairs"}), pairs=pairs)


def _visible(root, cases, index, report):
    linked = {r["id"] for r in report["items"] if r["status"] == "linked" and r["playable"]}
    entries = {e.id: e for e in index.items}
    accepted = {d.key: d for d in ledger(root / "collected").decisions}
    for case in cases:
        try:
            data = _present(case, entries, linked, root)
        except (ValueError, HTTPException):
            continue
        decision = accepted.get(case.key)
        if (decision and decision.id == case.id and decision.project == case.project
                and decision.recommendation == case.recommendation):
            data["decision"] = dict(number=case.number, status=decision.status, recorded_at=decision.recorded_at)
        yield data


def project_decisions(root, index, report):
    """Expose only verified editorial status. Keep the original evidence immutable."""
    try:
        view = root / "collected"
        if not (view / "director-decisions.json").exists():
            return
        cases = board_at(view).cases
        decisions = {c["id"]: c["decision"] for c in _visible(root, cases, index, report) if "decision" in c}
    except (OSError, ValueError, RuntimeError):
        return  # Ambiguous or unreadable evidence leaves every affected review open.
    for row in report["items"]:
        if row["id"] in decisions:
            row["continuity"]["decision"] = decisions[row["id"]]


@router.get("")
def comparisons(session: library.Session):
    try:
        root, cases, index = _read()
        if not cases:
            return dict(allowed=False, cases=[], unavailable=0)
        _, projects = library.snapshot(with_collection=False)
        report = collected.project(root, projects, index)
        visible = list(_visible(root, cases, index, report))
        return dict(allowed=False, cases=visible, unavailable=len(cases) - len(visible))
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(503, "Local review unavailable.") from None


@router.get("/{key}/{number}")
def still(request: Request, key: str, number: int):
    try:
        root, cases, index = _read()
        case = next(c for c in cases if c.key == key)
        if number < 0 or number >= len(case.images) or len(case.images) != 2 * len(case.pairs):
            raise ValueError
        frames = case.resolve({e.id: e for e in index.items})
        for _, item, source, _ in frames[number // 2 * 2 :][:2]:
            library.verified_media(root, item.source)
            library.verified_media(root, source)
        return library.serve(root, case.images[number].source(), request)
    except (OSError, StopIteration, RuntimeError, ValueError):
        raise HTTPException(404, "Review image unavailable.") from None
