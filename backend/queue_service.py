"""One PostgreSQL queue. Only simulate_route and list_trials serve the UI.

claim and record_event exercise synthetic worker lifecycles. A worker commits
the claim before any simulated response, then opens a new transaction. There
is no transport, credential, dispatch or permission path in this module.
"""
from dataclasses import replace
from decimal import Decimal, InvalidOperation

from psycopg.errors import UniqueViolation

from backend import providers
from m3 import contract as m


def _validate(conn, scope: m.Scope, *, current=True):
    m.require(not conn.autocommit, 'Kuyruk için veritabanı işlemi gerekli.')
    scope.validate()
    row = conn.execute("""
        SELECT w.current_attempt, p.name, w.episode_id, w.scene, a.revision, a.edition, a.epoch
        FROM applications a JOIN works w USING (project_id, work_id)
        JOIN projects p USING (project_id)
        WHERE a.project_id=%s AND a.work_id=%s AND a.attempt=%s FOR SHARE
        """, (scope.project, scope.work, scope.attempt)).fetchone()
    m.require(row and (not current or row['current_attempt'] == scope.attempt)
              and row['name'] == scope.production and row['episode_id'] == scope.episode
              and row['scene'] == scope.scene and row['revision'] == scope.revision
              and row['edition'] == scope.edition and row['epoch'] == scope.epoch,
              'Başvuru kapsamı veya sürümü geçersiz.')


def _job(conn, scope: m.Scope) -> m.Job:
    job = m.draft(scope)
    conn.execute("""
        INSERT INTO queue_jobs (job_id, project_id, work_id, attempt, episode_id, production,
            scene, revision, edition, epoch, plan, take, operation)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (project_id, work_id, attempt, plan, take, operation) DO NOTHING
        """, (job.uid, scope.project, scope.work, scope.attempt, scope.episode, scope.production,
              scope.scene, scope.revision, scope.edition, scope.epoch, scope.plan, scope.take,
              scope.operation))
    row = conn.execute("""
        SELECT * FROM queue_jobs WHERE project_id=%s AND work_id=%s AND attempt=%s
            AND plan=%s AND take=%s AND operation=%s FOR UPDATE
        """, (scope.project, scope.work, scope.attempt, scope.plan, scope.take, scope.operation)).fetchone()
    m.require(_scope(row) == scope, 'İş kapsamı değişti.')
    return m.Job(row['job_id'], scope)


def _scope(row):
    return m.Scope(row['project_id'], row['episode_id'], row['production'], row['work_id'],
                   row['attempt'], row['revision'], row['edition'], row['epoch'], row['scene'],
                   row['plan'], row['take'], row['operation'])


_JOIN = 'SELECT j.*, t.* FROM queue_jobs j JOIN queue_trials t USING (job_id)'


def _public(row):
    result = {k: row[k] for k in ('job_id', 'trial_id', 'provider', 'model', 'model_id',
              'height', 'mode', 'reference_kind', 'state', 'replay_key', 'unit',
              'quote_version', 'plan', 'take')}
    cost = row['actual_usd']
    return dict(result, estimate=str(row['estimate']), actual_usd=None if cost is None else str(cost),
                created_at=row['created_at'].isoformat(), simulated=True, allowed=False)


def list_trials(conn, scope: m.Scope) -> list[dict]:
    _validate(conn, scope, current=False)
    rows = conn.execute(_JOIN + """
        WHERE t.intent_sha IS NULL AND j.project_id=%s AND j.work_id=%s AND j.attempt=%s AND j.revision=%s
          AND j.edition=%s AND j.epoch=%s AND j.episode_id=%s AND j.scene=%s
          AND j.production=%s ORDER BY t.created_at DESC, t.trial_id
        """, (scope.project, scope.work, scope.attempt, scope.revision, scope.edition,
              scope.epoch, scope.episode, scope.scene, scope.production))
    return [_public(row) for row in rows]


def simulate_route(conn, scope: m.Scope, route: dict, request_id: str) -> dict:
    """Store a dry run. Replaying its ID can only retrieve the identical request."""
    _validate(conn, scope)
    # Roll back an orphan job even if the caller catches an invalid route or replay.
    with conn.transaction():
        job = _job(conn, scope)
        return _store(conn, job, route, request_id, providers.simulate(job, route))


def _store(conn, job, route, request_id, fixture, *, pilot_comparison_id=None):
    m.require(isinstance(request_id, str) and request_id.strip() and len(request_id) <= 128,
              'İstek kimliği.')
    t = fixture.trial
    # _job holds FOR UPDATE on this job until all variant rows are committed.
    mixed = conn.execute("""SELECT 1 FROM queue_trials WHERE job_id=%s
                            AND (intent_sha IS NOT NULL OR pilot_comparison_id IS DISTINCT FROM %s::uuid) LIMIT 1""",
                         (job.uid, pilot_comparison_id)).fetchone()
    m.require(not mixed and t.job == job, 'Pilot ve olağan denemeler ayrı iş gerektirir.')
    conn.execute("""
        INSERT INTO queue_trials (trial_id, job_id, request_id, provider, model, model_id,
            mode, height, reference_kind, unit, quote_version, estimate, tool, account_alias,
            fingerprint, pilot_comparison_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (request_id) DO NOTHING
        """, (t.trial_id, job.uid, request_id, t.provider, t.model, route['model_id'],
              route['mode'], route['height'], fixture.reference_kind, fixture.unit,
              fixture.quote_version, fixture.estimate, t.tool, t.account_alias, t.fingerprint,
              pilot_comparison_id))
    row = conn.execute(_JOIN + ' WHERE t.request_id=%s', (request_id,)).fetchone()
    m.require(row['pilot_comparison_id'] == pilot_comparison_id
              and all(row[k] == route[k] for k in ('mode', 'height', 'model_id')),
              'Karşılaştırma veya rota değişti.')
    _check_binding(row, fixture)
    return _public(row)


def _trial(row) -> m.Trial:
    job = m.Job(row['job_id'], _scope(row))
    # 'claimed' is local to the database and precedes a simulated provider event.
    state = 'dry_run' if row['state'] == 'claimed' else row['state']
    return m.Trial(job, row['trial_id'], row['provider'], row['model'], row['tool'],
                   row['account_alias'], row['fingerprint'], state, row['provider_job'])


def _check_binding(row, fixture):
    expected = replace(fixture.trial, trial_id=row['trial_id'])
    m.compare_binding(_trial(row), expected)
    m.require(row['unit'] == fixture.unit and row['estimate'] == fixture.estimate
              and row['reference_kind'] == fixture.reference_kind
              and row['quote_version'] == fixture.quote_version, 'Teklif değişti.')


def _locked(conn, scope, trial_id, *, current=False):
    _validate(conn, scope, current=current)
    row = conn.execute(_JOIN + """
        WHERE t.intent_sha IS NULL AND t.trial_id=%s AND j.project_id=%s AND j.work_id=%s
          AND j.attempt=%s FOR UPDATE OF t
        """, (trial_id, scope.project, scope.work, scope.attempt)).fetchone()
    m.require(row and _scope(row) == scope, 'Deneme bu kapsama ait değil.')
    return row


def _update(conn, sql, args):
    # A failed unique-index contender must not abort the caller's transaction.
    try:
        with conn.transaction():
            conn.execute(sql, args)
    except UniqueViolation as exc:
        raise ValueError('Kapasite dolu veya kimlik daha önce kullanıldı.') from exc


def claim(conn, scope: m.Scope, trial_id: str, preflight_id: str) -> dict:
    """Reserve one simulated slot with a single-use fixture ID. Never authorizes production."""
    row = _locked(conn, scope, trial_id, current=True)
    m.require(row['pilot_comparison_id'] is None, 'Pilot denemesi yalnızca prova içindir.')
    m.require(row['state'] == 'dry_run', 'Deneme daha önce alındı.')
    m.require(isinstance(preflight_id, str) and preflight_id.strip() and len(preflight_id) <= 128
              and preflight_id not in (row['request_id'], trial_id), 'Ön kontrol kimliği.')
    route = m.choose(row['model'], row['height'], row['mode'])
    m.require(route['model_id'] == row['model_id'], 'Model değişti.')
    _check_binding(row, providers.simulate(_trial(row).job, route))
    _update(conn, """
        UPDATE queue_trials SET state='claimed', preflight_id=%s, claimed_at=clock_timestamp()
        WHERE trial_id=%s
        """, (preflight_id, trial_id))
    return _public(dict(row, state='claimed'))


def record_event(conn, scope: m.Scope, trial_id: str, event: str, provider_job: str | None,
                 *, actual=None) -> dict:
    """Accept a fixture event, or a missing cost for the same terminal event."""
    row = _locked(conn, scope, trial_id)
    return _event(conn, row, event, provider_job, actual=actual)


def _event(conn, row, event, provider_job, *, actual=None):
    # Both consumers have already locked their own kind of trial.
    trial_id = row['trial_id']
    previous = _trial(row)
    m.require(row['preflight_id'], 'Ön kontrol eksik.')
    m.require(event in ('sent', 'running', 'uncertain', 'failed', 'completed'), 'Geçersiz olay.')
    m.require(provider_job is None or (isinstance(provider_job, str) and provider_job.strip()),
              'Sağlayıcı iş kimliği.')
    m.require(not previous.provider_job or provider_job == previous.provider_job, 'Farklı iş.')
    m.require(actual is None or event in ('failed', 'completed'), 'İş tamamlanmadı.')
    try:
        cost = m.amount(actual) if actual is not None else None
    except InvalidOperation as exc:
        raise ValueError('Geçersiz tutar.') from exc
    if previous.state == event and previous.provider_job == provider_job:
        if cost is None or cost == row['actual_usd']:
            return _public(row)
        m.require(row['actual_usd'] is None, 'Kayıtlı tutar değiştirilemez.')
    else:
        m.status_update(previous, provider_job, event)
    _update(conn, """
        UPDATE queue_trials SET state=%s, provider_job=%s, actual_usd=%s,
            finished_at=CASE WHEN %s IN ('failed', 'completed')
                         THEN coalesce(finished_at, clock_timestamp()) END
        WHERE trial_id=%s
        """, (event, provider_job, cost, event, trial_id))
    return _public(dict(row, state=event, actual_usd=cost))


def recover(conn, scope: m.Scope, trial_id: str) -> str:
    """A crash after claim leaves an unresolved job. No recovery path submits."""
    row = _locked(conn, scope, trial_id)
    if row['state'] == 'claimed':
        record_event(conn, scope, trial_id, 'uncertain', None)
        return 'RECONCILE_JOB_AND_COST'
    if row['state'] in ('failed', 'completed') and row['actual_usd'] is None:
        return 'RECONCILE_JOB_AND_COST'
    trial = _trial(row)
    return m.recovery(trial, trial)


def completed_trial(conn, scope: m.Scope, trial_id: str) -> tuple[m.Trial, Decimal]:
    row = _locked(conn, scope, trial_id)
    m.require(row['state'] == 'completed' and row['actual_usd'] is not None,
              'İş veya maliyet doğrulanmadı.')
    return _trial(row), row['actual_usd']
