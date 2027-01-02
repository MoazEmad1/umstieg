package io.github.moazemad1.umstieg.timetable;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;

public class Timetable {

    private static final int DEFAULT_WALK_SECONDS = 180;

    private static final String DAYS = """
            WITH day AS MATERIALIZED (
              SELECT d::date AS service_date,
                     (d::date + time '12:00') AT TIME ZONE 'Europe/Berlin' - interval '12 hours' AS midnight
              FROM generate_series((:from AT TIME ZONE 'Europe/Berlin')::date - 1,
                                   (:until AT TIME ZONE 'Europe/Berlin')::date, interval '1 day') d
            )""";

    private static final String RUNS = """
            LEFT JOIN gtfs_calendar k ON k.feed_id = :feed AND k.service_id = t.service_id
            LEFT JOIN gtfs_calendar_date e
              ON e.feed_id = :feed AND e.service_id = t.service_id AND e.date = c.service_date
            CROSS JOIN LATERAL (
              SELECT CASE WHEN g.route_type IN (109, 400) THEN date_trunc('minute', c.at) ELSE c.at END AS planned
            ) p
            WHERE coalesce(e.exception_type = 1,
                    c.service_date BETWEEN k.start_date AND k.end_date
                    AND (ARRAY[k.monday, k.tuesday, k.wednesday, k.thursday, k.friday, k.saturday, k.sunday])
                        [extract(isodow FROM c.service_date)::int], false)
              AND p.planned BETWEEN :from AND :until
            """;

    private static final String ARRIVALS = DAYS + """
            , call AS MATERIALIZED (
              SELECT d.service_date, d.midnight + make_interval(secs => s.arrival_time) AS at, s.*
              FROM day d
              CROSS JOIN unnest(:stops::text[]) u (stop_id)
              CROSS JOIN LATERAL (
                SELECT x.trip_id, x.stop_sequence, x.stop_id, x.arrival_time FROM gtfs_stop_time x
                WHERE x.feed_id = :feed AND x.stop_id = u.stop_id
                  AND x.departure_time BETWEEN extract(epoch FROM :from - d.midnight)::int
                                           AND extract(epoch FROM :until - d.midnight)::int + 3600
                  AND coalesce(x.drop_off_type, 0) <> 1
                OFFSET 0
              ) s
            )
            SELECT * FROM (
              SELECT DISTINCT ON (t.route_id, c.stop_id, p.planned, t.trip_headsign)
                     t.route_id, g.route_short_name, g.route_type, t.trip_headsign, c.stop_id, o.platform_code, p.planned
              FROM call c
              JOIN gtfs_trip t ON t.feed_id = :feed AND t.trip_id = c.trip_id
              JOIN gtfs_route g ON g.feed_id = :feed AND g.route_id = t.route_id
              JOIN gtfs_stop o ON o.feed_id = :feed AND o.stop_id = c.stop_id
            """ + RUNS + """
                AND EXISTS (SELECT 1 FROM gtfs_stop_time f
                            WHERE f.feed_id = :feed AND f.trip_id = c.trip_id AND f.stop_sequence < c.stop_sequence)
              ORDER BY t.route_id, c.stop_id, p.planned, t.trip_headsign
            ) a
            ORDER BY planned, route_short_name, trip_headsign, stop_id
            """;

    private static final String WALKS = """
            WITH listed AS (
              SELECT to_stop_id, max(min_transfer_time) AS walk FROM gtfs_transfer
              WHERE feed_id = :feed AND from_stop_id = :stop AND transfer_type = 2 AND min_transfer_time IS NOT NULL
                AND from_route_id IS NULL AND to_route_id IS NULL AND from_trip_id IS NULL AND to_trip_id IS NULL
              GROUP BY to_stop_id
            ), platform AS (
              SELECT stop_id,
                     coalesce(parent_station, substring(stop_id FROM '^(de:[0-9]+:[0-9]+)'), stop_id) AS station
              FROM gtfs_stop WHERE feed_id = :feed
            )
            SELECT p.stop_id, l.walk
            FROM platform p
            LEFT JOIN listed l ON l.to_stop_id = p.stop_id
            WHERE l.walk IS NOT NULL OR p.station = (SELECT station FROM platform WHERE stop_id = :stop)
            """;

    private static final String DEPARTURES = DAYS + """
            , call AS MATERIALIZED (
              SELECT d.service_date, d.midnight + make_interval(secs => s.departure_time) AS at, s.*
              FROM day d
              CROSS JOIN unnest(:stops::text[]) u (stop_id)
              CROSS JOIN LATERAL (
                SELECT x.trip_id, x.stop_sequence, x.stop_id, x.departure_time FROM gtfs_stop_time x
                WHERE x.feed_id = :feed AND x.stop_id = u.stop_id
                  AND x.departure_time BETWEEN extract(epoch FROM :from - d.midnight)::int
                                           AND extract(epoch FROM :until - d.midnight)::int + 60
                  AND coalesce(x.pickup_type, 0) <> 1
                OFFSET 0
              ) s
            )
            SELECT * FROM (
              SELECT DISTINCT ON (t.route_id, c.stop_id, p.planned, l.last_stop_id)
                     t.route_id, g.route_short_name, g.route_type, t.trip_headsign, c.stop_id, o.stop_name,
                     o.platform_code, p.planned, l.last_stop_id
              FROM call c
              JOIN gtfs_trip t ON t.feed_id = :feed AND t.trip_id = c.trip_id
              JOIN gtfs_route g ON g.feed_id = :feed AND g.route_id = t.route_id
              JOIN gtfs_stop o ON o.feed_id = :feed AND o.stop_id = c.stop_id
              CROSS JOIN LATERAL (
                SELECT z.stop_id AS last_stop_id, z.stop_sequence AS last_sequence FROM gtfs_stop_time z
                WHERE z.feed_id = :feed AND z.trip_id = c.trip_id
                ORDER BY z.stop_sequence DESC LIMIT 1
              ) l
            """ + RUNS + """
                AND l.last_sequence > c.stop_sequence
                AND t.route_id <> :route
              ORDER BY t.route_id, c.stop_id, p.planned, l.last_stop_id, t.trip_headsign
            ) b
            ORDER BY planned, route_short_name, trip_headsign, stop_id
            """;

    private final JdbcClient jdbc;
    private final long feedId;

    private Timetable(JdbcClient jdbc, long feedId) {
        this.jdbc = jdbc;
        this.feedId = feedId;
    }

    public static Timetable latest(JdbcClient jdbc) {
        long feedId = jdbc.sql("SELECT feed_id FROM gtfs_feed ORDER BY feed_id DESC LIMIT 1")
                .query(Long.class)
                .optional()
                .orElseThrow(() -> new IllegalStateException("no timetable loaded"));
        return new Timetable(jdbc, feedId);
    }

    public long feedId() {
        return feedId;
    }

    public List<Station> stations() {
        return jdbc.sql("""
                SELECT s.stop_name, array_agg(s.stop_id ORDER BY s.stop_id) AS stop_ids
                FROM gtfs_stop s
                WHERE s.feed_id = :feed AND s.stop_name IS NOT NULL
                  AND EXISTS (SELECT 1 FROM gtfs_stop_time t WHERE t.feed_id = :feed AND t.stop_id = s.stop_id)
                GROUP BY s.stop_name
                ORDER BY s.stop_name""")
                .param("feed", feedId)
                .query((rs, row) -> new Station(rs.getString("stop_name"),
                        Arrays.asList((String[]) rs.getArray("stop_ids").getArray())))
                .list();
    }

    public List<Arrival> arrivals(Station station, Instant from, Instant until) {
        return jdbc.sql(ARRIVALS)
                .param("feed", feedId)
                .param("stops", station.stopIds().toArray(String[]::new))
                .param("from", utc(from))
                .param("until", utc(until))
                .query((rs, row) -> new Arrival(rs.getString("route_id"), rs.getString("route_short_name"),
                        Mode.of(rs.getInt("route_type")), rs.getString("trip_headsign"), rs.getString("stop_id"),
                        rs.getString("platform_code"), planned(rs)))
                .list();
    }

    public List<Departure> departures(Arrival arrival, Instant until) {
        Map<String, Integer> walks = walksFrom(arrival.stopId());
        return jdbc.sql(DEPARTURES)
                .param("feed", feedId)
                .param("stops", walks.keySet().toArray(String[]::new))
                .param("route", arrival.routeId())
                .param("from", utc(arrival.planned()))
                .param("until", utc(until))
                .query((rs, row) -> {
                    Integer listed = walks.get(rs.getString("stop_id"));
                    return new Departure(rs.getString("route_id"), rs.getString("route_short_name"),
                            Mode.of(rs.getInt("route_type")), rs.getString("trip_headsign"), rs.getString("stop_id"),
                            rs.getString("stop_name"), rs.getString("platform_code"), planned(rs),
                            rs.getString("last_stop_id"), listed == null ? DEFAULT_WALK_SECONDS : listed, listed != null);
                })
                .list();
    }

    public boolean isChange(String fromStopId, String toStopId) {
        return walksFrom(fromStopId).containsKey(toStopId);
    }

    public Optional<Place> middle(List<String> stopIds) {
        return jdbc.sql("""
                SELECT stop_lat, stop_lon FROM (
                  SELECT stop_id, stop_lat, stop_lon, avg(stop_lat) OVER () AS lat, avg(stop_lon) OVER () AS lon
                  FROM gtfs_stop
                  WHERE feed_id = :feed AND stop_id = ANY(:stops) AND stop_lat IS NOT NULL AND stop_lon IS NOT NULL
                ) s
                ORDER BY power(stop_lat - lat, 2) + power((stop_lon - lon) * cos(radians(lat)), 2), stop_id
                LIMIT 1""")
                .param("feed", feedId)
                .param("stops", stopIds.toArray(String[]::new))
                .query((rs, row) -> new Place(rs.getDouble("stop_lat"), rs.getDouble("stop_lon")))
                .optional();
    }

    private Map<String, Integer> walksFrom(String stopId) {
        Map<String, Integer> walks = new HashMap<>();
        jdbc.sql(WALKS).param("feed", feedId).param("stop", stopId)
                .query(rs -> {
                    walks.put(rs.getString("stop_id"), rs.getObject("walk", Integer.class));
                });
        return walks;
    }

    private static Instant planned(ResultSet rs) throws SQLException {
        return rs.getObject("planned", OffsetDateTime.class).toInstant();
    }

    private static OffsetDateTime utc(Instant instant) {
        return instant.atOffset(ZoneOffset.UTC);
    }
}
