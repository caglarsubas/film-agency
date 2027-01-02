"""Join two authenticated Brioi account projections for one v3 Budget task.

These are host contracts, not provider API schemas. The trusted reader must
authenticate the dedicated key, verify the dispatch association, and project
the complete Task Logs and Usage Logs results for this exact task ID. If the
logs cannot establish the link or omit final amounts, return no evidence.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from araclar.pilot_billing import BillingPending, Evidence
from araclar.submission_transport import _job_path
from backend import pilot_scope, submission_queue as ledger
from m3.contract import require


@dataclass(frozen=True, slots=True, repr=False, kw_only=True)
class _Entry:
    challenge: str
    intent: str
    observed_at: datetime
    account: str
    key_sha: str
    task_id: str
    model: str
    group: str
    state: str


@dataclass(frozen=True, slots=True, repr=False, kw_only=True)
class Task(_Entry):
    """Terminal Task Logs entry. observed_at records the authenticated read time."""


@dataclass(frozen=True, slots=True, repr=False, kw_only=True)
class Usage(_Entry):
    """One Usage Logs bill carrying its own task ID and an explicit final amount."""
    usage_id: str
    status: str
    charged_units: int
    held_units: int
    refunded_units: int
    adjustment_count: int
    units_per_usd: int


@dataclass(frozen=True, slots=True, repr=False, kw_only=True)
class Logs:
    """Complete exact-ID results, including any duplicate, refund or correction."""
    tasks: tuple[Task, ...]
    usage: tuple[Usage, ...]
    tasks_complete: bool
    usage_complete: bool


def _entry(rows, kind, expected, start, end):
    require(type(rows) is tuple and len(rows) == 1 and type(rows[0]) is kind, "Ambiguous log entries")
    row = rows[0]
    binding = (row.challenge, row.intent, row.account, row.key_sha, row.task_id, row.model, row.group)
    require(all(type(s) is str for s in binding) and binding == expected
            and type(row.state) is str and row.state in ("completed", "failed")
            and type(row.observed_at) is datetime and row.observed_at.tzinfo == timezone.utc
            and start <= row.observed_at <= end, "Stale or unbound log entry")
    return row


class BrioiReceipt:
    """Supply to PilotBilling.from_connections as brioi_read.

    read(request, job, challenge) returns Logs from one fresh, authenticated
    lookup of both sources. The worker verifies terminal state and reservation.
    """
    def __init__(self, read):
        require(callable(read), "A trusted log reader is required")
        self._read = read

    def __call__(self, request, job, challenge):
        try:
            require(type(request) is ledger.Request and request.provider == "brioi", "Expected Budget request")
            pilot_scope.route(request)
            ledger._validate(request)
            ledger._uuid(challenge)
            _job_path(request.provider, job)
            expected = (challenge, request.identity, request.account, request.budget_key_sha,
                        job, request.target[3], "HappyWan | Budget")
            start = datetime.now(timezone.utc)
            logs = self._read(request, job, challenge)
            end = datetime.now(timezone.utc)
            require(type(logs) is Logs and logs.tasks_complete is True and logs.usage_complete is True
                    and end <= start + timedelta(minutes=1), "Incomplete or expired logs")
            task = _entry(logs.tasks, Task, expected, start, end)
            bill = _entry(logs.usage, Usage, expected, start, end)
            require(task.state == bill.state and type(bill.usage_id) is str and 0 < len(bill.usage_id) <= 256
                    and bill.usage_id.isprintable() and bill.usage_id == bill.usage_id.strip(),
                    "Missing or conflicting bill identity")
            require(type(bill.status) is str and bill.status in ("settled", "pending", "held")
                    and type(bill.units_per_usd) is int and bill.units_per_usd == 500_000
                    and all(type(n) is int and 0 <= n <= 10**9 * bill.units_per_usd
                            for n in (bill.charged_units, bill.held_units))
                    and all(type(n) is int and n == 0 for n in (bill.refunded_units, bill.adjustment_count)),
                    "Ambiguous charge")
            if bill.status == "settled" and bill.held_units == 0:
                receipt = dict(status=bill.status, charged_units=bill.charged_units,
                               held_units=bill.held_units, units_per_usd=bill.units_per_usd)
                return Evidence(task.challenge, task.intent, request.provider, task.account, task.task_id,
                                task.model, task.state, min(task.observed_at, bill.observed_at), receipt, task.key_sha)
        except Exception:
            pass
        else:
            raise BillingPending("Budget task charge pending")
        raise ValueError("Budget task charge unverified")
