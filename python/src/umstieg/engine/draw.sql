CREATE TEMP TABLE running ON COMMIT DROP AS
SELECT x.service_date, s.service_id
FROM draw_day d
CROSS JOIN LATERAL (VALUES (d.day - 1), (d.day), (d.day + 1)) x (service_date)
CROSS JOIN LATERAL (
  SELECT c.service_id FROM gtfs_calendar c
  WHERE c.feed_id = d.feed_id AND x.service_date BETWEEN c.start_date AND c.end_date
    AND (ARRAY[c.monday, c.tuesday, c.wednesday, c.thursday, c.friday, c.saturday, c.sunday])
        [extract(isodow FROM x.service_date)::int]
    AND NOT EXISTS (SELECT 1 FROM gtfs_calendar_date e
                    WHERE e.feed_id = c.feed_id AND e.service_id = c.service_id
                      AND e.date = x.service_date AND e.exception_type = 2)
  UNION
  SELECT e.service_id FROM gtfs_calendar_date e
  WHERE e.feed_id = d.feed_id AND e.date = x.service_date AND e.exception_type = 1
) s;

CREATE TEMP TABLE run ON COMMIT DROP AS
SELECT t.trip_id, t.route_id, r.service_date, g.route_type IN (109, 400) AS rail,
       (r.service_date + time '12:00') AT TIME ZONE 'Europe/Berlin' - interval '12 hours' AS midnight
FROM draw_day d
CROSS JOIN running r
JOIN gtfs_trip t ON t.feed_id = d.feed_id AND t.service_id = r.service_id
JOIN gtfs_route g ON g.feed_id = d.feed_id AND g.route_id = t.route_id;

ANALYZE run;

CREATE TEMP TABLE arrival ON COMMIT DROP AS
SELECT r.trip_id, r.route_id, s.stop_sequence, s.stop_id,
       CASE WHEN r.rail THEN date_trunc('minute', p.arr) ELSE p.arr END AS arr_plan
FROM draw_day d
JOIN run r ON r.service_date = d.day
JOIN gtfs_stop_time s ON s.feed_id = d.feed_id AND s.trip_id = r.trip_id
CROSS JOIN LATERAL (SELECT r.midnight + make_interval(secs => s.arrival_time) AS arr) p
WHERE p.arr IS NOT NULL
  AND ('x' || left(md5(concat_ws('/', d.day, r.trip_id, s.stop_sequence)), 8))::bit(32)::bigint
      % d.arrivals = 0
  AND EXISTS (SELECT 1 FROM gtfs_stop_time f
              WHERE f.feed_id = d.feed_id AND f.trip_id = r.trip_id
                AND f.stop_sequence < s.stop_sequence);

CREATE TEMP TABLE listed_transfer ON COMMIT DROP AS
SELECT t.from_stop_id, t.to_stop_id, max(t.min_transfer_time) AS min_transfer_time
FROM draw_day d
JOIN gtfs_transfer t ON t.feed_id = d.feed_id
WHERE t.transfer_type = 2
  AND t.min_transfer_time IS NOT NULL
  AND t.from_route_id IS NULL AND t.to_route_id IS NULL
  AND t.from_trip_id IS NULL AND t.to_trip_id IS NULL
GROUP BY t.from_stop_id, t.to_stop_id;

CREATE TEMP TABLE platform ON COMMIT DROP AS
SELECT s.stop_id,
       coalesce(s.parent_station, substring(s.stop_id FROM '^(de:[0-9]+:[0-9]+)'), s.stop_id) AS station
FROM draw_day d
JOIN gtfs_stop s ON s.feed_id = d.feed_id;

CREATE TEMP TABLE transfer_pair ON COMMIT DROP AS
SELECT x.stop_id AS from_stop_id, y.stop_id AS to_stop_id,
       coalesce(t.min_transfer_time, 180) AS min_transfer_time
FROM platform x
JOIN platform y ON y.station = x.station
LEFT JOIN listed_transfer t ON t.from_stop_id = x.stop_id AND t.to_stop_id = y.stop_id
WHERE x.stop_id IN (SELECT stop_id FROM arrival)
UNION ALL
SELECT t.from_stop_id, t.to_stop_id, t.min_transfer_time
FROM listed_transfer t
JOIN platform x ON x.stop_id = t.from_stop_id
JOIN platform y ON y.stop_id = t.to_stop_id
WHERE x.station <> y.station
  AND x.stop_id IN (SELECT stop_id FROM arrival);

CREATE TEMP TABLE departure ON COMMIT DROP AS
SELECT r.trip_id, r.service_date, r.route_id, s.stop_sequence, s.stop_id,
       CASE WHEN r.rail THEN date_trunc('minute', p.dep) ELSE p.dep END AS dep_plan
FROM draw_day d
CROSS JOIN run r
JOIN gtfs_stop_time s ON s.feed_id = d.feed_id AND s.trip_id = r.trip_id
CROSS JOIN LATERAL (SELECT r.midnight + make_interval(secs => s.departure_time) AS dep) p
WHERE s.stop_id IN (SELECT to_stop_id FROM transfer_pair)
  AND p.dep >= (SELECT min(arr_plan) FROM arrival)
  AND p.dep < (SELECT max(arr_plan) FROM arrival) + interval '11 minutes'
      + (SELECT make_interval(secs => max(min_transfer_time)) FROM transfer_pair);

CREATE INDEX ON departure (stop_id, dep_plan);
ANALYZE arrival;
ANALYZE transfer_pair;
ANALYZE departure;

CREATE TEMP TABLE trip_end ON COMMIT DROP AS
SELECT t.trip_id, e.stop_id AS last_stop_id, e.stop_sequence AS last_sequence
FROM draw_day d
CROSS JOIN (SELECT DISTINCT trip_id FROM departure) t
CROSS JOIN LATERAL (
  SELECT s.stop_id, s.stop_sequence FROM gtfs_stop_time s
  WHERE s.feed_id = d.feed_id AND s.trip_id = t.trip_id
  ORDER BY s.stop_sequence DESC LIMIT 1
) e;

ANALYZE trip_end;

CREATE TEMP TABLE drawn ON COMMIT DROP AS
SELECT c.*
FROM draw_day d
CROSS JOIN (
  SELECT DISTINCT ON (a.trip_id, a.stop_sequence, b.route_id, e.last_stop_id)
         a.trip_id AS a_trip_id, a.stop_sequence AS a_stop_sequence,
         a.route_id AS a_route_id, a.stop_id AS a_stop_id, a.arr_plan AS a_arr_plan,
         b.route_id AS b_route_id, b.stop_id AS b_stop_id, b.dep_plan AS b_dep_plan,
         e.last_stop_id AS b_last_stop_id
  FROM arrival a
  JOIN transfer_pair p ON p.from_stop_id = a.stop_id
  JOIN departure b
    ON b.stop_id = p.to_stop_id
   AND b.route_id <> a.route_id
   AND b.dep_plan >= a.arr_plan + make_interval(secs => p.min_transfer_time)
   AND b.dep_plan < a.arr_plan + make_interval(secs => p.min_transfer_time) + interval '10 minutes'
  JOIN trip_end e ON e.trip_id = b.trip_id AND e.last_sequence > b.stop_sequence
  ORDER BY a.trip_id, a.stop_sequence, b.route_id, e.last_stop_id,
           b.dep_plan, b.trip_id, b.service_date, b.stop_sequence
) c
WHERE ('x' || left(md5(concat_ws('/', d.day, c.a_trip_id, c.a_stop_sequence, c.b_route_id,
                                 c.b_last_stop_id)), 8))::bit(32)::bigint % d.connections = 0;
