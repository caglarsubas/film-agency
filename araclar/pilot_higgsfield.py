"""Host-only T01 bridge. No default client, credential lookup, retries or persisted handles."""
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import re
from threading import Lock

from araclar.submission_transport import _job_path, _media_target
from backend import draft_pilot, higgsfield_read, pilot_scope, provider_access, provider_http
from backend import submission_queue as ledger
from m3.contract import require


@dataclass(frozen=True)
class Offer:
    quote: ledger.Quote
    handle: str = field(repr=False)

    def payload(self, request):
        ledger.validate_quote(request, self.quote)
        args = {"params": {"ref": self.handle}}
        require(self.quote.reference == sha256(self.handle.encode()).hexdigest()
                and self.quote.dispatch_sha == ledger.digest(args), "Changed T01 dispatch")
        return args


def _model(data, params):
    # Same narrow fields as clients/pilot-reads.mjs. Ignore optional creative controls.
    model = {k: data[k] for k in ("id", "output_type", "supports_unlim", "aspect_ratios")}
    if "durations" in data:
        require(type(data["durations"]) is list and params["duration"] in data["durations"],
                "Unsupported T01 duration")
    if "duration_range" in data:
        bounds = data["duration_range"]
        require(type(bounds["min"]) is type(bounds["max"]) is int
                and bounds["min"] <= params["duration"] <= bounds["max"], "Conflicting duration range")
    fields = {"duration", "resolution", "mode"}
    model["parameters"] = [p for p in data["parameters"] if p["name"] in fields]
    require(not any(p.get("required") == "required" and p["name"] not in fields | params.keys()
                    for p in data["parameters"]) and not any(m.get("required") for m in data.get("medias", []))
            and model["supports_unlim"] is True and higgsfield_read._compatible(model, params),
            "Unsupported Seedance configuration")


def _balance(data, envelope):
    if "free_trial" not in data:
        # A trusted host may supply the filtered reader projection instead.
        return data
    lines = [line for block in envelope["content"] if block["type"] == "text"
             for line in block["text"].splitlines() if line.startswith("Unlimited generations:")]
    require(len(lines) == 1, "Ambiguous Unlimited coverage")
    return dict(unlimited_line=lines[0], **{k: data["free_trial"][k] for k in
                ("unlim_available", "unlim_remaining", "unlim_expires_at")})


def _zero(value):
    return type(value) in (int, float) and value == 0


def _receipt(request, offer, data):
    require(set(data) <= {"results", "references_read"}, "Unexpected generation response")
    if "references_read" in data:
        reference, = data["references_read"]
        params = draft_pilot.request_bytes(request.wire["payload"]["params"])
        require(reference["ref"] == offer.handle and reference["sha256"] == sha256(params).hexdigest()
                and type(reference["chars"]) is int and reference["chars"] == len(params), "Wrong quote reference")
    result = draft_pilot.decode("higgsfield", data)
    require(not result["ambiguous"], "Uncertain job")
    row = data["results"][0]
    require(row.get("job_id", row["id"]) == row["id"] and row.get("success", True) is True
            and row.get("isError", False) is False and row.get("aborted", False) is False
            and not any(k in row for k in ("adjustments", "unlim_choice", "next_step", "error")),
            "Conflicting job")
    if "payment" in row:
        payment = row["payment"]
        require(payment["source"] in ("unlim", "unlimited")
                and (payment["credits"] is None or _zero(payment["credits"])), "Unexpected payment")
    if "charge" in row:
        charge = row["charge"]
        require(charge["outcome"] == "not_charged" and _zero(charge.get("credits", 0)), "Unexpected charge")
    echoed = row["params"]
    expected = request.wire["payload"]["params"]
    require(echoed["prompt"] == request.prompt and all(
            draft_pilot.request_bytes(echoed[k]) == draft_pilot.request_bytes(expected[k])
            for k in expected.keys() & echoed.keys()) and echoed.get("mode", "t2v") == "t2v"
            and not any(echoed.get(k) for k in ("input_images", "reference_images", "medias", "image", "voice")),
            "Changed text-only request")
    if result["status"] == "completed":
        _media_target("higgsfield", row["id"], row["results"]["rawUrl"])


class HiggsfieldWire:
    """One pilot offer on one account-bound, non-retrying call(account, tool, args) client."""

    def __init__(self, account, call):
        require(type(account) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", account)
                and callable(call), "Trusted account client required")
        self._account, self._invoke = account, call
        self._lock = Lock()
        self._started = False
        self._offer = None
        self._job = None

    def _once(self, tool, args):
        wire = draft_pilot.request_bytes(args)
        reply = self._invoke(self._account, tool, args)
        require(wire == draft_pilot.request_bytes(args) and type(reply) is dict
                and len(draft_pilot.request_bytes(reply)) <= provider_http.MAX_BYTES, "Invalid tool exchange")
        data = reply.get("structuredContent", reply)
        for source in (reply, data):
            require(type(source) is dict and source.get("isError", False) is False
                    and source.get("success", True) is True and "error" not in source, "MCP error")
        return _balance(data, reply) if tool == "balance" else data

    def _coverage(self, request):
        pilot_scope.route(request)
        require(request.account == self._account and request.provider == "higgsfield"
                and request.wire == draft_pilot.build_pilot()["variants"][0]["request"], "Wrong T01 account")
        params = request.wire["payload"]["params"]
        _model(self._once("models_get", {"model_id": params["model"]}), params)
        require(higgsfield_read._coverage(self._once("balance", {}), params, provider_access._now())
                == "unlimited_covered", "Unlimited coverage required")

    def prepare(self, request):
        """Read only. The one-minute freshness limit is local, never a provider promise."""
        try:
            with self._lock:
                require(not self._started, "Already quoted")
                self._started = True
            expires = provider_access._now() + timedelta(minutes=1)
            self._coverage(request)
            data = self._once("estimate_video_cost", request.wire["payload"])
            handle = data["quote_ref"]
            require(set(data) == {"quote_ref", "cost"} and set(data["cost"]) == {"credits", "credits_exact"}
                    and all(_zero(n) for n in data["cost"].values()) and type(handle) is str
                    and handle.strip() == handle and handle.isprintable() and handle
                    and not handle.startswith(("sandbox:", "preset:")), "Invalid Unlimited quote")
            quote = ledger.Quote(request.identity, sha256(handle.encode()).hexdigest(), "unlimited",
                                 Decimal(0), Decimal(0), expires, ledger.digest({"params": {"ref": handle}}))
            offer = Offer(quote, handle)
            offer.payload(request)
            with self._lock:
                self._offer = offer
            return offer
        except Exception:
            pass
        raise ValueError("T01 quote unavailable")

    def submit(self, request, offer, *, before_send):
        """Worker only. Consume before I/O, even on denial, timeout or ambiguous acknowledgment."""
        try:
            with self._lock:
                require(offer is not None and self._offer is offer, "Unknown T01 offer")
                self._offer = None
            offer.payload(request)
            self._coverage(request)
            require(before_send() is None, "Missing final check")
            data = self._once("generate_video", offer.payload(request))
            _receipt(request, offer, data)
            self._job = data["results"][0]["id"]
            return data
        except Exception:
            pass
        raise ValueError("T01 dispatch uncertain")

    def call(self, account, tool, args):
        """Transports.poll supplies the single persisted or independently reconciled job ID."""
        try:
            require(account == self._account and tool == "jobs_wait", "Read-only job lookup")
            job = args["jobs"][0]["job_id"]
            _job_path("higgsfield", job)
            expected = dict(jobs=[dict(index=0, job_id=job)], timeout_seconds=0)
            require(self._job in (None, job) and draft_pilot.request_bytes(args) == draft_pilot.request_bytes(expected),
                    "Unexpected job")
            data = self._once("jobs_wait", expected)
            item, = data["jobs"]
            normalized = draft_pilot._wait_response(data, draft_pilot.TARGETS[0][3])
            result = draft_pilot.decode("higgsfield", normalized)
            require(not result["ambiguous"] and result["provider_job"] == job and item.get("type", "video") == "video"
                    and data.get("aborted", False) is False, "Invalid job result")
            completed, failed = result["status"] == "completed", result["status"] == "failed"
            require(data.get("all_terminal", completed or failed) is (completed or failed)
                    and item.get("isError", False) is False and (completed or not item.get("result_url")),
                    "Inconsistent lookup status")
            if "summary" in data:
                summary = dict(total=1, active=int(not (completed or failed)), errors=0,
                               completed=int(completed), failed=int(failed))
                require(draft_pilot.request_bytes(summary) == draft_pilot.request_bytes(data["summary"]),
                        "Inconsistent lookup totals")
            if completed:
                _media_target("higgsfield", job, item["result_url"])
            return data
        except Exception:
            pass
        raise ValueError("T01 lookup uncertain")
