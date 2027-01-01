"""Shot-specific checks for two angles, expressive timing, head motion and anchored set movement.

Coordinates select roles by location, never identity. The caller chooses targets from the brief
before review. A flag is a reason to inspect footage, even if both sampled-frame critics agree.
"""
from fractions import Fraction
import json
from math import isfinite
from statistics import median
import subprocess
from typing import Annotated, Literal

from pydantic import Field, model_validator

from backend import library
from backend.agent_evidence import Signal
from backend.repair_coverage import Frame

Unit = Annotated[float, Field(ge=0, le=1)]


class Region(library.Record):
    left: Unit
    top: Unit
    right: Unit
    bottom: Unit

    @model_validator(mode="after")
    def ordered(self):
        if self.right <= self.left or self.bottom <= self.top:
            raise ValueError("Empty region")
        return self

    def contains(self, face):
        x, y = face["x"] + face["w"]/2, face["y"] + face["h"]/2
        return self.left <= x < self.right and self.top <= y < self.bottom

    def overlaps(self, box):
        return (self.left < box.right and box.left < self.right
                and self.top < box.bottom and box.top < self.bottom)


class View(Region):
    start: Frame
    end_exclusive: Frame

    @model_validator(mode="after")
    def duration(self):
        if self.end_exclusive - self.start < 4:
            raise ValueError("Insufficient view")
        return self


class Eyeline(library.Record):
    kind: Literal["eyeline"]
    a: View
    b: View
    shared_axis: bool
    relation: Literal["opposed", "hold"] = "opposed"

    @model_validator(mode="after")
    def separate(self):
        if self.b.start < self.a.start or (self.relation == "hold" and (
                self.a.end_exclusive > self.b.start or not self.a.overlaps(self.b))):
            raise ValueError("Choose ordered views of the same role for a hold")
        if (self.a.start < self.b.end_exclusive and self.b.start < self.a.end_exclusive
                and self.a.overlaps(self.b)):
            raise ValueError("Use distinct subjects or views")
        return self


class Reaction(library.Record):
    kind: Literal["reaction"]
    lead: Region
    listener: Region

    @model_validator(mode="after")
    def separate(self):
        if self.lead.overlaps(self.listener):
            raise ValueError("Overlapping roles")
        return self


class Lift(library.Record):
    kind: Literal["lift"]
    subject: Region
    deadline: Frame
    direction: Literal["up", "down"] = "up"


class Stability(library.Record):
    kind: Literal["stability"]
    subject: Region
    anchors: list[Region] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def separate(self):
        if self.anchors[0].overlaps(self.anchors[1]) or any(a.overlaps(self.subject) for a in self.anchors):
            raise ValueError("Use separate static landmarks")
        return self


class LockedView(library.Record):
    kind: Literal["locked_view"]


Target = Annotated[Eyeline | Reaction | Lift | Stability | LockedView, Field(discriminator="kind")]


def result(kind, state, frames, note):
    return Signal(kind=kind, state=state, frames=sorted(set(frames)), note=note)


def unknown(kind, note):
    return result(kind, "uncertain", [], note)


def _track(rows, region, start, end, metric):
    track = {}
    last = None
    for n in range(start, end):
        selected = [f for f in rows.get(n, ()) if region.contains(f)]
        if len(selected) != 1:
            continue
        face, = selected
        if (face.get(metric) is None or not isfinite(face[metric]) or face.get("yaw") is None
                or abs(face["yaw"]) > 1.4 or face.get("pitch") is None or abs(face["pitch"]) > .7):
            continue
        if last is not None and (not .7 < face["w"]/last["w"] < 1.43
                                 or max(abs(face[k]-last[k]) for k in ("x", "y")) > .12):
            return {}
        last = face
        track[n] = face
    return track


def _side(rows, view):
    track = _track(rows, view, view.start, view.end_exclusive, "yaw")
    votes = {}
    for n, face in track.items():
        yaw = face["yaw"]
        if abs(yaw) >= .28:
            votes[n] = (yaw > 0, "head")
        elif abs(yaw) <= .15 and abs(face["pitch"]) <= .25:
            a, b = face.get("iris_left"), face.get("iris_right")
            if (a is not None and b is not None and a*b > 0 and min(abs(a), abs(b)) >= .09
                    and max(abs(a), abs(b)) <= .45 and abs(a+b) >= .25):
                votes[n] = (a > 0, "paired pupil positions")
    if (len(votes) < max(4, .60*(view.end_exclusive-view.start))
            or len({v[0] for v in votes.values()}) != 1
            or any(b-a > 4 for a, b in zip(votes, list(votes)[1:]))):
        return None
    side, method = votes[next(iter(votes))]
    return ("right" if side else "left", method, min(votes), max(votes))


def eyeline(rows, spec):
    a, b = _side(rows, spec.a), _side(rows, spec.b)
    if not spec.shared_axis or not a or not b:
        return unknown(spec.kind, "Need two stable, visible roles and a confirmed screen axis. Gaze is unresolved.")
    if (spec.a.end_exclusive <= spec.b.start and (spec.a.end_exclusive-a[3] > 4 or b[2]-spec.b.start > 3)):
        return unknown(spec.kind, "The look is obscured near the reverse. Inspect both sides of the cut.")
    same = a[0] == b[0]
    if spec.relation == "hold":
        return result(spec.kind, "supported" if same else "flag", [a[2], a[3], b[2], b[3]],
                      f"Entry {a[0]} ({a[1]}), exit {b[0]} ({b[1]}). "
                      + ("Same side at both ends. " if same else "Check the change of side. ")
                      + "The target and intervening gaze are unverified.")
    return result(spec.kind, "flag" if same else "supported", [a[2], a[3], b[2], b[3]],
                  f"First view {a[0]} ({a[1]}), second {b[0]} ({b[1]}). "
                  + ("Same-side cue. Check the reverse." if same else "Opposed directions.")
                  + " Exact eye contact is unverified.")


def _response(track, start, end, fps):
    count = end-start
    base = max(4, min(count//4, round(.75*fps)))
    if count < 16 or len(track) < .85*count or any(b-a > 2 for a, b in zip(track, list(track)[1:])):
        return None
    early = [row["mouth"] for n, row in track.items() if n < start+base]
    late = [row["mouth"] for n, row in track.items() if n >= end-count//3]
    if (len(early) < .75*base or len(late) < .20*count or max(early)-min(early) > .08
            or max(abs(v["yaw"]) for v in track.values()) > .85):
        return None
    baseline = median(early)
    hold = max(3, round(fps*.12))
    onset = next((n for n in range(start+base, end-hold+1)
                  if all(j in track and track[j]["mouth"] >= baseline+.05 for j in range(n, n+hold))), None)
    return onset, baseline, median(late)


def reaction(rows, spec, first, end, fps):
    a, b = [_response(_track(rows, region, first, end, "mouth"), first, end, fps)
            for region in (spec.lead, spec.listener)]
    if not a or not b or a[0] is None:
        return unknown(spec.kind, "Lead or listener lacks a stable baseline and visible mouth movement.")
    early = b[0] is not None and a[0]-b[0] >= max(2, round(.12*fps))
    broad = b[2] >= .12 and b[2]-b[1] >= .07
    pins = [a[0], end-1] + ([b[0]] if b[0] is not None else [])
    timing = f"Listener F{b[0]}, lead F{a[0]}." if b[0] is not None else f"No sustained opening before lead F{a[0]}."
    return result(spec.kind, "flag" if early or broad else "supported", pins,
                  f"{timing} Listener aperture {b[1]:.1%} to {b[2]:.1%} of face width. "
                  + ("Check for an early response. " if early else "")
                  + ("Review excess amplitude. " if broad else "")
                  + "Mouth motion cannot establish exact smile onset or emotion.")


def _pose(rows, region, start, end):
    data = _track(rows, region, start, end, "pitch")
    if len(data) < max(9, .7*(end-start)) or max(data) < end-4:
        return None
    n = len(data)//3
    keys = list(data)
    if any(b-a > 4 for a, b in zip(keys, keys[1:])):
        return None
    def angle(frames, name):
        return median(data[t][name] for t in frames)
    pre, post = keys[:n], keys[-n:]
    if abs(angle(post, "yaw")-angle(pre, "yaw")) > .50:
        return None
    return angle(pre, "pitch"), angle(post, "pitch"), pre[-1], post[0], post[-1]


def lift(rows, spec, start, end, cuts):
    deadline = spec.deadline
    if not start <= deadline < end:
        raise ValueError("Deadline outside view")
    if any(start < f <= deadline for f in cuts):
        return unknown(spec.kind, "A cut crosses the approach. Pin a single stable view before the deadline.")
    before = _pose(rows, spec.subject, start, deadline+1)
    if not before:
        return unknown(spec.kind, "Limited face coverage or a large turn prevents timing the lift.")
    baseline, final, first, last, stop = before
    delta = final-baseline
    pins = [first, last, stop]
    note = f"By F{deadline}, pitch changed {delta:+.3f} rad, ending at {final:+.3f} rad."
    if spec.direction == "down":
        if delta <= -.12 and final <= -.09:
            return result(spec.kind, "supported", pins, note+" Visible lowering only. Verify gaze order by eye.")
        if delta >= .12 and final > 0:
            return result(spec.kind, "flag", pins, note+" Head rises instead of lowering. Verify gaze separately.")
        return result(spec.kind, "uncertain", pins, note+" Lowering and gaze order require visual review.")
    if baseline <= -.09 and final <= -.09 and delta < .09:
        after = _pose(rows, spec.subject, deadline+1, end) if not any(deadline+1 < f < end for f in cuts) else None
        if after and after[1]-after[0] >= .14:
            pins.extend([after[2], after[4]])
            note += f" A later visible rise of {after[1]-after[0]:.3f} rad occurs in the following view."
        else:
            note += " Chin remains low in the visible approach. Inspect the timing."
        return result(spec.kind, "flag", pins, note+" Eye contact is unverified.")
    if final >= -.07 and (delta >= .12 or baseline >= -.07):
        return result(spec.kind, "supported", pins, note+" Visible head angle only.")
    return result(spec.kind, "uncertain", pins, note+" A partial change does not establish acknowledgement.")


def _motion(prev, curr, region):
    import numpy as np
    h, w = prev.shape
    x, y, r, b = [round(v) for v in (region.left*w, region.top*h, region.right*w, region.bottom*h)]
    x, y, r, b = max(x, 8), max(y, 8), min(r, w-8), min(b, h-8)
    if min(b-y, r-x) < 24:
        return None
    step = max(3, max(b-y, r-x)//60)
    tile = prev[y:b:step, x:r:step]
    if np.std(tile) < 9:
        return None
    views = np.lib.stride_tricks.sliding_window_view(curr[y-8:b+8, x-8:r+8], (b-y, r-x))
    loss = np.abs(views[:, :, ::step, ::step]-tile).clip(max=45).mean(axis=(2, 3))
    dy, dx = np.unravel_index(np.argmin(loss), loss.shape)
    if min(dx, dy, 16-dx, 16-dy) == 0 or loss[dy, dx] > 18 or np.count_nonzero(loss == loss[dy, dx]) > 1:
        return None
    return int(dx)-8, int(dy)-8


def stability(frames, spec, start):
    """Require recurring out-of-phase motion against two independently selected background areas."""
    if len(frames) < 11:
        return unknown(spec.kind, "Need at least ten steps for a repeated cadence check.")
    events, usable = [], 0
    for n, (prev, curr) in enumerate(zip(frames, frames[1:]), start+1):
        vectors = [_motion(prev, curr, box) for box in (spec.subject, *spec.anchors)]
        if None in vectors:
            continue
        obj, a, b = (x*x+y*y for x, y in vectors)
        if min(a, b) >= 4 and sum(x*y for x, y in zip(vectors[1], vectors[2])) < 0:
            continue
        usable += 1
        if obj == 0 and min(a, b) >= 4:
            events.append((n, "hold"))
        elif obj >= 16 and a == b == 0:
            events.append((n, "jump"))
    pairs = [(f, t) for (f, u), (t, v) in zip(events, events[1:])
             if u == "hold" and v == "jump" and t-f <= 3]
    if usable < .8*(len(frames)-1):
        return unknown(spec.kind, "Insufficient textured landmarks. Recheck after camera motion or occlusion.")
    pins = [n for pair in pairs[:3] for n in pair] or [start, start+len(frames)-1]
    return result(spec.kind, "flag" if len(pairs) >= 3 else "uncertain" if pairs else "supported", pins,
                  f"{len(pairs)} local hold/jump pairs relative to two anchors over {usable} measured steps. "
                  "Inspect cadence separately from physical displacement.")


def clock(path, fps):
    meta = subprocess.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
                                    "-enable_drefs", "0", "-select_streams", "v:0", "-show_entries",
                                    "stream=avg_frame_rate,r_frame_rate,nb_frames", "-of", "json", str(path)],
                                   stderr=subprocess.DEVNULL, timeout=30)
    stream, = json.loads(meta)["streams"]
    if any(abs(float(Fraction(stream[k]))-fps) > .001 for k in ("avg_frame_rate", "r_frame_rate")):
        raise ValueError("Unexpected frame rate")
    return int(stream["nb_frames"])


def _pixels(path, start, end):
    import numpy as np
    if end-start > 600:
        raise ValueError("Choose a shorter region")
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-threads", "2",
                                    "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0", "-i", str(path),
                                    "-an", "-map", "0:v:0", "-vf", f"trim=start_frame={start}:end_frame={end},scale=800:450",
                                    "-pix_fmt", "gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                                   stderr=subprocess.DEVNULL, timeout=180)
    return np.frombuffer(data, dtype=np.uint8).reshape(end-start, 450, 800).astype(np.int16)


def examine(path, start, end, fps, targets):
    if not targets:
        return []
    kinds = {"stability" if isinstance(t, LockedView) else t.kind for t in targets}
    if not 0 <= start < end <= clock(path, fps) or len(kinds) != len(targets):
        raise ValueError("Unbound or duplicate target")
    if end-start > 600:
        raise ValueError("Limit targeted checks to 600 frames")
    results, observations, pixels = [], None, None
    for target in targets:
        if isinstance(target, Eyeline) and any(v.start < start or v.end_exclusive > end for v in (target.a, target.b)):
            raise ValueError("Wrong view")
        if isinstance(target, (Stability, LockedView, Lift, Reaction)) and pixels is None:
            pixels = _pixels(path, start, end)
        if isinstance(target, LockedView):
            from araclar.agent_camera import locked_view
            results.append(locked_view(pixels, start))
            continue
        if not isinstance(target, Stability) and observations is None:
            from araclar.agent_faces import faces
            observations = faces(path, start, end)
        if isinstance(target, Eyeline):
            results.append(eyeline(observations, target))
            continue
        import numpy as np
        diff = np.abs(pixels[1:, ::4, ::4]-pixels[:-1, ::4, ::4]).mean(axis=(1, 2))
        cuts = [int(n)+start+1 for n in np.where(diff > max(30, 5*np.median(diff)))[0]]
        if isinstance(target, Lift):
            results.append(lift(observations, target, start, end, cuts))
        elif cuts:
            results.append(unknown(target.kind, "Split the camera views before measuring this action."))
        elif isinstance(target, Reaction):
            results.append(reaction(observations, target, start, end, fps))
        else:
            results.append(stability(pixels, target, start))
    return results


def focus(signals, anchors=()):
    """Respect manual timing pins, then look around measured events, never pass verdicts to a critic."""
    frames = list(anchors)
    for signal in signals:
        if signal.state == "flag":
            frames.extend(signal.frames)
    return list(dict.fromkeys(frames))[:3]


def motion_pins(path, start, end):
    """Direct the challenge toward the strongest transitions without prescribing an answer."""
    import numpy as np
    if not 4 <= end-start <= 600:
        raise ValueError("Select a bounded action")
    frames = _pixels(path, start, end)[:, ::5, ::5]
    differences = np.abs(frames[1:]-frames[:-1])
    # Include small regions such as hands as well as global movement.
    local = differences.reshape(len(differences), 6, 15, 8, 20).mean(axis=(2, 4))
    weight = local.max(axis=(1, 2)) + local.mean(axis=(1, 2))
    selected = []
    for i in np.argsort(-weight, kind="stable"):
        if weight[i] < 4 or len(selected) == 2:
            break
        f = start+int(i)+1
        if all(abs(f-other) >= max(4, (end-start)//5) for other in selected):
            selected.append(f)
    return selected
