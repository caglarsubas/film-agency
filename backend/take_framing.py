"""Time-bounded shot requirements. Preserve separate measurements and concerns."""

from statistics import median
from typing import Literal

from pydantic import Field, model_validator

from backend.semantic import Record, Unit
from backend.take_blocking import (
    Windows,
    principal,
    settling,
    side_hold,
    terminal_crossing,
)
from backend.take_detail import (
    Passenger,
    boundary_motion,
    cut_candidates,
    edge_run,
    late_step,
    lead_uncertain,
    unstable_pair,
)
from backend.take_motion import FrameLandmarks, Landmarks
from backend.take_review import Observation, Signal


class Shot(Record):
    """A single brief applies to a half-open interval on the source timeline."""

    first: int = Field(default=0, ge=0)
    stop: int | None = Field(default=None, gt=0)
    count: int | None = Field(default=None, ge=1, le=8)
    side: Literal["left", "right"] | None = None
    continuous: bool = False
    portrait: bool = False
    full_body: bool = False
    planted: bool = False
    bend_return: bool = False
    flash_by: int | None = Field(default=None, ge=0)
    throughout: bool = False
    dense: bool = False
    passenger: Passenger | None = None
    windows: Windows | None = None
    hold_side: Literal["left", "right"] | None = None
    cut_at: int | None = Field(default=None, gt=0)
    lead: bool = False
    hold_from: int | None = Field(default=None, ge=0)
    lane_left: Unit = 0
    lane_right: Unit = 1

    @model_validator(mode="after")
    def consistent(self):
        if self.stop is not None and self.stop <= self.first + 1:
            raise ValueError("Expected at least two frames")
        if self.flash_by is not None and (
            self.flash_by < self.first
            or self.stop is not None
            and self.flash_by >= self.stop
        ):
            raise ValueError("Flash deadline outside selected view")
        if (
            self.side and not self.lead or self.planted or self.bend_return
        ) and self.count != 1:
            raise ValueError("Select one foreground person for side or foot tracking")
        if self.cut_at is not None and (
            self.continuous
            or self.cut_at <= self.first
            or self.stop is not None
            and self.cut_at >= self.stop
        ):
            raise ValueError("The expected cut must be inside a changeable view")
        if self.dense and not (self.full_body or self.hold_from is not None):
            raise ValueError("Dense sampling requires a body or stop requirement")
        if self.passenger and (
            self.windows or self.needs_ankles or self.lead or self.full_body
        ):
            raise ValueError(
                "Scope the seated figure separately from other pose checks"
            )
        if self.hold_from is not None:
            if (
                not self.lead
                or self.hold_from < self.first
                or self.stop is not None
                and self.hold_from >= self.stop
            ):
                raise ValueError("Provide a lead and a hold deadline inside the view")
            if self.lane_left >= self.lane_right:
                raise ValueError("Specify a nonempty lane")
        elif (self.lane_left, self.lane_right) != (0, 1):
            raise ValueError("A lane requires a hold deadline")
        if self.lead and (
            self.count
            or not (self.side or self.full_body or self.hold_from is not None)
        ):
            raise ValueError("Use lead framing or group count separately")
        if (self.full_body and not self.lead or self.throughout) and not self.count:
            raise ValueError("Specify the required number of visible people")
        if self.portrait and (self.full_body or self.needs_pose):
            raise ValueError("A portrait cannot establish foot placement")
        if not (
            self.count
            or self.continuous
            or self.portrait
            or self.flash_by is not None
            or self.passenger
            or self.windows
            or self.hold_side
            or self.lead
            or self.cut_at is not None
        ):
            raise ValueError("Missing shot requirement")
        return self

    @property
    def needs_pose(self):
        return self.needs_ankles or self.passenger is not None

    @property
    def dense_pose(self):
        return self.dense and self.hold_from is not None

    @property
    def needs_ankles(self):
        return self.planted or self.bend_return or self.hold_from is not None


def moving_flash(gray, onset, end, delta):
    """A brief brightening may interrupt a smooth move without changing the view."""
    import numpy as np

    length = end - onset + 1
    left, right = onset - 1, end
    if left < length or right + length >= len(gray) or length > 3:
        return False
    # Compare equal spans on each side. A cut must not borrow motion from only one side.
    a, b, c, d = (
        gray[n].astype(float) for n in (left - length, left, right, right + length)
    )
    if min(x.std() for x in (a, b, c, d)) < 8 or abs(b.mean() - c.mean()) > 4:
        return False
    change = np.abs(b - c).mean()
    baseline = min(np.abs(a - b).mean(), np.abs(c - d).mean())
    if baseline < 3 or change > min(22, 1.4 * baseline):
        return False
    if (delta > 10).mean() < 0.3 or (delta < -15).mean() > 0.08:
        return False
    return all(
        np.corrcoef(x.ravel(), y.ravel())[0, 1] > 0.8
        for x, y in ((a, b), (b, c), (c, d))
    )


def light_pulses(gray):
    """A brief positive excursion must return to the same surroundings."""
    import numpy as np

    levels = gray.mean(axis=(1, 2))
    pulses = []
    for onset in np.flatnonzero(np.diff(levels) >= 8) + 1:
        left = gray[onset - 1].astype(float)
        for end in range(onset + 1, min(onset + 4, len(gray))):
            right = gray[end].astype(float)
            excursion = levels[onset:end].min() - max(levels[onset - 1], levels[end])
            if excursion < 8:
                continue
            delta = gray[onset] - (left + right) / 2
            # A white title frame between identical images is still a cut.
            flash = gray[onset].astype(float)
            if min(left.std(), flash.std()) < 8:
                continue
            correlation = np.corrcoef(left.ravel(), flash.ravel())[0, 1]
            if correlation < 0.55:
                continue
            strong = (
                excursion >= 18
                and (delta > 20).mean() >= 0.22
                and (delta < -15).mean() < 0.08
            )
            # Weaker flashes need much stronger spatial agreement and a swift recovery.
            soft = (
                end == onset + 1
                and correlation >= 0.8
                and (delta > 10).mean() >= 0.25
                and (delta < -12).mean() < 0.025
                and np.abs(right - left).mean() <= 6
            )
            recovered = np.abs(right - left).mean() <= 9
            moving = not recovered and moving_flash(gray, onset, end, delta)
            # Every frame of a multi-frame pulse must preserve the scene.
            if any(
                gray[j].std() < 8
                or np.corrcoef(left.ravel(), gray[j].ravel())[0, 1] < 0.55
                for j in range(onset + 1, end)
            ):
                continue
            if (recovered and (strong or soft)) or moving:
                pulses.append((int(onset), int(end)))
                break
    return pulses


def foreground(row):
    return [
        d.box
        for d in row.detections
        if d.label == "person" and d.score >= 0.65 and d.box[3] - d.box[1] >= 0.15
    ]


def cabin_position(row, count):
    """One separate, small detection within the upper part of a visible vehicle."""
    people = foreground(row)
    if count < 2 or len(people) != count - 1:
        return None
    cars = [
        d.box
        for d in row.detections
        if d.label in {"car", "bus", "truck"} and d.score >= 0.65
    ]
    small = [
        d.box
        for d in row.detections
        if d.label == "person"
        and d.score >= 0.65
        and 0.06 <= d.box[3] - d.box[1] < 0.15
    ]
    if len(small) != 1 or len(cars) != 1:
        return None
    x, y, r, b = small[0]
    left, top, right, bottom = cars[0]
    if not (left < x < r < right and top <= y < b <= top + 0.65 * (bottom - top)):
        return None
    if any(min(r, p[2]) > max(x, p[0]) and min(b, p[3]) > max(y, p[1]) for p in people):
        return None
    return ((x + r) / 2 - left) / (right - left), ((y + b) / 2 - top) / (bottom - top)


def cabin_group(window, count):
    positions = [cabin_position(row, count) for row in window]
    for i in range(len(window) - 2):
        span = window[i : i + 3]
        if not 8 <= span[-1].frame - span[0].frame <= 30:
            continue
        if any(b.frame - a.frame > 15 for a, b in zip(span, span[1:])):
            continue
        coords = positions[i : i + 3]
        if None not in coords and all(
            max(axis) - min(axis) < 0.08 for axis in zip(*coords)
        ):
            return span[0].frame, span[-1].frame
    return None


def sustained(rows, predicate):
    """Require consecutive evidence, never a single missed detection."""
    start = None
    for i, row in enumerate(rows):
        if not predicate(row):
            start = None
            continue
        if start is None or row.frame - rows[i - 1].frame > 15:
            start = i
        if i - start >= 2 and row.frame - rows[start].frame >= 8:
            return rows[start].frame, row.frame
    return None


def pose_track(data, first, stop):
    values = []
    for row in data.rows:
        if not first <= row.frame < stop:
            continue
        if len(row.people) != 1:
            continue
        p = row.people[0]
        if not all(k in p and p[k][2] >= 0.35 for k in ("neck", "left", "right")):
            continue
        if max(p["left"][1], p["right"][1]) >= 0.985:
            continue
        values.append((row.frame, p["neck"][1], *p["left"][:2], *p["right"][:2]))
    return values


def shot_checks(raw, rows, gray, spec, floor=None, sampled=None, bottom=None):
    first, stop = spec.first, spec.stop or raw["frames"]
    if (
        not first + 2 <= stop <= raw["frames"]
        or spec.flash_by is not None
        and spec.flash_by >= stop
    ):
        raise ValueError("Shot exceeds take")
    concerns, observations = [], []

    def cue(kind, pair=None, value=0):
        a, b = pair or (first, stop - 1)
        concerns.append(Signal(kind=kind, before=a, after=b, value=value))

    def seen(kind, pair, value):
        a, b = pair
        observations.append(Observation(kind=kind, before=a, after=b, value=value))

    pulses = [(n, end) for n, end in light_pulses(gray) if first < n < end < stop]
    returns = {n for onset, end in pulses for n in range(onset, end + 1)}
    cuts = [n for n in raw["starts"] if first < n < stop and n not in returns]
    if spec.cut_at is not None:
        if spec.cut_at >= stop:
            raise ValueError("Cut deadline outside the take")
        timed = cut_candidates(gray, cuts)
        if len(timed) != 1:
            cue("cut_count", value=len(cuts))
        elif abs(timed[0] - spec.cut_at) > 3:
            cue("cut_timing", (timed[0] - 1, timed[0]), timed[0] - spec.cut_at)
        else:
            seen("cut_on_time", (timed[0] - 1, timed[0]), timed[0])
    if spec.continuous:
        if cuts:
            cue("view_break", (cuts[0] - 1, cuts[0]), len(cuts))
        else:
            seen("continuous_view", (first, stop - 1), 0)
    if spec.flash_by is not None:
        n = pulses[0][0] if pulses else None
        if n is None:
            cue("flash_unverified")
        elif n > spec.flash_by:
            cue("late_flash", (n - 1, n), n - spec.flash_by)
        else:
            seen("flash_seen", (n - 1, n), n)

    windows = [
        [row for row in rows if lo <= row.frame < hi and row.frame not in returns]
        for lo, hi in zip([first, *cuts], [*cuts, stop], strict=True)
    ]

    def evidence(predicate):
        return next((span for w in windows if (span := sustained(w, predicate))), None)

    def brief_crop(fallback):
        uncertain = None
        if spec.dense:
            for lo, hi in zip([first, *cuts], [*cuts, stop], strict=True):
                detail = [
                    r for r in sampled if lo <= r.frame < hi and r.frame not in returns
                ]
                if match := edge_run(detail, spec.count or 1, gray, bottom):
                    if match[1]:
                        return match
                    uncertain = uncertain or match
        if uncertain:
            return uncertain
        # Sparse detections alone must not override missing dense support.
        pair = evidence(fallback)
        return pair, not spec.dense or bottom is None

    if spec.windows:
        result = None if cuts else spec.windows.measure(windows[0])
        if result:
            pair, aligned, delta = result
            if aligned:
                seen("window_aligned", pair, delta)
            else:
                cue("window_mismatch", pair, delta)
        else:
            cue("window_unverified")
    if spec.hold_side:
        result = None if cuts else side_hold(windows[0], spec.hold_side, stop)
        if result:
            pair, present = result
            sign = 1 if spec.hold_side == "right" else -1
            if present:
                seen("side_held", pair, sign)
            else:
                cue("side_loss", pair, sign)
        else:
            cue("hold_unverified")
    if spec.lead and spec.full_body:

        def crop_state(row):
            box = principal(foreground(row))
            if not box:
                return None
            _, y, _, b = box
            if y <= 0.005 or b >= 0.99:
                return "crop"
            return "full" if y > 0.02 and b < (0.98 if spec.dense else 0.97) else None

        cropped, supported = brief_crop(lambda row: crop_state(row) == "crop")
        if cropped:
            cue("lead_crop" if supported else "body_unverified", cropped)
        elif spec.dense and lead_uncertain(
            principal(foreground(r))
            for r in sampled
            if first <= r.frame < stop and r.frame not in returns
        ):
            cue("body_unverified")
        elif full := evidence(lambda row: crop_state(row) == "full"):
            seen("body_visible", full, 1)
        else:
            cue("body_unverified")
    if spec.portrait:
        span = evidence(
            lambda r: any(
                right - x >= 0.35 and b - y >= 0.65 for x, y, right, b in foreground(r)
            )
        )
        if span:
            seen("portrait_visible", span, 1)
        elif distant := evidence(
            lambda r: (
                foreground(r) and all(b - y < 0.6 for x, y, right, b in foreground(r))
            )
        ):
            cue("portrait_scale", distant)
        else:
            cue("framing_unverified")
    if spec.count:

        def count_matches(row):
            count = len(foreground(row))
            return count == 1 if spec.count == 1 else count >= spec.count

        def shortage(row):
            people = foreground(row)
            return (
                0 < len(people) < spec.count
                and all(
                    x > 0.01 and r < 0.99 and y > 0.01 and b < 0.97
                    for x, y, r, b in people
                )
                and len(people) == sum(d.label == "person" for d in row.detections)
            )

        match = evidence(count_matches)
        missing = evidence(shortage) if spec.throughout or not match else None
        extra = evidence(lambda r: len(foreground(r)) > 1) if spec.count == 1 else None
        cabin = None
        if not spec.full_body and not match:
            cabin = next(
                (pair for w in windows if (pair := cabin_group(w, spec.count))), None
            )
        if extra:
            cue("extra_subject", extra)
        elif missing:
            cue("subject_missing", missing, spec.count)
        elif cabin:
            seen("cabin_figure", cabin, spec.count)
        elif match:
            seen("subjects_visible", match, spec.count)
        else:
            cue("framing_unverified")
        if spec.full_body:
            crop, supported = brief_crop(
                lambda r: (
                    count_matches(r)
                    and any(y <= 0.005 or b >= 0.995 for _, y, _, b in foreground(r))
                )
            )
            full = evidence(
                lambda r: (
                    count_matches(r)
                    and all(y > 0.02 and b < 0.97 for _, y, _, b in foreground(r))
                )
            )
            if crop:
                cue("body_crop" if supported else "body_unverified", crop)
            elif full:
                seen("body_visible", full, spec.count)
            else:
                cue("body_unverified")
    if spec.side:
        sign = 1 if spec.side == "right" else -1

        def lead_side(row):
            boxes = foreground(row)
            box = (
                principal(boxes) if spec.lead else boxes[0] if len(boxes) == 1 else None
            )
            return ((box[0] + box[2]) / 2 - 0.5) * sign if box else 0

        if contrary := evidence(lambda r: lead_side(r) < -0.07):
            cue("wrong_side", contrary, sign)
        elif aligned := evidence(lambda r: lead_side(r) > 0.07):
            seen("subject_side", aligned, sign)
        else:
            cue("side_unverified")
    if spec.needs_pose:
        schema = FrameLandmarks if spec.dense_pose else Landmarks
        data = schema.model_validate(raw["landmarks"])
        if data.take_key != raw["key"] or data.frames != raw["frames"]:
            raise ValueError("Unmatched pose timeline")
        if spec.passenger:
            result = None if cuts else spec.passenger.measure(windows[0], data)
            if result:
                cue(*result)
            else:
                cue("window_unverified")
            return concerns, observations
        if spec.hold_from is not None:
            if spec.hold_from >= stop:
                raise ValueError("Hold deadline outside the take")
            if floor and not cuts:
                crossing = terminal_crossing(windows[0], floor, spec.hold_from)
                if crossing and stop - crossing[1] <= 6:
                    lo, hi, offset = crossing
                    cue("floor_crossing", (lo, hi), offset)
            unstable = False
            step = result = boundary = None
            if not any(n >= spec.hold_from for n in cuts) and raw["fps"] == 24:
                args = (spec.hold_from, stop, spec.lane_left, spec.lane_right)
                if spec.dense_pose:
                    step = result = late_step(data, *args)
                    boundary = boundary_motion(data, *args)
                    unstable = unstable_pair(data, *args)
                    data = Landmarks(
                        take_key=data.take_key, frames=data.frames, rows=data.rows[::3]
                    )
                if result is None:
                    result = settling(data, *args)
            if step or (result and result[1] >= 0.045):
                cue("late_stop", *result)
            elif boundary:
                cue("stop_boundary", *boundary)
            elif not unstable and result and result[1] <= 0.025:
                seen("steady_feet", *result)
            else:
                cue(
                    "pose_unverified",
                    (spec.hold_from, stop - 1) if spec.hold_from < stop - 1 else None,
                )
            return concerns, observations
        track = pose_track(data, first, stop)
        if (
            cuts
            or len(track) < 7
            or track[0][0] - first > 6
            or stop - 1 - track[-1][0] > 6
            or any(b[0] - a[0] > 9 for a, b in zip(track, track[1:]))
        ):
            cue("pose_unverified")
        else:
            edges = (track[0][0], track[-1][0])
            if spec.planted:
                # Compare successive triplets to reject a stray landmark.
                spans = []
                for axis in range(2, 6):
                    samples = [
                        median(r[axis] for r in track[i : i + 3])
                        for i in range(len(track) - 2)
                    ]
                    spans.append(max(samples) - min(samples))
                extent = round(max(spans), 3)
                if extent >= 0.1:
                    cue("foot_shift", edges, extent)
                elif extent <= 0.055:
                    seen("steady_feet", edges, extent)
                else:
                    cue("pose_unverified")
            if spec.bend_return:
                y = [r[1] for r in track]
                i = max(range(1, len(y) - 1), key=lambda i: median(y[i - 1 : i + 2]))
                depth = median(y[i - 1 : i + 2]) - max(median(y[:3]), median(y[-3:]))
                if depth >= 0.15:
                    seen("bend_return", (track[i][0], edges[1]), round(depth, 3))
                else:
                    cue("bend_unverified")
    return concerns, observations
