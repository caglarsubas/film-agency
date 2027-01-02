"""One read-only connection probe. There is no worker action or grant on this interface."""
import json
import sys

from araclar import pilot_decision, pilot_socket
from araclar.pilot_host import PilotHost
from backend import draft_pilot, pilot_record, pilot_scope, pilot_snapshot
from backend.pilot_mapping import PILOT
from m3.contract import require


def probe(source, provider):
    require(provider in pilot_scope.TAKES, "Unknown provider")
    reads = {"film_agency_status": dict(work=PILOT.remote_work),
             "film_agency_inbox": dict(work=PILOT.remote_work, view="works")}
    hf = {"models_get": dict(model_id="seedance_2_5"), "balance": {},
          "estimate_video_cost": draft_pilot.build_pilot()["variants"][0]["request"]["payload"]}

    def ask(calls, name, args):
        require(name in calls and pilot_record._same(args, calls[name]), "Unexpected read")
        print(json.dumps(dict(tool=name, arguments=args)), flush=True)
        return pilot_decision._read(source)

    def included(account, name, args):
        require(provider == "higgsfield" and account == "included", "Wrong account")
        return ask(hf, name, args)

    def denied(*_):
        raise ValueError("Read-only")

    host = PilotHost.mac(panel_call=lambda name, args: ask(reads, name, args), higgsfield_call=included,
                         director=denied, allow_keychain_ui=provider != "higgsfield")
    with pilot_socket.studio():
        return host.inspect(provider)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 3 and sys.argv[1] == "--stdio", "One read required")
        print(json.dumps(probe(sys.stdin.buffer, sys.argv[2])))
    except pilot_snapshot.INVALID:
        print(json.dumps(dict(state="unverified", allowed=False, submissions=0)))
        raise SystemExit(2) from None
