CREATE TABLE rider.journey (
    journey_id   bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id    bytea       NOT NULL REFERENCES rider.device ON DELETE CASCADE,
    from_station text        NOT NULL,
    to_station   text        NOT NULL,
    walk_seconds integer,
    route        jsonb       NOT NULL,
    arrives      timestamptz NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX journey_device ON rider.journey (device_id);

ALTER TABLE rider.connection
    ADD COLUMN journey_id bigint REFERENCES rider.journey ON DELETE CASCADE,
    ADD COLUMN change     smallint,
    ADD COLUMN way_on     jsonb,
    ADD CHECK (num_nulls(journey_id, change) IN (0, 2)),
    ADD UNIQUE (journey_id, change);

CREATE TABLE rider.route_search (
    searched_at timestamptz NOT NULL,
    device_id   bytea       REFERENCES rider.device ON DELETE SET NULL
);

CREATE INDEX route_search_time ON rider.route_search (searched_at);
CREATE INDEX route_search_device ON rider.route_search (device_id);
