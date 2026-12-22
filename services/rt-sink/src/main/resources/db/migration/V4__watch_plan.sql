ALTER TABLE engine.watch
    ADD COLUMN a_route_id     text        NOT NULL,
    ADD COLUMN a_stop_id      text        NOT NULL,
    ADD COLUMN a_arr_plan     timestamptz NOT NULL,
    ADD COLUMN b_route_id     text        NOT NULL,
    ADD COLUMN b_stop_id      text        NOT NULL,
    ADD COLUMN b_dep_plan     timestamptz NOT NULL,
    ADD COLUMN b_last_stop_id text        NOT NULL,
    ALTER COLUMN a_trip_id          DROP NOT NULL,
    ALTER COLUMN a_service_date     DROP NOT NULL,
    ALTER COLUMN a_stop_key_from_id DROP NOT NULL,
    ALTER COLUMN a_stop_key         DROP NOT NULL,
    ALTER COLUMN b_trip_id          DROP NOT NULL,
    ALTER COLUMN b_service_date     DROP NOT NULL,
    ALTER COLUMN b_stop_key_from_id DROP NOT NULL,
    ALTER COLUMN b_stop_key         DROP NOT NULL,
    ADD CHECK (num_nulls(a_trip_id, a_service_date, a_stop_key_from_id, a_stop_key) IN (0, 4)),
    ADD CHECK (num_nulls(b_trip_id, b_service_date, b_stop_key_from_id, b_stop_key) IN (0, 4));

DROP INDEX engine.watch_open;
CREATE INDEX watch_open ON engine.watch (watch_id) WHERE done_at IS NULL;

CREATE INDEX rt_stop_time_latest_stop ON rt_stop_time_latest (stop_id);
