"""Bind a single free Loopling MCP offer to a local request without persisting its handle."""
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256

from araclar import loopling_mcp, pilot_amendment, pilot_approval
from backend import draft_pilot, pilot_snapshot, provider_access, submission_queue as ledger
from m3.contract import require


def pilot_limit(provider):
    """The director's private limit can only reduce dispatch authority."""
    pilot, display = draft_pilot.build_pilot(), pilot_snapshot.report()
    decision = pilot_approval._decision(pilot, display)
    require(decision and provider in ("brioi", "loopling") and pilot_amendment.read(pilot, display),
            "No approved pilot ceiling")
    return ledger.money(Decimal(decision["approved_caps_usd"][provider]))


@dataclass(frozen=True)
class Offer:
    quote: ledger.Quote
    handle: str = field(repr=False)

    def payload(self, request):
        ledger.validate_quote(request, self.quote)
        args = dict(request.wire["payload"], quote=self.handle)
        require(request.loopling_mcp and self.quote.dispatch_sha == ledger.digest(args)
                and self.quote.reference == sha256(self.handle.encode()).hexdigest(),
                "Changed MCP dispatch")
        return args


def prepare(request, client, limit):
    """Only the dedicated-key connection that priced the clip may send it."""
    require(request.loopling_mcp and ledger.pilot_paid(request) and request.wire["operation"] == "clip_make",
            "Wrong pilot")
    pilot = draft_pilot.build_pilot()
    require(request.payload == draft_pilot.request_bytes(pilot["variants"][2]["request"]["payload"]),
            "Wrong clip")
    require(client.verify_quota(request.account, limit) is None, "Loopling quota unavailable")
    info, handle = loopling_mcp._read_quote(lambda name, args: client.call(request.account, name, args),
                                           pilot, provider_access._now)
    require(handle != "observed" and len(handle) <= 200 and handle.isprintable()
            and handle == handle.strip(), "Missing dispatch handle")
    cost = Decimal(info["price_usd"])
    require(0 < cost <= ledger.money(limit), "Clip exceeds the pilot limit")
    binding = ledger.Quote(request.identity, sha256(handle.encode()).hexdigest(), "binding", cost,
                           limit, loopling_mcp._time(info["expires_at"]),
                           ledger.digest(dict(request.wire["payload"], quote=handle)))
    return Offer(binding, handle)
