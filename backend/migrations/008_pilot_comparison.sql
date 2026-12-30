-- Yalnızca çevrimdışı prova. Mevcut işlerin ve sağlayıcıların kapasitesi değişmez.
ALTER TABLE queue_trials
    -- Üst kaydın değişmez özetine aynı işlemde atanan iş ve deneme kimlikleri de girer.
    ADD COLUMN pilot_comparison_id uuid REFERENCES comparison_plans(request_id)
        DEFERRABLE INITIALLY DEFERRED,
    ADD CONSTRAINT pilot_dry_run_only CHECK (pilot_comparison_id IS NULL OR
        (state = 'dry_run' AND provider_job IS NULL AND actual_usd IS NULL
         AND claimed_at IS NULL AND finished_at IS NULL));

CREATE UNIQUE INDEX pilot_provider_once ON queue_trials (pilot_comparison_id, provider)
    WHERE pilot_comparison_id IS NOT NULL;
CREATE UNIQUE INDEX pilot_separate_jobs ON queue_trials (job_id)
    WHERE pilot_comparison_id IS NOT NULL;
