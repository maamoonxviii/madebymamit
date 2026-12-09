-- Company Lab core tables: events, audit log, model spending.
-- All three are append-only. The database itself refuses UPDATE, DELETE and
-- TRUNCATE on them, for every role including the owner, so "append-only" does
-- not depend on the application behaving.

CREATE SCHEMA IF NOT EXISTS lab;

CREATE OR REPLACE FUNCTION lab.refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'lab.% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege';
END $$;

-- ---------------------------------------------------------------------------
-- events: everything that happens (ticket created, action taken, login, alert).
-- Stage 2 (the office view) reads from this.
--
-- public_data is the ONLY part that may ever leave this server. private_data
-- stays here. The public feed reads lab.public_events and nothing else.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.events (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at  timestamptz NOT NULL DEFAULT now(),   -- real clock
    sim_time     timestamptz,                          -- simulated office time, when in a session
    session_id   bigint,                               -- which watched session produced it
    kind         text NOT NULL CHECK (kind ~ '^[a-z]+(\.[a-z_]+)+$'),  -- e.g. ticket.created
    actor        text NOT NULL,                        -- persona id, 'it-agent', 'owner', 'system'
    subject      text,                                 -- ticket, user or system it concerns
    public_data  jsonb NOT NULL DEFAULT '{}'::jsonb,
    private_data jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX events_kind_time ON lab.events (kind, occurred_at);
CREATE INDEX events_time ON lab.events (occurred_at);

CREATE VIEW lab.public_events AS
    SELECT id, occurred_at, sim_time, session_id, kind, actor, public_data
    FROM lab.events;

-- ---------------------------------------------------------------------------
-- audit_log: one row for every action an agent asks for, whatever the outcome.
-- An approval or a denial is a NEW row pointing at the request (ref_id), never
-- an edit. Each row carries a hash of itself plus the previous row's hash, so
-- a removed or altered row breaks the chain and lab.audit_chain_ok() shows it.
-- ---------------------------------------------------------------------------
CREATE SEQUENCE lab.audit_log_id_seq;

CREATE TABLE lab.audit_log (
    -- Set by the trigger below while it holds the lock, so id order is always
    -- chain order. A value supplied by the writer is ignored.
    id           bigint PRIMARY KEY,
    at           timestamptz NOT NULL DEFAULT now(),
    requested_by text NOT NULL,          -- who asked: persona id, 'owner', 'schedule'
    actor        text NOT NULL,          -- who acted: 'it-agent', 'owner', 'n8n'
    ticket_ref   text,
    tool         text NOT NULL,          -- e.g. ad.reset_password
    target       text,                   -- the account, group or ticket acted on
    params       jsonb NOT NULL DEFAULT '{}'::jsonb,   -- never contains passwords
    decision     text NOT NULL CHECK (decision IN
                    ('allowed', 'refused', 'needs_approval', 'approved', 'denied')),
    result       text NOT NULL CHECK (result IN ('ok', 'failed', 'not_run')),
    detail       text,
    ref_id       bigint REFERENCES lab.audit_log (id),
    model        text,
    tokens_in    integer NOT NULL DEFAULT 0 CHECK (tokens_in >= 0),
    tokens_out   integer NOT NULL DEFAULT 0 CHECK (tokens_out >= 0),
    cost_usd     numeric(12, 6) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
    prev_hash    text,
    row_hash     text,
    -- A refused or waiting action must not have run.
    CHECK (decision NOT IN ('refused', 'needs_approval', 'denied') OR result = 'not_run')
);
CREATE INDEX audit_time ON lab.audit_log (at);
CREATE INDEX audit_ticket ON lab.audit_log (ticket_ref);

CREATE OR REPLACE FUNCTION lab.audit_row_text(r lab.audit_log) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT concat_ws('|', r.id, extract(epoch FROM r.at), r.requested_by, r.actor,
                     r.ticket_ref, r.tool, r.target, r.params::text, r.decision,
                     r.result, r.detail, r.ref_id, r.model, r.tokens_in, r.tokens_out,
                     r.cost_usd, r.prev_hash)
$$;

CREATE OR REPLACE FUNCTION lab.audit_chain() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, lab AS $$
BEGIN
    -- One writer at a time, so the chain has a single order.
    -- The id is taken under the same lock: two writers at once can never end
    -- up with ids in a different order from their place in the chain.
    PERFORM pg_advisory_xact_lock(hashtext('lab.audit_log'));
    NEW.id := nextval('lab.audit_log_id_seq');
    SELECT row_hash INTO NEW.prev_hash FROM lab.audit_log ORDER BY id DESC LIMIT 1;
    NEW.row_hash := encode(sha256(convert_to(lab.audit_row_text(NEW), 'UTF8')), 'hex');
    RETURN NEW;
END $$;

CREATE TRIGGER audit_chain BEFORE INSERT ON lab.audit_log
    FOR EACH ROW EXECUTE FUNCTION lab.audit_chain();

-- Limit of this check: someone with full control of the database could rewrite
-- every hash after an edit. The backup step therefore stores the newest
-- row_hash outside the database, and the restore test compares against it.
-- Returns the id of the first broken row, or NULL when the whole chain is intact.
CREATE OR REPLACE FUNCTION lab.audit_first_broken_row() RETURNS bigint
LANGUAGE sql STABLE AS $$
    SELECT min(id) FROM (
        SELECT a.id,
               a.row_hash IS DISTINCT FROM
                   encode(sha256(convert_to(lab.audit_row_text(a), 'UTF8')), 'hex') AS bad_hash,
               a.prev_hash IS DISTINCT FROM
                   lag(a.row_hash) OVER (ORDER BY a.id) AS bad_link
        FROM lab.audit_log a
    ) checked
    WHERE bad_hash OR bad_link
$$;

-- ---------------------------------------------------------------------------
-- model_calls: every call to a language model, with its cost.
-- The daily spending cap is checked against this table.
-- ---------------------------------------------------------------------------
CREATE TABLE lab.model_calls (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    session_id bigint,
    caller     text NOT NULL,            -- persona id or 'it-agent'
    purpose    text NOT NULL,            -- e.g. 'write_ticket', 'classify', 'eval'
    model      text NOT NULL,
    tokens_in  integer NOT NULL CHECK (tokens_in >= 0),
    tokens_out integer NOT NULL CHECK (tokens_out >= 0),
    cost_usd   numeric(12, 6) NOT NULL CHECK (cost_usd >= 0)
);
CREATE INDEX model_calls_time ON lab.model_calls (at);

-- Money spent so far today, where "today" is the Swedish calendar day.
CREATE OR REPLACE FUNCTION lab.spent_today_usd() RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT coalesce(sum(cost_usd), 0)
    FROM lab.model_calls
    WHERE (at AT TIME ZONE 'Europe/Stockholm')::date
        = (now() AT TIME ZONE 'Europe/Stockholm')::date
$$;

-- Money spent so far this Swedish calendar month.
CREATE OR REPLACE FUNCTION lab.spent_this_month_usd() RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT coalesce(sum(cost_usd), 0)
    FROM lab.model_calls
    WHERE date_trunc('month', at AT TIME ZONE 'Europe/Stockholm')
        = date_trunc('month', now() AT TIME ZONE 'Europe/Stockholm')
$$;

-- ---------------------------------------------------------------------------
-- Append-only enforcement.
-- ---------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['events', 'audit_log', 'model_calls'] LOOP
        EXECUTE format(
            'CREATE TRIGGER no_change BEFORE UPDATE OR DELETE ON lab.%I
             FOR EACH STATEMENT EXECUTE FUNCTION lab.refuse_change()', t);
        EXECUTE format(
            'CREATE TRIGGER no_truncate BEFORE TRUNCATE ON lab.%I
             FOR EACH STATEMENT EXECUTE FUNCTION lab.refuse_change()', t);
    END LOOP;
END $$;

-- ---------------------------------------------------------------------------
-- Roles. Passwords are set at deploy time from .env, never here.
--   lab_app   the lab services: may add rows and read them, nothing else.
--   lab_feed  the public feed exporter: may read the public view only.
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'lab_app') THEN
        CREATE ROLE lab_app NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'lab_feed') THEN
        CREATE ROLE lab_feed NOLOGIN;
    END IF;
END $$;

REVOKE ALL ON SCHEMA lab FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA lab FROM PUBLIC;
GRANT USAGE ON SCHEMA lab TO lab_app, lab_feed;
GRANT SELECT, INSERT ON lab.events, lab.audit_log, lab.model_calls TO lab_app;
GRANT SELECT ON lab.public_events TO lab_app, lab_feed;
GRANT EXECUTE ON FUNCTION lab.spent_today_usd(), lab.spent_this_month_usd(), lab.audit_first_broken_row() TO lab_app;
