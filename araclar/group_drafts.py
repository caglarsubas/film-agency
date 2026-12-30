"""Suggest review groups for pending display IDs supplied as a JSON array on stdin."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
from stat import S_ISREG
import subprocess
import sys

from araclar.draft_archive import CODE, Failure, publish, require, temporary
from backend import inbox

FRAME_BYTES = 12 * 8 * 3
MAX_DIFFERENCE = 16
TIME_WINDOW = 600
GROUP_LIMIT = 12


@dataclass(frozen=True)
class Sample:
    key: str
    created: float
    aspect: Fraction
    frames: tuple[bytes, ...]


def _sample(path, row):
    # The decoder reads the already verified open file. External references
    # and network protocols are disabled. Only tiny RGB grids reach Python.
    require(path.is_file() and path.resolve(strict=True) == path, "missing")
    indexes = (row.frames // 10, row.frames // 2, row.frames - 1 - row.frames // 10)
    unique = sorted(set(indexes))
    select = "+".join(f"eq(n,{n})" for n in unique)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        before = os.fstat(source.fileno())
        require(S_ISREG(before.st_mode) and before.st_size == row.bytes, "size")
        require(file_digest(source, "sha256").hexdigest() == row.sha256, "digest")
        source.seek(0)
        proc = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-filter_threads", "1",
            "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0", "-i", "/dev/fd/0",
            "-map", "0:V:0", "-vf", f"select='{select}',scale=12:8:flags=area",
            "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
        ], stdin=source, capture_output=True, timeout=600, env={"PATH": os.environ["PATH"]})
        require(not proc.returncode and not proc.stderr and len(proc.stdout) == len(unique) * FRAME_BYTES, "decode")
        after = path.lstat()
        require(os.path.samestat(before, after) and before.st_ctime_ns == after.st_ctime_ns, "changed")
    frames = {frame: proc.stdout[i * FRAME_BYTES:(i + 1) * FRAME_BYTES] for i, frame in enumerate(unique)}
    return Sample(inbox.display_id(row), row.created, Fraction(row.width, row.height),
                  tuple(frames[n] for n in indexes))


def _similar(a, b):
    return all(sum(abs(x - y) for x, y in zip(left, right, strict=True)) <= MAX_DIFFERENCE * FRAME_BYTES
               for left, right in zip(a.frames, b.frames, strict=True))


def _groups(samples):
    # Match every member to prevent chains of increasingly distant clips.
    # A second pass considers creation times only for visual singletons.
    pending = sorted(samples, key=lambda item: (item.created, item.key), reverse=True)
    result = []
    for basis, match in (("visual", _similar), ("time", lambda a, b: abs(a.created - b.created) <= TIME_WINDOW)):
        groups = []
        for item in pending:
            for members in groups:
                if (len(members) < GROUP_LIMIT and item.aspect == members[0].aspect
                        and all(match(item, member) for member in members)):
                    members.append(item)
                    break
            else:
                groups.append([item])
        pending = []
        for members in groups:
            if len(members) == 1 and basis == "visual":
                pending.append(members[0])
            else:
                result.append((members[0].created, dict(basis=basis if len(members) > 1 else "single",
                                                        clips=[item.key for item in members])))
    result.sort(key=lambda pair: (pair[0], pair[1]["clips"][0]), reverse=True)
    return [group for _, group in result]


def build(root, output, keys):
    require(isinstance(keys, list) and all(isinstance(k, str) and re.fullmatch(r"draft-[0-9a-f]{24}", k)
                                           for k in keys) and len(keys) == len(set(keys)), "input")
    require(root.is_absolute() and root not in (Path("/"), Path.home()) and not root.is_relative_to(CODE), "root")
    for folder in (root, root / "media", root / "receipts"):
        require(folder.is_dir() and folder.resolve(strict=True) == folder, "root")
    require(output.is_absolute() and output.parent.is_dir() and output.parent.resolve(strict=True) == output.parent
            and not output.is_relative_to(root) and not output.is_relative_to(CODE)
            and not output.is_symlink() and not output.exists(), "output")
    wanted = set(keys)
    matches = {}
    for path in (root / "receipts").glob("*.json"):
        try:
            row = inbox._receipt(path)
        except (OSError, ValueError, RuntimeError):
            continue  # A requested key without a valid receipt fails the whole run below.
        key = inbox.display_id(row)
        if key in wanted:
            require(key not in matches, "ambiguous")
            matches[key] = row
    require(matches.keys() == wanted, "missing")

    def read(row):
        return _sample(root / "media" / f"{row.id}.mp4", row)

    with ThreadPoolExecutor(max_workers=3) as pool:
        groups = _groups(pool.map(read, matches.values()))
    with temporary(output.parent) as partial:
        with partial.open("w", encoding="utf-8") as fp:
            os.fchmod(fp.fileno(), 0o600)
            json.dump({"version": 1, "groups": groups}, fp)
            fp.write("\n")
            fp.flush()
            os.fsync(fp.fileno())
        publish(partial, output)
    return dict(clips=len(keys), groups=len(groups),
                **{k: sum(g["basis"] == k for g in groups) for k in ("visual", "time", "single")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = build(args.root, args.output, json.load(sys.stdin))
    except Failure as error:
        print(json.dumps({"error": str(error)}))
        return 1
    except (Exception, KeyboardInterrupt):
        print(json.dumps({"error": "input_or_media_error"}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
