"""Opt-in pilot risk calculation. Requires the private T02 policy. No network or activation."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from araclar import brioi_policy
from backend import draft_pilot, provider_access, submission_queue as ledger
from m3.contract import require


@dataclass(frozen=True)
class Observation:
    """A trusted host must read this exact key's terms for each new challenge."""
    challenge: str
    intent: str
    key_sha: str = field(repr=False)
    observed_at: datetime
    expires: datetime
    strategy: str
    groups: tuple[str, ...]
    pre_execution_limit: bool
    cap_usd: Decimal
    remaining_usd: Decimal
    unit_usd: Decimal
    multiplier: Decimal
    estimated_usd: Decimal


def inspect(request, read, limit, *, previous=None):
    """Compare the billing group with an independent estimate and reserve the full ceiling."""
    require(callable(read) and request.budget_key_sha is not None and
            request.wire == draft_pilot.build_pilot()["variants"][1]["request"], "Unverified Budget route")
    brioi_policy.check(request, limit)
    challenge = str(uuid4())
    start = datetime.now(timezone.utc).replace(microsecond=0)
    row = read(request, challenge)
    now = datetime.now(timezone.utc)
    require(type(row) is Observation and row.challenge == challenge and row.intent == request.identity
            and row.key_sha == request.budget_key_sha and row.strategy == "custom"
            and row.groups == ("HappyWan | Budget",) and row.pre_execution_limit is True,
            "Wrong Budget evidence")
    require(row.observed_at.tzinfo == row.expires.tzinfo == timezone.utc
            and start <= row.observed_at <= now < row.expires <= row.observed_at + provider_access.LIFETIME,
            "Expired or reused Budget check")
    require(ledger.money(row.cap_usd) == ledger.money(row.remaining_usd) == ledger.money(limit)
            and limit.as_tuple().exponent >= -2, "Full approved quota required")
    # Strict precision keeps multiplication exact for this one five-second take.
    unit, multiplier = ledger.money(row.unit_usd), ledger.money(row.multiplier)
    require(0 < unit <= 100 and 0 < multiplier <= 1 and
            0 < ledger.money(row.estimated_usd) == unit * multiplier * 5 <= limit,
            "Rate or estimate mismatch")
    terms = ledger.digest([request.identity, str(unit.normalize()), str(multiplier.normalize()),
                           str(row.estimated_usd.normalize()), str(limit.normalize())])
    hold = ledger.BudgetHold(request.identity, terms, row.estimated_usd, limit, row.expires)
    if previous is not None:
        ledger.validate_quote(request, previous)
        require(hold.reference == previous.reference and hold.expected_usd == previous.expected_usd
                and hold.usd == previous.usd, "Budget terms changed")
    return hold
