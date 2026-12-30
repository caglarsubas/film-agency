"""Operator-only, local MP4 analysis. Output is numeric and pinned to one edit."""
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys

from fastapi import HTTPException

from backend import library
from backend.after_cut import scan
from backend.cut_review import Analysis, Cue, audio_step, captions, picture, plate_sizes, rehearsal


def levels(path, edit):
    """Read native-channel RMS without saving samples, resampling or summing to mono."""
    flags = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
    info = json.loads(subprocess.check_output(
        ["ffprobe", *flags, "-show_entries", "stream=codec_type,start_time,sample_rate",
         "-of", "json", str(path)], stderr=subprocess.DEVNULL))["streams"]
    audio = next(s for s in info if s["codec_type"] == "audio")
    video = next(s for s in info if s["codec_type"] == "video")
    samples = int(audio["sample_rate"])/edit.fps
    if not samples.is_integer() or abs(float(audio["start_time"])-float(video["start_time"])) > .0005:
        raise ValueError("Use aligned audio with an integral sample count per frame.")
    key = "lavfi.astats.Overall.RMS_level"
    filters = (f"asetnsamples=n={int(samples)}:p=0,astats=metadata=1:reset=1,"
               f"ametadata=mode=print:key={key}:file=-")
    output = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-xerror", *flags, "-i", str(path), "-map", "0:a:0",
         "-af", filters, "-f", "null", "-"], stderr=subprocess.DEVNULL, text=True)
    result = []
    for line in output.splitlines():
        if line.startswith("frame:") and int(line.split()[0].split(":")[1]) != len(result):
            raise ValueError("Audio metadata gap.")
        if line.startswith(key+"="):
            value = float(line.split("=")[1])
            result.append(-120. if value == -math.inf else value)
    if not result or not all(map(math.isfinite, result)):
        raise ValueError("No audio measurement.")
    return result


def evaluate(edit, key, picture_cues, context, resolve, db_by_frame=None):
    """Missing tracks remain unchecked. No inference from a matching scene number."""
    cues = list(picture_cues)
    subtitles = context.get("captions")
    windows = context.get("audio_actions")
    guide = context.get("rehearsals")
    voices = context.get("voice")
    covered = count = None
    if subtitles is not None:
        cues.extend(captions(subtitles, edit))
    if voices is not None:
        if not subtitles or len(voices) != len(subtitles):
            raise ValueError("Incomplete voice map.")
        for n, (cap, voice) in enumerate(zip(subtitles, voices, strict=True), 1):
            start, end = round(cap["start"]*edit.fps), round(cap["end"]*edit.fps)
            if (voice["cue"], voice["start"], voice["end"]) != (n,start,end):
                raise ValueError("Caption version differs.")
            at = voice["first_active"]
            if not 0 <= at < voice["end_active_exclusive"] <= edit.frames:
                raise ValueError("Invalid voice bounds.")
            if at < start:
                cues.append(Cue(kind="voice_lead", frame=at, through=start-1, value=start-at))
            if "margin_db" in voice:
                margin = voice["margin_db"]
                if not math.isfinite(margin):
                    raise ValueError("Invalid level difference.")
                if margin < 3:
                    cues.append(Cue(kind="voice_margin", frame=start, through=end-1, value=round(margin,2)))
    if "lower_edges" in context:
        # Bottom coordinates measured on a registered clean/captioned pair.
        edges = context["lower_edges"]
        if len(edges)!=edit.frames or not subtitles or any(type(y) is not int or not -1<=y<edit.height for y in edges):
            raise ValueError("Invalid picture comparison.")
        windows_by_caption = [(round(s["start"]*edit.fps),round(s["end"]*edit.fps)) for s in subtitles]
        insets = [edit.height-1-median(edges[a:b]) for a,b in windows_by_caption]
        typical = median(insets)
        for (a,b), inset in zip(windows_by_caption,insets,strict=True):
            if inset == edit.height:
                raise ValueError("Missing rendered caption evidence.")
            if typical-inset >= edit.height*.01:
                cues.append(Cue(kind="caption_inset",frame=a,through=b-1,value=round(typical-inset,1)))
    for ramp in context.get("ramps",[]):
        # Only declared automation is evidence of programmed timing.
        start, settled = ramp["action_start"], ramp["action_settled"]
        event = ramp["ramp_seconds"]*edit.fps
        if not 0 <= start < settled < edit.frames or not 0 <= event < edit.frames:
            raise ValueError("Invalid audio anchor.")
        if event > settled+1:
            cues.append(Cue(kind="late_ramp", frame=start, through=settled, value=round(event-settled,2)))
    if context.get("plates") is not None:
        covered, changes = plate_sizes(context["plates"],edit)
        cues.extend(changes)
    if windows is not None:
        for frame in windows:
            cues.append(audio_step(db_by_frame, edit, frame))
    if guide is not None:
        count = 0
        for item in guide:
            options = dict(item)
            take, pin = resolve(options.pop("take_id"))
            if options.pop("take_key") != pin or not pin:
                raise ValueError("Unbound rehearsal.")
            cues.extend(rehearsal(edit, take, pin, **options))
            count += int(options.get("speech_in") is not None)
    return Analysis(version=2, review_key=key, frames=edit.frames, source_frames=covered,
                    comparisons=context.get("comparisons",[]),
                    captions=len(subtitles) if subtitles is not None else None,
                    voice_windows=len(voices) if voices is not None else None,
                    audio_windows=len(windows) if windows is not None else None,
                    speech_windows=count, cues=sorted(cues, key=lambda c:(c.frame,c.kind)))


def analyze(catalog, spec):
    project = library.select(catalog.projects,spec["project"])
    work = library.select(project.works,spec["work"])
    clip = library.select(work.clips,spec["clip"])
    key = library.review_key(project.id, work, clip)
    if spec["review_key"] != key or len(clip.markers) < 2:
        raise ValueError("Stale edit.")
    path = Path(spec["video"]).resolve(strict=True)
    stamp = path.stat()
    raw = scan(path, clip, observer=picture)
    context = spec["context"]
    levels_db = levels(path, clip) if context.get("audio_actions") else None
    if stamp.st_mtime_ns != path.stat().st_mtime_ns or stamp.st_ino != path.stat().st_ino:
        raise ValueError("File changed during scan.")

    def resolve(take_id):
        take = library.select(work.clips,take_id)
        return take, library.reference_key(project.id,work,take)

    return evaluate(clip,key,raw,context,resolve,levels_db)


def main():
    try:
        spec = json.load(sys.stdin)
        catalog = library.Catalog.model_validate_json(Path(spec["catalog"]).read_bytes())
        print(analyze(catalog,spec).model_dump_json())
    except (ValueError, KeyError, TypeError, OSError, StopIteration, HTTPException, subprocess.SubprocessError):
        sys.exit("No report. Check the edit, file, track alignment and input versions.")


if __name__=="__main__":
    main()
