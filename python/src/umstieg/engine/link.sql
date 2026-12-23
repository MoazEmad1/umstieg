UPDATE engine.watch w
SET {side}_trip_id = m.trip_id, {side}_service_date = m.service_date,
    {side}_stop_key_from_id = m.stop_key_from_id, {side}_stop_key = m.stop_key
FROM (
  SELECT DISTINCT ON (w.watch_id) w.watch_id, l.trip_id, l.service_date, l.stop_key_from_id, l.stop_key
  FROM engine.watch w
  JOIN rt_stop_time_latest l
    ON l.source = 'production' AND l.stop_id = w.{side}_stop_id
   AND l.service_date BETWEEN (w.{side}_{plan} AT TIME ZONE 'Europe/Berlin')::date - 1
                          AND (w.{side}_{plan} AT TIME ZONE 'Europe/Berlin')::date
   AND date_trunc('minute', l.{event}_time - make_interval(secs => coalesce(l.{event}_delay, 0)))
     = date_trunc('minute', w.{side}_{plan})
  JOIN rt_trip_latest t
    ON t.source = l.source AND t.trip_id = l.trip_id AND t.service_date = l.service_date
   AND t.route_id = w.{side}_route_id
  LEFT JOIN LATERAL (
    SELECT e.stop_id AS last_stop_id FROM rt_stop_time_latest e
    WHERE e.source = l.source AND e.trip_id = l.trip_id AND e.service_date = l.service_date
      AND e.stop_id IS NOT NULL
    ORDER BY coalesce(e.arrival_time, e.departure_time) DESC NULLS LAST,
             e.stop_sequence DESC NULLS LAST, e.stop_key_from_id DESC, e.stop_key DESC
    LIMIT 1
  ) te ON '{side}' = 'b'
  WHERE w.watch_id = ANY(%(watch_ids)s)
    AND (
      SELECT c.{event}_delay FROM rt_stop_time_latest c
      JOIN rt_trip_latest ct
        ON ct.source = c.source AND ct.trip_id = c.trip_id AND ct.service_date = c.service_date
      WHERE c.source = 'production' AND c.trip_id = w.{side}_trip_id AND c.service_date = w.{side}_service_date
        AND c.stop_key_from_id = w.{side}_stop_key_from_id AND c.stop_key = w.{side}_stop_key
        AND c.schedule_relationship IS DISTINCT FROM 'SKIPPED'
        AND ct.schedule_relationship IS DISTINCT FROM 'CANCELED'
    ) IS NULL
  ORDER BY w.watch_id, (te.last_stop_id = w.b_last_stop_id) DESC NULLS LAST,
           CASE WHEN t.schedule_relationship = 'CANCELED' OR l.schedule_relationship = 'SKIPPED' THEN 2
                WHEN l.{event}_delay IS NULL THEN 3 ELSE 1 END,
           (l.trip_id = w.{side}_trip_id) DESC NULLS LAST, l.trip_id
) m
WHERE w.watch_id = m.watch_id
