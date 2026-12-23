WITH latest_feed AS (
  SELECT max(feed_id) AS feed_id FROM gtfs_feed
),
w AS (
  SELECT * FROM engine.watch WHERE watch_id = ANY(%(watch_ids)s)
),
plan AS (
  SELECT watch_id, a_stop_id AS from_stop_id, a_arr_plan, b_stop_id AS to_stop_id, b_dep_plan,
         a_route_id, b_route_id, b_last_stop_id AS last_stop_id
  FROM w
),
station AS (
  SELECT p.watch_id,
         coalesce(sx.parent_station, substring(p.from_stop_id FROM '^(de:[0-9]+:[0-9]+)'), p.from_stop_id) AS from_station,
         coalesce(sy.parent_station, substring(p.to_stop_id FROM '^(de:[0-9]+:[0-9]+)'), p.to_stop_id) AS to_station,
         (SELECT max(t.min_transfer_time) FROM gtfs_transfer t
           WHERE t.feed_id = (SELECT feed_id FROM latest_feed)
             AND t.transfer_type = 2 AND t.min_transfer_time IS NOT NULL
             AND t.from_route_id IS NULL AND t.to_route_id IS NULL
             AND t.from_trip_id IS NULL AND t.to_trip_id IS NULL
             AND t.from_stop_id = p.from_stop_id AND t.to_stop_id = p.to_stop_id) AS listed
  FROM plan p
  LEFT JOIN gtfs_stop sx ON sx.feed_id = (SELECT feed_id FROM latest_feed) AND sx.stop_id = p.from_stop_id
  LEFT JOIN gtfs_stop sy ON sy.feed_id = (SELECT feed_id FROM latest_feed) AND sy.stop_id = p.to_stop_id
)
SELECT w.watch_id, w.walk_seconds,
       p.a_route_id, am.mode AS a_mode, p.from_stop_id,
       p.b_route_id, bm.mode AS b_mode, p.to_stop_id, p.last_stop_id AS b_last_stop_id,
       coalesce(s.listed, CASE WHEN s.from_station = s.to_station THEN 180 END) AS min_transfer_time,
       s.listed IS NOT NULL AS walk_from_timetable,
       p.a_arr_plan, p.b_dep_plan,
       fa.value AS a_fc, fb.value AS b_fc,
       oa.state AS a_off, ob.state AS b_off,
       coalesce(la.value, p.a_arr_plan) AS a_last, coalesce(lb.value, p.b_dep_plan) AS b_last,
       w.cancelled_at
FROM w
JOIN plan p ON p.watch_id = w.watch_id
JOIN station s ON s.watch_id = w.watch_id
LEFT JOIN LATERAL (
  SELECT CASE r.route_type
           WHEN 109 THEN 'S-Bahn' WHEN 400 THEN 'U-Bahn' WHEN 900 THEN 'Tram'
           WHEN 3 THEN 'Bus' WHEN 700 THEN 'Bus' WHEN 1000 THEN 'Ferry' ELSE 'Regional'
         END AS mode
  FROM gtfs_route r WHERE r.route_id = p.a_route_id ORDER BY r.feed_id DESC LIMIT 1
) am ON true
LEFT JOIN LATERAL (
  SELECT CASE r.route_type
           WHEN 109 THEN 'S-Bahn' WHEN 400 THEN 'U-Bahn' WHEN 900 THEN 'Tram'
           WHEN 3 THEN 'Bus' WHEN 700 THEN 'Bus' WHEN 1000 THEN 'Ferry' ELSE 'Regional'
         END AS mode
  FROM gtfs_route r WHERE r.route_id = p.b_route_id ORDER BY r.feed_id DESC LIMIT 1
) bm ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value, x.schedule_relationship AS relationship
  FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = w.a_trip_id AND x.service_date = w.a_service_date
    AND x.stop_key_from_id = w.a_stop_key_from_id AND x.stop_key = w.a_stop_key
    AND x.fetched_at <= %(fetched_at)s
  ORDER BY x.fetched_at DESC LIMIT 1
) fa ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value, x.schedule_relationship AS relationship
  FROM rt_stop_time_change x
  WHERE x.source = 'production' AND x.trip_id = w.b_trip_id AND x.service_date = w.b_service_date
    AND x.stop_key_from_id = w.b_stop_key_from_id AND x.stop_key = w.b_stop_key
    AND x.fetched_at <= %(fetched_at)s
  ORDER BY x.fetched_at DESC LIMIT 1
) fb ON true
LEFT JOIN LATERAL (
  SELECT CASE
    WHEN (SELECT x.schedule_relationship FROM rt_trip_change x
          WHERE x.source = 'production' AND x.trip_id = w.a_trip_id AND x.service_date = w.a_service_date
            AND x.fetched_at <= %(fetched_at)s
          ORDER BY x.fetched_at DESC LIMIT 1) = 'CANCELED' THEN 'cancelled'
    WHEN fa.relationship = 'SKIPPED' THEN 'skipped'
  END AS state
) oa ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.arrival_time, x.departure_time) AS value FROM rt_stop_time_change x
  WHERE oa.state IS NOT NULL
    AND x.source = 'production' AND x.trip_id = w.a_trip_id AND x.service_date = w.a_service_date
    AND x.stop_key_from_id = w.a_stop_key_from_id AND x.stop_key = w.a_stop_key
    AND x.fetched_at <= %(fetched_at)s AND x.arrival_delay IS NOT NULL
  ORDER BY x.fetched_at DESC LIMIT 1
) la ON true
LEFT JOIN LATERAL (
  SELECT CASE
    WHEN (SELECT x.schedule_relationship FROM rt_trip_change x
          WHERE x.source = 'production' AND x.trip_id = w.b_trip_id AND x.service_date = w.b_service_date
            AND x.fetched_at <= %(fetched_at)s
          ORDER BY x.fetched_at DESC LIMIT 1) = 'CANCELED' THEN 'cancelled'
    WHEN fb.relationship = 'SKIPPED' THEN 'skipped'
  END AS state
) ob ON true
LEFT JOIN LATERAL (
  SELECT coalesce(x.departure_time, x.arrival_time) AS value FROM rt_stop_time_change x
  WHERE ob.state IS NOT NULL
    AND x.source = 'production' AND x.trip_id = w.b_trip_id AND x.service_date = w.b_service_date
    AND x.stop_key_from_id = w.b_stop_key_from_id AND x.stop_key = w.b_stop_key
    AND x.fetched_at <= %(fetched_at)s AND x.departure_delay IS NOT NULL
  ORDER BY x.fetched_at DESC LIMIT 1
) lb ON true
ORDER BY w.watch_id;
