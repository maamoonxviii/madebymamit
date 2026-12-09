-- Tightens how a locked-account sabotage is closed (security review):
--   * only the saboteur job, which runs as the database owner, may close one
--   * the ticket must come from the locked person, be about a locked account,
--     and be filed and resolved after the sabotage started
CREATE OR REPLACE FUNCTION lab.sabotage_close_locked_accounts() RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, lab AS $$
    WITH done AS (
        UPDATE lab.sabotage s
        SET detected_at = t.created_at, detected_by = 'the employee''s ticket #' || t.ticket_ref,
            repaired_at = t.resolved_at,
            repaired_by = CASE t.resolved_by WHEN 'it-agent' THEN 'IT agent' ELSE 'owner' END
        FROM lab.tickets t
        WHERE s.fault = 'lock_account' AND s.repaired_at IS NULL
          AND t.fault_id = 'sab-' || s.id AND t.requester = s.target
          AND t.scenario IN ('account_locked', 'locked_but_blames_password')
          AND t.created_at >= s.started_at AND t.resolved_at >= t.created_at
        RETURNING s.id)
    SELECT count(*)::integer FROM done
$$;
REVOKE EXECUTE ON FUNCTION lab.sabotage_close_locked_accounts() FROM lab_app, PUBLIC;
