-- Pending suggestions only. There is no authority, free text, media or execution state here.
CREATE TABLE desktop_proposals (
    request_id uuid PRIMARY KEY,
    project_id text NOT NULL CHECK (project_id = 'D01'),
    work_id text NOT NULL CHECK (work_id = 'D01-S04'),
    attempt integer NOT NULL,
    revision text NOT NULL CHECK (revision IN ('v2','v3')),
    shot text NOT NULL CHECK (shot = 'PILOT480'),
    context_id text NOT NULL CHECK (context_id ~ '^[0-9a-f]{64}$'),
    version integer NOT NULL CHECK (version BETWEEN 1 AND 5),
    correction text NOT NULL CHECK (correction IN
       ('lock_wide','show_shoes','right_hand','ferry_direction','hold_line')),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (project_id,work_id,attempt) REFERENCES applications,
    UNIQUE (context_id,version),
    UNIQUE (context_id,correction)
);
