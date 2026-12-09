-- The public feed's window into the lab. The feed exporter logs in as
-- lab_reader, which holds only the lab_feed role, and lab_feed may read only
-- what is granted here: public event data, the scorecard and the staff list.
-- It cannot read ticket marking keys, private event data or the audit log,
-- and it cannot write anything.

-- Events, without private data, without the automated tests' own people and
-- without the 50-ticket test runs.
CREATE VIEW lab.feed_events AS
SELECT id, occurred_at, kind, actor, subject, public_data
FROM lab.events
WHERE actor !~ '^test\.' AND actor <> 'it-agent-eval'
  AND coalesce(public_data ->> 'requester', '') !~ '^test\.';

-- The fictional staff, as shown publicly.
CREATE VIEW lab.feed_staff AS
SELECT username, full_name, role, department, it_skill, status, hired_on, left_on
FROM lab.staff
WHERE username !~ '^test\.';

GRANT SELECT ON lab.feed_events, lab.feed_staff, lab.scorecard_weekly, lab.scorecard_by_category,
    lab.scorecard_eval TO lab_feed;

-- The monitor reads the restore test results.
GRANT SELECT ON lab.restore_tests TO lab_app;
