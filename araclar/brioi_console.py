"""Private read-only operator bridge for the two signed-in Brioi log views.

The messages below are local projections, not provider endpoints or raw API
objects. A trusted host owns the authenticated session and must independently
resolve the dedicated key, the complete search and any adjustments. Never
connect a public client, saved export or provider-supplied instructions here.
"""
from datetime import datetime, timezone
import json
import os
from select import select
from time import monotonic
from uuid import uuid4

from araclar.brioi_receipt import BrioiReceipt, Logs, Task, Usage
from backend import pilot_scope, provider_access, submission_queue as ledger
from m3.contract import require


_VIEWS = ("task", "usage")
_BASE = {"task_id", "model", "group", "state"}
_BILL = {"usage_id", "status", "charged_units", "held_units", "refunded_units", "adjustment_count", "units_per_usd"}


class BrioiConsole:
    """One fixed signed-in account. The only external operation is a log read."""

    def __init__(self, read):
        require(callable(read), "Authenticated console required")
        self._read = read

    @classmethod
    def pipe(cls, source, sink):
        """Dedicated bounded JSONL channels to the private operator, never Studio HTTP."""
        def read(query):
            # Dedicated descriptors only. A buffered readline can hang forever
            # after just one byte. Bound partial replies and the initial write.
            src, dst = source.fileno(), sink.fileno()
            deadline = monotonic() + 25
            raw = json.dumps(query, separators=(",", ":")).encode() + b"\n"
            require(len(raw) <= 512 and select([], [dst], [], 25)[1]
                    and os.write(dst, raw) == len(raw), "Operator unavailable")
            line = bytearray()
            while not line.endswith(b"\n"):
                left = deadline - monotonic()
                require(left > 0 and select([src], [], [], left)[0], "Operator timeout")
                piece = os.read(src, 8193 - len(line))
                require(piece and len(line) + len(piece) <= 8192, "Invalid log projection")
                line.extend(piece)
            require(line.count(b"\n") == 1, "Extra log projection")
            return json.loads(line.decode(), object_pairs_hook=provider_access._unique)
        return cls(read)

    def _get(self, view, challenge, job=None):
        query = dict(view=view, challenge=challenge, operation="access" if job is None else "lookup")
        if job is not None:
            query["task_id"] = job
        row = self._read(query.copy())
        expected = dict(query, authenticated=True, account="brioi-budget-pilot", key_verified=True)
        if job is not None:
            expected.update(complete=True, total=1)
        require(type(row) is dict and row.keys() == expected.keys() | ({"entries"} if job else set())
                and all(type(row[k]) is type(v) and row[k] == v for k, v in expected.items()),
                "Unverified console response")
        if job is None:
            return
        rows = row["entries"]
        fields = _BASE if view == "task" else _BASE | _BILL
        require(type(rows) is list and len(rows) == 1 and type(rows[0]) is dict
                and rows[0].keys() == fields, "Expected one complete log record")
        return rows[0]

    def check_access(self):
        """No job, charges or authority. Recheck both views before asking the director."""
        try:
            start = datetime.now(timezone.utc)
            for view in _VIEWS:
                self._get(view, str(uuid4()))
            elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            require(0 <= elapsed <= 60, "Stale console read")
            return
        except Exception:
            pass
        raise ValueError("Budget log access unverified")

    def _logs(self, request, job, challenge):
        # BrioiReceipt has already checked the v3 route, task ID and challenge.
        # Only local correlation fields are added here. Each view must supply
        # its own task ID, group, model and state, even when a filter was used.
        common = dict(intent=request.identity, challenge=challenge, key_sha=request.budget_key_sha,
                      account=request.account)
        task = self._get("task", challenge, job)
        first = Task(**task, **common, observed_at=datetime.now(timezone.utc))
        bill = self._get("usage", challenge, job)
        last = Usage(**bill, **common, observed_at=datetime.now(timezone.utc))
        return Logs(tasks=(first,), usage=(last,), tasks_complete=True, usage_complete=True)

    def receipt(self):
        return BrioiReceipt(self._logs)


def corroborate(transport, request, job, state, ceiling, amount):
    """After an exact receipt, independently confirm terminal job and single-use counters."""
    from araclar.submission_worker import _response

    pilot_scope.route(request)
    ledger._validate(request)
    require(request.provider == "brioi", "Wrong task provider")
    row = transport.poll("brioi", request.account, job, budget_key_sha=request.budget_key_sha)
    _, observed, _ = _response(request, row, job)
    require(observed == state and row.get("model") == request.target[3], "Task mismatch")
    # No amount is ever derived from a quote, optional task cost, or balance delta.
    require(transport.verify_budget_usage(request, ceiling, amount) is None, "Budget usage mismatch")
