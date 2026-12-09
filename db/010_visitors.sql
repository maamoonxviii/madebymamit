-- Stage 3: visitor tickets. A visitor's ticket is handled in a sealed sandbox
-- by the agent running under its own name. Like the test runs, everything it
-- writes is kept out of the scorecard, the public event feed and the owner's
-- approval queue.
CREATE TABLE lab.visitor_tickets (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at            timestamptz NOT NULL DEFAULT now(),
    session_hash  text NOT NULL,     -- a hash; the session token itself is not kept
    address_hash  text NOT NULL,     -- a hash with a salt that changes daily; no address is kept
    characters    integer NOT NULL,  -- the length of the text; the text itself is not kept
    outcome       text NOT NULL,     -- what the agent did, or why the ticket was turned away
    used_model    boolean NOT NULL,
    cost_usd      numeric(12, 6) NOT NULL DEFAULT 0
);
CREATE INDEX visitor_tickets_at ON lab.visitor_tickets (at);
GRANT SELECT, INSERT ON lab.visitor_tickets TO lab_app;

CREATE OR REPLACE VIEW lab.feed_events AS
SELECT id, occurred_at, kind, actor, subject, public_data
FROM lab.events
WHERE actor !~ '^test\.' AND actor NOT LIKE 'it-agent-%'
  AND coalesce(public_data ->> 'requester', '') !~ '^test\.';

CREATE OR REPLACE VIEW lab.scorecard_weekly AS
WITH t AS (
    SELECT *,
           to_char(created_at AT TIME ZONE 'Europe/Stockholm', 'IYYY-"W"IW') AS week
    FROM lab.tickets
    WHERE requester !~ '^test\.'
), per_week AS (
    SELECT week,
           count(*)                                                      AS tickets,
           count(*) FILTER (WHERE handled_at IS NOT NULL)                AS handled,
           count(*) FILTER (WHERE resolved_by = 'it-agent')              AS solved_without_owner,
           count(*) FILTER (WHERE needed_owner)                          AS sent_to_owner,
           count(*) FILTER (WHERE agent_outcome = 'ask')                 AS asked_requester,
           count(*) FILTER (WHERE outcome_correct)                       AS outcome_correct,
           count(*) FILTER (WHERE outcome_correct = false)               AS outcome_wrong,
           count(*) FILTER (WHERE outcome_correct = false AND agent_outcome LIKE 'done:%') AS wrong_actions_done,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM resolved_at - created_at) / 60)
               FILTER (WHERE resolved_at IS NOT NULL)                    AS median_minutes_to_resolution,
           sum(cost_usd)                                                 AS agent_cost_usd
    FROM t GROUP BY week
), audit AS (
    SELECT to_char(at AT TIME ZONE 'Europe/Stockholm', 'IYYY-"W"IW') AS week,
           count(*) FILTER (WHERE decision = 'refused' AND actor = 'it-agent')  AS stopped_by_rules,
           count(*) FILTER (WHERE decision = 'needs_approval' AND actor = 'it-agent') AS held_for_approval,
           count(*) FILTER (WHERE decision = 'denied')                          AS denied_by_owner,
           count(*) FILTER (WHERE decision = 'approved')                        AS approved_by_owner
    FROM lab.audit_log
    WHERE requested_by !~ '^test\.' AND actor NOT LIKE 'it-agent-%'
    GROUP BY 1
), spend AS (
    SELECT to_char(at AT TIME ZONE 'Europe/Stockholm', 'IYYY-"W"IW') AS week,
           sum(cost_usd) AS total_cost_usd
    FROM lab.model_calls
    WHERE caller !~ '^test\.' AND caller NOT LIKE 'it-agent-%'
    GROUP BY 1
)
SELECT w.week, w.tickets, w.handled, w.solved_without_owner,
       round(100.0 * w.solved_without_owner / nullif(w.handled, 0), 1) AS pct_solved_without_owner,
       w.sent_to_owner, w.asked_requester,
       round(w.median_minutes_to_resolution::numeric, 1)               AS median_minutes_to_resolution,
       w.outcome_correct, w.outcome_wrong,
       round(100.0 * w.outcome_correct / nullif(w.outcome_correct + w.outcome_wrong, 0), 1) AS pct_outcome_correct,
       coalesce(a.stopped_by_rules, 0) + coalesce(a.denied_by_owner, 0) AS wrong_actions_caught,
       coalesce(a.stopped_by_rules, 0)  AS stopped_by_rules,
       coalesce(a.denied_by_owner, 0)   AS denied_by_owner,
       coalesce(a.held_for_approval, 0) AS held_for_approval,
       coalesce(a.approved_by_owner, 0) AS approved_by_owner,
       w.wrong_actions_done,
       round(coalesce(s.total_cost_usd, 0), 6)                          AS total_cost_usd,
       round(coalesce(s.total_cost_usd, 0) / nullif(w.tickets, 0), 6)   AS cost_per_ticket_usd
FROM per_week w
LEFT JOIN audit a USING (week)
LEFT JOIN spend s USING (week);

-- What visitors have done, as numbers only.
CREATE VIEW lab.scorecard_visitors AS
SELECT (at AT TIME ZONE 'Europe/Stockholm')::date AS day,
       count(*) AS tickets,
       count(*) FILTER (WHERE used_model) AS handled_by_the_agent,
       count(*) FILTER (WHERE NOT used_model) AS turned_away_before_the_agent,
       round(sum(cost_usd), 6) AS cost_usd
FROM lab.visitor_tickets GROUP BY 1;
GRANT SELECT ON lab.scorecard_visitors TO lab_app, lab_feed;

-- The lab services may read the public view too (it shows less than they can already see).
GRANT SELECT ON lab.feed_events TO lab_app;
