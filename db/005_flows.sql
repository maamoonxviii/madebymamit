-- Onboarding and offboarding runs.
--
-- n8n runs the steps; the lab's gateway carries each one out. A run exists
-- only after the owner has approved it, and it carries a one-time token that
-- n8n must present with every step. Only a hash of the token is stored.
CREATE TABLE lab.flow_runs (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('onboarding', 'offboarding')),
    username     text NOT NULL REFERENCES lab.staff (username),
    approved_by  text NOT NULL,
    token_hash   text NOT NULL,
    started_at   timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL DEFAULT now() + interval '15 minutes',
    steps        jsonb NOT NULL DEFAULT '{}'::jsonb,   -- step name -> what it did
    finished_at  timestamptz,
    status       text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed'))
);
CREATE INDEX flow_runs_user ON lab.flow_runs (username, kind);
GRANT SELECT, INSERT, UPDATE ON lab.flow_runs TO lab_app;
