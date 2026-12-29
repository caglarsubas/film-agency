-- A take is independent of the provider and may have multiple offline route trials.
CREATE TABLE queue_jobs (
    job_id text PRIMARY KEY,
    project_id text NOT NULL,
    work_id text NOT NULL,
    attempt int NOT NULL,
    episode_id text NOT NULL,
    production text NOT NULL,
    scene text NOT NULL,
    revision text NOT NULL,
    edition text NOT NULL,
    epoch text NOT NULL,
    plan text NOT NULL,
    take text NOT NULL,
    operation text NOT NULL CHECK (operation = 'ai_video'),
    FOREIGN KEY (project_id, work_id, attempt)
        REFERENCES applications(project_id, work_id, attempt),
    UNIQUE (project_id, work_id, attempt, plan, take, operation)
);

-- No credentials, user prompts or permissions. Costs are fixture values only.
CREATE TABLE queue_trials (
    trial_id text PRIMARY KEY,
    job_id text NOT NULL REFERENCES queue_jobs(job_id),
    request_id text UNIQUE NOT NULL,
    provider text NOT NULL CHECK (provider IN ('brioi', 'loopling', 'higgsfield')),
    model text NOT NULL,
    model_id text,
    mode text NOT NULL,
    height int NOT NULL CHECK (height > 0),
    reference_kind text NOT NULL,
    unit text NOT NULL,
    quote_version text NOT NULL,
    estimate numeric NOT NULL CHECK (estimate >= 0),
    actual_usd numeric CHECK (actual_usd >= 0),
    tool text NOT NULL,
    account_alias text NOT NULL,
    fingerprint text NOT NULL CHECK (fingerprint ~ '^[a-f0-9]{64}$'),
    replay_key text GENERATED ALWAYS AS
        (CASE WHEN provider = 'loopling' THEN trial_id END) STORED,
    preflight_id text UNIQUE,
    provider_job text,
    state text NOT NULL DEFAULT 'dry_run'
        CHECK (state IN ('dry_run', 'claimed', 'sent', 'running', 'uncertain', 'completed', 'failed')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    claimed_at timestamptz,
    finished_at timestamptz,
    CHECK ((state = 'dry_run') = (preflight_id IS NULL)),
    CHECK (state IN ('dry_run','claimed','uncertain') OR provider_job IS NOT NULL),
    CHECK (actual_usd IS NULL OR state IN ('failed','completed')),
    CHECK (preflight_id NOT IN (trial_id, request_id)),
    UNIQUE (provider, account_alias, provider_job)
);

CREATE INDEX queue_trials_history ON queue_trials (job_id, created_at DESC);
-- Concurrent workers on distinct DB connections must compete for the same slot.
-- An unknown cost keeps the slot occupied even after the terminal event.
CREATE UNIQUE INDEX queue_provider_slot ON queue_trials (provider)
    WHERE state <> 'dry_run' AND (state NOT IN ('failed','completed') OR actual_usd IS NULL);
CREATE UNIQUE INDEX queue_take_slot ON queue_trials (job_id)
    WHERE state <> 'dry_run' AND (state <> 'failed' OR actual_usd IS NULL);
