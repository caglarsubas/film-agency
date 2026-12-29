"""One-shot, read-only JSON-lines bridge for an authorized panel client.

There is no network client in the app. A caller answers one request per line.
Never take arbitrary database identifiers as the scope of an external read.
"""
import argparse
import json
import sys

from backend import panel

DEMOS = {"D01-S04": "D01", "D01-S06": "D01", "D02-S04": "D02"}
MAX_REPLY = 256 * 1024


def check(work, replies, output):
    project = DEMOS[work]

    def read(tool, **filters):
        print(json.dumps({"tool": tool, "arguments": filters}), file=output, flush=True)
        line = replies.readline(MAX_REPLY + 1)
        if not line or len(line) > MAX_REPLY or not line.endswith(b"\n"):
            raise ConnectionError
        try:
            response = json.loads(line)
        except (ValueError, RecursionError):
            raise ConnectionError from None
        if not isinstance(response, dict) or response.get("isError"):
            raise ConnectionError
        return response

    def status(code):
        return read("film_agency_status", work=code)

    def works(code):
        return read("film_agency_inbox", work=code, view="works")

    result = panel.verify_mapping(project, "E01", work, "demo-" + work, status, works)
    print(json.dumps({"result": result}), file=output, flush=True)
    return 0 if result["state"] == "matched" else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", choices=DEMOS)
    args = parser.parse_args()
    raise SystemExit(check(args.work, sys.stdin.buffer, sys.stdout))
