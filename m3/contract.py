"""Pure M3 contract examples. No worker, credentials, I/O to providers or production permission."""
from dataclasses import dataclass, replace
from decimal import Decimal
from hashlib import sha256
from math import ceil, isfinite
from pathlib import Path
from uuid import uuid4
import json
import re

POLICY = json.loads(Path(__file__).with_name("rotalar.json").read_text(encoding="utf-8"))
ROUTES = POLICY["routes"]
ZERO = Decimal("0")

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def check_policy(policy):
    for k in ("production", "network", "auto_fallback", "auto_top_up"):
        require(policy[k] is False, k)
    require(policy["max_live_spend_usd"] == "0", "spending")
    require(type(policy["pilot_slots_per_provider"]) is int and policy["pilot_slots_per_provider"] == 1, "slots")

def choose(model, height, mode):
    check_policy(POLICY)
    items = [r for r in ROUTES if (model, height, mode) == (r["model"],r["height"],r["mode"])]
    require(len(items) == 1, "unknown or ambiguous route")
    return dict(items[0], needs_catalog_check=True, allowed=False)

def amount(value):
    require(isinstance(value, (str,int,Decimal)) and not isinstance(value,bool), "exact values only")
    n = Decimal(value)
    require(n.is_finite() and n>=0, "negative or non-finite value")
    return n

def fixture_cost(route, seconds, *, unit, price, ref_seconds=0, tokens=None):
    """Synthetic numbers only. Return estimated incremental cost, never a spending decision."""
    duration, ref = amount(seconds), amount(ref_seconds)
    require(duration>0, "duration")
    kind = route["pricing"]
    require(not ref or kind=="output_plus_reference", "reference pricing not specified")
    if kind=="subscription":
        require(unit=="included" and price is None and tokens is None, "paid fallback")
        return ZERO
    rate=amount(price)
    require(rate>0,"missing test rate")
    if kind=="route_quote":
        require(unit=="quote" and tokens is None,"route-specific quote required")
        return rate
    if kind=="seconds_or_tokens" and unit=="per_million_tokens":
        require(type(tokens) is int and tokens>0,"missing token count")
        return rate * tokens / 1_000_000
    require(unit=="second" and tokens is None and kind in {"seconds","seconds_or_tokens","output_plus_reference"}, "wrong unit")
    return rate*(duration+ref)

@dataclass(frozen=True)
class Scope:
    project:str
    episode:str
    production:str
    work:str
    attempt:int
    revision:str
    edition:str
    epoch:str
    scene:str
    plan:str
    take:str
    operation:str
    def validate(self):
        require(all(isinstance(v,str) and v.strip() for k,v in vars(self).items() if k!='attempt'),"empty scope")
        require(type(self.attempt) is int and self.attempt>0 and self.operation=="ai_video","scope")
        require(re.fullmatch("[a-f0-9]{64}",self.edition),"edition")

@dataclass(frozen=True)
class Job:
    uid:str
    scope:Scope

def draft(scope):
    scope.validate()
    return Job(str(uuid4()),scope)  # assigned before routing

@dataclass(frozen=True)
class Trial:
    job:Job
    trial_id:str
    provider:str
    model:str
    tool:str
    account_alias:str
    fingerprint:str
    state:str="dry_run"
    provider_job:str|None=None
    @property
    def replay_key(self):
        return self.trial_id if self.provider=="loopling" else None

def simulate(job,route,tool,account_alias,payload_bytes,occupied=0):
    """Stand-in for a typed, non-authorizing call from the existing queue."""
    job.scope.validate()
    require(type(occupied) is int and occupied==0,"provider busy")
    require(route==choose(route['model'],route['height'],route['mode']),"invalid routing")
    require(route["origin"]=="M3","candidate awaiting catalog")
    require(tool and account_alias and isinstance(payload_bytes,bytes) and payload_bytes,"missing operation")
    body=json.loads(payload_bytes)
    for field in ("provider","model","height","mode"):
        require(body[field]==route[field],"request routing mismatch")
    return Trial(job,str(uuid4()),route["provider"],route["model"],tool,account_alias,sha256(payload_bytes).hexdigest())

def compare_binding(left,right):
    # Real status, one-use preflight and its independent request_id must come from the live adapter.
    keys=("job","trial_id","provider","model","tool","account_alias","fingerprint")
    require(all(getattr(left,k)==getattr(right,k) for k in keys),"recheck required")
    return {"scope_matches":True,"allowed":False}

def recovery(saved,requested):
    """Only the latest stored state drives recovery. A caller cannot reset it."""
    compare_binding(saved,requested)
    require(not requested.provider_job or requested.provider_job==saved.provider_job,"provider job changed")
    if saved.state=="uncertain":
        return "RECONCILE_JOB_AND_COST"
    if saved.state in ("sent","running"):
        return "READ_STATUS_ONLY" if saved.provider_job else "RECONCILE_JOB_AND_COST"
    if saved.state=="failed":
        return "RECONCILE_BEFORE_NEW_TRIAL"
    if saved.state=="completed":
        return "VERIFY_LOCAL_RECEIPT"
    return "NO_DISPATCH"

def status_update(previous,external_id,event):
    """A synthetic provider event never creates an actual job."""
    transitions={"dry_run":{"sent","uncertain"},"sent":{"running","failed","completed","uncertain"},
                 "running":{"failed","completed","uncertain"},"uncertain":{"failed","running","completed"}}
    require(event in transitions.get(previous.state,set()),"invalid transition")
    require(external_id or event=="uncertain","missing job reference")
    require(not previous.provider_job or previous.provider_job==external_id,"different provider job")
    return replace(previous,state=event,provider_job=external_id)

def receipt(trial,scope,provider_job,expected_sha,raw,cost):
    require(trial.state=="completed" and trial.provider_job and trial.provider_job==provider_job,"job mismatch")
    require(trial.job.scope==scope,"scope mismatch")
    require(raw and sha256(raw).hexdigest()==expected_sha,"incorrect local bytes")
    return dict(project=scope.project,episode=scope.episode,work=scope.work,attempt=scope.attempt,
                revision=scope.revision,edition=scope.edition,scene=scope.scene,plan=scope.plan,take=scope.take,
                sha=expected_sha,local_job=trial.job.uid,trial=trial.trial_id,provider=trial.provider,model=trial.model,
                provider_job=provider_job,actual_usd=str(amount(cost)),allowed=False,quality="not_reviewed")

def pilot_summary(rows):
    """One provider and route at a time. Count unknown cost separately. Durations in seconds."""
    require(len(rows)>0 and len({(x['provider'],x['route']) for x in rows})==1,'mixed population')
    require(len(set(x['trial_id'] for x in rows))==len(rows),'duplicate trial')
    totals={"n":len(rows)}
    for name in ("completed","failed","timeout","pending"):
        totals[name]=sum(x["status"]==name for x in rows)
    require(sum(totals[n] for n in ("completed","failed","timeout","pending"))==len(rows),'status')
    for field in ("queue","generation"):
        values=sorted(x[field] for x in rows if x["status"]=="completed" and x.get(field) is not None)
        require(all(isfinite(z) and z>=0 for z in values),'duration')
        totals[field]={"n":len(values),**{f"p{p}":values[ceil(p*len(values)/100)-1] if values else None for p in (50,95)}}
    for field in ("estimated_usd","actual_usd"):
        seen=[amount(x[field]) for x in rows if x.get(field) is not None]
        totals[field]={"known_sum":str(sum(seen,ZERO)),"unknown":len(rows)-len(seen)}
    return totals
