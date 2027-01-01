-- The existing provider and take slot indexes also cover host submissions.
-- Only opaque identities and hashes enter the queue, never authorization documents.
ALTER TABLE queue_trials
    ADD COLUMN intent_sha text CHECK (intent_sha ~ '^[0-9a-f]{64}$'),
    ADD COLUMN director_request uuid UNIQUE,
    ADD COLUMN correction_of text REFERENCES queue_trials(trial_id),
    ADD COLUMN proposal_sha text CHECK (proposal_sha ~ '^[0-9a-f]{64}$'),
    ADD CONSTRAINT worker_not_fixture CHECK (
      (intent_sha IS NULL AND director_request IS NULL AND correction_of IS NULL AND proposal_sha IS NULL)
      OR (intent_sha IS NOT NULL AND director_request IS NOT NULL AND state <> 'dry_run'
          AND pilot_comparison_id IS NULL AND claimed_at IS NOT NULL AND model_id IS NOT NULL
          AND reference_kind = 'text' AND height = 480 AND unit = 'USD'
          AND (proposal_sha IS NULL OR (state = 'completed' AND actual_usd IS NOT NULL)))
    );

-- Enforce one execution per immutable request, independently of the process.
CREATE UNIQUE INDEX worker_open_request ON queue_trials (intent_sha) WHERE intent_sha IS NOT NULL;

-- A completed take may expire before billing is reconciled. Keep the verified
-- bytes and their location independent of final cost and review.
CREATE TABLE submission_media (
    trial_id text PRIMARY KEY REFERENCES queue_trials(trial_id),
    sha text NOT NULL CHECK (sha ~ '^[0-9a-f]{64}$'),
    size_bytes bigint NOT NULL CHECK (size_bytes BETWEEN 1 AND 1073741824)
);
