"""Host-only v3 settlement. No credentials, provider endpoints, DB writes or dispatch."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Context, Decimal, localcontext
from uuid import uuid4

from araclar import loopling_result
from araclar.loopling_wire import LooplingWire
from araclar.pilot_higgsfield import HiggsfieldWire
from araclar.submission_transport import _job_path
from backend import draft_pilot, pilot_scope, submission_queue as ledger
from m3.contract import require


class BillingPending(ValueError):
    """A matching provider record still has an outstanding hold or pending charge."""


@dataclass(frozen=True, repr=False)
class Evidence:
    """One authenticated account's observation of one provider job.

    The trusted reader must resolve the account (and Budget key), verify the
    dispatch-to-job binding, and reject multiple records, conflicting echoes,
    refunds or adjustments before projecting these fields. observed_at is the
    time of this fresh read, not the potentially much older job completion time.
    Never construct evidence from a browser request or a saved pricing report.
    """
    challenge: str
    intent: str
    provider: str
    account: str
    provider_job: str
    model: str
    state: str
    observed_at: datetime
    receipt: dict
    key_sha: str | None = field(default=None, repr=False)


def _fields(row, *names):
    require(type(row) is dict and row.keys() == set(names), "Ambiguous billing record")


def _zero(value):
    return type(value) in (int, float, Decimal) and value == 0


def _unlimited(row):
    _fields(row, "payment", "charge")
    payment, charge = row["payment"], row["charge"]
    _fields(payment, "source", "credits")
    _fields(charge, "outcome", "credits")
    require(payment["source"] in ("unlim", "unlimited")
            and (payment["credits"] is None or _zero(payment["credits"])), "Unexpected funding source")
    if charge["outcome"] in ("pending", "held"):
        raise BillingPending
    require(charge["outcome"] == "not_charged" and _zero(charge["credits"]), "Missing final zero charge")
    return Decimal(0)


def _units(charged, held, rate):
    require(all(type(n) is int and 0 <= n <= 10**9 * rate for n in (charged, held)),
            "Invalid billing units")
    if held:
        raise BillingPending
    # Both denominators terminate exactly. Do not let host precision round away an overrun.
    with localcontext(Context(prec=28)):
        return Decimal(charged) / rate


def _amount(evidence):
    row = evidence.receipt
    if evidence.provider == "higgsfield":
        return _unlimited(row)
    if evidence.provider == "brioi":
        # Host projection of a final per-task bill in Brioi quota units.
        # /api/usage/token/ counters and pre-execution estimates are insufficient.
        _fields(row, "status", "charged_units", "held_units", "units_per_usd")
        require(type(row["units_per_usd"]) is int and row["units_per_usd"] == 500_000
                and row["status"] in ("settled", "pending", "held"), "Unknown Budget bill")
        amount = _units(row["charged_units"], row["held_units"], 500_000)
        if row["status"] != "settled":
            raise BillingPending
        return amount
    require(evidence.provider == "loopling", "Unsupported provider")
    _fields(row, "charged_cents", "held_cents")
    amount = _units(row["charged_cents"], row["held_cents"], 100)
    require(evidence.state != "failed" or amount == 0, "Charged failed clip")
    return amount


def _higgsfield(wire, request, job, final_read, challenge):
    # The bound bridge checks identity, index, summary and media. A terminal
    # jobs_wait without an explicit payment AND charge cannot prove zero cost.
    response = wire.call(request.account, "jobs_wait", dict(jobs=[dict(index=0, job_id=job)], timeout_seconds=0))
    require(response.keys() <= {"jobs", "all_terminal", "summary", "aborted", "isError", "success", "timed_out", "poll_after_seconds"}
            and response.get("timed_out", False) is False,
            "Unexpected billing envelope")
    item, = response["jobs"]
    require(item.keys() <= {"index", "job_id", "model", "status", "result_url", "type", "error",
                            "isError", "payment", "charge", "params", "success", "short_id", "thumbnail_url",
                            "file_name"}
            and item["job_id"] == job and item["model"] == request.target[3] and item.get("success", True) is True,
            "Unexpected job record")
    params = item.get("params", {})
    expected = request.wire["payload"]["params"]
    require(type(params) is dict and params.keys() <= expected.keys() and all(
        type(v) is type(expected[k]) and v == expected[k] for k, v in params.items()), "Changed job parameters")
    state = draft_pilot.decode("higgsfield", draft_pilot._wait_response(response, item["model"]))["status"]
    if "payment" not in item and "charge" not in item and final_read is not None:
        # The compact polling response need not contain billing. The host may supply
        # an independent, authenticated final receipt for this exact job.
        proof = final_read(request, job, challenge)
        require(type(proof) is Evidence and proof.state == state, "Different final state")
        return proof
    return state, dict(payment=item["payment"], charge=item["charge"])


def _loopling(wire, request, job, ceiling):
    row = wire.call(request.account, "clip_get", dict(id=job, wait_s=0))
    require(row.keys() <= {"id", "job_id", "task_id", "status", "charged_cents", "held_cents", "price_cents",
                           "price", "request", "params", "priced_as", "video_url", "video_expires_at",
                           "duration_s", "duration", "model", "model_id", "provider", "prompt", "resolution",
                           "aspect_ratio", "generate_audio", "success", "isError", "error", "result_expired"},
            "Unexpected clip record")
    with localcontext(Context(prec=28)):
        _, state, _, amount = loopling_result.parse(row, job, ceiling, request.prompt)
    if amount is None:
        raise BillingPending
    # The existing terminal clip_get contract allows omission of held_cents
    # only after validating the final charged_cents and rejecting active holds.
    return state, dict(charged_cents=row["charged_cents"], held_cents=row.get("held_cents", 0))


def _unavailable(*_):
    raise ValueError("No per-job billing source")


class PilotBilling:
    """Worker settlement callback backed solely by an injected per-job reader.

    read(request, provider_job, challenge) must return a fresh Evidence or fail.
    A worker with the terminal queue row can also check state and ceiling here.
    The worker always rechecks the bound job, intent and ceiling before saving.
    """

    def __init__(self, read):
        require(callable(read), "An authenticated billing reader is required")
        self._read = read
        self._hf = self._ll = self._hf_read = self._budget_transport = None

    @classmethod
    def from_connections(cls, *, higgsfield, loopling, brioi_read=None, higgsfield_read=None,
                         brioi_transport=None):
        """Reuse the exact worker wires. Call only with a locked trial's job, state and ceiling.

        Brioi needs an independently authenticated Evidence reader until a verified
        task-level receipt is available. Missing evidence leaves the full hold in place.
        """
        require(isinstance(higgsfield, HiggsfieldWire) and isinstance(loopling, LooplingWire),
                "Expected account-bound worker connections")
        client = cls(_unavailable if brioi_read is None else brioi_read)
        require(higgsfield_read is None or callable(higgsfield_read), "Invalid final receipt reader")
        if brioi_transport is not None:
            from araclar.submission_transport import Transports
            require(isinstance(brioi_transport, Transports), "Expected the worker Budget connection")
            client._budget_transport = brioi_transport
        client._hf, client._ll, client._hf_read = higgsfield, loopling, higgsfield_read
        return client

    def _observe(self, request, job, challenge, ceiling):
        if self._hf is None or request.provider == "brioi":
            return self._read(request, job, challenge)
        if request.provider == "higgsfield":
            result = _higgsfield(self._hf, request, job, self._hf_read, challenge)
            if type(result) is Evidence:
                return result
            state, receipt = result
        else:
            state, receipt = _loopling(self._ll, request, job, ceiling)
        return Evidence(challenge, request.identity, request.provider, request.account, job,
                        request.target[3], state, datetime.now(timezone.utc), receipt)

    def __call__(self, request, provider_job, *, state=None, ceiling=None):
        pending = False
        try:
            require(type(request) is ledger.Request, "Expected a v3 request")
            pilot_scope.route(request)
            ledger._validate(request)
            if request.loopling_mcp:
                loopling_result.job_id(provider_job)
            else:
                _job_path(request.provider, provider_job)
            if self._hf is not None:
                require(state is not None and ceiling is not None, "Terminal trial required")
            require(state is None or state in ("completed", "failed"), "Nonterminal trial")
            if ceiling is not None:
                require((ledger.money(ceiling) == 0) == (request.provider == "higgsfield"), "Invalid hold")
            challenge = str(uuid4())
            intent = request.identity
            start = datetime.now(timezone.utc)
            row = self._observe(request, provider_job, challenge, ceiling)
            now = datetime.now(timezone.utc)
            require(type(row) is Evidence and type(row.observed_at) is datetime
                    and row.observed_at.tzinfo == timezone.utc
                    and start <= row.observed_at <= now <= start + timedelta(minutes=1),
                    "Stale observation")
            expected = (challenge, intent, request.provider, request.account, provider_job, request.target[3])
            actual = (row.challenge, row.intent, row.provider, row.account, row.provider_job, row.model)
            require(all(type(s) is str for s in actual) and actual == expected
                    and type(row.key_sha) is type(request.budget_key_sha) and row.key_sha == request.budget_key_sha
                    and type(row.state) is str and row.state in ("completed", "failed")
                    and (state is None or row.state == state), "Wrong billing record")
            amount = ledger.money(_amount(row))
            require(ceiling is None or amount <= ceiling, "Over reservation")
            if request.provider == "brioi" and self._budget_transport is not None:
                from araclar.brioi_console import corroborate
                corroborate(self._budget_transport, request, provider_job, state, ceiling, amount)
                require(start <= datetime.now(timezone.utc) <= start + timedelta(minutes=1),
                        "Expired Budget confirmation")
            return ledger.Settlement(intent, provider_job, amount)
        except BillingPending:
            pending = True
        except Exception:
            pass
        # No provider payloads, IDs, account details or chained errors leave the boundary.
        if pending:
            raise BillingPending("Pilot charge pending")
        raise ValueError("Pilot charge unverified")
