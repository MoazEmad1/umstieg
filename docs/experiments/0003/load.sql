CREATE TABLE IF NOT EXISTS x0003_trip (day date, trip_id text, start_date text, route_id text);
CREATE TABLE IF NOT EXISTS x0003_stop (day date, trip_id text, start_date text, stop_sequence integer, stop_id text);

BEGIN;
DELETE FROM x0003_trip WHERE day = :'day';
DELETE FROM x0003_stop WHERE day = :'day';
CREATE TEMP TABLE t (trip_id text, start_date text, route_id text) ON COMMIT DROP;
CREATE TEMP TABLE s (trip_id text, start_date text, stop_sequence integer, stop_id text) ON COMMIT DROP;
\copy t FROM '/export/trips.csv' (FORMAT csv, HEADER)
\copy s FROM '/export/stops.csv' (FORMAT csv, HEADER)
INSERT INTO x0003_trip SELECT :'day', * FROM t;
INSERT INTO x0003_stop SELECT :'day', * FROM s;
COMMIT;

SELECT :'day' AS day, (SELECT count(*) FROM x0003_trip WHERE day = :'day') AS trips,
       (SELECT count(*) FROM x0003_stop WHERE day = :'day') AS stops;
