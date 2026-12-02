\pset footer off

CREATE TEMP TABLE report_day AS
SELECT unnest(string_to_array(:'days', ','))::date AS day;

CREATE TEMP TABLE candidate AS
SELECT d.day, l.trip_id, l.service_date, l.stop_key_from_id, l.stop_key,
       coalesce(l.departure_time, l.arrival_time) AS actual,
       CASE WHEN l.departure_time IS NOT NULL THEN l.departure_delay ELSE l.arrival_delay END AS delay,
       l.schedule_relationship AS stop_status,
       t.schedule_relationship AS trip_status,
       t.route_id
FROM report_day d
JOIN rt_stop_time_latest l
  ON l.source = 'production'
 AND l.service_date BETWEEN d.day - 1 AND d.day + 1
 AND coalesce(l.departure_time, l.arrival_time) >= d.day::timestamp AT TIME ZONE 'UTC' + interval '30 minutes'
 AND coalesce(l.departure_time, l.arrival_time) < d.day::timestamp AT TIME ZONE 'UTC' + interval '23 hours 45 minutes'
LEFT JOIN rt_trip_latest t
  ON t.source = l.source AND t.trip_id = l.trip_id AND t.service_date = l.service_date;

\echo
\echo Stop events in the window and why some are left out
SELECT day,
       count(*) AS in_window,
       count(*) FILTER (WHERE trip_status = 'CANCELED') AS trip_cancelled,
       count(*) FILTER (WHERE trip_status IS DISTINCT FROM 'CANCELED' AND stop_status IN ('SKIPPED', 'NO_DATA')) AS skipped_or_no_data,
       count(*) FILTER (WHERE trip_status IS DISTINCT FROM 'CANCELED' AND stop_status IS DISTINCT FROM 'SKIPPED'
                          AND stop_status IS DISTINCT FROM 'NO_DATA' AND delay IS NULL) AS no_delay,
       count(*) FILTER (WHERE trip_status IS DISTINCT FROM 'CANCELED' AND stop_status IS DISTINCT FROM 'SKIPPED'
                          AND stop_status IS DISTINCT FROM 'NO_DATA' AND delay IS NOT NULL) AS kept
FROM candidate
GROUP BY day
ORDER BY day;

CREATE TEMP TABLE event AS
SELECT c.day, c.trip_id, c.service_date, c.stop_key_from_id, c.stop_key, c.actual,
       c.actual - make_interval(secs => c.delay) AS timetable,
       coalesce(m.mode, 'Unknown') AS mode,
       coalesce(m.line, 'Unknown') AS line
FROM candidate c
LEFT JOIN LATERAL (
  SELECT CASE r.route_type
           WHEN 109 THEN 'S-Bahn' WHEN 400 THEN 'U-Bahn' WHEN 900 THEN 'Tram'
           WHEN 3 THEN 'Bus' WHEN 700 THEN 'Bus' WHEN 1000 THEN 'Ferry' ELSE 'Regional'
         END AS mode,
         r.route_short_name AS line
  FROM gtfs_route r WHERE r.route_id = c.route_id ORDER BY r.feed_id DESC LIMIT 1
) m ON true
WHERE c.trip_status IS DISTINCT FROM 'CANCELED'
  AND c.stop_status IS DISTINCT FROM 'SKIPPED'
  AND c.stop_status IS DISTINCT FROM 'NO_DATA'
  AND c.delay IS NOT NULL;

CREATE TEMP TABLE forecast AS
SELECT e.day, e.mode, e.line, h.minutes,
       f.value IS NULL AS no_forecast,
       extract(epoch FROM coalesce(f.value, e.timetable) - e.actual) AS feed_error,
       extract(epoch FROM e.timetable - e.actual) AS timetable_error
FROM event e
CROSS JOIN (VALUES (5), (10), (20)) AS h(minutes)
LEFT JOIN LATERAL (
  SELECT coalesce(c.departure_time, c.arrival_time) AS value
  FROM rt_stop_time_change c
  WHERE c.source = 'production'
    AND c.trip_id = e.trip_id
    AND c.service_date = e.service_date
    AND c.stop_key_from_id = e.stop_key_from_id
    AND c.stop_key = e.stop_key
    AND c.fetched_at <= e.actual - make_interval(mins => h.minutes)
  ORDER BY c.fetched_at DESC
  LIMIT 1
) f ON true;

\echo
\echo Error by day, mode and minutes ahead. Error is forecast minus actual in seconds; early_60 means the train left at least 60 s before the forecast.
SELECT coalesce(day::text, 'both') AS day,
       coalesce(mode, 'All') AS mode,
       minutes,
       count(*) AS events,
       round(avg(abs(feed_error))) AS mae,
       round(percentile_cont(0.9) WITHIN GROUP (ORDER BY abs(feed_error))) AS p90,
       round(100.0 * avg((abs(feed_error) <= 60)::int), 2) AS within_60,
       round(100.0 * avg((feed_error >= 60)::int), 2) AS early_60,
       round(100.0 * avg(no_forecast::int), 2) AS no_forecast,
       round(avg(abs(timetable_error))) AS tt_mae,
       round(percentile_cont(0.9) WITHIN GROUP (ORDER BY abs(timetable_error))) AS tt_p90,
       round(100.0 * avg((abs(timetable_error) <= 60)::int), 2) AS tt_within_60,
       round(100.0 * avg((timetable_error >= 60)::int), 2) AS tt_early_60
FROM forecast
GROUP BY GROUPING SETS ((day, mode, minutes), (day, minutes), (mode, minutes), (minutes))
ORDER BY day NULLS LAST, mode NULLS FIRST, minutes;

\echo
\echo Error by line, for lines with at least 500 stop events that day
SELECT day, mode, line,
       count(*) / 3 AS events,
       round(avg(abs(feed_error)) FILTER (WHERE minutes = 5)) AS mae_5,
       round(avg(abs(feed_error)) FILTER (WHERE minutes = 10)) AS mae_10,
       round(avg(abs(feed_error)) FILTER (WHERE minutes = 20)) AS mae_20,
       round(100.0 * avg((feed_error >= 60)::int) FILTER (WHERE minutes = 10), 2) AS early_60_at_10,
       round(avg(abs(timetable_error)) FILTER (WHERE minutes = 10)) AS tt_mae
FROM forecast
GROUP BY day, mode, line
HAVING count(*) / 3 >= 500
ORDER BY day, mode, line;

CREATE SCHEMA IF NOT EXISTS report;

CREATE TABLE IF NOT EXISTS report.forecast_error (
    day          date    NOT NULL,
    mode         text    NOT NULL,
    minutes      integer NOT NULL,
    events       bigint  NOT NULL,
    mae          numeric NOT NULL,
    early_60     numeric NOT NULL,
    no_forecast  numeric NOT NULL,
    tt_mae       numeric NOT NULL,
    tt_early_60  numeric NOT NULL,
    PRIMARY KEY (day, mode, minutes)
);

DELETE FROM report.forecast_error WHERE day IN (SELECT day FROM report_day);

INSERT INTO report.forecast_error
SELECT day, coalesce(mode, 'All'), minutes, count(*),
       avg(abs(feed_error)),
       100.0 * avg((feed_error >= 60)::int),
       100.0 * avg(no_forecast::int),
       avg(abs(timetable_error)),
       100.0 * avg((timetable_error >= 60)::int)
FROM forecast
GROUP BY GROUPING SETS ((day, mode, minutes), (day, minutes));
