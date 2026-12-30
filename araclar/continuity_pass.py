"""Pinned local continuity checks. A cue can request inspection, never authorize a cut."""

from functools import partial
from pathlib import Path
import subprocess
from types import SimpleNamespace
from typing import Annotated, Literal

from pydantic import Field, model_validator

from araclar.collect_results import _path
from araclar.director_frames import _check
from backend import after_cut, collected, gaze_continuity, library


Unit = Annotated[float, Field(ge=0, le=1)]
Box = tuple[Unit, Unit, Unit, Unit]
Frame = Annotated[int, Field(ge=0)]


class Window(library.Record):
    first: Frame
    stop: Frame

    @model_validator(mode="after")
    def ordered(self):
        if self.first >= self.stop:
            raise ValueError("Empty view")
        return self


class Face(Window):
    roi: Box


class Direction(library.Record):
    left: Face
    right: Face
    same_axis: bool = False

    @model_validator(mode="after")
    def distinct(self):
        a, b = self.left, self.right
        if a.stop > b.first and b.stop > a.first:
            if not (a.first == b.first and a.stop == b.stop and (
                a.roi[2] <= b.roi[0] or b.roi[2] <= a.roi[0] or
                a.roi[3] <= b.roi[1] or b.roi[3] <= a.roi[1]
            )):
                raise ValueError("Use two distinct singles or disjoint subjects in one view")
        return self


class Lift(library.Record):
    view: Face
    deadline: Frame
    stable_view: bool = False


class Features(Window):
    hand: Box
    prop: Box


class Reach(Features):
    locked_camera: bool = False
    background: Box | None = None


class Release(library.Record):
    placed: Frame
    views: list[Features] = Field(min_length=1, max_length=12)
    pace_seconds: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def contiguous(self):
        previous = self.placed
        for view in self.views:
            if view.first != previous:
                raise ValueError("Re-anchor on consecutive frames")
            previous = view.stop
        return self


class Plan(Window):
    sha256: collected.Digest
    kind: Literal["source", "guide"] = "source"
    cuts: list[Frame] = Field(default_factory=list, max_length=512)
    direction: Direction | None = None
    lift: Lift | None = None
    reach: Reach | None = None
    release: Release | None = None

    @model_validator(mode="after")
    def bounded(self):
        if self.stop - self.first > 3600 or self.cuts != sorted(set(self.cuts)):
            raise ValueError("Use a bounded, ordered sequence")
        if any(not self.first < n < self.stop for n in self.cuts):
            raise ValueError("Cut outside interval")
        windows = []
        if self.direction:
            windows.extend([self.direction.left, self.direction.right])
        if self.lift:
            windows.append(self.lift.view)
            if not self.lift.view.first <= self.lift.deadline < self.lift.view.stop:
                raise ValueError("Invalid lift deadline")
        if self.reach:
            windows.append(self.reach)
        if self.release:
            windows.extend(self.release.views)
        if any(v.first < self.first or v.stop > self.stop for v in windows):
            raise ValueError("Check outside interval")
        return self


def _motion(frames, clip, *, plan):
    import numpy as np
    from backend.motion_cadence import analyze_cadence
    from backend.motion_stutter import analyze_stutter

    # Ignore the surrounding sequence even when the selected range is part of a larger edit.
    batch = []
    count = 0
    for n, frame in enumerate(frames):
        if plan.first <= n < plan.stop:
            batch.append(frame)
        count += 1
    if count != clip.frames:
        raise ValueError("Incomplete recording")
    segment = SimpleNamespace(frames=len(batch), fps=clip.fps, markers=[])
    cuts = sorted(set(plan.cuts) | {s.frame + plan.first for s in after_cut.observe(batch, segment)
                                    if s.kind == "internal_change"})
    gray = np.frombuffer(b"".join(batch), np.uint8).reshape(-1, 90, 160)
    starts = [0] + [n - plan.first for n in cuts]
    result = analyze_stutter(gray, clip.fps, starts)
    candidates = analyze_cadence(gray, clip.fps, starts, result)
    for candidate in candidates:
        candidate["peer"] += plan.first
        candidate["anchors"] = [n + plan.first for n in candidate["anchors"]]
    result["cadence_review"] = candidates
    for event in result["events"] + candidates:
        for field in ("before", "hold", "after"):
            event[field] += plan.first
    return cuts, result


def _detail(path, first, stop):
    import numpy as np

    if stop - first > 600:
        raise ValueError("Use a short interaction")
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
        "-f", "mov", "-enable_drefs", "0", "-noautorotate", "-i", str(path), "-map", "0:v:0",
        "-an", "-sn", "-dn", "-vf", f"trim=start_frame={first}:end_frame={stop},scale=480:270:flags=area,format=gray",
        "-fps_mode", "passthrough", "-f", "rawvideo", "-",
    ], timeout=180, stderr=subprocess.DEVNULL)
    return np.frombuffer(raw, np.uint8).reshape(stop - first, 270, 480)


def _interaction(path, fps, action):
    from backend.interaction_timing import analyze_reach, stable_release

    views = action.views if isinstance(action, Release) else [action]
    start = views[0].first
    gray = _detail(path, start, views[-1].stop)
    anchors = [dict(first=v.first-start, stop=v.stop-start, hand=v.hand, prop=v.prop) for v in views]
    if isinstance(action, Release):
        result = stable_release(gray, fps, placed=0, views=anchors, pace_seconds=action.pace_seconds)
    else:
        result = analyze_reach(gray, fps, **anchors[0], background=action.background)
    if result.get("frame") is not None:
        result["frame"] += start
    for view in result["coverage"]:
        for key in ("first", "stop", "tracked_stop"):
            view[key] += start
    if result["reason"] == "insufficient_track":
        # Report the first missing sample, never turn disappearance into release.
        for view in result["coverage"]:
            n = view["tracked_stop"]
            if n < view["stop"]:
                result["inspect"] = dict(first=max(view["first"], n - 2), stop=min(view["stop"], n + 3),
                                         lost_at=n)
                break
    result.pop("views")  # No individual movement tracks on the CLI.
    return result


def check(path: Path, clip, plan: Plan):
    """Screen one file. Frame numbers in every result use its original clock."""
    if path.resolve(strict=True) != path or plan.sha256 != clip.source.sha256 or plan.stop > clip.frames:
        raise ValueError("Stale scope")
    cuts, motion = after_cut.scan(path, clip, observer=partial(_motion, plan=plan))
    checks = dict(stutter=motion)
    result = dict(kind=plan.kind, first=plan.first, stop=plan.stop, fps=clip.fps,
                  cuts=cuts, checks=checks, allowed=False)

    def crosses(view):
        return any(view.first < n < view.stop for n in cuts)

    def faces(view):
        return gaze_continuity.sample(path, view.first, view.stop, roi=view.roi)

    if d := plan.direction:
        if not d.same_axis or crosses(d.left) or crosses(d.right):
            checks["direction"] = dict(state="uncertain", reason="axis_unverified" if not d.same_axis else "cut")
        else:
            checks["direction"] = gaze_continuity.directions(faces(d.left), faces(d.right), same_axis=True)
    if lift := plan.lift:
        # Only shorten the tail after the deadline. Never change the subject,
        # baseline or deadline by splicing two angles.
        view = lift.view
        boundary = next((n for n in cuts if view.first < n < view.stop), view.stop)
        if not lift.stable_view or boundary <= lift.deadline:
            checks["lift"] = dict(state="uncertain", reason="view_unverified" if not lift.stable_view else "cut")
        else:
            visible = view.model_copy(update={"stop": boundary})
            result_lift = gaze_continuity.head_lift(faces(visible), deadline=lift.deadline, stable_view=True)
            if boundary < view.stop:
                result_lift["trimmed_stop"] = boundary
            checks["lift"] = result_lift
    if reach := plan.reach:
        if crosses(reach) or not (reach.locked_camera or reach.background):
            checks["reach"] = dict(status="unverified", reason="cut" if crosses(reach) else "camera_unverified")
        else:
            checks["reach"] = _interaction(path, clip.fps, reach)
    if release := plan.release:
        checks["release"] = (dict(status="unverified", reason="cut") if any(map(crosses, release.views))
                             else _interaction(path, clip.fps, release))
    _check(path, clip.source)
    return result


def inspect(root, entry, plan=None):
    if entry.damaged:
        raise ValueError("Damaged source")
    path = _path(root, entry)
    clip = entry
    if plan is None:
        plan = Plan(sha256=entry.source.sha256, first=0, stop=entry.frames)
    if plan.kind == "guide":
        d = entry.resolution
        if not d or not d.matches(entry) or not d.window or entry.conflict or entry.disputed:
            raise ValueError("Unverified edit")
        w = d.window
        if plan.stop <= w.start or plan.first >= w.stop:
            raise ValueError("Window does not include the recorded use")
        clip = SimpleNamespace(frames=w.frames, fps=w.fps, source=w.media())
        path = root / "collected/view" / Path(clip.source.path).name
    return dict(id=entry.id, **check(path, clip, plan))
