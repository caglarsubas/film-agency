"""Mac-side review worker. Read Studio and local files, write only a private report and memoized observations."""
import argparse
import fcntl
from functools import cached_property
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlencode
from uuid import uuid4

from pydantic import Field

from araclar import agent_actions, agent_approach, agent_checks, agent_doors, agent_entry, agent_timing, agent_regions
from araclar import agent_vision as vision
from araclar.agent_tracks import timeline, measure
from backend import collected, library, repair_agents, repairs
from backend.continuity import ReviewKey
from backend.repair_coverage import Frame


def snapshot(project, work):
    conn = HTTPConnection("127.0.0.1", 8777, timeout=60)
    try:
        query = urlencode(dict(project=project, work=work))
        conn.request("GET", "/api/v1/repair-plans?" + query, headers={"X-Session-Id": str(uuid4())})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Studio review is unavailable")
        report = json.loads(response.read(8_000_000))
        edit, = report["works"]
        if ((project, work) != (edit["project"], edit["work"]) or report["allowed"] is not False
                or report["network"] is not False or report["submissions"] != 0
                or report.get("corrections_unavailable") or report.get("coverage_unavailable")):
            raise ValueError("Invalid local report")
        return report
    finally:
        conn.close()


class Archive:
    def __init__(self, root):
        self.root = root
        self.catalog = library.base_catalog(root/"library")
        volumes = json.loads((root/"library/compose.private.yaml").read_bytes())["services"]["app"]["volumes"]
        self.paths = {row["target"]: Path(row["source"]) for row in volumes}
        self.tracks = {}

    @cached_property
    def index(self):
        return collected.Index.model_validate_json((self.root/"collected/view/collection.json").read_bytes())

    def track(self, edit, excerpt=None):
        project = library.select(self.catalog, edit["project"])
        work = library.select(project.works, edit["work"])
        item = excerpt or edit
        if excerpt and excerpt["source"] in ("historical", "rehearsal"):
            clip = library.select(self.index.items, item["id"])
            if not clip.resolution or clip.resolution.project != project.id or not clip.resolution.matches(clip):
                raise ValueError("Archive scope mismatch")
            pin = collected.archive_digest(clip)
        else:
            clip = library.select(work.clips, item["id"] if excerpt else edit["clip"])
            pin = (library.reference_key if clip.group == "take" else library.review_key)(project.id, work, clip)
        if (pin != (item["source_key"] if excerpt else edit["review_key"])
                or (clip.frames, clip.fps) != (item["frames"], item["fps"])):
            raise ValueError("Stale source")
        mount = Path("/run/pictal") / clip.source.path
        path = self.paths.get(str(mount)) or self.paths[str(mount.parent)]/mount.name
        if not path.is_absolute() or path.is_symlink() or not path.is_file():
            raise ValueError("Missing archive file")
        info = path.stat()
        key = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if info.st_size != clip.source.size or library.content_hash(path, key) != clip.source.sha256:
            raise ValueError("Changed media")
        if pin not in self.tracks:
            self.tracks[pin] = timeline(path, clip.frames, clip.fps)
        return path, self.tracks[pin]


def alternate(plan):
    eligible = [e for e in plan.get("coverage", []) if e["shot"] == plan["correction"]["shot"]
                and e["use"] != "exclude" and e["end_exclusive"]-e["start"] >= 4]
    return min(eligible, key=lambda e: (e["use"] != "reference", e["fit"] != "exact", e["id"]), default=None)


class Lock(library.Record):
    clip: library.Slug
    box: list[int] = Field(min_length=4, max_length=4)


class Window(library.Record):
    correction_key: ReviewKey
    start: Frame
    end_exclusive: Frame
    defer_red: bool = False
    targets: list[agent_checks.Target] = Field(default_factory=list, max_length=4)
    lock: Lock | None = None
    actions: list[agent_actions.Action] = Field(default_factory=list, max_length=6)
    approach: agent_approach.ApproachView | None = None
    timing: agent_timing.TimingView | None = None
    boarding: agent_entry.EntryView | None = None
    doors: agent_doors.DoorView | None = None
    follow_motion: bool = False
    anchors: list[Frame] = Field(default_factory=list, max_length=3)
    zone: int | None = Field(default=None, ge=0, le=15)


def locked_region(archive, edit, plan, path, window):
    from hashlib import file_digest

    lock = window.lock
    match, = [e for e in plan.get("coverage", []) if e["id"] == lock.clip and e["use"] == "reference"
              and e["shot"] == plan["correction"]["shot"]]
    reference_path, _ = archive.track(edit, match)

    def source(file, span, rate):
        with file.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        return agent_regions.Source(path=str(file), sha256=digest, start=span["start"],
                                    end_exclusive=span["end_exclusive"], fps=rate)

    return agent_regions.compare(source(reference_path, match, match["fps"]),
                                 source(path, window.model_dump(), edit["fps"]), lock.box)


def targeted(path, start, end, fps, spec, cache):
    """Share the same independent checks between benchmark and active Studio plans."""
    signals = agent_checks.examine(path, start, end, fps, spec.targets)
    if spec.approach:
        signals.append(agent_approach.examine(path, start, end, fps, spec.approach))
    if spec.timing:
        signals.append(agent_timing.examine(path, start, end, fps, spec.timing))
    if spec.boarding:
        signals.append(agent_entry.examine(path, start, end, fps, spec.boarding))
    if spec.doors:
        signals.extend(agent_doors.examine(path, start, end, fps, spec.doors))
    actions, records = agent_actions.examine(path, start, end, spec.actions, cache)
    return signals + actions, records


def examine(archive, report, windows, pins, cache):
    edit, = report["works"]
    rows = []
    for plan in report["plans"]:
        if not (direction := plan.get("correction")):
            continue
        shot = next(s for s in plan["brief"]["shots"] if s["code"] == direction["shot"])
        window = Window.model_validate(windows[plan["id"]]) if plan["id"] in windows else None
        if window and window.correction_key != direction["key"]:
            raise ValueError("Stale window")
        start, end = (window.start, window.end_exclusive) if window else (plan["start"], plan["end_exclusive"])
        if not (0 <= start < plan["end_exclusive"] and plan["start"] < end <= edit["frames"]):
            raise ValueError("Unbound review window")
        observations, signals = [], []
        action_key = None
        for kind, source in (("guide", None), ("challenge", None), ("alternate", alternate(plan))):
            if kind == "alternate" and not source:
                continue
            path, tracks = archive.track(edit, source)
            if kind == "guide" and window:
                signals, records = targeted(path, start, end, edit["fps"], window, cache)
                action_key = agent_actions.archive_evidence(cache, records, direction["key"])
                if window.lock:
                    signals.append(locked_region(archive, edit, plan, path, window))
            if source:
                start, end = source["start"], source["end_exclusive"]
            metrics = measure(tracks, start, end, window.zone if window and not source else None)
            anchors = []
            if window and kind == "challenge":
                anchors = agent_checks.focus(signals, window.anchors)
                if window.follow_motion and not anchors:
                    anchors = agent_checks.motion_pins(path, start, end)
            obs = vision.inspect_frames(path, shot["action"], start, end, pins, cache,
                                        observations[0] if kind == "challenge" else None,
                                        anchors)
            if signals and not source:
                obs["signals"] = [s.model_dump() for s in signals]
            obs.update(kind=kind, clip=source["id"] if source else edit["clip"], **metrics)
            observations.append(obs)
        rows.append(dict(id=plan["id"], correction_key=direction["key"], rounds=observations,
                         action_key=action_key, defer_red=bool(window and window.defer_red)))
        print(f"Reviewed {len(rows)} card(s)", flush=True)
    if not rows or set(windows) - {r["id"] for r in rows}:
        raise ValueError("Missing or unbound direction")
    return dict(project=edit["project"], work=edit["work"], review_key=edit["review_key"], cards=rows)


def _private_directory(directory):
    if (directory.resolve() != directory or not directory.is_dir() or directory.stat().st_uid != os.getuid()
            or directory.stat().st_mode & 0o077 or directory.is_relative_to(Path(__file__).resolve().parents[1])):
        raise ValueError("A private local directory outside the checkout is required")


def publish(output, pack, selected):
    """A local swap only. Preserve unrelated works and retain earlier versions for rollback."""
    _private_directory(output)
    dest = output/"repair-agents.json"
    if dest.is_symlink():
        raise ValueError("Unsafe destination")
    previous = None
    if dest.exists():
        if not dest.is_file() or dest.stat().st_mode & 0o077 or dest.stat().st_size > 2_000_000:
            raise ValueError("Unsafe earlier version")
        previous = dest.read_bytes()
        old = repair_agents.Pack.model_validate_json(previous)
        others = [s for s in old.works if (s.project, s.work) not in selected]
        if others and old.weights != pack.weights:
            raise ValueError("Refresh all works with the same pinned models")
        pack = repair_agents.Pack(version=1, weights=pack.weights, works=others + pack.works)
    pack.works.sort(key=lambda s: (s.project, s.work))
    content = pack.model_dump_json(exclude_defaults=True).encode()
    if len(content) > 2_000_000:
        raise ValueError("Report exceeds Studio limit")
    if previous == content:
        return False
    if previous:
        os.link(dest, output/f"repair-agents-{uuid4()}.json")
    with tempfile.NamedTemporaryFile(dir=output, delete=False) as fp:
        fp.write(content)
        fp.flush()
        os.fsync(fp.fileno())
    Path(fp.name).replace(dest)
    return True


def execute(root, project, works, config, cache, output):
    archive = Archive(root)
    pins = vision.local_models()
    if set(config) - set(works) or len(set(works)) != len(works):
        raise ValueError("Unexpected work")
    scenes = [examine(archive, snapshot(project, work), config.get(work, {}), pins, cache) for work in works]
    pack = repair_agents.Pack.model_validate(dict(version=1, weights=pins, works=scenes))
    if vision.local_models() != pins:
        raise ValueError("Installed weights changed")
    for work in works:
        current = snapshot(project, work)
        lessons = repairs.Pack.model_validate_json((root/"reviews/repair-lessons.json").read_bytes()).lessons
        repair_agents.attach(current, pack, {lesson.id: lesson.tag for lesson in lessons})
    return publish(output, pack, {(project, work) for work in works})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--work", action="append", required=True)
    parser.add_argument("--windows", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", type=Path, help="Private staging directory. Defaults to the Studio reviews folder.")
    parser.add_argument("--watch", action="store_true", help="Watch for a new pinned correction, without submitting it.")
    args = parser.parse_args()
    os.umask(0o077)
    root = args.root.resolve(strict=True)
    output = args.output or root/"reviews"
    cache = args.cache or root/"agent-cache"
    _private_directory(output)
    _private_directory(root/"reviews")
    if cache.is_relative_to(root/"reviews") or cache.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Keep the observation cache outside the service mount")
    cache.mkdir(mode=0o700, exist_ok=True)
    _private_directory(cache)
    last = None
    with os.fdopen(os.open(output/".agent.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            config = json.loads(args.windows.read_bytes()) if args.windows else {}
            state = [config, [[p["correction"]["key"] for p in snapshot(args.project, w)["plans"]
                               if p.get("correction")] for w in args.work]]
            if state != last:
                changed = execute(root, args.project, args.work, config, cache, output)
                print("Review updated" if changed else "No changes", flush=True)
                last = state
            if not args.watch:
                return
            time.sleep(90)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"Local review stopped ({type(exc).__name__}). No submission.") from None
