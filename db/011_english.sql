-- English text for staff tickets, for the public view's English version.
-- The staff write in Swedish. New tickets carry their English in the event
-- itself; this table holds the English for tickets written before that.
CREATE TABLE IF NOT EXISTS lab.ticket_english (
    ticket_ref text PRIMARY KEY,
    title_en   text NOT NULL,
    body_en    text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT ON lab.ticket_english TO lab_app;
GRANT SELECT ON lab.ticket_english TO lab_feed;
