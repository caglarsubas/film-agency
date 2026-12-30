"""Pipe only the current local provider projection into the Studio container."""
import fcntl
import os
import stat
import sys

from backend import draft_pilot, provider_access as access


def _receive(stream):
    if os.getenv("PICTAL_PROVIDER_PROJECTION") != "1":
        return False
    raw = stream.read(access.MAX_REPORT_BYTES + 1)
    clean = access.decode_report(raw, draft_pilot.build_pilot())
    if clean["state"] != "fresh":
        return False
    path = access._file()
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        attr = os.fstat(fd)
        if attr.st_uid != os.getuid() or stat.S_IMODE(attr.st_mode) != 0o700:
            return False
        # Serialize concurrent imports. A delayed transfer cannot rewind the check.
        fcntl.flock(fd, fcntl.LOCK_EX)
        previous = access.report()
        if previous["state"] == "fresh" and previous["checked_at"] >= clean["checked_at"]:
            return previous == clean
        access._store(path, clean)
        return access.report() == clean
    finally:
        os.close(fd)


def main(args, source, target):
    try:
        if args == ["--export"] and os.getenv("PICTAL_PROVIDER_PROJECTION") != "1":
            current = access.report()
            if current["state"] == "fresh":
                target.write(draft_pilot.request_bytes(current) + b"\n")
                return 0
        elif not args and _receive(source):
            return 0
    except (OSError, ValueError, RuntimeError):
        pass
    return 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer))
