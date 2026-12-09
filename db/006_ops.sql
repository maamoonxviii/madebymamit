-- Backup and restore results are evidence, so the lab's own services may read
-- them but not write them. Only the backup and restore jobs, which run as the
-- database owner from the server's cron, can add rows.
CREATE TABLE lab.backups (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    taken_at  timestamptz NOT NULL DEFAULT now(),
    snapshot  text NOT NULL
);
GRANT SELECT ON lab.backups TO lab_app;
REVOKE INSERT, UPDATE, DELETE ON lab.restore_tests FROM lab_app;
GRANT SELECT ON lab.restore_tests TO lab_app;
