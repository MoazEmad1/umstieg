CREATE TEMP TABLE counted AS
WITH route AS (
  SELECT DISTINCT ON (route_id) route_id,
         CASE route_type
           WHEN 109 THEN 'S-Bahn' WHEN 400 THEN 'U-Bahn' WHEN 900 THEN 'Tram'
           WHEN 3 THEN 'Bus' WHEN 700 THEN 'Bus' WHEN 1000 THEN 'Ferry' ELSE 'Regional'
         END AS mode
  FROM gtfs_route
  ORDER BY route_id, feed_id DESC
)
SELECT c.a_route_id, c.from_stop_id, c.b_route_id, c.b_last_stop_id, c.to_stop_id,
       am.mode AS a_mode, bm.mode AS b_mode,
       floor((extract(epoch FROM c.b_dep_plan - c.a_arr_plan) - c.min_transfer_time) / 60)::bigint AS slack_min,
       count(*) AS n,
       count(*) FILTER (WHERE c.b_dep - c.a_arr >= make_interval(secs => c.min_transfer_time)) AS held
FROM connection c
LEFT JOIN route am ON am.route_id = c.a_route_id
LEFT JOIN route bm ON bm.route_id = c.b_route_id
WHERE NOT c.b_cancelled
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8;
