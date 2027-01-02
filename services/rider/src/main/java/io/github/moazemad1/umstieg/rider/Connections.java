package io.github.moazemad1.umstieg.rider;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.support.TransactionTemplate;

import io.github.moazemad1.umstieg.rider.Connection.State;
import io.github.moazemad1.umstieg.rider.LiveTimes.Board;
import io.github.moazemad1.umstieg.rider.LiveTimes.Event;
import io.github.moazemad1.umstieg.timetable.Arrival;
import io.github.moazemad1.umstieg.timetable.Departure;
import io.github.moazemad1.umstieg.timetable.Mode;
import io.github.moazemad1.umstieg.timetable.Station;
import tools.jackson.databind.json.JsonMapper;

public class Connections {

    private static final Duration SOONEST = Duration.ofMinutes(5);
    private static final Duration LATEST = Duration.ofMinutes(60);
    private static final Duration LONGEST_DELAY = Duration.ofMinutes(45);
    private static final Duration LONGEST_WALK = Duration.ofMinutes(30);
    private static final Duration SPARE = Duration.ofMinutes(10);
    private static final Duration NEXT_WITHIN = Duration.ofMinutes(90);
    private static final int MOST_OPEN = 10;
    static final Duration KEPT = Duration.ofDays(1);

    private static final String SELECT = """
            SELECT c.*, w.a_route_id, w.a_stop_id, w.a_arr_plan, w.b_route_id, w.b_stop_id, w.b_dep_plan,
                   w.b_last_stop_id, w.cancelled_at, s.minutes, s.p, o.sent_at AS alerted_at, a.p IS NOT NULL AS at_risk
            FROM rider.connection c
            JOIN engine.watch w ON w.watch_id = c.watch_id
            LEFT JOIN LATERAL (
              SELECT minutes, p FROM engine.score WHERE watch_id = c.watch_id ORDER BY minutes LIMIT 1
            ) s ON true
            LEFT JOIN engine.alert a ON a.watch_id = c.watch_id
            LEFT JOIN engine.outbox o ON o.watch_id = c.watch_id
            WHERE c.device_id = ? AND w.b_dep_plan > ?
            ORDER BY w.a_arr_plan, c.watch_id
            """;

    private record Row(long id, Leg arrival, Leg departure, int walkSeconds, Double p, Integer minutes,
            Instant cancelledAt, Instant alertedAt, boolean atRisk, Long journeyId, Integer change, Way wayOn) {
    }

    private final JdbcClient jdbc;
    private final TransactionTemplate transactions;
    private final CurrentTimetable current;
    private final LiveTimes live;
    private final JsonMapper json;
    private final Clock clock;

    public Connections(JdbcClient jdbc, TransactionTemplate transactions, CurrentTimetable current, LiveTimes live,
            JsonMapper json, Clock clock) {
        this.jdbc = jdbc;
        this.transactions = transactions;
        this.current = current;
        this.live = live;
        this.json = json;
        this.clock = clock;
    }

    List<Leg> arrivals(Station station) {
        Instant now = clock.instant();
        Instant from = now.minus(LONGEST_DELAY);
        Instant until = now.plus(LATEST);
        Board board = live.board(Event.ARRIVAL, station.stopIds(), from, until);
        return current.timetable().arrivals(station, from, until).stream()
                .map(a -> Leg.of(a, station.name(), board.get(a.routeId(), a.stopId(), a.planned())))
                .filter(a -> !a.time().isBefore(now.plus(SOONEST)))
                .sorted(Comparator.comparing(Leg::time))
                .toList();
    }

    List<Choice> departures(String routeId, String stopId, Instant planned) {
        return departures(arrival(routeId, stopId, planned));
    }

    private List<Choice> departures(Leg arrival) {
        Instant now = clock.instant();
        List<Departure> found = current.timetable().departures(
                asArrival(arrival), arrival.planned().plus(LONGEST_WALK).plus(SPARE)).stream()
                .filter(b -> {
                    Instant ready = arrival.planned().plusSeconds(b.walkSeconds());
                    return !b.planned().isBefore(ready) && b.planned().isBefore(ready.plus(SPARE));
                })
                .toList();
        if (found.isEmpty()) {
            return List.of();
        }
        Board board = live.board(Event.DEPARTURE, found.stream().map(Departure::stopId).toList(),
                found.getFirst().planned(), found.getLast().planned());
        return found.stream()
                .map(b -> new Choice(Leg.of(b, board.get(b.routeId(), b.stopId(), b.planned())), b.walkSeconds(),
                        b.walkListed()))
                .filter(c -> c.departure().time().isAfter(now))
                .toList();
    }

    Connection add(byte[] device, String aRoute, String aStop, Instant aPlanned, String bRoute, String bStop,
            Instant bPlanned, String bLastStop, Integer walkSeconds) {
        Leg arrival = arrival(aRoute, aStop, aPlanned);
        if (tooSoon(arrival)) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "arrives too soon");
        }
        Choice choice = departures(arrival).stream()
                .filter(c -> c.departure().routeId().equals(bRoute) && c.departure().stopId().equals(bStop)
                        && c.departure().planned().equals(bPlanned) && c.departure().lastStopId().equals(bLastStop))
                .findFirst()
                .orElseThrow(() -> new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "unknown departure"));
        int walk = walkSeconds == null ? choice.walkSeconds() : walkSeconds;
        if (walk != choice.walkSeconds()) {
            requireWalk(walk);
        }
        long id = transactions.execute(status -> addOnce(device, arrival, choice.departure(), walk));
        return find(device, id).orElseThrow();
    }

    private long addOnce(byte[] device, Leg a, Leg b, int walk) {
        lock(device);
        for (Row row : rows(device, clock.instant())) {
            if (row.journeyId() == null && same(row.arrival(), a) && same(row.departure(), b) && row.walkSeconds() == walk) {
                return row.id();
            }
        }
        requireRoomFor(device, 1);
        return insert(device, a, b, walk, null, null);
    }

    void lock(byte[] device) {
        jdbc.sql("SELECT 1 FROM rider.device WHERE device_id = ? FOR UPDATE").param(device).query(Integer.class).single();
    }

    void requireRoomFor(byte[] device, int more) {
        if (rows(device, clock.instant()).size() + more > MOST_OPEN) {
            throw new Refused(HttpStatus.CONFLICT, "too many open changes");
        }
    }

    boolean tooSoon(Leg arrival) {
        return arrival.time().isBefore(clock.instant().plus(SOONEST));
    }

    static void requireWalk(int seconds) {
        if (seconds < 60 || seconds > 420) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "walk time must be 1 to 7 minutes");
        }
    }

    long insert(byte[] device, Leg a, Leg b, int walk, Long journeyId, Integer change) {
        long id = jdbc.sql("""
                INSERT INTO engine.watch (a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id, b_dep_plan,
                                          b_last_stop_id, walk_seconds)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING watch_id""")
                .params(a.routeId(), a.stopId(), utc(a.planned()), b.routeId(), b.stopId(), utc(b.planned()),
                        b.lastStopId(), walk)
                .query(Long.class).single();
        jdbc.sql("""
                INSERT INTO rider.connection (watch_id, device_id, a_station, a_line, a_mode, a_towards, a_platform,
                                              b_station, b_line, b_mode, b_towards, b_platform, walk_seconds,
                                              journey_id, change)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""")
                .params(id, device, a.station(), a.line(), a.mode().name(), a.towards(), a.platform(),
                        b.station(), b.line(), b.mode().name(), b.towards(), b.platform(), walk, journeyId, change)
                .update();
        return id;
    }

    Instant checkedAt() {
        return jdbc.sql("SELECT fetched_at FROM engine.progress WHERE source = 'production'")
                .query(OffsetDateTime.class).optional().map(OffsetDateTime::toInstant).orElse(null);
    }

    List<Connection> list(byte[] device) {
        return rows(device, clock.instant().minus(KEPT)).stream().map(this::view).toList();
    }

    Optional<Connection> find(byte[] device, long id) {
        return rows(device, Instant.EPOCH).stream().filter(row -> row.id() == id).findFirst().map(this::view);
    }

    void keepWayOn(long id, Way wayOn) {
        jdbc.sql("UPDATE rider.connection SET way_on = ?::jsonb WHERE watch_id = ?")
                .params(json.writeValueAsString(wayOn), id).update();
    }

    boolean remove(byte[] device, long id) {
        return jdbc.sql("DELETE FROM rider.connection WHERE device_id = ? AND watch_id = ? AND journey_id IS NULL")
                .params(device, id).update() == 1;
    }

    private Connection view(Row row) {
        Leg a = row.arrival().with(live.board(Event.ARRIVAL, List.of(row.arrival().stopId()),
                row.arrival().planned(), row.arrival().planned()));
        Leg b = row.departure().with(live.board(Event.DEPARTURE, List.of(row.departure().stopId()),
                row.departure().planned(), row.departure().planned()));
        State state = state(row, a, b);
        boolean needsNext = row.wayOn() == null
                && (state == State.AT_RISK || state == State.CANCELLED && !a.cancelled());
        return new Connection(row.id(), state, a, b, row.walkSeconds(), Connection.rounded(row.p()), row.minutes(),
                row.alertedAt(), needsNext ? next(a, b, row.walkSeconds()).orElse(null) : null, row.wayOn(), row.journeyId(),
                row.change());
    }

    private State state(Row row, Leg a, Leg b) {
        if (!b.time().isAfter(clock.instant())) {
            return State.OVER;
        }
        if (a.cancelled() || b.cancelled()) {
            return State.CANCELLED;
        }
        if (row.atRisk()) {
            return State.AT_RISK;
        }
        if (row.cancelledAt() != null) {
            return State.TAKEN_BACK;
        }
        return row.p() == null ? State.WAITING : State.WATCHED;
    }

    private Optional<Leg> next(Leg a, Leg b, int walk) {
        List<Departure> later = current.timetable().departures(asArrival(a), b.planned().plus(NEXT_WITHIN)).stream()
                .filter(d -> d.routeId().equals(b.routeId()) && d.lastStopId().equals(b.lastStopId()))
                .filter(d -> d.planned().isAfter(b.planned()))
                .toList();
        if (later.isEmpty()) {
            return Optional.empty();
        }
        Board board = live.board(Event.DEPARTURE, later.stream().map(Departure::stopId).toList(),
                later.getFirst().planned(), later.getLast().planned());
        Instant ready = a.time().plusSeconds(walk);
        return later.stream()
                .map(d -> Leg.of(d, board.get(d.routeId(), d.stopId(), d.planned())))
                .filter(d -> !d.cancelled() && !d.time().isBefore(ready))
                .min(Comparator.comparing(Leg::time));
    }

    private Leg arrival(String routeId, String stopId, Instant planned) {
        String station = current.stationName(stopId);
        if (station == null) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "unknown stop");
        }
        Arrival found = current.timetable().arrivals(new Station(station, List.of(stopId)), planned, planned).stream()
                .filter(a -> a.routeId().equals(routeId))
                .findFirst()
                .orElseThrow(() -> new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "unknown arrival"));
        return Leg.of(found, station, live.board(Event.ARRIVAL, List.of(stopId), planned, planned)
                .get(routeId, stopId, planned));
    }

    private List<Row> rows(byte[] device, Instant leavesAfter) {
        return jdbc.sql(SELECT).params(device, utc(leavesAfter)).query((rs, i) -> new Row(
                rs.getLong("watch_id"),
                new Leg(rs.getString("a_route_id"), rs.getString("a_stop_id"), null, rs.getString("a_station"),
                        rs.getString("a_line"), Mode.valueOf(rs.getString("a_mode")), rs.getString("a_towards"),
                        rs.getString("a_platform"), instant(rs.getObject("a_arr_plan", OffsetDateTime.class)), null, false),
                new Leg(rs.getString("b_route_id"), rs.getString("b_stop_id"), rs.getString("b_last_stop_id"),
                        rs.getString("b_station"), rs.getString("b_line"), Mode.valueOf(rs.getString("b_mode")),
                        rs.getString("b_towards"), rs.getString("b_platform"),
                        instant(rs.getObject("b_dep_plan", OffsetDateTime.class)), null, false),
                rs.getInt("walk_seconds"),
                rs.getObject("p", Double.class),
                rs.getObject("minutes", Integer.class),
                instant(rs.getObject("cancelled_at", OffsetDateTime.class)),
                instant(rs.getObject("alerted_at", OffsetDateTime.class)),
                rs.getBoolean("at_risk"),
                rs.getObject("journey_id", Long.class),
                rs.getObject("change", Integer.class),
                rs.getString("way_on") == null ? null : json.readValue(rs.getString("way_on"), Way.class)))
                .list();
    }

    private static boolean same(Leg one, Leg other) {
        return one.routeId().equals(other.routeId()) && one.stopId().equals(other.stopId())
                && one.planned().equals(other.planned());
    }

    private static Arrival asArrival(Leg a) {
        return new Arrival(a.routeId(), a.line(), a.mode(), a.towards(), a.stopId(), a.platform(), a.planned());
    }

    private static Instant instant(OffsetDateTime time) {
        return time == null ? null : time.toInstant();
    }

    private static OffsetDateTime utc(Instant instant) {
        return instant.atOffset(ZoneOffset.UTC);
    }
}
