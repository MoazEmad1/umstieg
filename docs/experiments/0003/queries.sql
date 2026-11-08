CREATE TABLE IF NOT EXISTS x0003_trip (day date, trip_id text, start_date text, route_id text);
CREATE TABLE IF NOT EXISTS x0003_stop (day date, trip_id text, start_date text, stop_sequence integer, stop_id text);

CREATE OR REPLACE FUNCTION x0003_runs(feed bigint, service text, d date) RETURNS boolean AS $$
    SELECT CASE
        WHEN EXISTS (SELECT 1 FROM gtfs_calendar_date
                     WHERE feed_id = feed AND service_id = service AND date = d AND exception_type = 2) THEN false
        WHEN EXISTS (SELECT 1 FROM gtfs_calendar_date
                     WHERE feed_id = feed AND service_id = service AND date = d AND exception_type = 1) THEN true
        ELSE EXISTS (SELECT 1 FROM gtfs_calendar c
                     WHERE c.feed_id = feed AND c.service_id = service AND d BETWEEN c.start_date AND c.end_date
                       AND CASE extract(isodow FROM d)
                               WHEN 1 THEN c.monday WHEN 2 THEN c.tuesday WHEN 3 THEN c.wednesday
                               WHEN 4 THEN c.thursday WHEN 5 THEN c.friday WHEN 6 THEN c.saturday
                               ELSE c.sunday END)
    END
$$ LANGUAGE sql STABLE;

\echo P1 trips whose trip_id is in the timetable
SELECT r.day, count(*) AS trips, count(t.trip_id) AS matched,
       round(100.0 * count(t.trip_id) / count(*), 2) AS pct
FROM x0003_trip r
LEFT JOIN gtfs_trip t ON t.feed_id = 1 AND t.trip_id = r.trip_id
GROUP BY r.day ORDER BY r.day;

\echo P2 matched trips that run on their start_date
SELECT r.day, count(*) AS matched,
       count(*) FILTER (WHERE x0003_runs(1, t.service_id, to_date(r.start_date, 'YYYYMMDD'))) AS runs,
       round(100.0 * count(*) FILTER (WHERE x0003_runs(1, t.service_id, to_date(r.start_date, 'YYYYMMDD'))) / count(*), 2) AS pct
FROM x0003_trip r
JOIN gtfs_trip t ON t.feed_id = 1 AND t.trip_id = r.trip_id
WHERE r.start_date IS NOT NULL
GROUP BY r.day ORDER BY r.day;

\echo P3 stop updates whose stop_id is in the timetable
SELECT s.day, count(*) AS stops, count(g.stop_id) AS matched,
       round(100.0 * count(g.stop_id) / count(*), 2) AS pct
FROM x0003_stop s
LEFT JOIN gtfs_stop g ON g.feed_id = 1 AND g.stop_id = s.stop_id
WHERE s.stop_id IS NOT NULL
GROUP BY s.day ORDER BY s.day;

\echo P4 stop updates with the same stop_id as the timetable at that stop_sequence
SELECT s.day, count(*) AS stops,
       count(*) FILTER (WHERE st.stop_id = s.stop_id) AS same,
       round(100.0 * count(*) FILTER (WHERE st.stop_id = s.stop_id) / count(*), 2) AS pct,
       count(*) FILTER (WHERE st.stop_id IS NULL) AS no_such_sequence,
       count(*) FILTER (WHERE st.stop_id <> s.stop_id
                        AND coalesce(planned.parent_station, planned.stop_id) = coalesce(seen.parent_station, seen.stop_id)) AS same_station,
       count(*) FILTER (WHERE st.stop_id <> s.stop_id
                        AND coalesce(planned.parent_station, planned.stop_id) IS DISTINCT FROM coalesce(seen.parent_station, seen.stop_id)) AS other_station
FROM x0003_stop s
JOIN gtfs_trip t ON t.feed_id = 1 AND t.trip_id = s.trip_id
LEFT JOIN gtfs_stop_time st ON st.feed_id = 1 AND st.trip_id = s.trip_id AND st.stop_sequence = s.stop_sequence
LEFT JOIN gtfs_stop planned ON planned.feed_id = 1 AND planned.stop_id = st.stop_id
LEFT JOIN gtfs_stop seen ON seen.feed_id = 1 AND seen.stop_id = s.stop_id
WHERE s.stop_sequence IS NOT NULL AND s.stop_id IS NOT NULL
GROUP BY s.day ORDER BY s.day;

\echo Unmatched trips by the route_type of their route_id
SELECT r.day, gr.route_type, count(*) AS trips
FROM x0003_trip r
LEFT JOIN gtfs_trip t ON t.feed_id = 1 AND t.trip_id = r.trip_id
LEFT JOIN gtfs_route gr ON gr.feed_id = 1 AND gr.route_id = r.route_id
WHERE t.trip_id IS NULL
GROUP BY r.day, gr.route_type ORDER BY r.day, trips DESC;

\echo Trips by start_date
SELECT day, start_date, count(*) AS trips FROM x0003_trip GROUP BY day, start_date ORDER BY day, start_date;

\echo Unmatched trips with a trip_id above the largest one in the timetable
SELECT r.day,
       count(*) FILTER (WHERE r.trip_id::bigint > (SELECT max(trip_id::bigint) FROM gtfs_trip WHERE feed_id = 1)) AS above_max,
       count(*) AS unmatched
FROM x0003_trip r
LEFT JOIN gtfs_trip t ON t.feed_id = 1 AND t.trip_id = r.trip_id
WHERE t.trip_id IS NULL AND r.trip_id ~ '^[0-9]+$'
GROUP BY r.day ORDER BY r.day;

\echo Unmatched trips by start_date
SELECT r.day, r.start_date, count(*) FILTER (WHERE t.trip_id IS NULL) AS unmatched, count(*) AS trips
FROM x0003_trip r
LEFT JOIN gtfs_trip t ON t.feed_id = 1 AND t.trip_id = r.trip_id
GROUP BY r.day, r.start_date ORDER BY r.day, r.start_date;

\echo Stop updates by whether the stop_id starts with de:
SELECT s.day, s.stop_id LIKE 'de:%' AS de_prefix, count(*) FILTER (WHERE g.stop_id IS NULL) AS unmatched, count(*) AS stops
FROM x0003_stop s
LEFT JOIN gtfs_stop g ON g.feed_id = 1 AND g.stop_id = s.stop_id
WHERE s.stop_id IS NOT NULL
GROUP BY s.day, de_prefix ORDER BY s.day, de_prefix;

\echo Stop IDs without de: by whether they have a stop_sequence
SELECT s.day, s.stop_sequence IS NULL AS no_sequence, g.stop_id IS NULL AS unmatched, count(*) AS stops
FROM x0003_stop s
LEFT JOIN gtfs_stop g ON g.feed_id = 1 AND g.stop_id = s.stop_id
WHERE s.stop_id NOT LIKE 'de:%'
GROUP BY s.day, no_sequence, unmatched ORDER BY s.day, no_sequence, unmatched;
