-- Stage 4: the saboteur. A job on the server breaks something on purpose and
-- records when the lab noticed and when it was working again.
-- Only that job (running as the database owner) can write here.
CREATE TABLE lab.sabotage (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault        text NOT NULL,              -- e.g. stop_glpi, stall_agent, lock_account
    target       text NOT NULL,
    root_cause   text NOT NULL,              -- what was actually done, in plain words
    started_at   timestamptz NOT NULL DEFAULT now(),
    detected_at  timestamptz,                -- when the lab's own monitoring or staff noticed
    detected_by  text,
    repaired_at  timestamptz,
    repaired_by  text
);
GRANT SELECT ON lab.sabotage TO lab_app;

-- For a locked account the lab itself supplies the detection (the employee's
-- ticket) and the repair (the ticket being resolved). This fills them in.
CREATE OR REPLACE FUNCTION lab.sabotage_close_locked_accounts() RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, lab AS $$
    WITH done AS (
        UPDATE lab.sabotage s
        SET detected_at = t.created_at, detected_by = 'the employee''s ticket #' || t.ticket_ref,
            repaired_at = t.resolved_at,
            repaired_by = CASE t.resolved_by WHEN 'it-agent' THEN 'IT agent' ELSE 'owner' END
        FROM lab.tickets t
        WHERE s.fault = 'lock_account' AND s.repaired_at IS NULL
          AND t.fault_id = 'sab-' || s.id AND t.resolved_at IS NOT NULL
        RETURNING s.id)
    SELECT count(*)::integer FROM done
$$;
GRANT EXECUTE ON FUNCTION lab.sabotage_close_locked_accounts() TO lab_app;

CREATE VIEW lab.scorecard_sabotage AS
SELECT fault,
       count(*) AS runs,
       count(detected_at) AS detected,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM detected_at - started_at))
             FILTER (WHERE detected_at IS NOT NULL)::numeric, 0) AS median_seconds_to_detect,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM repaired_at - started_at))
             FILTER (WHERE repaired_at IS NOT NULL)::numeric, 0) AS median_seconds_to_repair
FROM lab.sabotage
GROUP BY fault;

CREATE VIEW lab.feed_sabotage AS
SELECT id, fault, target, root_cause, started_at, detected_at, detected_by, repaired_at, repaired_by
FROM lab.sabotage
WHERE repaired_at IS NOT NULL;     -- a fault is published once it is over

GRANT SELECT ON lab.scorecard_sabotage TO lab_app, lab_feed;
GRANT SELECT ON lab.feed_sabotage TO lab_feed;
