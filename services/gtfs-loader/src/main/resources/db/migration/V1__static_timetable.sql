CREATE TABLE gtfs_feed (
    feed_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sha256       text        NOT NULL UNIQUE,
    archive_path text        NOT NULL,
    size_bytes   bigint      NOT NULL,
    loaded_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE gtfs_agency (
    feed_id         bigint NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    agency_id       text   NOT NULL,
    agency_name     text   NOT NULL,
    agency_url      text,
    agency_timezone text,
    agency_lang     text,
    agency_phone    text,
    PRIMARY KEY (feed_id, agency_id)
);

CREATE TABLE gtfs_route (
    feed_id          bigint   NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    route_id         text     NOT NULL,
    agency_id        text,
    route_short_name text,
    route_long_name  text,
    route_desc       text,
    route_type       integer  NOT NULL,
    route_color      text,
    route_text_color text,
    PRIMARY KEY (feed_id, route_id)
);

CREATE TABLE gtfs_stop (
    feed_id             bigint           NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    stop_id             text             NOT NULL,
    stop_code           text,
    stop_name           text,
    stop_desc           text,
    stop_lat            double precision,
    stop_lon            double precision,
    location_type       smallint,
    parent_station      text,
    wheelchair_boarding smallint,
    platform_code       text,
    zone_id             text,
    level_id            text,
    PRIMARY KEY (feed_id, stop_id)
);

CREATE TABLE gtfs_trip (
    feed_id               bigint   NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    trip_id               text     NOT NULL,
    route_id              text     NOT NULL,
    service_id            text     NOT NULL,
    trip_headsign         text,
    trip_short_name       text,
    direction_id          smallint,
    block_id              text,
    shape_id              text,
    wheelchair_accessible smallint,
    bikes_allowed         smallint,
    PRIMARY KEY (feed_id, trip_id)
);

CREATE TABLE gtfs_calendar (
    feed_id    bigint  NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    service_id text    NOT NULL,
    monday     boolean NOT NULL,
    tuesday    boolean NOT NULL,
    wednesday  boolean NOT NULL,
    thursday   boolean NOT NULL,
    friday     boolean NOT NULL,
    saturday   boolean NOT NULL,
    sunday     boolean NOT NULL,
    start_date date    NOT NULL,
    end_date   date    NOT NULL,
    PRIMARY KEY (feed_id, service_id)
);

CREATE TABLE gtfs_calendar_date (
    feed_id        bigint   NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    service_id     text     NOT NULL,
    date           date     NOT NULL,
    exception_type smallint NOT NULL,
    PRIMARY KEY (feed_id, service_id, date)
);

CREATE TABLE gtfs_transfer (
    feed_id           bigint   NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    from_stop_id      text,
    to_stop_id        text,
    transfer_type     smallint NOT NULL,
    min_transfer_time integer,
    from_route_id     text,
    to_route_id       text,
    from_trip_id      text,
    to_trip_id        text
);

CREATE INDEX gtfs_transfer_from_stop ON gtfs_transfer (feed_id, from_stop_id);

CREATE TABLE gtfs_stop_time (
    feed_id        bigint   NOT NULL REFERENCES gtfs_feed ON DELETE CASCADE,
    trip_id        text     NOT NULL,
    stop_sequence  integer  NOT NULL,
    stop_id        text     NOT NULL,
    arrival_time   integer,
    departure_time integer,
    stop_headsign  text,
    pickup_type    smallint,
    drop_off_type  smallint,
    PRIMARY KEY (feed_id, trip_id, stop_sequence)
) PARTITION BY LIST (feed_id);
