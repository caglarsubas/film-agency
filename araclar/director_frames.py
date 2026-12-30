"""Prepare a reviewed list of frame comparisons on this Mac. No provider, queue or database."""

import argparse
from fractions import Fraction
import json
from hashlib import file_digest, sha256
import os
from pathlib import Path
import subprocess

from pydantic import TypeAdapter

from araclar.collect_results import _directory, _save
from araclar.draft_archive import Failure, publish, temporary
from backend import collected, director


def _check(path, source):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size != source.size:
        raise ValueError
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != source.sha256:
            raise ValueError("Source changed")


def _extract(video, frame, folder):
    # Select a decoded frame by its display index. Do not seek to a nearby keyframe.
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-threads",
        "1",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-enable_drefs",
        "0",
        "-i",
        str(video),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-filter_threads",
        "1",
        "-vf",
        f"select=eq(n\\,{frame})",
        "-fps_mode",
        "passthrough",
        "-frames:v",
        "1",
        "-c:v",
        "mjpeg",
        "-q:v",
        "2",
        "-f",
        "image2pipe",
        "pipe:1",
    ]
    data = subprocess.run(command, timeout=120, check=True, capture_output=True).stdout
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ValueError("Frame unavailable")
    image = director.Image(digest=sha256(data).hexdigest(), size=len(data))
    target = folder / Path(image.source().path).name
    if not target.exists():
        if target.is_symlink():
            raise ValueError
        with temporary(folder) as staged:
            staged.write_bytes(data)
            publish(staged, target)
    _check(target, image.source())
    return image


def prepare(root, cards: list[director.Card]) -> director.Board:
    view = root / "collected/view"
    index = view / "collection.json"
    if (
        not index.is_file()
        or index.resolve(strict=True) != index
        or index.stat().st_size > 32 * 1024 * 1024
        or not 1 <= len(cards) <= 100
    ):
        raise ValueError("Invalid collection")
    _directory(view)
    raw = index.read_bytes()
    entries = {e.id: e for e in collected.Index.model_validate_json(raw).items}
    plans = [(card, card.resolve(entries)) for card in cards]
    inputs = {}
    for _, frames in plans:
        for _, entry, source, _ in frames:
            for media in (entry.source, source):
                folder, name = media.path.split("/")
                path = (view if folder == "collected" else root / "drafts/media") / name
                inputs[path] = media
    for path, media in inputs.items():
        _check(path, media)
    videos = {media.path: path for path, media in inputs.items()}
    # Additional screenings have no existing collector clock. Verify the
    # declared constant frame rate and frame count against the local file.
    references = {}
    for card in cards:
        for moment in card.moments():
            ref = moment.reference
            if ref and references.setdefault(ref.sha256, ref) != ref:
                raise ValueError("Inconsistent screening clocks")
    for ref in references.values():
        command = [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-enable_drefs",
            "0",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames,avg_frame_rate,r_frame_rate",
            "-of",
            "json",
            str(videos[ref.media().path]),
        ]
        (stream,) = json.loads(subprocess.run(command, timeout=150, check=True, capture_output=True).stdout)[
            "streams"
        ]
        if int(stream["nb_read_frames"]) != ref.frames or any(
            abs(float(Fraction(stream[k])) - ref.fps) > 0.0001 for k in ("r_frame_rate", "avg_frame_rate")
        ):
            raise ValueError("Screening clock mismatch")
    prepared = []
    for card, frames in plans:
        images = [_extract(videos[s.path], m.frame, view) for m, _, s, _ in frames]
        prepared.append(director.Prepared(**card.model_dump(), images=images))
    board = director.Board(version=1, cases=prepared)
    for path, media in inputs.items():
        _check(path, media)
    if index.read_bytes() != raw or len(board.model_dump_json().encode()) > 2_000_000:
        raise ValueError("Refresh the review inputs")
    _save(view / "director.json", board, replace=True)
    return board


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(os.getenv("FILM_DATA_DIR", "~/FilmAgencyData")).expanduser()
    )
    args = parser.parse_args()
    os.umask(0o077)
    try:
        root = args.root.resolve(strict=True)
        file = root / "collection-input/director.json"
        if (
            not file.is_file()
            or file.resolve(strict=True) != file
            or file.stat().st_size > 1_800_000
            or file.stat().st_mode & 0o077
            or file.stat().st_uid != os.getuid()
        ):
            raise ValueError
        prepare(root, TypeAdapter(list[director.Card]).validate_json(file.read_bytes()))
    except (ValueError, OSError, RuntimeError, Failure, subprocess.SubprocessError, KeyError, ZeroDivisionError):
        print("Local comparison unavailable.")
        return 2
    print("Local comparisons ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
