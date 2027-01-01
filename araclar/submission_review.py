"""Read-only, local evidence for one verified 5 s text take. Never submits or approves."""
from hashlib import sha256 as digest
from pathlib import Path
import subprocess

from araclar import agent_approach, agent_checks, agent_faces, agent_timing, agent_tracks
from araclar.draft_archive import Failure, fingerprint, probe
from backend import draft_pilot, pilot_videos

_VIEWS = {"locked_view": agent_checks.LockedView, "approach": agent_approach.ApproachView,
          "timing": agent_timing.TimingView}
# Controlled additions only. Observations, paths and provider data stay out of the prompt.
_GUIDES = {
    "locked_view": ("Lock the tripod and focal length throughout. Keep the horizon and fixed background "
                    "landmarks at the same screen coordinates from the first frame through the last."),
    "approach": ("Start with the moving tip and its target clearly separated. Show the tip travelling "
                 "continuously toward the target, keeping both visible throughout the approach."),
    "timing": ("Begin the upward look as the final mouth movement finishes. Keep the eyes and mouth "
               "visible through the transition and sustain the new eyeline."),
}
_PIER = (draft_pilot.PROMPT, draft_pilot.PROMPT + " " + _GUIDES["locked_view"])
_MANUAL = [
    "Check the same passenger, blue coat, both shoes and position behind the yellow line throughout.",
    "Follow the red ticket in the right hand through the lift and return. Check grip and continuity.",
    "Verify a white ferry travels left to right behind the passenger. Check daylight, cuts, text and logos.",
]


def _selection(prompt, view):
    if view is None:
        return agent_checks.LockedView(kind="locked_view") if prompt in _PIER else None
    if isinstance(view, tuple(_VIEWS.values())):
        view = view.model_dump()
    if type(view) is not dict or type(view.get("kind")) is not str or view["kind"] not in _VIEWS:
        raise ValueError("unknown_review_view")
    return _VIEWS[view["kind"]].model_validate(view)


def _signal(path, media, spec, measurements):
    end, fps = media.frames, media.fps
    if spec.kind == "timing":
        if agent_checks.clock(path, fps) != end:
            raise ValueError("unbound_review_clock")
        frames = agent_checks._pixels(path, 0, end)
        rows = agent_faces.faces(path, 0, end)
        signal, measurements["timing"] = agent_timing.review(frames, 0, fps, spec, rows)
        return signal
    if spec.kind == "approach":
        return agent_approach.examine(path, 0, end, fps, spec)
    signal, = agent_checks.examine(path, 0, end, fps, [spec])
    return signal


def _decision(prompt, spec, signal, measurements):
    if signal is None:
        return "inspect", None, "Select a view for this prompt before assessing the action."
    if signal.state == "uncertain" or (
            spec.kind == "timing" and measurements["timing"]["cross_check"] != "within_3"):
        return "inspect", None, "Check the original take. The selected measurement is inconclusive."
    if signal.state == "flag":
        guide = _GUIDES[spec.kind]
        revision = prompt + " " + guide
        if guide in prompt or len(revision) > 2000:
            return "inspect", None, "Review the flagged frames manually before further rewriting."
        return "revise", revision, signal.note
    if measurements["cadence"] is not None or measurements["delta"] == 0:
        return "inspect", None, "Inspect cadence and scene motion across the original take."
    if prompt in _PIER and measurements["red_cue"] is None:
        return "inspect", None, "Check the ticket by eye. No sustained red area was resolved."
    return "director", None, "Review the full take and the unmeasured details before deciding."


def review(path: Path, sha256: str, prompt: str, *, view=None) -> dict:
    """Use the exact pilot prompt or an explicit screen-space view. Frame indices are zero-based."""
    if type(prompt) is not str or not prompt.strip() or "\x00" in prompt:
        raise ValueError("invalid_review_prompt")
    spec = _selection(prompt, view)
    path = Path(path).absolute()
    try:
        source = fingerprint(path)
        if source["sha256"] != sha256:
            raise ValueError("review_hash_mismatch")
        media = pilot_videos.Media(size=source["bytes"], sha256=sha256, **probe(path))
        tracks = agent_tracks.timeline(path, media.frames, media.fps)
        measurements = agent_tracks.measure(tracks, 0, media.frames)
        signal = None
        if spec:
            try:
                signal = _signal(path, media, spec, measurements)
            except ModuleNotFoundError as exc:
                if exc.name != "numpy":
                    raise
                kind = "stability" if spec.kind == "locked_view" else spec.kind
                signal = agent_checks.unknown(kind, "The local NumPy measurement dependency is unavailable.")
            signal.check_window(0, media.frames)
        if fingerprint(path) != source:
            raise ValueError("review_media_changed")
    except (Failure, OSError, subprocess.SubprocessError, KeyError, ZeroDivisionError) as exc:
        raise ValueError("invalid_review_media") from exc

    state, correction, reason = _decision(prompt, spec, signal, measurements)
    manual = list(_MANUAL) if prompt in _PIER else []
    if spec and spec.kind == "approach":
        manual.append("Check contact, grip and release separately. Proximity cannot establish contact.")
    if spec and spec.kind == "timing":
        manual.append("Check expression, speech timing and the gaze target against the intended action.")
    manual.append("Watch every frame and listen to the intended mix. Only the selected cues were measured.")
    report = dict(version=1, state=state, reason=reason, correction=correction,
                  correction_sha256=digest(correction.encode()).hexdigest() if correction else None,
                  requires_director=True, allowed=False, sha256=sha256,
                  prompt_sha256=digest(prompt.encode()).hexdigest(), media=media.model_dump(),
                  view=spec.model_dump() if spec else None, measurements=measurements,
                  signals=[signal.model_dump()] if signal else [], manual_checks=manual)
    report["review_sha256"] = digest(draft_pilot.request_bytes(report)).hexdigest()
    return report
