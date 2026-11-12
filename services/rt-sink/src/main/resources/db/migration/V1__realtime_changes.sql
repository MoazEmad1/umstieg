CREATE TABLE rt_snapshot (
    snapshot_id   text        PRIMARY KEY,
    source        text        NOT NULL,
    fetched_at    timestamptz NOT NULL,
    status        integer,
    latency_ms    integer,
    bytes         bigint,
    feed_ts       timestamptz,
    entity_count  integer,
    trip_updates  integer     NOT NULL,
    dead_letters  integer     NOT NULL,
    error         text,
    received_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX rt_snapshot_source_fetched_at ON rt_snapshot (source, fetched_at);

CREATE TABLE rt_trip_latest (
    source                text        NOT NULL,
    trip_id               text        NOT NULL,
    service_date          date        NOT NULL,
    service_date_inferred boolean     NOT NULL,
    route_id              text,
    direction_id          integer,
    start_time            text,
    schedule_relationship text,
    delay                 integer,
    fetched_at            timestamptz NOT NULL,
    snapshot_id           text        NOT NULL,
    PRIMARY KEY (source, trip_id, service_date)
);

CREATE TABLE rt_trip_change (
    source                text        NOT NULL,
    trip_id               text        NOT NULL,
    service_date          date        NOT NULL,
    fetched_at            timestamptz NOT NULL,
    snapshot_id           text        NOT NULL,
    route_id              text,
    direction_id          integer,
    start_time            text,
    schedule_relationship text,
    delay                 integer,
    PRIMARY KEY (source, trip_id, service_date, fetched_at)
);

CREATE TABLE rt_stop_time_latest (
    source                text        NOT NULL,
    trip_id               text        NOT NULL,
    service_date          date        NOT NULL,
    stop_key_from_id      boolean     NOT NULL,
    stop_key              text        NOT NULL,
    service_date_inferred boolean     NOT NULL,
    stop_sequence         integer,
    stop_id               text,
    arrival_delay         integer,
    arrival_time          timestamptz,
    departure_delay       integer,
    departure_time        timestamptz,
    schedule_relationship text,
    fetched_at            timestamptz NOT NULL,
    snapshot_id           text        NOT NULL,
    PRIMARY KEY (source, trip_id, service_date, stop_key_from_id, stop_key)
) PARTITION BY RANGE (service_date);

CREATE TABLE rt_stop_time_change (
    source                text        NOT NULL,
    trip_id               text        NOT NULL,
    service_date          date        NOT NULL,
    stop_key_from_id      boolean     NOT NULL,
    stop_key              text        NOT NULL,
    fetched_at            timestamptz NOT NULL,
    snapshot_id           text        NOT NULL,
    stop_sequence         integer,
    stop_id               text,
    arrival_delay         integer,
    arrival_time          timestamptz,
    departure_delay       integer,
    departure_time        timestamptz,
    schedule_relationship text,
    PRIMARY KEY (source, trip_id, service_date, stop_key_from_id, stop_key, fetched_at)
) PARTITION BY RANGE (service_date);

CREATE FUNCTION rt_ensure_partitions(day date) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    suffix text := to_char(day, 'YYYYMMDD');
BEGIN
    EXECUTE format('CREATE TABLE IF NOT EXISTS %I PARTITION OF rt_stop_time_latest FOR VALUES FROM (%L) TO (%L)',
                   'rt_stop_time_latest_' || suffix, day, day + 1);
    EXECUTE format('CREATE TABLE IF NOT EXISTS %I PARTITION OF rt_stop_time_change FOR VALUES FROM (%L) TO (%L)',
                   'rt_stop_time_change_' || suffix, day, day + 1);
END;
$$;
