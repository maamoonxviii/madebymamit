-- The per-fault summary counts a fault once it is over, like the list of runs
-- does. A fault still in progress (for example a locked account whose owner
-- has not yet come to work) is neither detected nor missed yet. One that is
-- given up on is closed without a detection time and counts as not detected.
CREATE OR REPLACE VIEW lab.scorecard_sabotage AS
SELECT fault,
       count(*) AS runs,
       count(detected_at) AS detected,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM detected_at - started_at))
             FILTER (WHERE detected_at IS NOT NULL)::numeric, 0) AS median_seconds_to_detect,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM repaired_at - started_at))
             FILTER (WHERE repaired_at IS NOT NULL)::numeric, 0) AS median_seconds_to_repair
FROM lab.sabotage
WHERE repaired_at IS NOT NULL
GROUP BY fault;
