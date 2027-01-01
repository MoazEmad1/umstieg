ALTER TABLE engine.watch ADD COLUMN drawn_for date;

CREATE INDEX watch_drawn_for ON engine.watch (drawn_for) WHERE drawn_for IS NOT NULL;

CREATE TABLE engine.processed (
    snapshot_id text        PRIMARY KEY,
    fetched_at  timestamptz NOT NULL,
    finished_at timestamptz NOT NULL
);
