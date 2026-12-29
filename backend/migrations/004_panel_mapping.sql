-- Local work codes are unique only inside a production. A panel code must
-- resolve to exactly one work even when two projects use the same scene.
CREATE TABLE panel_mapping (
    project_id text,
    work_id text,
    remote_work text NOT NULL UNIQUE CHECK (length(trim(remote_work)) > 0),
    PRIMARY KEY (project_id, work_id),
    FOREIGN KEY (project_id, work_id) REFERENCES works
);
