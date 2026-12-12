-- A ticket held for the owner only because the rule book's daily limit was
-- reached was scored as wrong when the expected answer was the account action
-- itself. Holding it is the right answer, so those tickets are scored again.
-- Safe to run more than once.
UPDATE lab.tickets t
SET outcome_correct = true
WHERE t.agent_outcome = 'approval'
  AND t.outcome_correct IS NOT TRUE
  AND t.truth_outcome LIKE 'done:ad.%'
  AND EXISTS (SELECT 1 FROM lab.audit_log a
              WHERE a.ticket_ref = t.ticket_ref AND a.decision = 'needs_approval'
                AND a.detail LIKE 'already % account actions for this person today');
