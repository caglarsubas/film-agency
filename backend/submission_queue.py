"""Host worker ledger. No transport, credentials or approval endpoint in Studio."""
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import re
from uuid import UUID, uuid4

from backend import db, draft_pilot, pilot_scope, queue_service as queue
from m3 import contract as m


def digest(value):
    return sha256(draft_pilot.request_bytes(value)).hexdigest()


def _uuid(value):
    m.require(type(value) is str and str(UUID(value)) == value and UUID(value).version == 4, "Expected new UUID")


@dataclass(frozen=True)
class Request:
    scope: m.Scope
    remote_work: str
    job: str
    request_id: str
    provider: str
    account: str
    prompt: str = field(repr=False)
    parent: str | None = None
    loopling_mcp: bool = False
    budget_key_sha: str | None = field(default=None, repr=False)

    @property
    def target(self):
        m.require(self.provider in {v[0] for v in draft_pilot.TARGETS}, "Unknown provider")
        return next(v for v in draft_pilot.TARGETS if v[0] == self.provider)

    @property
    def wire(self):
        provider, model, mode, code, _ = self.target
        route = m.choose(model, 480, mode)
        m.require(route["provider"] == provider and route["origin"] == "M3"
                  and route["model_id"] == (None if provider == "higgsfield" else code), "Changed route")
        wire = draft_pilot.text_request(dict(provider=provider, model=model, mode=mode, height=480),
                                        code, self.prompt)
        m.require(type(self.loopling_mcp) is bool, "Invalid transport")
        if (pilot_scope.selected(self.scope) or self.loopling_mcp or self.budget_key_sha is not None
                or self.account in ("brioi-budget-pilot", "loopling-pilot")):
            pilot_scope.route(self)
        if self.loopling_mcp:
            # The quote handle only exists in the host while authorizing one dispatch.
            return dict(transport="mcp", operation="clip_make", payload=wire["payload"])
        return wire

    @property
    def payload(self):
        return draft_pilot.request_bytes(self.wire["payload"])

    @property
    def fingerprint(self):
        return sha256(self.payload).hexdigest()

    @property
    def identity(self):
        intent = dict(scope=asdict(self.scope), remote=self.remote_work, job=self.job,
                      request=self.request_id, provider=self.provider, account=self.account,
                      parent=self.parent, wire=self.wire)
        if self.budget_key_sha is not None:
            intent.update(pricing="hard_quota", key_sha=self.budget_key_sha)
        return digest(intent)


@dataclass(frozen=True)
class Quote:
    """A binding per-operation quote from the host, never a displayed rate or a forecast."""
    intent: str
    reference: str = field(repr=False)
    kind: str
    usd: Decimal
    available_usd: Decimal
    expires: datetime
    dispatch_sha: str | None = None

    @property
    def identity(self):
        parts = [self.intent, self.reference, self.kind, str(self.usd), self.expires.isoformat()]
        return digest(parts if self.dispatch_sha is None else parts + [self.dispatch_sha])


@dataclass(frozen=True)
class Grant:
    """One human decision covering exactly this request and quote, including a free request."""
    decision_id: str
    quote: str
    ceiling_usd: Decimal
    expires: datetime


@dataclass(frozen=True)
class BudgetHold:
    """Reserve the entire approved key quota. The estimated live rate is evidence only."""
    intent: str
    reference: str = field(repr=False)
    expected_usd: Decimal
    usd: Decimal
    expires: datetime
    dispatch_sha: None = field(default=None, init=False)

    @property
    def identity(self):
        return digest(["hard_quota", self.intent, self.reference, str(self.expected_usd),
                       str(self.usd), self.expires.isoformat()])


@dataclass(frozen=True)
class BudgetGrant(Grant):
    """Only an explicit final decision accepting live pricing up to the full quota."""
    accept_live_rate: bool
    expected_usd: Decimal


@dataclass(frozen=True)
class Settlement:
    intent: str
    provider_job: str
    actual_usd: Decimal


def money(n):
    m.require(type(n) is Decimal and n.is_finite() and 0 <= n <= 10**9
              and n.as_tuple().exponent >= -12, "Invalid USD amount")
    return n


def pilot_paid(request):
    return pilot_scope.selected(request.scope) and request.provider in ("loopling", "brioi")


def quoted_mcp(request):
    return request.loopling_mcp or (request.provider == "higgsfield" and pilot_scope.selected(request.scope))


def _bound_intent(request, fingerprint):
    # The intent covers the complete settings and the exact one-use MCP dispatch.
    return digest([request.identity, fingerprint]) if quoted_mcp(request) else request.identity


def validate_quote(request, quote):
    if request.budget_key_sha is not None:
        m.require(type(quote) is BudgetHold and quote.intent == request.identity
                  and type(quote.reference) is str and re.fullmatch("[a-f0-9]{64}", quote.reference)
                  and 0 < money(quote.expected_usd) <= money(quote.usd), "Invalid Budget reservation")
        _fresh(quote.expires)
        return
    m.require(isinstance(quote, Quote) and quote.intent == request.identity
              and type(quote.reference) is str and 0 < len(quote.reference.strip()) <= 256,
              "No current quote for this request")
    m.require(money(quote.usd) <= money(quote.available_usd), "Insufficient verified limit")
    if quoted_mcp(request):
        m.require(type(quote.dispatch_sha) is str and re.fullmatch("[a-f0-9]{64}", quote.dispatch_sha)
                  and re.fullmatch("[a-f0-9]{64}", quote.reference), "Missing clip quote binding")
    else:
        m.require(quote.dispatch_sha is None, "MCP offer cannot authorize this route")
    if request.provider == "higgsfield":
        m.require(quote.kind == "unlimited" and quote.usd == 0, "Unlimited coverage required")
    else:
        m.require(quote.kind == "binding" and quote.usd > 0, "Binding transaction quote required")
    _fresh(quote.expires)


def _fresh(expires):
    m.require(type(expires) is datetime and expires.tzinfo is not None
              and expires > datetime.now(timezone.utc), "Expired or missing authorization")


def verify(request, quote, grant):
    validate_quote(request, quote)
    m.require(isinstance(grant, Grant) and grant.quote == quote.identity
              and money(grant.ceiling_usd) >= quote.usd, "Director decision missing or mismatched")
    if request.budget_key_sha is not None:
        m.require(type(grant) is BudgetGrant and grant.accept_live_rate is True
                  and money(grant.expected_usd) == quote.expected_usd and grant.ceiling_usd == quote.usd,
                  "Explicit approval of live pricing and full ceiling required")
    else:
        m.require(type(grant) is Grant, "Unexpected live-rate grant")
    if request.provider == "higgsfield" and pilot_scope.selected(request.scope):
        m.require(grant.ceiling_usd == 0, "Zero-credit pilot only")
    _uuid(grant.decision_id)
    _fresh(grant.expires)


def _binding(conn, scope):
    queue._validate(conn, scope)
    row = conn.execute("""SELECT p.remote_work, a.result, a.active FROM panel_mapping p
        JOIN applications a USING (project_id, work_id)
        WHERE p.project_id=%s AND p.work_id=%s AND a.attempt=%s FOR SHARE""",
                       (scope.project, scope.work, scope.attempt)).fetchone()
    m.require(row and row["result"] == "GEÇER" and scope.edition == db.EDITION, "Current application required")
    if pilot_scope.selected(scope):
        pilot_scope.application(scope, row["remote_work"], row["active"])
    return row["remote_work"]


def _validate(request):
    _uuid(request.request_id)
    m.require(type(request.account) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", request.account),
              "Expected a non-secret account alias")
    m.require(type(request.prompt) is str and 0 < len(request.prompt.strip()) <= 8000
              and "\x00" not in request.prompt, "Expected text prompt")
    for value in (request.scope.project, request.scope.plan, request.scope.take):
        m.require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,59}", value), "Invalid shot identifier")
    if request.parent is not None:
        _uuid(request.parent)
    request.wire  # recheck the fixed, text-only route


def _lineage(conn, request):
    if request.parent is None:
        return
    parent = conn.execute(queue._JOIN + """ WHERE t.trial_id=%s AND t.intent_sha IS NOT NULL
                          FOR SHARE OF t""", (request.parent,)).fetchone()
    m.require(parent and parent["state"] == "completed" and parent["actual_usd"] is not None
              and parent["proposal_sha"] == sha256(request.prompt.encode()).hexdigest()
              and parent["account_alias"] == request.account and parent["provider"] == request.provider
              and parent["tool"] == request.wire["operation"]
              and parent["take"] != request.scope.take
              and replace(queue._scope(parent), take=request.scope.take) == request.scope,
              "Changed proposal, provider or shot")


def prepare(scope, provider, account, prompt, *, request_id, parent=None, loopling_mcp=False,
            budget_key_sha=None):
    """Allocate the queue job before routing, without acquiring permission or reserving a slot."""
    with db.connect() as conn:
        remote = _binding(conn, scope)
        job = queue._job(conn, scope)
        request = Request(scope, remote, job.uid, request_id, provider, account, prompt, parent, loopling_mcp,
                          budget_key_sha)
        _validate(request)
        _lineage(conn, request)
        return request


def locked(conn, request):
    row = conn.execute(queue._JOIN + """ WHERE t.request_id=%s AND t.intent_sha IS NOT NULL
                       FOR UPDATE OF t""", (request.request_id,)).fetchone()
    if row is not None:
        m.require(queue._scope(row) == request.scope and row["job_id"] == request.job
                  and row["intent_sha"] == _bound_intent(request, row["fingerprint"])
                  and (quoted_mcp(request) or row["fingerprint"] == request.fingerprint)
                  and row["provider"] == request.provider and row["account_alias"] == request.account
                  and row["model_id"] == request.target[3] and row["tool"] == request.wire["operation"]
                  and row["correction_of"] == request.parent, "Stored request changed")
    return row


def lock_shot(conn, scope):
    # Serialize new claims, the dispatch boundary and uncertain/terminal transitions.
    shot = digest([scope.project, scope.work, scope.attempt, scope.plan])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (shot,))


def guard(conn, request, *, reserved=None):
    scope = request.scope
    lock_shot(conn, scope)
    if pilot_scope.selected(scope):
        # The pilot permits one request per take, even after a failure or a refund.
        prior = conn.execute("""SELECT 1 FROM queue_trials WHERE job_id=%s AND intent_sha IS NOT NULL
                                AND trial_id IS DISTINCT FROM %s LIMIT 1""", (request.job, reserved)).fetchone()
        m.require(not prior, "Pilot take already used")
    conflict = conn.execute(queue._JOIN + """
        WHERE (t.job_id=%s AND t.intent_sha IS NULL)
           OR (j.project_id=%s AND j.work_id=%s AND j.attempt=%s AND j.plan=%s
               AND t.intent_sha IS NOT NULL AND t.trial_id IS DISTINCT FROM %s AND
                  (t.state IN ('claimed','uncertain') OR
                   (t.state IN ('failed','completed') AND t.actual_usd IS NULL)))
        LIMIT 1""", (request.job, scope.project, scope.work, scope.attempt, scope.plan, reserved)).fetchone()
    m.require(not conflict, "Separate fixture jobs and reconcile unresolved submissions first")


def check_new_pilot(request):
    """Reject stale or substituted requests before reading a key or obtaining a quote."""
    _validate(request)
    if not pilot_scope.selected(request.scope):
        return False
    with db.connect() as conn:
        job = conn.execute("SELECT * FROM queue_jobs WHERE job_id=%s FOR SHARE", (request.job,)).fetchone()
        m.require(job and queue._scope(job) == request.scope
                  and _binding(conn, request.scope) == request.remote_work, "Pilot mapping changed")
        guard(conn, request)
    return True


def _budget(conn, request, quote, grant, ceiling, reserved=None):
    if not pilot_paid(request):
        return
    # This pilot has one aggregate allowance per provider, across accounts,
    # takes, epochs, attempts and transports. Include all unresolved holds.
    s = request.scope
    key = digest([s.project, s.work, s.plan, request.provider])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,2))", (key,))
    spent = conn.execute("""SELECT COALESCE(sum(COALESCE(t.actual_usd,t.estimate)),0) AS usd,
                               count(*) AS previous,
                               bool_or(t.account_alias='brioi-budget-pilot') AS budget_used,
                               bool_or(t.tool='clip_make' AND t.fingerprint=%s) AS replay
        FROM queue_trials t JOIN queue_jobs j USING(job_id)
        WHERE j.project_id=%s AND j.work_id=%s AND j.plan=%s AND t.provider=%s
          AND t.intent_sha IS NOT NULL AND t.trial_id IS DISTINCT FROM %s""",
                         (quote.dispatch_sha, s.project, s.work, s.plan, request.provider, reserved)).fetchone()
    m.require(callable(ceiling) and not spent["replay"], "Missing limit or reused clip quote")
    limit = money(ceiling(request.provider))
    # A refund does not approve another take under this single-use policy.
    m.require(not spent["budget_used"] and (request.budget_key_sha is None or
              (not spent["previous"] and quote.usd == limit)), "Budget pilot already used or limit changed")
    m.require(0 < quote.usd <= grant.ceiling_usd <= limit and spent["usd"] + quote.usd <= limit,
              "Pilot spending limit exceeded")


def before_send(conn, request, trial, quote, grant, *, ceiling=None):
    """Re-check the committed reservation after transport setup. Hold through the single send."""
    m.require(not conn.autocommit and _binding(conn, request.scope) == request.remote_work,
              "Panel mapping changed")
    guard(conn, request, reserved=trial)
    row = locked(conn, request)
    m.require(row and row["trial_id"] == trial and row["state"] == "claimed"
              and str(row["director_request"]) == grant.decision_id
              and row["quote_version"] == quote.identity and row["estimate"] == quote.usd
              and row["fingerprint"] == (quote.dispatch_sha or request.fingerprint),
              "Reservation changed")
    _budget(conn, request, quote, grant, ceiling, trial)
    verify(request, quote, grant)


def claim(request, quote, grant, gate, *, ceiling=None):
    """Commit a one-use reservation before the first byte leaves for a provider."""
    _validate(request)
    verify(request, quote, grant)
    trial, preflight = str(uuid4()), str(uuid4())
    scope = request.scope
    with db.connect() as conn:
        m.require(_binding(conn, scope) == request.remote_work and queue._job(conn, scope).uid == request.job,
                  "Panel mapping or job changed")
        m.require(not scope.epoch.startswith("demo-"), "Rehearsal decision cannot authorize a submission")
        _lineage(conn, request)
        guard(conn, request)
        _budget(conn, request, quote, grant, ceiling)
        fingerprint = quote.dispatch_sha or request.fingerprint
        provider, model, mode, model_id, _ = request.target
        tool = request.wire["operation"]
        queue._update(conn, """
            INSERT INTO queue_trials(trial_id,job_id,request_id,provider,model,model_id,mode,
                height,reference_kind,unit,quote_version,estimate,tool,account_alias,fingerprint,
                state,claimed_at,preflight_id,intent_sha,director_request,correction_of)
            VALUES (%s,%s,%s,%s,%s,%s,%s,480,'text','USD',%s,%s,%s,%s,%s,
                    'claimed',clock_timestamp(),%s,%s,%s,%s)""",
            (trial, request.job, request.request_id, provider, model, model_id, mode,
             quote.identity, quote.usd, tool, request.account, fingerprint,
             preflight, _bound_intent(request, fingerprint), grant.decision_id, request.parent))
        verify(request, quote, grant)
        active = conn.execute("""SELECT cardinality(active) AS n FROM applications
            WHERE project_id=%s AND work_id=%s AND attempt=%s""",
            (scope.project, scope.work, scope.attempt)).fetchone()["n"]
        result = gate.check(replace(scope, work=request.remote_work), tool, fingerprint,
                            preflight, active_count=active)
        m.require(result is None, "Invalid preflight response")
        verify(request, quote, grant)
    return trial


def snapshot(row):
    state = row["state"]
    cost = row["actual_usd"]
    if state in ("claimed", "uncertain") or (state in ("completed", "failed") and cost is None):
        action = "reconcile"
    elif state in ("sent", "running"):
        action = "poll"
    elif state == "completed":
        action = "review"
    else:
        action = "stop"
    return dict(trial_id=row["trial_id"], state=state, action=action, actual_usd=None if cost is None else str(cost),
                allowed=False, requires_director=True, auto_retry=False)
