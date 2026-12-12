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

CREATE TEMP TABLE build_stats AS
SELECT (SELECT count(*) FROM arrival) AS arrivals,
       (SELECT count(*) FROM arrival a
         WHERE NOT EXISTS (SELECT 1 FROM connection c
                            WHERE c.a_trip_id = a.trip_id AND c.a_service_date = a.service_date
                              AND c.a_stop_key_from_id = a.stop_key_from_id AND c.a_stop_key = a.stop_key))
         AS arrivals_without_connection,
       (SELECT count(*) FROM connection WHERE NOT walk_from_timetable) AS connections_default_walk,
       (SELECT count(*) FROM stop_event e
         CROSS JOIN build_day d
         JOIN trip_start ts ON ts.trip_id = e.trip_id AND ts.service_date = e.service_date
         WHERE NOT e.cancelled AND e.arr IS NULL AND e.dep IS NOT NULL
           AND (e.stop_key_from_id, e.stop_key) <> (ts.first_key_from_id, ts.first_key)
           AND e.dep >= d.day::timestamp AT TIME ZONE 'UTC' + interval '30 minutes'
           AND e.dep < d.day::timestamp AT TIME ZONE 'UTC' + interval '23 hours 45 minutes') AS departure_only_not_first,
       (SELECT count(*) FROM connection WHERE b_cancelled) AS connections_cancelled;

CREATE TEMP TABLE a_arrival AS
SELECT DISTINCT a_trip_id, a_service_date, a_stop_key_from_id, a_stop_key, a_arr_plan
FROM connection
WHERE NOT b_cancelled;

CREATE TEMP TABLE a_step AS
SELECT s.*,
       lead(s.since) OVER (PARTITION BY s.a_trip_id, s.a_service_date, s.a_stop_key_from_id, s.a_stop_key
                           ORDER BY s.since NULLS FIRST) AS until
FROM (
  SELECT a.a_trip_id, a.a_service_date, a.a_stop_key_from_id, a.a_stop_key,
         NULL::timestamptz AS since, a.a_arr_plan AS value
  FROM a_arrival a
  UNION ALL
  SELECT a.a_trip_id, a.a_service_date, a.a_stop_key_from_id, a.a_stop_key,
         x.fetched_at, coalesce(x.arrival_time, x.departure_time, a.a_arr_plan)
  FROM a_arrival a
  JOIN rt_stop_time_change x
    ON x.source = 'production' AND x.trip_id = a.a_trip_id AND x.service_date = a.a_service_date
   AND x.stop_key_from_id = a.a_stop_key_from_id AND x.stop_key = a.a_stop_key
) s;

CREATE TEMP TABLE live_moment AS
SELECT st.a_trip_id, st.a_service_date, st.a_stop_key_from_id, st.a_stop_key,
       min(snap.fetched_at) FILTER (WHERE h.minutes = 5) AS live_at_5,
       min(snap.fetched_at) FILTER (WHERE h.minutes = 10) AS live_at_10,
       min(snap.fetched_at) FILTER (WHERE h.minutes = 20) AS live_at_20
FROM a_step st
CROSS JOIN (VALUES (5), (10), (20)) h(minutes)
CROSS JOIN LATERAL (
  SELECT r.fetched_at FROM rt_snapshot r
  WHERE r.source = 'production'
    AND r.fetched_at >= greatest(st.since, st.value - make_interval(mins => h.minutes))
  ORDER BY r.fetched_at LIMIT 1
) snap
WHERE st.until IS NULL OR snap.fetched_at < st.until
GROUP BY st.a_trip_id, st.a_service_date, st.a_stop_key_from_id, st.a_stop_key;

CREATE TEMP TABLE transfer_row AS
SELECT c.a_service_date AS service_date,
       c.a_trip_id, c.a_route_id, am.mode AS a_mode, am.line AS a_line, c.from_stop_id,
       c.b_trip_id, c.b_route_id, bm.mode AS b_mode, bm.line AS b_line, c.to_stop_id, c.b_last_stop_id,
       c.min_transfer_time, c.walk_from_timetable,
       c.a_arr_plan, c.b_dep_plan, c.a_arr, c.b_dep,
       fa5.value AS a_fc_5, fb5.value AS b_fc_5,
       fa10.value AS a_fc_10, fb10.value AS b_fc_10,
       fa20.value AS a_fc_20, fb20.value AS b_fc_20,
       lm.live_at_5, la5.value AS a_fc_live_5, lb5.value AS b_fc_live_5,
       lm.live_at_10, la10.value AS a_fc_live_10, lb10.value AS b_fc_live_10,
       lm.live_at_20, la20.value AS a_fc_live_20, lb20.value AS b_fc_live_20
FROM connection c
LEFT JOIN live_moment lm
  ON lm.a_trip_id = c.a_trip_id AND lm.a_service_date = c.a_service_date
 AND lm.a_stop_key_from_id = c.a_stop_key_from_id AND lm.a_stop_key = c.a_stop_key
LEFT JOIN LATERAL (
  SELECT CASE r.route_type
           WHEN 109 THEN 'S-Bahn' WHEN 400 THEN 'U-Bahn' WHEN 900 THEN 'Tram'
           WHEN 3 THEN 'Bus' WHEN 700 THEN 'Bus' WHEN 1000 THEN 'Ferry' ELSE 'Regional'
         END AS mode,
         r.route_short_name AS line
  FROM gtfs_route r WHERE r.route_id = c.a_route_id ORDER BY r.feed_id DESC LIMIT 1
) am ON true
LEFT JOIN LATERAL (
  SELECT CASE r.route_type
           WHEN 109 THEN 'S-Bahn' WHEN 400 THEN 'U-Bahn' WHEN 900 THEN 'Tram'
           WHEN 3 THEN 'Bus' WHEN 700 THEN 'Bus' WHEN 1000 THEN 'Ferry' ELSE 'Regional'
         END AS mode,
         r.route_short_name AS line
  FROM gtfs_route r WHERE r.route_id = c.b_route_id ORDER BY r.feed_id DESC LIMIT 1
) bm ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.a_trip_id AND x.service_date = c.a_service_date
    AND x.stop_key_from_id = c.a_stop_key_from_id AND x.stop_key = c.a_stop_key
    AND x.fetched_at <= c.a_arr - interval '5 minutes'
  ORDER BY x.fetched_at DESC LIMIT 1
) fa5 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.b_trip_id AND x.service_date = c.b_service_date
    AND x.stop_key_from_id = c.b_stop_key_from_id AND x.stop_key = c.b_stop_key
    AND x.fetched_at <= c.a_arr - interval '5 minutes'
  ORDER BY x.fetched_at DESC LIMIT 1
) fb5 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.a_trip_id AND x.service_date = c.a_service_date
    AND x.stop_key_from_id = c.a_stop_key_from_id AND x.stop_key = c.a_stop_key
    AND x.fetched_at <= c.a_arr - interval '10 minutes'
  ORDER BY x.fetched_at DESC LIMIT 1
) fa10 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.b_trip_id AND x.service_date = c.b_service_date
    AND x.stop_key_from_id = c.b_stop_key_from_id AND x.stop_key = c.b_stop_key
    AND x.fetched_at <= c.a_arr - interval '10 minutes'
  ORDER BY x.fetched_at DESC LIMIT 1
) fb10 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.a_trip_id AND x.service_date = c.a_service_date
    AND x.stop_key_from_id = c.a_stop_key_from_id AND x.stop_key = c.a_stop_key
    AND x.fetched_at <= c.a_arr - interval '20 minutes'
  ORDER BY x.fetched_at DESC LIMIT 1
) fa20 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.b_trip_id AND x.service_date = c.b_service_date
    AND x.stop_key_from_id = c.b_stop_key_from_id AND x.stop_key = c.b_stop_key
    AND x.fetched_at <= c.a_arr - interval '20 minutes'
  ORDER BY x.fetched_at DESC LIMIT 1
) fb20 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.a_trip_id AND x.service_date = c.a_service_date
    AND x.stop_key_from_id = c.a_stop_key_from_id AND x.stop_key = c.a_stop_key
    AND x.fetched_at <= lm.live_at_5
  ORDER BY x.fetched_at DESC LIMIT 1
) la5 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.b_trip_id AND x.service_date = c.b_service_date
    AND x.stop_key_from_id = c.b_stop_key_from_id AND x.stop_key = c.b_stop_key
    AND x.fetched_at <= lm.live_at_5
  ORDER BY x.fetched_at DESC LIMIT 1
) lb5 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.a_trip_id AND x.service_date = c.a_service_date
    AND x.stop_key_from_id = c.a_stop_key_from_id AND x.stop_key = c.a_stop_key
    AND x.fetched_at <= lm.live_at_10
  ORDER BY x.fetched_at DESC LIMIT 1
) la10 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.b_trip_id AND x.service_date = c.b_service_date
    AND x.stop_key_from_id = c.b_stop_key_from_id AND x.stop_key = c.b_stop_key
    AND x.fetched_at <= lm.live_at_10
  ORDER BY x.fetched_at DESC LIMIT 1
) lb10 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.a_trip_id AND x.service_date = c.a_service_date
    AND x.stop_key_from_id = c.a_stop_key_from_id AND x.stop_key = c.a_stop_key
    AND x.fetched_at <= lm.live_at_20
  ORDER BY x.fetched_at DESC LIMIT 1
) la20 ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = c.b_trip_id AND x.service_date = c.b_service_date
    AND x.stop_key_from_id = c.b_stop_key_from_id AND x.stop_key = c.b_stop_key
    AND x.fetched_at <= lm.live_at_20
  ORDER BY x.fetched_at DESC LIMIT 1
) lb20 ON true
WHERE NOT c.b_cancelled;
