"""Small macOS event listener. Keep all archive decoding in a short-lived child."""
import argparse
from contextlib import ExitStack, closing
import os
from pathlib import Path
import select
import subprocess
import sys
import time

FOLDERS = ("drafts/receipts", "collected/receipts", "collected/view",
           "validation-watch/scopes", "validation-watch/labels")
INTERVAL = 900


def command(root, pin):
    return [sys.executable, "-E", "-S", "-B", "-m", "araclar.agent_watch", "--root", str(root), "--pin", pin]


def listen(root, pin):
    """Subscribe before the first scan. Reopen replaced directories on service restart."""
    with ExitStack() as stack:
        queue = stack.enter_context(closing(select.kqueue()))
        changes = []
        replaced = select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME | select.KQ_NOTE_REVOKE
        for sub in FOLDERS:
            path = root/sub
            if path.resolve() != path:
                raise ValueError("Expected local archive")
            fd = os.open(path, os.O_EVTONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            changes.append(select.kevent(fd, filter=select.KQ_FILTER_VNODE,
                                         flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                                         fflags=select.KQ_NOTE_WRITE | replaced))
        queue.control(changes, 0)
        while True:
            # The CLI records per-take verification failures and retries them on a later scan.
            subprocess.run(command(root, pin), check=False)
            events = queue.control([], len(changes), INTERVAL)
            if any(e.fflags & replaced for e in events):
                return
            if events:
                # Debounce bursts of atomic receipt writes. Events during analysis remain queued.
                time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    args = parser.parse_args()
    listen(args.root, args.pin)


if __name__ == "__main__":
    main()
