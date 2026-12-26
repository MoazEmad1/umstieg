CREATE TEMP TABLE stop_event AS
SELECT l.trip_id, l.service_date, l.stop_key_from_id, l.stop_key, l.stop_sequence, l.stop_id, t.route_id,
       coalesce(t.schedule_relationship = 'CANCELED', false)
         OR coalesce(l.schedule_relationship IN ('SKIPPED', 'NO_DATA'), false) AS cancelled,
       l.arrival_time AS arr,
       l.arrival_time - make_interval(secs => l.arrival_delay) AS arr_plan,
       l.departure_time AS dep,
       l.departure_time - make_interval(secs => l.departure_delay) AS dep_plan
FROM build_day d
JOIN rt_stop_time_latest l
  ON l.source = 'production'
 AND l.service_date BETWEEN d.day - 1 AND d.day + 1
JOIN rt_trip_latest t
  ON t.source = l.source AND t.trip_id = l.trip_id AND t.service_date = l.service_date
WHERE l.stop_id IS NOT NULL
  AND t.route_id IS NOT NULL;

CREATE INDEX ON stop_event (stop_id, dep_plan);

CREATE TEMP TABLE trip_end AS
SELECT DISTINCT ON (trip_id, service_date) trip_id, service_date, stop_id AS last_stop_id,
       stop_key_from_id AS last_key_from_id, stop_key AS last_key
FROM stop_event
ORDER BY trip_id, service_date, coalesce(arr, dep) DESC NULLS LAST,
         stop_sequence DESC NULLS LAST, stop_key_from_id DESC, stop_key DESC;

CREATE TEMP TABLE trip_start AS
SELECT DISTINCT ON (trip_id, service_date) trip_id, service_date,
       stop_key_from_id AS first_key_from_id, stop_key AS first_key
FROM stop_event
ORDER BY trip_id, service_date, coalesce(arr, dep) NULLS LAST,
         stop_sequence NULLS LAST, stop_key_from_id, stop_key;

CREATE TEMP TABLE listed_transfer AS
SELECT from_stop_id, to_stop_id, max(min_transfer_time) AS min_transfer_time
FROM gtfs_transfer
WHERE feed_id = (SELECT max(feed_id) FROM gtfs_feed)
  AND transfer_type = 2
  AND min_transfer_time IS NOT NULL
  AND from_route_id IS NULL AND to_route_id IS NULL
  AND from_trip_id IS NULL AND to_trip_id IS NULL
GROUP BY from_stop_id, to_stop_id;

CREATE TEMP TABLE platform AS
SELECT p.stop_id,
       coalesce(s.parent_station, substring(p.stop_id FROM '^(de:[0-9]+:[0-9]+)'), p.stop_id) AS station
FROM (SELECT DISTINCT stop_id FROM stop_event) p
LEFT JOIN gtfs_stop s ON s.feed_id = (SELECT max(feed_id) FROM gtfs_feed) AND s.stop_id = p.stop_id;

CREATE TEMP TABLE transfer_pair AS
SELECT x.stop_id AS from_stop_id, y.stop_id AS to_stop_id,
       coalesce(t.min_transfer_time, 180) AS min_transfer_time,
       t.min_transfer_time IS NOT NULL AS walk_from_timetable
FROM platform x
JOIN platform y ON y.station = x.station
LEFT JOIN listed_transfer t ON t.from_stop_id = x.stop_id AND t.to_stop_id = y.stop_id
UNION ALL
SELECT t.from_stop_id, t.to_stop_id, t.min_transfer_time, true
FROM listed_transfer t
JOIN platform x ON x.stop_id = t.from_stop_id
JOIN platform y ON y.stop_id = t.to_stop_id
WHERE x.station <> y.station;

CREATE TEMP TABLE arrival AS
SELECT e.*
FROM stop_event e
CROSS JOIN build_day d
JOIN trip_start ts ON ts.trip_id = e.trip_id AND ts.service_date = e.service_date
WHERE NOT e.cancelled
  AND (e.stop_key_from_id, e.stop_key) <> (ts.first_key_from_id, ts.first_key)
  AND e.arr_plan IS NOT NULL
  AND e.arr >= d.day::timestamp AT TIME ZONE 'UTC' + interval '30 minutes'
  AND e.arr < d.day::timestamp AT TIME ZONE 'UTC' + interval '23 hours 45 minutes';

CREATE TEMP TABLE connection AS
SELECT DISTINCT ON (a.trip_id, a.service_date, a.stop_key_from_id, a.stop_key, b.route_id, te.last_stop_id)
       a.trip_id AS a_trip_id, a.service_date AS a_service_date,
       a.stop_key_from_id AS a_stop_key_from_id, a.stop_key AS a_stop_key,
       a.route_id AS a_route_id, a.stop_id AS from_stop_id,
       a.arr_plan AS a_arr_plan, a.arr AS a_arr,
       b.trip_id AS b_trip_id, b.service_date AS b_service_date,
       b.stop_key_from_id AS b_stop_key_from_id, b.stop_key AS b_stop_key,
       b.route_id AS b_route_id, b.stop_id AS to_stop_id, te.last_stop_id AS b_last_stop_id,
       b.dep_plan AS b_dep_plan, b.dep AS b_dep, b.cancelled AS b_cancelled,
       p.min_transfer_time, p.walk_from_timetable
FROM arrival a
JOIN transfer_pair p ON p.from_stop_id = a.stop_id
JOIN stop_event b
  ON b.stop_id = p.to_stop_id
 AND b.route_id <> a.route_id
 AND b.dep_plan >= a.arr_plan + make_interval(secs => p.min_transfer_time)
 AND b.dep_plan < a.arr_plan + make_interval(secs => p.min_transfer_time) + interval '10 minutes'
JOIN trip_end te
  ON te.trip_id = b.trip_id AND te.service_date = b.service_date
 AND (te.last_key_from_id, te.last_key) <> (b.stop_key_from_id, b.stop_key)
ORDER BY a.trip_id, a.service_date, a.stop_key_from_id, a.stop_key, b.route_id, te.last_stop_id,
         b.dep_plan, b.trip_id, b.service_date, b.stop_key_from_id, b.stop_key;
