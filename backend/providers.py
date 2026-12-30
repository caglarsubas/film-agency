"""Offline route adapters. All durations, rates and account aliases are fixtures."""
from dataclasses import dataclass
from decimal import Decimal
import json

from m3 import contract as m


@dataclass(frozen=True)
class Simulation:
    trial: m.Trial
    unit: str
    estimate: Decimal
    reference_kind: str
    quote_version: str = 'fixture-v1'


def _brioi(route):
    if route['mode'] == 'multi_reference':
        return 'images', {'count': 2, 'aspect': '16:9'}, dict(unit='quote', price='0.99')
    if route['pricing'] == 'output_plus_reference':
        return 'video', {'seconds': 2}, dict(unit='second', price='0.01', ref_seconds=2)
    m.require(route['pricing'] == 'seconds_or_tokens', 'Bilinmeyen Brioi tarifesi.')
    return 'text', {}, dict(unit='per_million_tokens', price='10', tokens=1500)


def _loopling(route):
    if route['mode'] == 'text_or_frames':
        return 'frames', {'first': 'frame-a', 'last': 'frame-b'}, dict(unit='second', price='0.01')
    return 'text', {}, dict(unit='second', price='0.01')


def _higgsfield(route):
    return 'text', {}, dict(unit='included', price=None)


_ADAPTERS = {'brioi': _brioi, 'loopling': _loopling, 'higgsfield': _higgsfield}


def _fixture(route):
    expected = m.choose(route['model'], route['height'], route['mode'])
    m.require(route == expected and expected['origin'] == 'M3', 'Rota kullanılamıyor.')
    return _ADAPTERS[route['provider']](route)


# Requested combinations, not a second catalog. No Loopling HappyWan mode is known.
_PILOT = (
    ('higgsfield', 'Seedance 2.5', 480, 'unlimited'),
    ('brioi', 'Kling 4.5', 480, 'multi_reference'),
    ('brioi', 'HappyWan', 480, 'standard'),
    ('loopling', 'Kling 4.5', 480, 'text_or_frames'),
    ('loopling', 'HappyWan', 480, None),
)


def _pilot_item(provider, model, height, mode):
    row = dict(provider=provider, model=model, height=height, mode=mode, model_id=None,
               reference_kind=None, reference_source=None, status='unavailable', allowed=False,
               blockers=['catalog_unverified', 'account_entitlement_unverified'])
    if provider == 'higgsfield':
        row['blockers'].append('unlimited_unverified')
    else:
        row['blockers'].extend(['pricing_unverified', 'spend_not_authorized'])
    candidates = [r for r in m.ROUTES
                  if (r['provider'], r['model'], r['height']) == (provider, model, height)
                  and (mode is None or r['mode'] == mode)]
    if len(candidates) != 1:
        return dict(row, reason='ambiguous_local_route' if candidates else 'no_local_route')
    candidate = candidates[0]
    try:
        route = m.choose(model, height, candidate['mode'])
        m.require(route['provider'] == provider, 'Sağlayıcı uyuşmuyor.')
        kind, _, quote = _fixture(route)
        m.fixture_cost(route, 5, **quote)
    except ValueError:
        return dict(row, reason='unsupported_fixture')
    return dict(row, mode=route['mode'], model_id=route['model_id'], status='offline_fixture',
                reference_kind=kind, reference_source='mock', reason=None)


def pilot_readiness():
    """Inspect mock settings only. No jobs, claims, applications or account reads."""
    m.check_policy(m.POLICY)
    return dict(version=1, view='pilot', allowed=False, network=False,
                max_live_spend_usd=m.POLICY['max_live_spend_usd'], aligned_references_verified=False,
                blockers=['pilot_panel_binding_required', 'live_transport_disabled', 'production_variant_approval_required',
                          'live_status_and_preflight_required', 'generation_not_authorized'],
                items=[_pilot_item(*target) for target in _PILOT])


def simulate(job: m.Job, route: dict, *, seconds: int = 5, prompt: str | None = None,
             aspect: str | None = None, seed: int | None = None) -> Simulation:
    kind, references, quote = _fixture(route)
    provider = route['provider']
    body = {k: route[k] for k in ('provider', 'model', 'model_id', 'height', 'mode')}
    body.update(seconds=seconds, reference_kind=kind, references=references, job_id=job.uid)
    # Keep existing queue request bytes unchanged. Only comparison rehearsals
    # carry a per-variant prompt, aspect and seed in their local fingerprint.
    if prompt is not None:
        m.require(prompt.strip() and aspect, 'Eksik prova ayarı.')
        body.update(prompt=prompt, aspect=aspect, seed=seed)
        if 'aspect' in references:
            references['aspect'] = aspect
    data = json.dumps(body, sort_keys=True, separators=(',', ':')).encode()
    trial = m.simulate(job, route, f'mock.{provider}.video', f'fixture-{provider}', data)
    estimate = m.fixture_cost(route, body['seconds'], **quote)
    return Simulation(trial, quote['unit'], estimate, kind)
