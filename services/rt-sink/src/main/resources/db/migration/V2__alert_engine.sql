CREATE SCHEMA engine;

CREATE TABLE engine.watch (
    watch_id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    a_trip_id          text        NOT NULL,
    a_service_date     date        NOT NULL,
    a_stop_key_from_id boolean     NOT NULL,
    a_stop_key         text        NOT NULL,
    b_trip_id          text        NOT NULL,
    b_service_date     date        NOT NULL,
    b_stop_key_from_id boolean     NOT NULL,
    b_stop_key         text        NOT NULL,
    walk_seconds       integer     CHECK (walk_seconds > 0),
    created_at         timestamptz NOT NULL DEFAULT now(),
    done_at            timestamptz
);

CREATE INDEX watch_open ON engine.watch (a_service_date) WHERE done_at IS NULL;

CREATE TABLE engine.score (
    watch_id     bigint           NOT NULL REFERENCES engine.watch,
    minutes      smallint         NOT NULL CHECK (minutes IN (5, 10, 20)),
    snapshot_id  text             NOT NULL,
    fetched_at   timestamptz      NOT NULL,
    p            double precision NOT NULL CHECK (p BETWEEN 0 AND 1),
    inputs       jsonb            NOT NULL,
    model_commit text             NOT NULL,
    scored_at    timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (watch_id, minutes)
);

CREATE TABLE engine.alert (
    watch_id    bigint           PRIMARY KEY REFERENCES engine.watch,
    minutes     smallint         NOT NULL CHECK (minutes IN (5, 10, 20)),
    rule        text             NOT NULL,
    p           double precision NOT NULL,
    snapshot_id text             NOT NULL,
    fetched_at  timestamptz      NOT NULL,
    created_at  timestamptz      NOT NULL DEFAULT now(),
    FOREIGN KEY (watch_id, minutes) REFERENCES engine.score
);

CREATE TABLE engine.outbox (
    outbox_id  bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id   bigint      NOT NULL UNIQUE REFERENCES engine.alert,
    payload    jsonb       NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    sent_at    timestamptz,
    attempts   integer     NOT NULL DEFAULT 0,
    last_error text
);

CREATE INDEX outbox_unsent ON engine.outbox (created_at) WHERE sent_at IS NULL;

CREATE TABLE engine.outcome (
    watch_id   bigint      PRIMARY KEY REFERENCES engine.watch,
    a_arr      timestamptz,
    b_dep      timestamptz,
    held       boolean,
    settled_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE engine.progress (
    source      text        PRIMARY KEY,
    snapshot_id text        NOT NULL,
    fetched_at  timestamptz NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
