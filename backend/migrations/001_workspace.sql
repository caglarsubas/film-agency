CREATE TABLE projects (
    project_id text PRIMARY KEY,
    name text NOT NULL
);

CREATE TABLE episodes (
    project_id text REFERENCES projects,
    episode_id text,
    PRIMARY KEY (project_id, episode_id)
);

CREATE TABLE works (
    project_id text,
    work_id text,
    episode_id text NOT NULL,
    scene text NOT NULL,
    title text NOT NULL,
    current_attempt integer NOT NULL CHECK (current_attempt > 0),
    PRIMARY KEY (project_id, work_id),
    UNIQUE (project_id, episode_id, scene),
    FOREIGN KEY (project_id, episode_id) REFERENCES episodes
);

CREATE TABLE applications (
    project_id text,
    work_id text,
    attempt integer CHECK (attempt > 0),
    revision text NOT NULL,
    edition text NOT NULL CHECK (edition ~ '^[a-f0-9]{64}$'),
    epoch text NOT NULL,
    result text NOT NULL CHECK (result IN ('GEÇER','DÜZELT')),
    summary text NOT NULL,
    active text[] NOT NULL,
    PRIMARY KEY (project_id, work_id, attempt),
    FOREIGN KEY (project_id, work_id) REFERENCES works
);

ALTER TABLE works ADD CONSTRAINT active_application
    FOREIGN KEY (project_id, work_id, current_attempt) REFERENCES applications
    DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE drafts (
    project_id text,
    work_id text,
    attempt integer,
    session_id uuid,
    version integer NOT NULL CHECK (version > 0),
    body text NOT NULL CHECK (length(body) <= 8000),
    PRIMARY KEY (project_id, work_id, attempt, session_id),
    FOREIGN KEY (project_id, work_id, attempt) REFERENCES applications
);

-- Each successful write is immutable. A retry returns the original reply.
CREATE TABLE mutations (
    session_id uuid,
    request_id uuid,
    project_id text NOT NULL,
    work_id text NOT NULL,
    attempt integer NOT NULL,
    kind text NOT NULL CHECK (kind IN ('draft','question')),
    version integer,
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, request_id),
    FOREIGN KEY (project_id, work_id, attempt) REFERENCES applications,
    CHECK ((kind = 'question' AND version IS NULL AND length(body) BETWEEN 1 AND 1000)
        OR (kind = 'draft' AND version IS NOT NULL AND version > 0 AND length(body) <= 8000))
);
CREATE INDEX session_inbox ON mutations (project_id, work_id, attempt, session_id, created_at)
    WHERE kind = 'question';

-- Rehearsal catalog only. No media bytes or path-based scene matching.
CREATE TABLE inventory_preview (
    project_id text NOT NULL REFERENCES projects,
    source_id text NOT NULL,
    version text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes >= 0),
    name text NOT NULL,
    sha text CHECK (sha ~ '^[0-9a-f]{64}$'),
    work_id text,
    attempt integer,
    PRIMARY KEY (project_id, source_id, version),
    FOREIGN KEY (project_id, work_id, attempt) REFERENCES applications,
    CHECK ((work_id IS NULL) = (attempt IS NULL)),
    CHECK (work_id IS NULL OR sha IS NOT NULL)
);
