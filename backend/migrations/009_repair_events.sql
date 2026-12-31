-- A guide frame and a candidate frame live on separate clocks.
-- A comparison records an observation, never a production or acceptance decision.
CREATE TABLE repair_events (
    request_id uuid PRIMARY KEY,
    project_id text NOT NULL,
    work_id text NOT NULL,
    plan_id text NOT NULL,
    plan_key text NOT NULL CHECK (plan_key ~ '^[a-f0-9]{64}$'),
    version integer NOT NULL CHECK (version BETWEEN 1 AND 100),
    payload jsonb NOT NULL CHECK (payload->>'kind' IN ('feedback','recheck')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (project_id,work_id,plan_id,plan_key,version)
);

CREATE FUNCTION reject_repair_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Repair history is immutable.';
END;
$$;
CREATE TRIGGER immutable_repairs BEFORE UPDATE OR DELETE OR TRUNCATE ON repair_events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_repair_change();
