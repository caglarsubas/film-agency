"""Offline continuity screening on an unmarked take. No inference from titles or notes."""

import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field, model_validator

from backend import library
from backend.after_cut import scan as scan_gray
from backend.continuity import ReviewKey
from backend.cut_review import picture
from backend.semantic import Evidence, Record, Sample, Unit, evaluate
from backend.semantic_scan import detector, digest, sample, sample_indexes, view_matches
from backend.take_constraints import Cast, cast_cues, has_bag, rail_gap
from backend.take_framing import Shot, shot_checks
from backend.take_motion import Motion, PullArea, edge_reveal, paired_highlights, pose_cues, texture_cues
from backend.take_review import Signal, TakeReport


class FloorLine(Record):
    left: Unit
    right: Unit
    limit: Unit

    @model_validator(mode="after")
    def ordered(self):
        if self.left >= self.right or not 0 < self.limit < 1:
            raise ValueError("Invalid floor boundary")
        return self


class Detail(Record):
    """Previously reviewed problem area on the 160 by 90 grayscale plane."""

    reference: ReviewKey
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(ge=8)
    height: int = Field(ge=8)
    pixels: list[int] = Field(max_length=14400)

    @model_validator(mode="after")
    def valid_region(self):
        if (
            self.x + self.width > 160
            or self.y + self.height > 90
            or len(self.pixels) != self.width * self.height
            or not all(0 <= v <= 255 for v in self.pixels)
        ):
            raise ValueError("Invalid region")
        return self


class Staging(Record):
    """An operator locates a fixed reference and specifies the required screen side."""

    anchor: Unit
    side: Literal["left", "right"]


class Brief(Record):
    shot: Shot | None = None
    cast: Cast | None = None
    roof_join: bool = False
    stairs: Literal["descending_away", "descending_toward"] | None = None
    unbroken: bool = False
    staging: Staging | None = None
    single_pull: PullArea | None = None
    pickup_rows: list[Annotated[int, Field(ge=1, le=32)]] | None = Field(default=None, min_length=1, max_length=16)
    establish_pair_at_end: bool = False
    continuous_pullback: bool = False
    passing_greeting: bool = False
    background_plate: bool = False
    motion: Motion | None = None
    seated_reveal: bool = False
    track_passage: bool = False
    luggage: bool = False
    whole_vehicle: bool = False
    floor: FloorLine | None = None
    detail: Detail | None = None

    @property
    def needs_pose(self):
        return bool(self.cast or self.motion or (self.shot and self.shot.needs_pose))


def indexes(starts, frames, shot=None):
    selected = set(sample_indexes(starts, frames)) | set(range(0, frames, 15))
    if shot and shot.dense and shot.full_body:
        end = shot.stop or frames
        if end > frames or shot.first >= end:
            raise ValueError("Shot exceeds take")
        selected.update(range(shot.first, end))
    return sorted(selected)


def retreating_edge(window, tiles):
    """A foreground figure withdraws at an edge while one companion stays fixed."""
    ys, xs = tiles.nonzero()
    if not len(xs) or (max(xs) >= 4 and min(xs) < 12):
        return False
    mirror = min(xs) >= 12
    if mirror:
        xs = 15 - xs
    anchors = []
    edges = []
    for row in window:
        boxes = [d.box for d in row.detections if d.label == "person" and d.score >= 0.4]
        if len(boxes) != 2:
            return False
        if mirror:
            boxes = [(1 - r, y, 1 - x, b) for x, y, r, b in boxes]
        edge, fixed = sorted(boxes)
        if edge[0] > 0.01 or edge[2] >= fixed[0] or edge[3] - edge[1] < 0.4:
            return False
        if fixed[0] < 0.4 or max(xs) / 16 > edge[2] or min(ys) / 9 < edge[1] or max(ys) / 9 >= edge[3]:
            return False
        anchors.append(fixed)
        edges.append(edge[2])
    if any(max(values) - min(values) > 0.045 for values in zip(*anchors)):
        return False
    return edges[-1] < edges[0] * 0.65 and all(0.012 <= a - b <= 0.2 for a, b in zip(edges, edges[1:]))


def walking_out(rows, starts, center, tiles):
    """Only suppress changes confined to a tracked person shrinking at the same edge."""
    prior = [row for row in rows if row.frame < center][-2:]
    following = [row for row in rows if row.frame >= center][:2]
    if len(prior) != 2 or len(following) != 2:
        return False
    if following[-1].frame - prior[0].frame > 30 or any(
        prior[0].frame < cut <= following[-1].frame for cut in starts
    ):
        return False
    if retreating_edge(prior + following, tiles):
        return True
    track = []
    for row in prior + following:
        persons = [d for d in row.detections if d.label == "person"]
        if len(persons) != 1 or persons[0].score < 0.75:
            return False
        track.append(persons[0].box)
    if track[-1][2] > 0.995:
        track = [(1 - r, y, 1 - x, b) for x, y, r, b in track]
        tiles = tiles[:, ::-1]
    if track[-1][0] > 0.005 or track[0][0] < 0.06 or track[1][0] > 0.07:
        return False
    if track[-1][2] >= 0.65 * track[1][2]:
        return False
    for a, b in zip(track, track[1:]):
        if not 0.005 < a[2] - b[2] <= 0.22 or abs(a[1] - b[1]) > 0.08 or abs(a[3] - b[3]) > 0.08:
            return False
    ys, xs = tiles.nonzero()
    return max(xs) / 16 <= min(0.25, track[1][2]) and (min(ys) + 1) / 9 >= min(b[1] for b in track)


def localized_jump(gray, starts, rows=()):
    """Compare two-frame changes to both flanks of the same tile, away from cuts."""
    import numpy as np

    if len(gray) < 9:
        return []
    gray = np.asarray(gray, dtype=np.int16)
    steps = np.abs(np.diff(gray, axis=0)).mean(axis=(1, 2))
    changes = np.abs(gray[2:] - gray[:-2]).reshape(-1, 9, 10, 16, 10).mean(axis=(2, 4))
    # Require a short event, local contrast and a fairly stable rest of frame.
    middle = changes[3:-3]
    flank = np.maximum.reduce([changes[:-6], changes[1:-5], changes[5:-1], changes[6:]])
    ratio = middle / (flank + 3)
    keep = (middle >= 45) & (ratio >= 2.5)
    eligible = (middle.mean(axis=(1, 2)) < 16) & (np.sum(middle >= 45, axis=(1, 2)) <= 18)
    strength = np.where(keep, ratio, 0).max(axis=(1, 2))
    candidates = []
    for index in np.argsort(-strength):
        center = int(index) + 4
        if strength[index] == 0:
            break
        if (
            not eligible[index]
            or any(abs(center - cut) <= 3 for cut in starts[1:])
            or any(abs(center - s.before) <= 6 for s in candidates)
        ):
            continue
        control = max(
            np.median(steps[center - 4 : center - 1]), np.median(steps[center + 1 : center + 4]), 0.5
        )
        if max(steps[center - 1 : center + 1]) < 1.3 * control:
            continue
        if walking_out(rows, starts, center, keep[index]):
            continue
        candidates.append(
            Signal(
                kind="local_jump", before=center - 1, after=center + 1, value=round(float(strength[index]), 2)
            )
        )
        if len(candidates) == 4:
            break
    return candidates


def people(s):
    return [
        d.box for d in s.detections if d.label == "person" and d.score >= 0.6 and d.box[3] - d.box[1] > 0.35
    ]


def track(rows, brief):
    """Compare stable detections within one camera view only."""
    if len(rows) < 4:
        return []
    signals = []
    first, last = rows[0].frame, rows[-1].frame
    subjects = [people(row) for row in rows]
    widths = [max((r - x for x, y, r, b in group), default=0) for group in subjects]
    if brief.staging:
        anchor = brief.staging.anchor
        side = 1 if brief.staging.side == "left" else -1
        positions = []
        for row in rows[:3]:
            visible = [
                d.box
                for d in row.detections
                if d.label == "person" and d.score >= 0.6 and d.box[3] - d.box[1] >= 0.15
            ]
            if len(visible) == 1:
                x, _, r, _ = visible[0]
                positions.append(((x + r) / 2 - anchor) * side)
        if len(positions) == 3 and min(positions) > 0.04:
            signals.append(
                Signal(kind="screen_side", before=first, after=rows[2].frame, value=round(min(positions), 3))
            )
    if brief.seated_reveal:
        for i in range(2, len(rows) - 1):
            if (
                max(map(len, subjects[i - 2 : i])) == 1
                and min(map(len, subjects[i : i + 2])) >= 3
                and min(widths[i - 2 : i]) > 0.55
            ):
                signals.append(
                    Signal(
                        kind="crowd_reveal",
                        before=rows[i - 1].frame,
                        after=rows[i].frame,
                        value=len(subjects[i]) - 1,
                    )
                )
                break
    if brief.track_passage:
        for i in range(1, len(rows) - 1):
            if (
                widths[i - 1] > 0.45
                and 0.12 < widths[i] < widths[i - 1] * 0.55
                and 0 < widths[i + 1] < widths[i - 1] * 0.65
                and rows[i].frame - rows[i - 1].frame <= 15
            ):
                signals.append(
                    Signal(
                        kind="scale_reset",
                        before=rows[i - 1].frame,
                        after=rows[i].frame,
                        value=round(widths[i] / widths[i - 1], 3),
                    )
                )
                break
    if brief.floor and not (brief.shot and brief.shot.hold_from is not None):
        line = brief.floor

        def foot(group):
            valid = [
                b for x, y, r, b in group if line.left <= (x + r) / 2 <= line.right and b < 0.985 and y > 0.01
            ]
            return valid[0] if len(valid) == 1 else None

        bottom = [foot(g) for g in subjects]
        if all(n is not None and n > line.limit + 0.02 for n in bottom[:3]):
            signals.append(
                Signal(
                    kind="floor_start",
                    before=first,
                    after=rows[2].frame,
                    value=round(min(bottom[:3]) - line.limit, 3),
                )
            )
        elif all(n is not None and n < line.limit - 0.02 for n in bottom[:2]):
            for i in range(2, len(rows) - 1):
                if all(n is not None and n > line.limit + 0.02 for n in bottom[i : i + 2]):
                    signals.append(
                        Signal(
                            kind="floor_crossing",
                            before=first,
                            after=rows[i + 1].frame,
                            value=round(bottom[i + 1] - line.limit, 3),
                        )
                    )
                    break
    if brief.passing_greeting and len(rows) >= 6:
        # Two visible figures draw closer, then stay in place through the last samples.
        pairs = [sorted((x + r) / 2 for x, y, r, b in group if y > 0.01 and b < 0.98) for group in subjects]
        ends = pairs[-4:]
        if all(len(pair) == 2 for pair in [pairs[0], *ends]) and last - rows[-4].frame >= 9:
            distance = pairs[0][1] - pairs[0][0] - (ends[-1][1] - ends[-1][0])
            if distance > 0.12 and all(max(xs) - min(xs) < 0.025 for xs in zip(*ends)):
                signals.append(
                    Signal(kind="approach_stop", before=rows[-4].frame, after=last, value=round(distance, 3))
                )
    if brief.whole_vehicle:

        def margin(s):
            boxes = [
                d.box
                for d in s.detections
                if d.label in {"boat", "car", "truck", "bus"} and d.score >= 0.6 and d.box[2] - d.box[0] > 0.2
            ]
            if len(boxes) == 1:
                x, _, r, _ = boxes[0]
                return min(x, 1 - r)

        edges = [margin(r) for r in rows]
        if sum(v is not None and v <= 0.01 for v in edges[:3]) >= 2:
            recovery = next(
                (r.frame for r, v in zip(rows[3:], edges[3:]) if v is not None and v >= 0.03), last
            )
            signals.append(Signal(kind="edge_crop", before=first, after=recovery, value=0))
        elif sum(v is not None for v in edges[:3]) < 2:
            signals.append(Signal(kind="blocked_view", before=first, after=last, value=0))
    return signals


def luggage_cues(rows, starts, length):
    """Do not infer missing luggage from cropped or occluded views."""
    if sum(has_bag(s) for s in rows) >= 2:
        return []
    # Point the reviewer to the longest view with repeated full figures.
    # A crop transition limits the observable interval.
    windows = []
    for lo, hi in zip(starts, starts[1:] + [length], strict=True):
        wide = [
            s.frame
            for s in rows
            if lo <= s.frame < hi and any(y > 0.03 and b < 0.96 and b - y > 0.4 for x, y, r, b in people(s))
        ]
        if len(wide) >= 3:
            windows.append((wide[-1] - wide[0], wide[0], wide[-1]))
    if not windows:
        return [Signal(kind="blocked_view", before=0, after=length - 1, value=0)]
    duration, a, b = max(windows)
    return [
        Signal(
            kind="blocked_view" if duration < length * 0.45 else "missing_prop",
            before=a,
            after=b,
            value=duration,
        )
    ]


def evaluate_take(raw, gray, brief, *, bottom=None):
    import numpy as np

    length = raw["frames"]
    starts = raw["starts"]
    if bottom is not None and (
        bottom.dtype != np.uint8 or bottom.ndim != 3 or bottom.shape[0] != length
        or bottom.shape[1] < 16 or bottom.shape[2] != 3
    ):
        raise ValueError("Expected one native RGB border per frame")
    sampled = [Sample.model_validate(s) for s in raw["samples"]]
    if [s.frame for s in sampled] != indexes(starts, length, brief.shot) or len(gray) != length * 160 * 90:
        raise ValueError("Incomplete scan")
    # The higher cadence applies only to the requested check. Preserve existing
    # count, movement, floor, and global comparisons on their original clock.
    base = set(indexes(starts, length))
    rows = [row for row in sampled if row.frame in base]
    old = set(sample_indexes(starts, length))
    evidence = Evidence(
        version=1,
        review_key=raw["key"],
        frames=length,
        detector=raw["model"],
        starts=starts,
        views=raw["views"],
        samples=[r for r in rows if r.frame in old],
        cases=[],
    )
    prior = evaluate(evidence)["cues"]
    found = [
        Signal(
            kind="entry" if s["kind"] == "look_back" else "exit",
            before=s["frame"] - 1,
            after=s["frame"],
            value=s["after"] - s["before"],
        )
        for s in prior
    ]
    a = np.frombuffer(gray, np.uint8).reshape(length, 90, 160).astype(np.int16)
    found.extend(localized_jump(a, starts, rows))
    observations = []
    if brief.shot:
        concerns, observations = shot_checks(raw, rows, a, brief.shot, brief.floor, sampled, bottom)
        found.extend(concerns)
        if brief.shot.dense_pose and (brief.cast or brief.motion):
            pose = raw["landmarks"]
            raw = dict(raw, landmarks=dict(pose, rows=pose["rows"][::3]))
    if brief.cast:
        found.extend(cast_cues(raw, rows, a, brief.cast))
    if brief.unbroken and len(starts) > 1:
        cut = starts[1]
        found.append(Signal(kind="view_break", before=cut - 1, after=cut, value=len(starts) - 1))
    if brief.roof_join and length >= 2:
        found.append(
            rail_gap(a, starts) or Signal(kind="rail_unverified", before=0, after=length - 1, value=0)
        )
    if brief.stairs and length >= 2:
        from backend.take_stairs import risers

        pattern = risers(a, starts)
        if pattern and brief.stairs == "descending_away":
            start, end, steps = pattern
            found.append(Signal(kind="riser_pattern", before=start, after=end, value=steps))
        elif not pattern:
            found.append(Signal(kind="stairs_unverified", before=0, after=length - 1, value=0))
    if brief.motion:
        found.extend(pose_cues(raw, brief.motion, starts))
    if brief.continuous_pullback:
        # A general view change only conflicts with an explicit continuous move.
        by_frame = {s.frame: people(s) for s in rows}
        for start, cut, end in zip(starts, starts[1:], starts[2:] + [length]):
            if min(cut - start, end - cut) < 10:
                continue
            before = [by_frame[cut - d] for d in (10, 5, 1)]
            after = [by_frame[cut + d] for d in (0, 4, 9)]
            if all(len(g) == 1 and g[0][2] - g[0][0] > 0.55 for g in before) and all(
                len(g) >= 2 and max(b[2] - b[0] for b in g) < 0.5 for g in after
            ):
                found.append(
                    Signal(
                        kind="interrupted_pullback",
                        before=cut - 1,
                        after=cut,
                        value=round(
                            max(b[2] - b[0] for b in after[0]) / (before[-1][0][2] - before[-1][0][0]), 3
                        ),
                    )
                )
    for lo, hi in zip(starts, starts[1:] + [length], strict=True):
        if hi - lo >= 10:
            window = [s for s in rows if lo <= s.frame < hi]
            for signal in track(window, brief):
                if signal.kind == "crowd_reveal" and edge_reveal(a[signal.before : signal.after + 1]):
                    continue
                found.append(signal)
            if brief.single_pull:
                found.extend(paired_highlights(a[lo:hi], lo, brief.single_pull))
            if brief.establish_pair_at_end and hi == length:
                end = window[-3:]
                counts = [sum(d.label == "person" for d in row.detections) for row in end]
                if max(counts) < 2:
                    found.append(
                        Signal(
                            kind="unverified_pair",
                            before=end[0].frame,
                            after=end[-1].frame,
                            value=max(counts),
                        )
                    )
            if brief.background_plate and raw["fps"] == 24 and not any(people(s) for s in window):
                found.extend(texture_cues(a[lo:hi], lo))
        elif hi - lo > 1:
            found.append(Signal(kind="short_sample", before=lo, after=hi - 1, value=hi - lo))
    if brief.pickup_rows and length >= 2:
        from backend.prop_continuity import inspect_grid

        # A cut invalidates grid coordinates. Report missing coverage instead
        # of subtracting unrelated camera setups.
        inventory = inspect_grid(a.astype(np.uint8), expected_rows=brief.pickup_rows) if len(starts) == 1 else None
        if inventory is None:
            found.append(Signal(kind="grid_unverified", before=0, after=length-1, value=0))
        else:
            for issue in inventory.issues:
                count = sum(inventory.opening) if issue in ("layout", "inventory") else len(inventory.vacancies)
                found.append(Signal(kind="grid_" + issue, before=0, after=length-1, value=count))
    if brief.luggage and length >= 2:
        found.extend(luggage_cues(rows, starts, length))
    if (d := brief.detail) and length >= 2:
        if d.reference == raw["key"]:
            raise ValueError("A reference cannot validate itself")
        template = np.array(d.pixels).reshape(d.height, d.width)
        patch = a[:, d.y : d.y + d.height, d.x : d.x + d.width]
        distance = np.abs(patch - template).mean(axis=(1, 2))
        if template.std() >= 15 and np.count_nonzero(distance < 6) >= 0.9 * length:
            found.append(
                Signal(kind="set_detail", before=0, after=length - 1, value=round(float(median(distance)), 2))
            )
    return TakeReport(
        version=1,
        take_key=raw["key"],
        frames=length,
        detector=raw["model"],
        samples=len(sampled),
        cuts=starts[1:],
        baseline=len(prior),
        observations=observations,
        signals=sorted(found, key=lambda s: (s.before, s.kind)),
    )


def bottom_rows(path, clip):
    """Read the final row before downscaling can blend shoes with ground."""
    import numpy as np

    # Decode a chroma-aligned row pair and retain only the last RGB line.
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-filter_threads", "1", "-protocol_whitelist", "file", "-f", "mov",
        "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn", "-vf",
        "crop=iw:2:0:ih-2:exact=1,format=rgb24", "-fps_mode", "passthrough",
        "-f", "rawvideo", "-",
    ]
    rows = np.empty((clip.frames, clip.width, 3), dtype=np.uint8)
    size = 3 * clip.width
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            for row in rows:
                pair = proc.stdout.read(size * 2)
                if len(pair) != size * 2:
                    raise ValueError("Incomplete border decode")
                row[:] = np.frombuffer(pair, dtype=np.uint8, offset=size).reshape(-1, 3)
            if proc.stdout.read(1):
                raise ValueError("Unexpected border frames")
        finally:
            if proc.poll() is None:
                proc.stdout.close()
    if proc.returncode or digest(path) != clip.source.sha256:
        raise ValueError("Unverified source borders")
    return rows


def scan_take(spec):
    catalog = library.Catalog.model_validate_json(Path(spec["catalog"]).read_bytes())
    project = library.select(catalog.projects, spec["project"])
    work = library.select(project.works, spec["work"])
    clip = library.select(work.clips, spec["clip"])
    key = library.reference_key(project.id, work, clip)
    if clip.group != "take" or spec["take_key"] != key:
        raise ValueError("Take changed")
    brief = Brief.model_validate(spec.get("brief", {}))
    model = Path(spec["model"]).resolve(strict=True)
    if model.suffix != ".onnx" or digest(model) != spec["model_sha256"]:
        raise ValueError("Wrong model")
    path = Path(spec["video"]).resolve(strict=True)

    def analyze(it, edit):
        frames = list(it)
        if len(frames) != edit.frames or any(len(f) != 160 * 90 for f in frames):
            raise ValueError("Invalid decode")
        return b"".join(frames), picture(frames, edit)

    gray, changes = scan_gray(path, clip, observer=analyze)
    starts = sorted({0} | {c.frame for c in changes if c.kind == "change"})
    samples = sample(path, clip, indexes(starts, clip.frames, brief.shot), detector(model))
    views = view_matches(path, clip, starts) if len(starts) > 1 else []
    raw = dict(
        key=key,
        fps=clip.fps,
        model=spec["model_sha256"],
        frames=clip.frames,
        starts=starts,
        samples=samples,
        views=views,
    )
    if brief.needs_pose:
        raw["landmarks"] = spec["landmarks"]
    shot = brief.shot
    bottom = bottom_rows(path, clip) if shot and shot.dense and shot.full_body else None
    return evaluate_take(raw, gray, brief, bottom=bottom)


if __name__ == "__main__":
    try:
        print(scan_take(json.load(sys.stdin)).model_dump_json())
    except (
        ImportError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        RuntimeError,
        HTTPException,
        subprocess.SubprocessError,
    ):
        sys.exit("No report. Check take, model and local inputs.")
