-- Versions are local creative notes, independent of queue jobs and decisions.
CREATE TABLE storyboard_versions (
    request_id uuid PRIMARY KEY,
    project_id text NOT NULL,
    work_id text NOT NULL,
    clip_id text NOT NULL,
    review_key text NOT NULL CHECK (review_key ~ '^[a-f0-9]{64}$'),
    frame bigint NOT NULL CHECK (frame >= 0),
    version integer NOT NULL CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    payload jsonb NOT NULL CHECK (payload ?& ARRAY['intent', 'entry', 'exit', 'camera',
                                                  'lighting', 'continuity', 'take_id']),
    take_pin jsonb,
    CHECK ((payload->>'take_id' IS NULL) = (take_pin IS NULL)),
    UNIQUE (project_id, work_id, clip_id, review_key, frame, version)
);

CREATE FUNCTION reject_storyboard_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Shot blueprints are immutable.';
END;
$$;
CREATE TRIGGER immutable_storyboard BEFORE UPDATE OR DELETE OR TRUNCATE ON storyboard_versions
    FOR EACH STATEMENT EXECUTE FUNCTION reject_storyboard_change();
