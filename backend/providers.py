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


def simulate(job: m.Job, route: dict, *, seconds: int = 5, prompt: str | None = None,
             aspect: str | None = None, seed: int | None = None) -> Simulation:
    expected = m.choose(route['model'], route['height'], route['mode'])
    m.require(route == expected and expected['origin'] == 'M3', 'Rota kullanılamıyor.')
    provider = route['provider']
    kind, references, quote = _ADAPTERS[provider](route)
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
