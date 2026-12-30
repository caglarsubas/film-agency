"""Three independent request drafts. No client, credentials, submission or media."""
from hashlib import sha256
import json
import re

from backend import draft_wire
from m3 import contract as m


# Synthetic brief for the existing pier fixture. A single visible action lets
# reviewers distinguish camera drift, identity swaps and loss of contact.
PROMPT = ("One continuous locked wide shot on a ferry pier in daylight. A lone adult in a "
          "blue coat stands behind a yellow line, both shoes visible and still. The passenger "
          "raises a red ticket with the right hand, then lowers it. A white ferry moves "
          "steadily from left to right behind the passenger. No cuts, text or logos.")
TARGETS = (
    ("higgsfield", "Seedance 2.5", "unlimited", "seedance_2_5", "subscription"),
    ("brioi", "HappyWan", "standard", "happywan", "output_plus_reference"),
    ("loopling", "Kling 4.5", "text_or_frames", "kling-4.5", "seconds"),
)


def request_bytes(request: dict) -> bytes:
    """Canonical UTF-8 bytes of the rehearsal envelope, never a live preflight digest."""
    return json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _digest(request):
    return sha256(request_bytes(request)).hexdigest()


def _higgsfield(model, prompt, seconds):
    # Previously observed MCP model alias. Revalidate text mode and the exact
    # Unlimited entitlement before any future production integration.
    params = dict(model=model, prompt=prompt, aspect_ratio="16:9", duration=seconds, count=1,
                  resolution="480p", use_unlim=True, use_credits=False, continue_usage_limit=False)
    return dict(transport="mcp", operation="generate_video", payload=dict(params=params))


def decode(provider: str, response: dict) -> dict:
    """Normalize one synthetic response. A completed event still requires local QC."""
    if provider != "higgsfield":
        return draft_wire.decode(provider, response)
    result = dict(provider_job=None, status="uncertain", ambiguous=True, auto_retry=False)
    if type(response) is not dict:
        return result
    results = response.get("results")
    if type(results) is not list or len(results) != 1 or type(results[0]) is not dict:
        return result
    row = results[0]
    job = row.get("id")
    if (type(job) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", job)
            or row.get("type") != "video" or row.get("model") != TARGETS[0][3]):
        return result
    result["provider_job"] = job
    if any(response.get(key) for key in ("adjustments", "error", "unlim_choice", "next_step")):
        return result
    status = row.get("status")
    if type(status) is not str:
        return result
    event = {"pending": "sent", "waiting": "sent", "queued": "sent", "in_progress": "running",
             "failed": "failed", "canceled": "failed", "completed": "completed"}.get(status)
    if event == "completed":
        output = row.get("results")
        url = output.get("rawUrl") if type(output) is dict else None
        if type(url) is not str or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/\S+", url):
            return result
    if not event:
        return result
    return dict(result, status=event, ambiguous=False)


def build_pilot() -> dict:
    m.check_policy(m.POLICY)
    pilot = dict(view="draft", version=1, synthetic=True, allowed=False, network=False,
                 max_live_spend_usd="0", auto_fallback=False, auto_retry=False,
                 reference_kind="text", prompt=PROMPT, seconds=5, aspect="16:9", height=480,
                 variants=[], live_estimate_usd=None, submissions=0,
                 blockers=["pilot_panel_binding_required", "live_status_and_preflight_required",
                           "live_transport_disabled", "generation_not_authorized"])
    for take, (provider, model, mode, model_id, pricing) in enumerate(TARGETS, 1):
        route = m.choose(model, pilot["height"], mode)
        higgs = provider == "higgsfield"
        m.require(route["provider"] == provider and route["origin"] == "M3"
                  and route["pricing"] == pricing and type(route["height"]) is int
                  and route["model_id"] == (None if higgs else model_id), "Pilot rotası değişti.")
        wire = (_higgsfield(model_id, PROMPT, pilot["seconds"]) if higgs
                else draft_wire.encode(provider, PROMPT, pilot["seconds"]))
        payload = wire["payload"]
        body = dict(model=model_id, prompt=PROMPT, duration=5, resolution="480p", aspect_ratio="16:9")
        if higgs:
            body = dict(params=dict(body, count=1, use_unlim=True, use_credits=False, continue_usage_limit=False))
        operation = {"higgsfield": "generate_video", "brioi": "POST /v1/videos",
                     "loopling": "POST /v1/video/generations"}[provider]
        expected = dict(transport="mcp" if higgs else "rest", operation=operation, payload=body)
        m.require(request_bytes(wire) == request_bytes(expected), "Pilot girdileri eşleşmiyor.")
        selection = {k: route[k] for k in ("provider", "model", "mode", "height")}
        request = dict(**selection, **wire)
        unit, rate = ("included", None) if higgs else ("second", "0.01")
        estimate = m.fixture_cost(route, pilot["seconds"], unit=unit, price=rate)
        pilot["variants"].append(dict(
            **selection, take=take, model_id=model_id, model_id_source="historical" if higgs else "local",
            request=request, request_sha256=_digest(request), payload_sha256=_digest(payload),
            allowed=False, estimate=str(estimate), unit=unit, quote_version="fixture-text-v1",
            live_estimate_usd=None, max_parallel=1, reference_kind="text",
            blockers=["catalog_unverified", "account_entitlement_unverified",
                      "unlimited_unverified" if higgs else "pricing_unverified",
                      "spend_not_authorized"]))
    return dict(pilot, pilot_id=_digest(pilot))


def _variant(trial: m.Trial) -> dict:
    pilot = build_pilot()
    trial.job.scope.validate()
    scope = trial.job.scope
    m.require((scope.project, scope.episode, scope.work, scope.scene, scope.attempt, scope.plan,
               scope.revision, scope.epoch) ==
              ("D01", "E01", "D01-S04", "S04", 2, "PILOT480", "v2", "demo-D01-S04-2"),
              "Deneme sentetik pilot kapsamı dışında.")
    variants = [v for v in pilot["variants"] if v["provider"] == trial.provider]
    m.require(len(variants) == 1 and trial.trial_id and trial.job.uid, "Pilot denemesi bulunamadı.")
    v = variants[0]
    m.require(trial.fingerprint == v["request_sha256"] and trial.model == v["model"]
              and trial.account_alias == f"fixture-{trial.provider}"
              and trial.tool == f"mock.{trial.provider}.video"
              and trial.job.scope.take == f"T{v['take']:02d}", "Pilot denemesi değişti.")
    return v


def preview(trial: m.Trial) -> dict:
    """Prepare one inert transport envelope for an already assigned fixture trial."""
    variant = _variant(trial)
    m.require(trial.state == "dry_run" and trial.provider_job is None, "Yeniden gönderim kapalı.")
    request = variant["request"]
    headers = {"Idempotency-Key": trial.replay_key} if trial.provider == "loopling" else {}
    return dict(transport=request["transport"], operation=request["operation"], headers=headers,
                payload=request["payload"], payload_sha256=variant["payload_sha256"],
                allowed=False, network=False)


def observe(trial: m.Trial, response: dict) -> m.Trial:
    """Apply a fixture response without resubmission, charge inference or downloading media."""
    _variant(trial)
    event = decode(trial.provider, response)
    job = event["provider_job"]
    if event["ambiguous"] and trial.state == "uncertain" and not job:
        return trial
    return m.status_update(trial, job or trial.provider_job, event["status"])
