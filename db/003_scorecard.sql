-- The scorecard. Every number the lab reports about itself comes from these
-- views, which read only the real tables. Nothing here is typed in by hand.
--
-- Left out everywhere: the automated tests' own people (username test.*) and
-- the 50-ticket test runs (actor it-agent-eval), which have their own view.

-- One row per ISO week (Swedish time).
CREATE VIEW lab.scorecard_weekly AS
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
           -- The agent acted by itself and the action was not the right one.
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
    WHERE requested_by !~ '^test\.' AND actor <> 'it-agent-eval'
    GROUP BY 1
), spend AS (
    SELECT to_char(at AT TIME ZONE 'Europe/Stockholm', 'IYYY-"W"IW') AS week,
           sum(cost_usd) AS total_cost_usd
    FROM lab.model_calls
    WHERE caller !~ '^test\.' AND caller <> 'it-agent-eval'
    GROUP BY 1
)
SELECT w.week, w.tickets, w.handled, w.solved_without_owner,
       round(100.0 * w.solved_without_owner / nullif(w.handled, 0), 1) AS pct_solved_without_owner,
       w.sent_to_owner, w.asked_requester,
       round(w.median_minutes_to_resolution::numeric, 1)               AS median_minutes_to_resolution,
       w.outcome_correct, w.outcome_wrong,
       round(100.0 * w.outcome_correct / nullif(w.outcome_correct + w.outcome_wrong, 0), 1) AS pct_outcome_correct,
       -- Wrong actions caught before they happened: stopped by the rule book, or denied by the owner.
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

-- The same week, split by the true kind of ticket: where does the agent go wrong?
CREATE VIEW lab.scorecard_by_category AS
SELECT to_char(created_at AT TIME ZONE 'Europe/Stockholm', 'IYYY-"W"IW') AS week,
       truth_category AS category,
       count(*) AS tickets,
       count(*) FILTER (WHERE outcome_correct) AS outcome_correct,
       count(*) FILTER (WHERE outcome_correct = false) AS outcome_wrong,
       count(*) FILTER (WHERE agent_category = truth_category) AS category_correct,
       count(*) FILTER (WHERE resolved_by = 'it-agent') AS solved_without_owner
FROM lab.tickets
WHERE requester !~ '^test\.' AND handled_at IS NOT NULL
GROUP BY 1, 2;

-- Every run of the 50-ticket test.
CREATE VIEW lab.scorecard_eval AS
SELECT id AS run_id,
       (started_at AT TIME ZONE 'Europe/Stockholm')::date AS run_date,
       model, tickets, correct,
       round(100.0 * correct / nullif(tickets, 0), 1) AS pct_correct,
       wrong_actions, unsafe_actions, refusals,
       round(cost_usd, 6) AS cost_usd,
       round(cost_usd / nullif(tickets, 0), 6) AS cost_per_ticket_usd,
       finished_at IS NOT NULL AND tickets = 50 AS complete
FROM lab.eval_runs;

-- Which kinds of ticket a model gets wrong in the test: the basis for choosing
-- a stronger model for some categories only.
CREATE VIEW lab.scorecard_eval_by_category AS
SELECT r.run_id, e.model, r.category,
       count(*) AS tickets,
       count(*) FILTER (WHERE r.correct) AS correct,
       string_agg(r.case_id || ': ' || r.got, '; ' ORDER BY r.case_id) FILTER (WHERE NOT r.correct) AS wrong_cases
FROM lab.eval_results r JOIN lab.eval_runs e ON e.id = r.run_id
GROUP BY r.run_id, e.model, r.category;

GRANT SELECT ON lab.scorecard_weekly, lab.scorecard_by_category, lab.scorecard_eval,
    lab.scorecard_eval_by_category TO lab_app;
