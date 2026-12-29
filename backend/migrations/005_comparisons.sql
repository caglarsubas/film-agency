-- One atomic snapshot holds a plan and all of its local simulations in order.
-- No submission, queue state, session binding or provider credential is created.
CREATE TABLE comparison_plans (
    request_id uuid PRIMARY KEY,
    project_id text NOT NULL,
    work_id text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    fingerprint text NOT NULL CHECK (fingerprint ~ '^[a-f0-9]{64}$'),
    payload jsonb NOT NULL,
    simulations jsonb NOT NULL,
    plan text GENERATED ALWAYS AS (payload->>'plan') STORED NOT NULL,
    take text GENERATED ALWAYS AS (payload->>'take') STORED NOT NULL,
    CHECK (payload ?& ARRAY['plan', 'take', 'revision', 'prompt', 'seconds', 'aspect', 'variants']),
    CHECK (jsonb_typeof(payload->'variants') = 'array'
        AND jsonb_array_length(payload->'variants') BETWEEN 1 AND 3
        AND jsonb_typeof(simulations) = 'array'
        AND jsonb_array_length(simulations) = jsonb_array_length(payload->'variants')),
    UNIQUE (project_id, work_id, plan, take, version)
);
CREATE INDEX comparison_history ON comparison_plans (project_id, work_id, created_at DESC);

CREATE FUNCTION reject_comparison_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Comparison versions are immutable.';
END;
$$;
CREATE TRIGGER immutable_comparisons BEFORE UPDATE OR DELETE OR TRUNCATE ON comparison_plans
    FOR EACH STATEMENT EXECUTE FUNCTION reject_comparison_change();
