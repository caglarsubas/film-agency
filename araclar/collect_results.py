"""Host-side collector for already completed videos. No generation, upload or quote."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import fcntl
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

from pydantic import TypeAdapter

from araclar import draft_archive as archive, rest_history
from backend import collected as c, draft_wire, inbox, library
from araclar.draft_archive import require


class Assignment(c.Shot):
    provider: library.Provider
    id: str
    model: library.ModelName
    sha256: c.Digest | None
    prompt_sha256: c.Digest | None


def _directory(path):
    require(path.resolve() == path and not path.is_relative_to(archive.CODE)
            and path not in (Path("/"), Path.home()), "directory")
    path.mkdir(mode=0o700, exist_ok=True, parents=True)
    require(path.is_dir() and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o022, "directory")
    return path


def _save(path, data, *, replace=False):
    with archive.temporary(path.parent) as tmp:
        with tmp.open("wb") as out:
            out.write(data.model_dump_json().encode())
            out.flush()
            os.fsync(out.fileno())
        require(not path.is_symlink())
        if replace:
            tmp.replace(path)
        else:
            archive.publish(tmp, path)


def _read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 4096)
    row = c.Result.model_validate_json(path.read_bytes())
    require(path.stem == row.job_key)
    return row


def _check_id(provider, job):
    if provider == "higgsfield":
        archive.check_id(job)
    else:
        draft_wire.status_request(provider, job)


def history_pages(show_generations):
    """Call the connected read tool only. A lost or repeated cursor never marks a scan complete."""
    cursor, visited = None, set()
    for _ in range(500):
        args = dict(type="video", only_completed=True, size=100)
        if cursor is not None:
            args["cursor"] = cursor
        try:
            reply = show_generations(**args)
            data = reply["structuredContent"]
            if reply.get("isError") or data.get("error") or not isinstance(data.get("items"), list):
                return
        except Exception:
            return
        visited.add(cursor)
        yield dict(data, cursor=cursor)
        cursor = data.get("next_cursor")
        if (type(cursor) not in (str, int, float) or cursor in visited
                or not data["items"] or len(data["items"]) > 100):
            return


def higgsfield(pages):
    """Consume show_generations structuredContent pages with their requested cursor.
    Return a partial scan on broken pagination, retaining preceding good results.
    """
    cursor, visited, items, failed = None, set(), [], 0
    for page in pages:
        if (not isinstance(page, dict) or page.get("cursor") != cursor or cursor in visited
                or page.get("error") or type(page.get("items")) is not list or len(page["items"]) > 100):
            break
        visited.add(cursor)
        for item in page["items"]:
            try:
                require(item["type"] == "video" and item["status"] == "completed")
                params, output = item["params"], item["results"]
                require("exrUrl" not in output or not output["exrUrl"])
                require(output.get("previewSource") != "input")
                draft = next((params.get(k) for k in ("draft", "draft_mode", "is_draft")
                              if params.get(k) is not None), None)
                require(type(draft) is bool or draft is None)
                prompt = params.get("prompt") or ""
                require(type(prompt) is str)
                items.append(dict(id=item["id"], model=item["model"], created=item["createdAt"],
                                  url=output["rawUrl"], draft=draft,
                                  prompt_sha256=sha256(prompt.encode()).hexdigest() if prompt else ""))
            except (TypeError, KeyError, AttributeError, ValueError, archive.Failure):
                failed += 1
        if "next_cursor" not in page:
            break
        cursor = page["next_cursor"]
        if cursor is None:
            return items, "partial" if failed else "complete", failed
        if type(cursor) not in (int, float, str) or not page["items"]:
            break
    return items, "partial" if visited else "unavailable", failed


def _download(provider, row, path):
    url = row["url"]
    if provider == "higgsfield":
        archive.transfer(url, path)
        return
    require(rest_history.allowed_url(provider, url))
    with path.open("wb") as out:
        if provider == "brioi":
            require(url == f"https://vip.brioi.com/v1/videos/{row['id']}/content")
            rest_history.download_content(row["id"], out)
        else:
            require(provider == "loopling")
            media = urlsplit(url)
            with closing(http.client.HTTPSConnection("media.loopling.ai", timeout=45)) as conn:
                conn.request("GET", media.path + "?" + media.query, headers={"Accept-Encoding": "identity"})
                with conn.getresponse() as res:
                    require(res.status == 200 and res.getheader("Content-Encoding", "identity") == "identity")
                    length = res.getheader("Content-Length")
                    require(length is None or 0 < int(length) <= archive.MAX_BYTES)
                    size = 0
                    while chunk := res.read(archive.CHUNK):
                        size += len(chunk)
                        require(size <= archive.MAX_BYTES)
                        out.write(chunk)
                    require(size and (length is None or size == int(length)))
        out.flush()
        os.fsync(out.fileno())


def _verify(path, result):
    require(archive.fingerprint(path) == dict(bytes=result.source.size, sha256=result.source.sha256), "mismatch")


def _copy(root, provider, item):
    job, model, created = item["id"], item["model"], item["created"]
    require(type(created) in (int, float) and 0 <= created <= 253402300799)
    if provider == "higgsfield":
        archive.child_url(item["url"])
    else:
        require(rest_history.allowed_url(provider, item["url"]))
    key = c.job_key(provider, job)
    record = root / "collected" / "receipts" / (key + ".json")
    saved = _read(record) if record.exists() else None
    is_draft = provider == "higgsfield" and item.get("draft") is True
    prompt = item["prompt_sha256"] or None
    if saved:
        require(saved.provider == provider and saved.model == model and saved.created == int(created)
                and saved.prompt_sha256 == prompt and is_draft == saved.source.path.startswith("incoming/"), "conflict")
        if _path(root, saved).exists():
            _verify(_path(root, saved), saved)
            return saved, False
    dest = root / "collected" / "view"
    downloaded = False
    identity = dict(provider=provider, model=model, created=int(created), prompt_sha256=prompt, job_key=key)
    if is_draft:
        original = root / "drafts" / "media" / (job + ".mp4")
        receipt = root / "drafts" / "receipts" / (job + ".json")
        if not receipt.exists() or not original.exists():
            row = dict(id=job, type="video", status="completed", draft=True, created=created,
                       url=item["url"], model=model)
            archive.check_item(row)
            downloaded = archive.archive(root / "drafts", row, None) == "downloaded"
        old = inbox._receipt(receipt)
        require(old.created == created and old.model == model)
        source = library.Source(path=f"incoming/{job}.mp4", sha256=old.sha256, size=old.bytes)
        result = c.Result(**identity, source=source, width=old.width, height=old.height, fps=old.fps, frames=old.frames)
        _verify(original, result)
    else:
        with archive.temporary(dest) as tmp:
            _download(provider, item, tmp)
            meta = archive.fingerprint(tmp)
            source = library.Source(path=f"collected/{meta['sha256']}.mp4", sha256=meta["sha256"], size=meta["bytes"])
            result = c.Result(**identity, source=source, **archive.probe(tmp))
            require(saved is None or saved == result, "conflict")
            path = _path(root, result)
            try:
                archive.publish(tmp, path)
                downloaded = True
            except archive.Failure:
                _verify(path, result)
    if not saved:
        _save(record, result)
    require(saved is None or saved == result, "conflict")
    return result, downloaded


def _path(root, entry):
    directory = root / "drafts/media" if entry.source.path.startswith("incoming/") else root / "collected/view"
    return directory / Path(entry.source.path).name


def _batch(root, provider, rows, status, failed):
    unique, conflicts, results = {}, set(), {}
    for row in rows:
        try:
            job = row["id"]
            _check_id(provider, job)
            if unique.setdefault(job, row) != row:
                conflicts.add(c.job_key(provider, job))
        except (archive.Failure, TypeError, KeyError, ValueError):
            failed += 1

    def copy(item):
        try:
            return _copy(root, provider, item)
        except Exception:
            # Never emit external text (including signed URLs or decoder diagnostics).
            return None

    ok = [item for job, item in unique.items() if c.job_key(provider, job) not in conflicts]
    new = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for row, answer in zip(ok, pool.map(copy, ok), strict=True):
            if answer is None:
                conflicts.add(c.job_key(provider, row["id"]))
            else:
                result, downloaded = answer
                results[result.job_key] = result
                new += int(downloaded)
    failed += len(conflicts)
    if failed and status in ("complete", "known_only"):
        status = "partial"
    scan = c.Scan(provider=provider, seen=len(unique), failed=failed, status=status)
    return scan, results, conflicts, new


def _local_drafts(root, results, damaged, previous_keys):
    # The separate daily task may have archived new drafts since the last history scan.
    # Never invent a prompt for them, or replace missing collection evidence with weaker data.
    for path in (root / "drafts/receipts").glob("*.json"):
        key = c.job_key("higgsfield", path.stem)
        if key in results or key in previous_keys or key in damaged:
            continue
        try:
            row = inbox._receipt(path)
            source = library.Source(path=f"incoming/{row.id}.mp4", sha256=row.sha256, size=row.bytes)
            entry = c.Result(provider="higgsfield", job_key=key, model=row.model, created=int(row.created),
                             source=source, prompt_sha256=None, width=row.width, height=row.height,
                             frames=row.frames, fps=row.fps)
            _verify(_path(root, entry), entry)
            results[key] = entry
        except (ValueError, OSError, archive.Failure):
            damaged.add(key)


def prepare(root):
    _directory(root)
    _directory(root / "collected")
    _directory(root / "collected/receipts")
    _directory(root / "collected/view")
    require((root / "drafts").resolve() == root / "drafts")
    archive.directories(root / "drafts")
    require(not (root / "drafts/existing.json").exists())


def _input(root, name, schema):
    path = root / "collection-input" / name
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError
    if not path.exists():
        return []
    require(path.stat().st_size <= 16 * 1024 * 1024 and path.is_file() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077)
    return TypeAdapter(list[schema]).validate_json(path.read_bytes(), strict=True)


class Job(library.Record):
    provider: library.Provider
    id: str


def _evidence(results, assignments, disputed, damaged):
    conflicts = disputed | damaged
    shots, hints = defaultdict(list), defaultdict(list)
    for item in assignments:
        key = c.job_key(item.provider, item.id)
        result = results.get(key)
        if not result:
            continue
        if (item.model != result.model or item.model == "unknown"
                or not (item.sha256 or item.prompt_sha256)
                or (item.sha256 and item.sha256 != result.source.sha256)
                or (item.prompt_sha256 and item.prompt_sha256 != result.prompt_sha256)):
            conflicts.add(key)
            continue
        shot = c.Shot(**item.model_dump(include=set(c.Shot.model_fields)))
        if shot not in shots[key]:
            shots[key].append(shot)
    # Identical prompts can suggest a shot but are never auto-assigned.
    for key, scopes in shots.items():
        result = results[key]
        if result.prompt_sha256 and key not in conflicts:
            hints[result.prompt_sha256].extend(scopes)
    entries = []
    for key, result in results.items():
        suggestions = [] if key in shots else hints.get(result.prompt_sha256, [])[:50]
        entries.append(c.Entry(**result.model_dump(), shots=shots[key], conflict=key in conflicts,
                               disputed=key in disputed, damaged=key in damaged, suggestions=suggestions))
    return sorted(entries, key=lambda e: (-e.created, e.id))


def _apply_reviews(root, entries):
    """Check private evidence before publishing only the scoped decision."""
    decisions = _input(root, "resolutions.json", c.Resolution)
    by_key = {d.job_key: d for d in decisions}
    require(len(by_key) == len(decisions))
    folder = root / "collection-input" / "evidence"
    for entry in entries:
        d = by_key.get(entry.job_key)
        if d is None:
            continue
        path = folder / (d.evidence_sha256 + ".json")
        try:
            if (folder.is_symlink() or path.is_symlink() or not path.is_file()
                    or path.stat().st_size > 1024 * 1024 or path.stat().st_uid != os.getuid()
                    or path.stat().st_mode & 0o077):
                raise ValueError
            raw = path.read_bytes()
            proof = json.loads(raw)
            if (not d.matches(entry) or sha256(raw).hexdigest() != d.evidence_sha256
                    or not isinstance(proof, dict)
                    or proof.get("resolution") != d.model_dump(exclude={"evidence_sha256"}, exclude_unset=True)
                    or any(not isinstance(proof.get(k), dict) or not proof[k] for k in ("history", "visual"))):
                raise ValueError
            if (d.match_note == "failed_rehearsal"
                    and proof["history"].get("director_decision") != d.match_note):
                raise ValueError
            if d.kind == "archive_record":
                history, visual = proof["history"], proof["visual"]
                # Outside the catalog there is no independent shot pin. Require
                # a bound record, a second file and a measured frame comparison.
                if (not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                            for v in (history.get("record_sha256"), visual.get("reference_sha256")))
                        or history.get("record_sha256") == visual["reference_sha256"]
                        or visual.get("source_frames") != entry.frames
                        or type(visual.get("matched_frames")) is not int
                        or not min(24, entry.frames) <= visual["matched_frames"] <= entry.frames):
                    raise ValueError
            if "continuity" in proof:
                review = c.Continuity.model_validate(proof["continuity"])
                if not review.bound(entry, d):
                    raise ValueError
                entry.continuity = review
            entry.resolution = d
        except (ValueError, OSError):
            # One missing or changed proof must not suppress the rest of the archive.
            entry.conflict = True


def collect(root, pages=None):
    """Collect from read-only adapters, or recheck local receipts if pages is None."""
    prepare(root)
    with _lock(root):
        return _collect(root, pages)


@contextmanager
def _lock(root):
    # The folder descriptor is private to this host. A second scan never races publication.
    descriptor = os.open(root / "collected", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(descriptor)


def _collect(root, pages):
    previous = None
    index_path = root / "collected/view/collection.json"
    require(not index_path.is_symlink())
    if index_path.exists():
        require(index_path.is_file() and index_path.stat().st_size < 32 * 1024 * 1024)
        previous = c.Index.model_validate_json(index_path.read_bytes())
    assignments = _input(root, "assignments.json", Assignment) + _input(root, "additional.json", Assignment)
    jobs = defaultdict(dict)
    for job in _input(root, "provider-jobs.json", Job) + assignments:
        _check_id(job.provider, job.id)
        jobs[job.provider][job.id] = None
    results, conflicts, scans = {}, set(), []
    new = 0
    if pages is not None:
        for provider in c.PROVIDERS:
            if provider == "higgsfield":
                rows, status, errors = higgsfield(pages)
            else:
                rows, status = rest_history.collect(provider, jobs[provider].keys())
                errors = len(jobs[provider]) - len(rows)
            scan, received, rejected, downloaded = _batch(root, provider, rows, status, errors)
            scans.append(scan)
            results.update(received)
            conflicts.update(rejected)
            new += downloaded
    elif previous:
        scans = previous.providers
    else:
        scans = [c.Scan(provider=p, status="unavailable", seen=0, failed=0) for p in c.PROVIDERS]

    # An expired provider result or partial scan cannot erase local history.
    # Retain verification failures visibly, without assigning their clips.
    damaged = set()
    if previous:
        conflicts.update(e.job_key for e in previous.items if e.disputed and e.job_key not in results)
    for path in (root / "collected/receipts").glob("*.json"):
        if path.stem in results:
            continue
        try:
            old = _read(path)
            results[old.job_key] = old
            _verify(_path(root, old), old)
        except (ValueError, OSError, archive.Failure):
            damaged.add(path.stem)
    # A receipt from the daily archive has no collection copy until the next provider scan.
    prior_keys = {e.job_key for e in previous.items if not e.daily_only} if previous else set()
    prior_results = set(results)
    _local_drafts(root, results, damaged, prior_keys)
    daily = set(results) - prior_results
    if previous:
        for entry in previous.items:
            if entry.job_key not in results:
                damaged.add(entry.job_key)
                results[entry.job_key] = c.Result(**entry.model_dump(include=set(c.Result.model_fields)))
    index = c.Index(version=1, providers=scans, checked_at=int(time.time()) if pages is not None or not previous
                    else previous.checked_at, items=_evidence(results, assignments, conflicts, damaged))
    _apply_reviews(root, index.items)
    for entry in index.items:
        entry.daily_only = entry.job_key in daily
    require(len(index.model_dump_json().encode()) <= 32 * 1024 * 1024)
    _save(index_path, index, replace=True)
    return dict(downloaded=new, total=len(index.items), damaged=len(damaged),
                conflicts=sum(1 for e in index.items if e.conflict and not e.damaged),
                providers=[s.model_dump() for s in scans])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(os.getenv("FILM_DATA_DIR", "~/FilmAgencyData")).expanduser())
    parser.add_argument("--reconcile", action="store_true", help="Verify only local archives and matching evidence.")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        pages = None
        if not args.reconcile:
            raw = sys.stdin.buffer.read(64 * 1024 * 1024 + 1)
            require(len(raw) <= 64 * 1024 * 1024)
            pages = json.loads(raw)
            require(type(pages) is list)
        result = collect(args.root, pages)
    except Exception:
        print('{"error":"collection_unavailable"}')
        return 2
    print(json.dumps(result, sort_keys=True))
    incomplete = any(s["status"] not in ("complete", "known_only") for s in result["providers"])
    return int(bool(result["damaged"] or result["conflicts"] or (incomplete and not args.reconcile)))


if __name__ == "__main__":
    raise SystemExit(main())
