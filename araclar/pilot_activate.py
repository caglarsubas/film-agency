"""Host-only local activation. No job, key, provider, director grant or panel preflight."""
import json
import sys

from araclar import pilot_decision, pilot_release, pilot_socket
from backend import pilot_binding, pilot_readiness, pilot_snapshot
from m3.contract import require


def activate(call):
    def read():
        return pilot_release.current_release(call)

    with pilot_socket.studio():
        result = pilot_binding.bind(read)
        # Reopen the committed data, using a new panel exchange to check for intervening changes.
        status = pilot_readiness.observe(expected_epoch=read()["epoch"])
        require(status["schema"] == "verified" and all(status[k] is True for k in (
            "active_v3", "epoch_matches", "jobs_consistent", "pilot_trials_clear", "provider_slots_clear")),
            "Local activation must be rechecked")
        return dict(result, epoch_matches=True, slots_clear=True)


def main(source, args):
    def ask(tool, arguments):
        print(json.dumps(dict(tool=tool, arguments=arguments)), flush=True)
        return pilot_decision._read(source)

    try:
        require(args == ["--stdio"], "Explicit local activation required")
        print(json.dumps(activate(ask)))
    except pilot_snapshot.INVALID:
        print(json.dumps(dict(state="unverified", allowed=False, submissions=0)))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.stdin.buffer, sys.argv[1:]))
