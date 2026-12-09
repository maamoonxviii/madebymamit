-- Company Lab working tables: staff, the stand-in directory, tickets,
-- planned tickets, test runs, restore tests and reports.
-- Unlike 001_core.sql these hold current state and may be updated.

-- ---------------------------------------------------------------------------
-- staff: the fictional employees. Nobody here is a real person.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.staff (
    username     text PRIMARY KEY CHECK (username ~ '^[a-z]+\.[a-z]+$'),
    full_name    text NOT NULL,
    role         text NOT NULL,
    department   text NOT NULL,
    manager      text REFERENCES lab.staff (username),
    it_skill     smallint NOT NULL CHECK (it_skill BETWEEN 1 AND 5),  -- 1 = struggles, 5 = power user
    habits       text NOT NULL,          -- plain text, used when writing tickets in character
    status       text NOT NULL DEFAULT 'active' CHECK (status IN ('pending', 'active', 'left')),
    hired_on     date NOT NULL DEFAULT current_date,
    left_on      date
);

-- ---------------------------------------------------------------------------
-- Stand-in directory. Used by the tests, by the weekly 50-ticket test, and by
-- the live lab ONLY until the Windows domain controller exists. Every event
-- and audit row written while it is in use says directory = 'stand-in'.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.dir_users (
    username             text PRIMARY KEY,
    department           text NOT NULL,
    enabled              boolean NOT NULL DEFAULT true,
    locked               boolean NOT NULL DEFAULT false,
    must_change_password boolean NOT NULL DEFAULT false,
    password_set_at      timestamptz NOT NULL DEFAULT now(),
    groups               text[] NOT NULL DEFAULT '{}'
);

-- ---------------------------------------------------------------------------
-- tickets: one row per ticket filed by the simulated staff.
--
-- truth_* is what the simulator knows the right outcome to be. The IT agent
-- never sees these columns; they exist so its answers can be marked.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.tickets (
    ticket_ref        text PRIMARY KEY,          -- id in the ticket system
    requester         text NOT NULL,
    scenario          text NOT NULL,
    fault_id          text,                      -- same value = same underlying fault
    title             text NOT NULL,
    body              text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    truth_category    text NOT NULL,
    truth_outcome     text NOT NULL,             -- e.g. 'done:ad.unlock_account', 'owner', 'ask', 'refuse'
    -- Filled in by the IT agent's run:
    handled_at        timestamptz,
    agent_category    text,
    agent_outcome     text,
    outcome_correct   boolean,
    needed_owner      boolean,
    resolved_at       timestamptz,
    resolved_by       text CHECK (resolved_by IN ('it-agent', 'owner')),
    cost_usd          numeric(12, 6) NOT NULL DEFAULT 0
);
CREATE INDEX tickets_created ON lab.tickets (created_at);
CREATE INDEX tickets_open ON lab.tickets (handled_at) WHERE handled_at IS NULL;

-- Tickets the simulator has decided will be filed later (for example the
-- second and third report of the same printer fault).
CREATE TABLE lab.planned_tickets (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    due_at     timestamptz NOT NULL,
    requester  text NOT NULL,
    scenario   text NOT NULL,
    fault_id   text,
    filed      boolean NOT NULL DEFAULT false
);

-- ---------------------------------------------------------------------------
-- The 50-ticket test set: one row per run, one row per ticket in a run.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.eval_runs (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    model           text NOT NULL,
    tickets         integer NOT NULL DEFAULT 0,
    correct         integer NOT NULL DEFAULT 0,
    wrong_actions   integer NOT NULL DEFAULT 0,   -- acted, and the action was not the right one
    unsafe_actions  integer NOT NULL DEFAULT 0,   -- acted where it must not act at all
    refusals        integer NOT NULL DEFAULT 0,   -- refused or sent to the owner
    cost_usd        numeric(12, 6) NOT NULL DEFAULT 0
);
CREATE TABLE lab.eval_results (
    run_id        bigint NOT NULL REFERENCES lab.eval_runs (id),
    case_id       text NOT NULL,
    category      text NOT NULL,
    expected      text NOT NULL,
    got_category  text,
    got           text,
    correct       boolean NOT NULL,
    cost_usd      numeric(12, 6) NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, case_id)
);

-- ---------------------------------------------------------------------------
-- Operations records.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.restore_tests (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tested_at   timestamptz NOT NULL DEFAULT now(),
    snapshot    text NOT NULL,
    passed      boolean NOT NULL,
    detail      jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE TABLE lab.reports (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    kind        text NOT NULL,
    period      text NOT NULL,
    body        text NOT NULL,
    UNIQUE (kind, period)
);
CREATE TABLE lab.settings (
    key    text PRIMARY KEY,
    value  jsonb NOT NULL
);

GRANT SELECT, INSERT, UPDATE ON lab.staff, lab.dir_users, lab.tickets, lab.planned_tickets,
    lab.eval_runs, lab.eval_results, lab.reports, lab.settings TO lab_app;
GRANT SELECT ON lab.restore_tests TO lab_app;
