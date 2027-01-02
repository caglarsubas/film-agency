-- Pictal's local text review is separate from production jobs and human approvals.
-- The Mac projects only a model picker, the fixed app cap and a catalog timestamp.
CREATE TABLE native_review_catalog (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    catalog_checked_at text NOT NULL,
    weekly_limit_pct integer NOT NULL CHECK (weekly_limit_pct = 10),
    models jsonb NOT NULL CHECK (jsonb_typeof(models) = 'array'
                                AND jsonb_array_length(models) BETWEEN 1 AND 100)
);

CREATE TABLE native_reviews (
    request_id uuid PRIMARY KEY,
    ordinal bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    project_id text NOT NULL CHECK (project_id = 'D01'),
    work_id text NOT NULL CHECK (work_id = 'D01-S04'),
    attempt integer NOT NULL CHECK (attempt IN (2,3)),
    revision text NOT NULL CHECK (revision = 'v' || attempt::text),
    shot text NOT NULL CHECK (shot = 'PILOT480'),
    context_id text NOT NULL CHECK (context_id ~ '^[0-9a-f]{64}$'),
    base_version integer NOT NULL CHECK (base_version BETWEEN 0 AND 5),
    catalog_checked_at text NOT NULL,
    model text NOT NULL CHECK (model ~ '^[a-zA-Z0-9._:-]{1,128}$'),
    focus text NOT NULL CHECK (focus IN ('framing','continuity','motion')),
    status text NOT NULL DEFAULT 'prepared' CHECK (status IN
        ('prepared','running','pending','blocked','cancelled')),
    source text CHECK (source IN ('simulation','subscription')),
    lease_sha text UNIQUE CHECK (lease_sha ~ '^[0-9a-f]{64}$'),
    correction text CHECK (correction IN
        ('lock_wide','show_shoes','right_hand','ferry_direction','hold_line')),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (project_id,work_id,attempt) REFERENCES applications,
    CHECK ((status IN ('prepared','cancelled') AND source IS NULL AND lease_sha IS NULL)
        OR (status IN ('running','pending','blocked') AND source IS NOT NULL AND lease_sha IS NOT NULL)),
    CHECK ((status = 'pending') = (correction IS NOT NULL))
);

-- Retain previous, superseded and inconclusive runs without recycling a lease.
CREATE UNIQUE INDEX native_review_open ON native_reviews (context_id,base_version,catalog_checked_at)
    WHERE status IN ('prepared','running');
CREATE INDEX native_review_latest ON native_reviews (context_id,base_version,catalog_checked_at,ordinal DESC);
