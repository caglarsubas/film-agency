"""Offline frame observations. No semantic judgement or automatic acceptance."""
from collections.abc import Iterable
from hashlib import file_digest
from pathlib import Path
import re
import subprocess
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend import library

WIDTH, HEIGHT = 160, 90
PIXELS = WIDTH * HEIGHT


# Retrieval cues for the reviewer. Never infer that a defect exists from a word.
CUES = {
    "blocking": r"continuity|wide|position|geography|anchor|placement|eyeline|spatial|handoff|axis|yerleşim|devamlılık|konum|mekân",
    "identity": r"face|facial|identity|wardrobe|costume|outfit|clothing|yüz|kıyafet|kostüm",
    "motion": r"motion|move|slide|sliding|gait|walk|float|gesture|natural|physics|hareket|kayma|doğal",
    "props": r"prop|object|contact|grip|fingers?|hands?|ownership|nesne|tutuş|parmak",
    "framing": r"crop|framing|scale|perspective|zoom|resolution|border|glitch|kadraj|ölçek|çözünürlük",
    "speech": r"speech|dialogue|phoneme|line reading|pronunci|voice|lip|syllable|diction|replik|telaffuz|dudak",
    "sound": r"audio|music|sound|ambient|ambience|fade|loudness|mix|volume|müzik|ses|mik(s|saj)",
    "titles": r"caption|title|wording|legib|logo|text|altyazı|yazı",
    "timing": r"timing|rhythm|duration|pacing|tempo|pause|reaction|beat|pace|süre|zaman|ritim"
}


def topics_for(feedback):
    text = " ".join(feedback)
    return [name for name, cue in CUES.items() if re.search(r"\b(?:" + cue + ")", text, re.IGNORECASE)]


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["framing", "flash", "hold", "internal_change", "short_interval"]
    frame: int = Field(ge=0)
    through: int = Field(ge=0)


def _distance(left, right):
    return sum(abs(x-y) for x, y in zip(left, right, strict=True)) / len(left)


def observe(frames: Iterable[bytes], edit: library.Clip) -> list[Signal]:
    """Scan grayscale thumbnails in display order. Keep at most three samples."""
    marks = {m.frame for m in edit.markers}
    previous = before = None
    last_step = 0
    hold = 0
    border = None
    changed_at = 0
    prior_run = 0
    last_cut = None
    count = 0
    events = []

    def record(kind, start, through):
        events.append(Signal(kind=kind, frame=start, through=through))

    def close_hold(end):
        if end - hold + 1 >= max(6, round(edit.fps * 0.5)):
            record("hold", hold, end)

    for n, frame in enumerate(frames):
        if len(frame) != PIXELS or n >= edit.frames:
            raise ValueError("Unexpected frame size or count.")
        count += 1
        # Require bilateral dark margins and visible content, then debounce
        # both sides of the change. A black dissolve alone is insufficient.
        if max(frame[::7]) > 50:
            bars = all(max(frame[i::WIDTH]) <= 10 for i in (0, 1, WIDTH-2, WIDTH-1))
            if bars != border:
                prior_run = n - changed_at if border is not None else 0
                border, changed_at = bars, n
            if n - changed_at == 9 and prior_run >= 10:
                record("framing", changed_at, changed_at)
        else:
            border, prior_run = None, 0

        sample = frame[::11]
        if previous is not None:
            step = _distance(sample, previous)
            if step > 0.55:
                close_hold(n-1)
                hold = n
            if before is not None and min(step, last_step) >= 25 and _distance(sample, before) < 6:
                record("flash", n-1, n-1)
            if step >= 32:
                if last_cut is not None and 1 < n - last_cut <= edit.fps * 0.6:
                    record("short_interval", last_cut, n-1)
                if not any(i in marks for i in (n-1, n, n+1)):
                    record("internal_change", n, n)
                last_cut = n
            last_step = step
        before, previous = previous, sample
    if count != edit.frames:
        raise ValueError("Incomplete decode.")
    close_hold(count-1)
    return sorted(events, key=lambda x: (x.frame, x.kind))


def scan(path: Path, edit: library.Clip, *, observer=observe):
    """Run on the local host with FFmpeg. The Studio container needs no decoder."""
    path = path.resolve(strict=True)
    stat = path.stat()
    if not path.is_file() or path.suffix.lower() != ".mp4" or stat.st_size != edit.source.size:
        raise ValueError("Invalid source.")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != edit.source.sha256:
            raise ValueError("Source mismatch.")
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
               "-f", "mov", "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn",
               "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area,format=gray", "-fps_mode", "passthrough",
               "-f", "rawvideo", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            observations = observer(iter(lambda: proc.stdout.read(PIXELS), b""), edit)
        finally:
            proc.stdout.close()
    current = path.stat()
    if proc.returncode or stat.st_ino != current.st_ino or stat.st_mtime_ns != current.st_mtime_ns:
        raise ValueError("Decode failed or source changed.")
    return observations
