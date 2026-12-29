"""Explicit archive of completed video drafts supplied on stdin.

A separate operator command, never called by the application or its job queue.
Only the fixed CDN can supply bytes. Manifest URLs are never persisted.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from fractions import Fraction
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from urllib.parse import urlsplit
from uuid import UUID

HOST = "d8j0ntlcm91z4.cloudfront.net"
# A full handoff includes sibling QC code. A standalone clone can live
# directly under the user's home or the system temporary directory.
REPOSITORY = Path(__file__).resolve().parents[1]
CODE = REPOSITORY.parent if (REPOSITORY.parent / "film-agency-qc").is_dir() else REPOSITORY
MAX_BYTES = 1024**3
CHUNK = 1024**2
FIELDS = {"id", "draft", "status", "type", "url", "created", "model"}


class Failure(Exception):
    """Only fixed, non-sensitive category names reach the console."""


def require(condition, reason="invalid"):
    if not condition:
        raise Failure(reason)


def child_url(value):
    require(isinstance(value, str) and value.startswith(f"https://{HOST}/"))
    require(value.isascii() and value.isprintable() and len(value) <= 4096)
    parsed = urlsplit(value)
    require(parsed.netloc == HOST and not parsed.query and not parsed.fragment)
    require(re.fullmatch(r"/[a-zA-Z0-9_./~-]+\.mp4", parsed.path))
    require(all(part not in ("", ".", "..") for part in parsed.path[1:].split("/")))
    return parsed.path


def check_id(value):
    require(isinstance(value, str) and str(UUID(value)) == value and UUID(value).int)


def check_item(row):
    require(isinstance(row, dict) and row.keys() == FIELDS)
    check_id(row["id"])
    require(row["draft"] is True and row["status"] == "completed" and row["type"] == "video")
    require(type(row["created"]) in (float, int) and math.isfinite(row["created"]) and row["created"] >= 0)
    require(isinstance(row["model"], str) and re.fullmatch(r"[\w.()+ /-]{1,120}", row["model"])
            and row["model"].strip() and "//" not in row["model"])
    child_url(row["url"])


def directories(root):
    require(root.is_absolute() and not root.is_symlink(), "directory")
    root = root.resolve()
    require(root not in (Path("/"), Path.home()) and not root.is_relative_to(CODE), "directory")
    for folder in (root, root / "media", root / "receipts"):
        require(not folder.is_symlink(), "directory")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(folder.is_dir() and folder.stat().st_uid == os.getuid(), "directory")
    return root


def external_files(root):
    index = root / "existing.json"
    require(not index.is_symlink(), "existing")
    if not index.exists():
        return {}
    require(index.is_file(), "existing")
    data = json.loads(index.read_text(encoding="utf-8"))
    require(isinstance(data, dict), "existing")
    for key, item in data.items():
        check_id(key)
        require(isinstance(item, dict) and item.keys() == {"path", "sha256"}, "existing")
        path = Path(item["path"])
        require(path.is_absolute() and path.suffix.lower() == ".mp4" and not path.is_symlink()
                and not path.resolve().is_relative_to(root) and not path.resolve().is_relative_to(CODE)
                and re.fullmatch("[a-f0-9]{64}", item["sha256"]), "existing")
    return data


@contextmanager
def temporary(folder):
    with NamedTemporaryFile(dir=folder, prefix=".partial-", delete=False) as handle:
        path = Path(handle.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def publish(staged, destination):
    # Same-directory hard link creates the destination only if it is absent.
    try:
        os.link(staged, destination)
    except FileExistsError:
        raise Failure("conflict") from None


def transfer(url, path):
    target = child_url(url)
    for attempt in range(3):
        try:
            with closing(http.client.HTTPSConnection(HOST, timeout=45)) as conn:
                conn.request("GET", target, headers={"Accept-Encoding": "identity"})
                with conn.getresponse() as response:
                    if response.status in (408, 429, 500, 502, 503, 504):
                        raise ConnectionError()
                    require(response.status == 200, "http")
                    length = response.getheader("Content-Length", "")
                    require(length.isdecimal() and 0 < int(length) <= MAX_BYTES, "size")
                    require(response.getheader("Content-Encoding", "identity") == "identity"
                            and not response.getheader("Transfer-Encoding"), "encoding")
                    size = 0
                    with path.open("wb") as out:
                        while chunk := response.read(CHUNK):
                            size += len(chunk)
                            require(size <= int(length), "size")
                            out.write(chunk)
                        if size != int(length):
                            raise ConnectionError()
                        out.flush()
                        os.fsync(out.fileno())
            return
        except (OSError, http.client.HTTPException):
            if attempt == 2:
                raise Failure("transfer") from None
            time.sleep(2 ** attempt)


def probe(path):
    # Only a local ISO media file is permitted. Never follow external data references.
    source = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0"]
    proc = subprocess.run([
        "ffprobe", *source, "-select_streams", "V:0", "-show_entries",
        "stream=width,height,nb_frames,avg_frame_rate:format=duration:format_tags=major_brand",
        "-of", "json", str(path),
    ], capture_output=True, timeout=45)
    require(not proc.returncode and not proc.stderr, "video")
    data = json.loads(proc.stdout)
    fmt = data["format"]
    require(re.fullmatch(r"isom|iso[2-9]|mp4[12]|avc1|dash|M4V ", fmt.get("tags", {}).get("major_brand", ""))
            and 0 < float(fmt.get("duration", 0)) <= 600 and data["streams"], "video")
    stream = data["streams"][0]
    fps = float(Fraction(stream["avg_frame_rate"]))
    width, height = int(stream["width"]), int(stream["height"])
    require(0 < fps <= 1000 and 0 < width <= 8192 and 0 < height <= 8192, "video")
    proc = subprocess.run([
        "ffmpeg", "-nostdin", "-xerror", "-threads", "1", *source, "-i", str(path),
        "-map", "0:V:0", "-map", "0:a?", "-fps_mode", "passthrough",
        "-nostats", "-progress", "pipe:1", "-f", "null", "-",
    ], capture_output=True, timeout=600)
    frames = re.findall(rb"(?m)^frame=\s*(\d+)", proc.stdout)
    require(not proc.returncode and not proc.stderr and frames and b"progress=end" in proc.stdout, "decode")
    count = int(frames[-1])
    require(count > 0 and count == int(stream.get("nb_frames", count)), "frames")
    return dict(frames=count, fps=fps, width=width, height=height)


def fingerprint(path):
    require(not path.is_symlink() and path.is_file(), "missing")
    size = path.stat().st_size
    require(0 < size <= MAX_BYTES, "size")
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    return dict(bytes=size, sha256=digest)


def archive(root, item, external):
    key = item["id"]
    destination = root / "media" / (key + ".mp4")
    receipt = root / "receipts" / (key + ".json")
    require(not destination.is_symlink() and not receipt.is_symlink(), "conflict")
    source = Path(external["path"]) if external else destination
    identity = dict(id=key, created=item["created"], model=item["model"])
    if receipt.exists():
        require(receipt.is_file(), "conflict")
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        require(isinstance(saved, dict) and saved.keys() == identity.keys() | {
            "bytes", "sha256", "frames", "fps", "width", "height"}, "conflict")
        require(all(saved[k] == v for k, v in identity.items()), "conflict")
        if external or source.exists():
            details = fingerprint(source)
            require(not external or details["sha256"] == external["sha256"], "mismatch")
            require({**identity, **details, **probe(source)} == saved, "conflict")
            return "skipped"
    else:
        saved = None
    require(not destination.exists(), "conflict")
    with temporary(destination.parent) as tmp:
        if not external:
            transfer(item["url"], tmp)
            source = tmp
        details = fingerprint(source)
        require(not external or details["sha256"] == external["sha256"], "mismatch")
        record = {**identity, **details, **probe(source)}
        # Publish the receipt first. A crash before the video link can be
        # recovered only by revalidating the exact same bytes on a later run.
        if saved is not None:
            require(saved == record, "conflict")
        else:
            with temporary(receipt.parent) as pending:
                with pending.open("w", encoding="utf-8") as fp:
                    json.dump(record, fp, allow_nan=False)
                    fp.write("\n")
                    fp.flush()
                    os.fsync(fp.fileno())
                publish(pending, receipt)
        if external:
            return "existing"
        publish(source, destination)
        return "downloaded"


def run(root, rows):
    require(isinstance(rows, list))
    items = {}
    for row in rows:
        check_item(row)
        require(items.setdefault(row["id"], row) == row, "duplicate")
    root = directories(root)
    external = external_files(root)

    def worker(item):
        try:
            return archive(root, item, external.get(item["id"]))
        except Failure as exc:
            return str(exc)
        except Exception:
            return "io_or_format"

    with ThreadPoolExecutor(max_workers=3) as pool:
        counts = Counter(pool.map(worker, items.values()))
    result = {k: counts.pop(k, 0) for k in ("downloaded", "existing", "skipped")}
    result.update(requested=len(rows), duplicates=len(rows) - len(items),
                  failed=sum(counts.values()), errors=dict(counts))
    return result


def daily(root, rows):
    """Protect new jobs first, then audit *all* local receipts, including expired jobs."""
    require(isinstance(rows, list))
    root = directories(root)
    external = external_files(root)
    receipts, media = root / "receipts", root / "media"
    errors = Counter()
    items, reject = {}, set()
    duplicates = 0
    for row in rows:
        key = row.get("id") if isinstance(row, dict) else None
        try:
            check_id(key)
        except (ValueError, Failure):
            errors["invalid_id"] += 1
            continue
        try:
            check_item(row)
            if key in items:
                require(row == items[key], "duplicate")
                duplicates += 1
            else:
                items[key] = row
        except (Failure, ValueError, OverflowError):
            reject.add(key)
    for key in reject:
        items.pop(key, None)
    errors["rejected"] += len(reject)

    # A missing MP4 with an intact receipt is recoverable only by the same hash.
    new = [item for key, item in items.items() if not (receipts / (key + ".json")).exists()
           or (key not in external and not (media / (key + ".mp4")).exists())]
    saved = run(root, new)
    errors.update(saved["errors"])
    verified = retired = total_bytes = 0
    paths = list(receipts.glob("*.json"))
    for path in paths:
        try:
            key = path.stem
            check_id(key)
            require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 4096)
            record = json.loads(path.read_bytes())
            require(record["id"] == key and record.keys() == {
                "id", "model", "created", "fps", "frames", "width", "height", "bytes", "sha256"})
            require(all(type(record[k]) is int and record[k] > 0 for k in ("frames", "width", "height", "bytes")))
            require(type(record["fps"]) in (int, float) and 0 < record["fps"] <= 1000)
            if key in items:
                require(all(items[key][k] == record[k] for k in ("created", "model")))
            source = Path(external[key]["path"]) if key in external else media / (key + ".mp4")
            actual = fingerprint(source)
            require(all(record[k] == v for k, v in actual.items()))
            require(key not in external or actual["sha256"] == external[key]["sha256"])
            total_bytes += actual["bytes"]
            verified += 1
            retired += key not in items
        except (OSError, ValueError, TypeError, KeyError, Failure, OverflowError):
            errors["audit"] += 1
    errors["orphan"] += sum(not (receipts / (p.stem + ".json")).is_file() for p in media.glob("*.mp4"))
    # This describes local bytes at a specific time, not provider pagination
    # or backup status. Publish atomically without any identifiers or paths.
    summary = dict(checked_at=int(time.time()), receipts=len(paths), verified=verified,
                   verified_bytes=total_bytes, errors=sum(errors.values()))
    report = receipts / "last-check"
    require(not report.is_symlink() and (not report.exists() or report.is_file()), "report")
    with temporary(receipts) as temp:
        with temp.open("w") as out:
            json.dump(summary, out)
            out.flush()
            os.fsync(out.fileno())
        temp.replace(report)
    return dict(requested=len(rows), duplicates=duplicates, downloaded=saved["downloaded"],
                existing=saved["existing"], verified=verified, outside_input=retired,
                errors=dict(+errors), failed=sum(errors.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--daily", action="store_true",
                        help="Archive new drafts then verify local bytes, including older receipts.")
    args = parser.parse_args()
    try:
        result = (daily if args.daily else run)(args.root, json.load(sys.stdin))
    except Failure as exc:
        result = dict(failed=1, errors={str(exc): 1})
    except Exception:
        result = dict(failed=1, errors={"input_or_setup": 1})
    print(json.dumps(result, sort_keys=True), flush=True)
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
