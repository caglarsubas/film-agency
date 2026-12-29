-- One verified result per completed trial. The trial references the scoped job.
CREATE TABLE output_receipts (
    trial_id text PRIMARY KEY REFERENCES queue_trials(trial_id),
    sha text NOT NULL CHECK (sha ~ '^[a-f0-9]{64}$'),
    receipt jsonb NOT NULL,
    CHECK (receipt->>'trial' = trial_id AND receipt->>'sha' = sha),
    UNIQUE (trial_id, sha)
);

-- Only synthetic test links can be represented. No API for creating links.
CREATE TABLE fixture_library_links (
    trial_id text PRIMARY KEY,
    sha text NOT NULL,
    source text UNIQUE NOT NULL CHECK (source ~ '^libfile_fixture_[A-Za-z0-9_-]{1,160}$'),
    FOREIGN KEY (trial_id, sha) REFERENCES output_receipts(trial_id, sha)
);

-- Analysis is memoized by exact scope, source and active rules, never a decision.
CREATE TABLE qc_reports (
    trial_id text NOT NULL REFERENCES output_receipts(trial_id),
    manifest_sha text NOT NULL CHECK (manifest_sha ~ '^[a-f0-9]{64}$'),
    report_sha text NOT NULL CHECK (report_sha ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY (trial_id, manifest_sha)
);
