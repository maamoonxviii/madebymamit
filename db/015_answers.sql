-- When the IT agent asks an employee a question, the employee answers. The
-- answer is kept here, together with what the person's problem really was and
-- how the agent's first step (asking) was scored, because the ticket itself is
-- handled again and scored on its second handling.
CREATE TABLE IF NOT EXISTS lab.ticket_answers (
    ticket_ref               text PRIMARY KEY,
    question_outcome_correct boolean,
    scenario                 text NOT NULL,
    answer                   text NOT NULL,
    answer_en                text NOT NULL DEFAULT '',
    answered_at              timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT ON lab.ticket_answers TO lab_app;
GRANT SELECT ON lab.ticket_answers TO lab_feed;
