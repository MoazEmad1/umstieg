\getenv password RIDER_DB_PASSWORD

SELECT 'CREATE ROLE rider' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rider') \gexec
ALTER ROLE rider LOGIN PASSWORD :'password' CONNECTION LIMIT 10;
ALTER ROLE rider SET statement_timeout = '30s';

GRANT USAGE ON SCHEMA engine, rider TO rider;
GRANT SELECT ON gtfs_feed, gtfs_route, gtfs_stop, gtfs_trip, gtfs_calendar, gtfs_calendar_date,
    gtfs_transfer, gtfs_stop_time, rt_trip_latest, rt_stop_time_latest TO rider;
GRANT SELECT ON engine.watch, engine.score, engine.alert, engine.outbox, engine.progress TO rider;
GRANT INSERT (a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id, b_dep_plan, b_last_stop_id, walk_seconds)
    ON engine.watch TO rider;
GRANT UPDATE (sent_at, attempts, last_error) ON engine.outbox TO rider;
GRANT SELECT, INSERT, UPDATE, DELETE ON rider.device, rider.connection, rider.journey, rider.route_search TO rider;
