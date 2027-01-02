CREATE SCHEMA rider;

CREATE TABLE rider.device (
    device_id  bytea       PRIMARY KEY CHECK (length(device_id) = 32),
    endpoint   text,
    p256dh     bytea       CHECK (length(p256dh) = 65),
    auth       bytea       CHECK (length(auth) = 16),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nulls(endpoint, p256dh, auth) IN (0, 3))
);

CREATE TABLE rider.connection (
    watch_id     bigint  PRIMARY KEY REFERENCES engine.watch,
    device_id    bytea   NOT NULL REFERENCES rider.device ON DELETE CASCADE,
    a_station    text    NOT NULL,
    a_line       text    NOT NULL,
    a_mode       text    NOT NULL,
    a_towards    text,
    a_platform   text,
    b_station    text    NOT NULL,
    b_line       text    NOT NULL,
    b_mode       text    NOT NULL,
    b_towards    text,
    b_platform   text,
    walk_seconds integer NOT NULL,
    try_after    timestamptz
);

CREATE INDEX connection_device ON rider.connection (device_id);
