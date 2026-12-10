-- Copies of the backups that lie somewhere other than the server they protect,
-- and the backups of the domain controller. Written only by the collecting job
-- (as the database owner), so a lab service cannot make these checks look fine.
CREATE TABLE IF NOT EXISTS lab.offsite_copies (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text NOT NULL CHECK (kind IN ('lab-backup', 'dc-directory', 'dc-image')),
    made_at     timestamptz NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    detail      text NOT NULL DEFAULT ''
);
GRANT SELECT ON lab.offsite_copies TO lab_app, lab_feed;
