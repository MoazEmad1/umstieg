package io.github.moazemad1.umstieg.rider;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.Collection;
import java.util.HashMap;
import java.util.Map;

import org.springframework.jdbc.core.simple.JdbcClient;

public class LiveTimes {

    enum Event {
        ARRIVAL, DEPARTURE
    }

    record Live(Instant expected, boolean cancelled) {
        static final Live NONE = new Live(null, false);
    }

    record Board(Map<String, Live> times) {
        Live get(String routeId, String stopId, Instant planned) {
            return times.getOrDefault(key(routeId, stopId, planned), Live.NONE);
        }
    }

    private static final String SQL = """
            SELECT DISTINCT ON (t.route_id, l.stop_id, p.planned)
                   t.route_id, l.stop_id, p.planned, l.EVENT_time AS expected, l.EVENT_delay AS delay, o.cancelled
            FROM rt_stop_time_latest l
            JOIN rt_trip_latest t
              ON t.source = l.source AND t.trip_id = l.trip_id AND t.service_date = l.service_date
            CROSS JOIN LATERAL (
              SELECT date_trunc('minute', l.EVENT_time - make_interval(secs => coalesce(l.EVENT_delay, 0))) AS planned
            ) p
            CROSS JOIN LATERAL (
              SELECT coalesce(t.schedule_relationship = 'CANCELED', false)
                     OR coalesce(l.schedule_relationship = 'SKIPPED', false) AS cancelled
            ) o
            WHERE l.source = 'production' AND l.stop_id = ANY(:stops)
              AND l.service_date BETWEEN (:from AT TIME ZONE 'Europe/Berlin')::date - 1
                                     AND (:until AT TIME ZONE 'Europe/Berlin')::date
              AND p.planned BETWEEN date_trunc('minute', :from) AND :until
            ORDER BY t.route_id, l.stop_id, p.planned,
                     CASE WHEN o.cancelled THEN 2 WHEN l.EVENT_delay IS NULL THEN 3 ELSE 1 END, l.trip_id
            """;

    private final JdbcClient jdbc;

    public LiveTimes(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    Board board(Event event, Collection<String> stopIds, Instant from, Instant until) {
        Map<String, Live> times = new HashMap<>();
        if (stopIds.isEmpty()) {
            return new Board(times);
        }
        jdbc.sql(SQL.replace("EVENT", event.name().toLowerCase()))
                .param("stops", stopIds.stream().distinct().toArray(String[]::new))
                .param("from", from.atOffset(ZoneOffset.UTC))
                .param("until", until.atOffset(ZoneOffset.UTC))
                .query(rs -> {
                    boolean cancelled = rs.getBoolean("cancelled");
                    boolean live = !cancelled && rs.getObject("delay") != null;
                    times.put(key(rs.getString("route_id"), rs.getString("stop_id"),
                                    rs.getObject("planned", OffsetDateTime.class).toInstant()),
                            new Live(live ? rs.getObject("expected", OffsetDateTime.class).toInstant() : null, cancelled));
                });
        return new Board(times);
    }

    private static String key(String routeId, String stopId, Instant planned) {
        return routeId + "|" + stopId + "|" + planned.truncatedTo(ChronoUnit.MINUTES);
    }
}
