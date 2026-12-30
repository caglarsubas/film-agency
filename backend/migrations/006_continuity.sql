-- One immutable chain per observation. Its root owns the scope and evidence.
CREATE TABLE continuity_events (
    request_id uuid PRIMARY KEY,
    finding_id uuid NOT NULL,
    previous_id uuid UNIQUE,
    status text NOT NULL CHECK (status IN ('open', 'rechecked')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    project_id text,
    work_id text,
    clip_id text,
    review_key text CHECK (review_key ~ '^[a-f0-9]{64}$'),
    cut_frame bigint CHECK (cut_frame > 0),
    severity text CHECK (severity IN ('blocker', 'major', 'minor', 'note')),
    owner text CHECK (length(owner) BETWEEN 1 AND 80),
    observation text CHECK (length(observation) BETWEEN 1 AND 1000),
    UNIQUE (request_id, finding_id),
    FOREIGN KEY (previous_id, finding_id) REFERENCES continuity_events(request_id, finding_id),
    CHECK (
        (previous_id IS NULL AND finding_id = request_id AND status = 'open' AND
         num_nulls(project_id, work_id, clip_id, review_key, cut_frame, severity, owner, observation) = 0)
        OR
        (previous_id IS NOT NULL AND finding_id <> request_id AND previous_id <> request_id AND
         num_nonnulls(project_id, work_id, clip_id, review_key, cut_frame, severity, owner, observation) = 0)
    )
);
CREATE INDEX continuity_clip ON continuity_events(project_id, work_id, clip_id, review_key)
    WHERE previous_id IS NULL;
CREATE INDEX continuity_history ON continuity_events(finding_id);

CREATE FUNCTION reject_continuity_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Continuity observations and rechecks are immutable.';
END;
$$;
CREATE TRIGGER immutable_continuity BEFORE UPDATE OR DELETE OR TRUNCATE ON continuity_events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_continuity_change();
