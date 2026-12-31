"""Install one verified set of offline timing patterns, separate from provider outputs."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from araclar.draft_archive import require
from araclar.pilot_rehearsal import rehearsal
from backend import draft_pilot, pilot_videos, result_links


def _copy(stage, root):
    report, directory, _ = pilot_videos._catalog()
    require(directory == root / "pilot/videos" and report["allowed"] is False, "root")
    identities = []
    for item in report["items"]:
        provider = item["provider"]
        receipt, video = pilot_videos.paths(directory, provider, linked=True)
        files = [receipt, video] + [
            result_links.path(directory, provider, phase) for phase in ("request", "completion", "archive")
        ]
        for source in files:
            require(source.resolve(strict=True) == source and source.is_file(), "input")
            shutil.copyfile(source, stage / source.name)
            (stage / source.name).chmod(0o600)
        identities.append((provider, item["media"]["key"]))
    marker = dict(version=1, digest=pilot_videos.digest(identities), source="synthetic_patterns")
    with (stage / "patterns.json").open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(draft_pilot.request_bytes(marker))
    pilot_videos.pattern_catalog(stage)


def install():
    """Run only against an existing host gallery. Never overwrite a previous installation."""
    require(os.getenv("PICTAL_PILOT_SNAPSHOT") != "1", "host_only")
    directory = pilot_videos.storage()
    destination = pilot_videos.rehearsal_path(directory)
    if os.path.lexists(destination):
        pilot_videos.pattern_catalog(destination)
        return "verified"
    with rehearsal() as (root, summary):
        require(summary["linked"] == summary["verified"] == 3 and not summary["failed"]
                and not summary["submissions"] and not summary["network"] and not summary["allowed"], "run")
        with TemporaryDirectory(dir=directory, prefix=".rehearsal-") as temporary:
            stage = Path(temporary)
            _copy(stage, root)
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                require(os.path.samestat(directory.lstat(), os.fstat(fd)), "directory")
                if os.path.lexists(destination):
                    pilot_videos.pattern_catalog(destination)
                    return "verified"
                stage.rename(destination)
            finally:
                os.close(fd)
    pilot_videos.pattern_catalog(destination)
    return "installed"


def main():
    try:
        require(len(sys.argv) == 1, "arguments")
        status = install()
    except Exception:
        status = "unavailable"
    print(json.dumps(dict(result=status, synthetic=True, network=False, submissions=0, allowed=False)))
    return int(status == "unavailable")


if __name__ == "__main__":
    os.umask(0o077)
    settings = {k: os.environ[k] for k in ("PATH", "FILM_DATA_DIR", "PICTAL_PILOT_SNAPSHOT") if k in os.environ}
    os.environ.clear()
    os.environ.update(settings, PGPASSFILE=os.devnull)
    with os.fdopen(os.dup(1), "w") as summary, open(os.devnull, "w") as quiet:
        os.dup2(quiet.fileno(), 1)
        os.dup2(quiet.fileno(), 2)
        sys.stdout = summary
        raise SystemExit(main())
