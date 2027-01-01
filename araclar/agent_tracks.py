"""Local, frame-based measurements for editing, voice/sound and light/color reviewers."""
from array import array
from fractions import Fraction
import json
import math
from statistics import median
import subprocess
import sys

SAMPLE_RATE = 16000
WIDTH, HEIGHT = 128, 72
SIZE = WIDTH * HEIGHT


def _decode(path, *args):
    return subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-threads", "2",
                           "-filter_threads", "1", "-protocol_whitelist", "file", "-i", str(path),
                           *args, "-"], capture_output=True, check=True, timeout=180).stdout


def _sound(path, video, streams, fps, frames):
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if not audio:
        return None
    if "start_time" not in audio or "start_time" not in video:
        return []
    offset = float(video["start_time"])-float(audio["start_time"])
    data = _decode(path, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
                   "-t", str(frames/fps + max(0, offset) + 1), "-f", "s16le")
    pcm = array("h", data)
    if sys.byteorder != "little":
        pcm.byteswap()
    levels = []
    first = round(offset*SAMPLE_RATE)
    for i in range(frames):
        stop = round((offset+(i+1)/fps)*SAMPLE_RATE)
        block = pcm[first:stop] if 0 <= first < stop <= len(pcm) else ()
        if block:
            rms = math.sqrt(sum(x*x for x in block)/len(block))
            levels.append((20*math.log10(max(rms, 1)/32768), max(map(abs, block))))
        else:
            levels.append(None)
        first = stop
    return levels


def timeline(path, frames, fps):
    meta = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
                           "stream=codec_type,avg_frame_rate,r_frame_rate,start_time", "-of", "json", str(path)],
                          timeout=45, check=True, capture_output=True)
    streams = json.loads(meta.stdout)["streams"]
    video, = [s for s in streams if s["codec_type"] == "video"]
    if (not 0 < frames <= 9000 or not 1 <= fps <= 240 or
            any(abs(float(Fraction(video[key]))-fps) > 0.001 for key in ("avg_frame_rate", "r_frame_rate"))):
        raise ValueError("Unverified timebase")
    data = _decode(path, "-map", "0:v:0", "-an", "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area,format=rgb24",
                   "-fps_mode", "passthrough", "-frames:v", str(frames+1), "-f", "rawvideo")
    if len(data) != SIZE*3*frames:
        raise ValueError("Frame count mismatch")
    light, changes, previous, regions = [], [], None, []
    for off in range(0, len(data), SIZE*3):
        frame = data[off:off+SIZE*3]
        channels = [frame[i::3] for i in range(3)]
        r, g, b = [sum(channel)/SIZE for channel in channels]
        red = sum(1 for x, y, z in zip(*channels) if x >= 55 and x >= 2*y and x >= 2*z)
        light.append((.2126*r+.7152*g+.0722*b, r-b, red))
        # Track local cadence separately. A moving subject can hide a stuttering background.
        sample = channels[1]
        diffs = [abs(a-b) for a, b in zip(previous, sample)] if previous else [0]*SIZE
        raw = [sum(diffs[i:i+32]) for i in range(0, SIZE, 32)]
        regions.append([sum(raw[i:i+72:4])/576 for y in range(0, len(raw), 72) for i in range(y, y+4)])
        changes.append(sum(raw)/SIZE)
        previous = sample
    return changes, light, _sound(path, video, streams, fps, frames), regions


def sound_notes(levels, start, end):
    if levels is None:
        return "No audio stream. Use the synchronized mix to check dialogue and room tone."
    if not levels or None in levels[start:end]:
        return "Audio timing or coverage incomplete. Listen to the synchronized mix at both boundaries."
    window = levels[start:end]
    peak = max(v[1] for v in window)
    high = max(v[0] for v in window)
    active = [i for i in range(start, end) if levels[i][0] > -45]
    body = (f"Audio above −45 dBFS at F{active[0]}–{active[-1]} ({len(active)} frames above threshold). "
            if active else "No frame above −45 dBFS. ")
    gaps = []
    for cut in (start, end):
        left, right = levels[max(0, cut-3):cut], levels[cut:cut+3]
        if len(left) == len(right) == 3 and None not in left+right:
            diff = median(v[0] for v in right)-median(v[0] for v in left)
            if abs(diff) >= 9:
                gaps.append(f"{diff:+.1f} dB at F{cut}")
    note = "Check level change "+", ".join(gaps)+". " if gaps else ""
    if peak >= 32760:
        note += "Check near-full-scale peaks. "
    return body+f"Max frame RMS {high:.1f} dBFS in mono. "+note+"Listen for words, speaker, sync and room tone."


def light_notes(values, start, end):
    selected = range(start, end)
    y = [values[n][0] for n in selected]
    warmth = [values[n][1] for n in selected]
    cue = max(range(max(1, start), min(end+1, len(values))),
              key=lambda n: abs(values[n][0]-values[n-1][0]))
    swing = values[cue][0]-values[cue-1][0]
    # Strong red over at least four adjacent frames. A color cue cannot identify a prop.
    runs = [i for i in range(start, end-3) if min(row[2] for row in values[i:i+4]) >= 10]
    red = max(runs, key=lambda n: values[n][2]) if runs else None
    note = (f"Mean luma {min(y):.0f}–{max(y):.0f}/255. Largest step {swing:+.1f} at F{cue} including joins. "
            f"Mean red minus blue {min(warmth):+.0f} to {max(warmth):+.0f}. "
            "Check light direction and reflections by eye.")
    if red is not None:
        note += f" Sustained red near F{red} ({values[red][2]}/{SIZE} samples). Verify its source."
    return note, red


def cadence(regions, start, end, zone=None):
    """Find four repeated local stalls with intervening motion. Never adjudicate position."""
    zones = range(16) if zone is None else [zone]
    for i in range(start+1, end-14):
        for z in zones:
            # An isolated still or the end of an action is insufficient evidence.
            if all(regions[j][z] < 3 and regions[j+1][z] >= max(4.0, 2.5*regions[j][z])
                   and regions[j+2][z] >= 6 for j in range(i, i+13, 4)):
                return i
    return None


def measure(tracks, start, end, zone=None):
    changes, colors, sound, regions = tracks
    if not (0 <= start < end-1 < len(changes)):
        raise ValueError("Invalid measurement range")
    peak = max(range(start+1, end), key=changes.__getitem__)
    light, red = light_notes(colors, start, end)
    return dict(peak=peak, delta=changes[peak], before=changes[start] if start else None,
                after=changes[end] if end < len(changes) else None, light=light, red_cue=red,
                sound=sound_notes(sound, start, end), cadence=cadence(regions, start, end, zone))
