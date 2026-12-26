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
