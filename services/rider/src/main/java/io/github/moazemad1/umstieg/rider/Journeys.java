package io.github.moazemad1.umstieg.rider;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.support.TransactionTemplate;

import io.github.moazemad1.umstieg.rider.Journey.Part;
import io.github.moazemad1.umstieg.rider.LiveTimes.Board;
import io.github.moazemad1.umstieg.rider.LiveTimes.Event;
import io.github.moazemad1.umstieg.rider.Route.Change;
import io.github.moazemad1.umstieg.rider.Route.Unwatched;
import io.github.moazemad1.umstieg.rider.Transitous.Option;
import io.github.moazemad1.umstieg.timetable.Place;
import tools.jackson.databind.json.JsonMapper;

public class Journeys {

    private static final Duration FURTHEST = Duration.ofDays(1);
    private static final Duration USABLE = Duration.ofMinutes(30);
    private static final Duration PATIENCE = Duration.ofSeconds(10);
    private static final Duration PATIENCE_BEFORE_ALERT = Duration.ofSeconds(3);
    private static final int USUAL_WALK = 180;

    record Found(UUID search, List<Route> routes) {
    }

    private record Kept(byte[] device, String from, String to, Integer walkSeconds, List<Route> routes, Instant until) {
    }

    private record Row(long id, String from, String to, Integer walkSeconds, Route route) {
    }

    private final JdbcClient jdbc;
    private final TransactionTemplate transactions;
    private final CurrentTimetable current;
    private final LiveTimes live;
    private final Connections connections;
    private final Transitous planner;
    private final SearchLimit limit;
    private final JsonMapper json;
    private final Clock clock;
    private final Map<UUID, Kept> kept = new ConcurrentHashMap<>();

    public Journeys(JdbcClient jdbc, TransactionTemplate transactions, CurrentTimetable current, LiveTimes live,
            Connections connections, Transitous planner, SearchLimit limit, JsonMapper json, Clock clock) {
        this.jdbc = jdbc;
        this.transactions = transactions;
        this.current = current;
        this.live = live;
        this.connections = connections;
        this.planner = planner;
        this.limit = limit;
        this.json = json;
        this.clock = clock;
    }

    Found search(byte[] device, String from, String to, Instant at, Integer walkSeconds) {
        Place start = place(from);
        Place end = place(to);
        if (from.equals(to)) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "start and destination are the same");
        }
        if (walkSeconds != null) {
            Connections.requireWalk(walkSeconds);
        }
        Instant now = clock.instant();
        Instant leave = at == null || at.isBefore(now) ? now : at;
        if (leave.isAfter(now.plus(FURTHEST))) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "more than a day ahead");
        }
        limit.takeForRider(device);
        List<Option> options = planner.search(start, end, leave, minutes(walkSeconds), PATIENCE)
                .orElseThrow(() -> new Refused(HttpStatus.SERVICE_UNAVAILABLE, "no answer from the route search"));
        List<Route> routes = new RouteMatcher(current, walkSeconds).match(options).stream().map(this::withoutTooSoon).toList();
        kept.values().removeIf(k -> k.until().isBefore(now));
        UUID search = UUID.randomUUID();
        kept.put(search, new Kept(device, from, to, walkSeconds, routes, now.plus(USABLE)));
        return new Found(search, routes);
    }

    Journey add(byte[] device, UUID search, int index) {
        Kept found = search == null ? null : kept.get(search);
        if (found == null || !Arrays.equals(found.device(), device) || found.until().isBefore(clock.instant())
                || index < 0 || index >= found.routes().size()) {
            throw new Refused(HttpStatus.GONE, "unknown route");
        }
        Route route = withoutTooSoon(found.routes().get(index));
        if (route.changes().stream().allMatch(c -> c.unwatched() != null)) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "nothing to watch");
        }
        long id = transactions.execute(status -> insert(device, found, route));
        return list(device).stream().filter(j -> j.id() == id).findFirst().orElseThrow();
    }

    private long insert(byte[] device, Kept found, Route route) {
        connections.lock(device);
        for (Row row : rows(device)) {
            if (row.route().tripIds().equals(route.tripIds()) && row.from().equals(found.from()) && row.to().equals(found.to())
                    && Objects.equals(row.walkSeconds(), found.walkSeconds())) {
                return row.id();
            }
        }
        connections.requireRoomFor(device, (int) route.changes().stream().filter(c -> c.unwatched() == null).count());
        long id = jdbc.sql("""
                INSERT INTO rider.journey (device_id, from_station, to_station, walk_seconds, route, arrives)
                VALUES (?, ?, ?, ?, ?::jsonb, ?) RETURNING journey_id""")
                .params(device, found.from(), found.to(), found.walkSeconds(), json.writeValueAsString(route),
                        route.arrives().atOffset(ZoneOffset.UTC))
                .query(Long.class).single();
        for (int i = 0; i < route.changes().size(); i++) {
            Change change = route.changes().get(i);
            if (change.unwatched() == null) {
                connections.insert(device, route.rides().get(i).to(), route.rides().get(i + 1).from(), change.walkSeconds(),
                        id, i);
            }
        }
        return id;
    }

    List<Journey> list(byte[] device) {
        Map<Long, Map<Integer, Connection>> watched = connections.list(device).stream()
                .filter(c -> c.journeyId() != null)
                .collect(Collectors.groupingBy(Connection::journeyId, Collectors.toMap(Connection::change, c -> c)));
        return rows(device).stream().map(row -> view(row, watched.getOrDefault(row.id(), Map.of()))).toList();
    }

    boolean remove(byte[] device, long id) {
        return jdbc.sql("DELETE FROM rider.journey WHERE device_id = ? AND journey_id = ?").params(device, id).update() == 1;
    }

    void forget(byte[] device) {
        kept.values().removeIf(k -> Arrays.equals(k.device(), device));
    }

    int deleteOld(Instant before) {
        kept.values().removeIf(k -> k.until().isBefore(clock.instant()));
        return jdbc.sql("DELETE FROM rider.journey WHERE arrives < ?").param(before.atOffset(ZoneOffset.UTC)).update();
    }

    Optional<Way> wayOn(byte[] device, Connection broken) {
        Row row = rows(device).stream().filter(r -> Objects.equals(r.id(), broken.journeyId())).findFirst().orElse(null);
        if (row == null) {
            return Optional.empty();
        }
        Route route = withLive(row.route());
        int walk = broken.walkSeconds();
        int missed = broken.arrival().cancelled() ? broken.change() : broken.change() + 1;
        Ride avoid = route.rides().get(missed);
        Leg stand = missed == 0 ? avoid.from() : route.rides().get(missed - 1).to();
        Instant now = clock.instant();
        Instant ready = missed == 0 ? now : stand.time().plusSeconds(walk);
        Optional<Place> start = current.timetable().middle(List.of(stand.stopId()));
        Optional<Place> end = current.station(row.to()).flatMap(s -> current.timetable().middle(s.stopIds()));
        if (start.isEmpty() || end.isEmpty() || !limit.takeForAlert()) {
            return Optional.empty();
        }
        return planner.search(start.get(), end.get(), ready.isBefore(now) ? now : ready, minutes(row.walkSeconds()),
                        PATIENCE_BEFORE_ALERT)
                .orElse(List.of()).stream()
                .filter(o -> o.trips().stream().noneMatch(t -> t.tripId().equals(avoid.tripId())))
                .min(Comparator.comparing(Option::arrives).thenComparing(o -> o.trips().size())
                        .thenComparing(Option::leaves, Comparator.reverseOrder()))
                .map(o -> way(o, route.arrives()));
    }

    private Way way(Option option, Instant insteadOf) {
        Transitous.Trip first = option.trips().getFirst();
        String station = current.stationName(first.from().stopId());
        return new Way(first.line(), first.mode(), first.towards(), station == null ? first.from().station() : station,
                first.from().platform(), first.from().expected() == null ? first.from().planned() : first.from().expected(),
                option.trips().size() - 1, option.arrives(), insteadOf);
    }

    private Journey view(Row row, Map<Integer, Connection> watched) {
        Route route = withLive(row.route());
        List<Part> parts = new ArrayList<>();
        for (int i = 0; i < route.changes().size(); i++) {
            Change change = route.changes().get(i);
            parts.add(new Part(change.walkSeconds(), change.unwatched(), watched.get(i)));
        }
        return new Journey(row.id(), row.from(), row.to(), !route.arrives().isAfter(clock.instant()), route.walkBefore(),
                route.rides(), parts, route.walkAfter());
    }

    private Route withLive(Route route) {
        Board departures = board(Event.DEPARTURE, route.rides().stream().map(Ride::from).toList());
        Board arrivals = board(Event.ARRIVAL, route.rides().stream().map(Ride::to).toList());
        return new Route(route.walkBefore(), route.rides().stream()
                .map(r -> new Ride(r.tripId(), r.from().with(departures), r.to().with(arrivals))).toList(),
                route.changes(), route.walkAfter());
    }

    private Board board(Event event, List<Leg> legs) {
        return live.board(event, legs.stream().map(Leg::stopId).toList(),
                legs.stream().map(Leg::planned).min(Comparator.naturalOrder()).orElseThrow(),
                legs.stream().map(Leg::planned).max(Comparator.naturalOrder()).orElseThrow());
    }

    private Route withoutTooSoon(Route route) {
        List<Change> changes = new ArrayList<>();
        for (int i = 0; i < route.changes().size(); i++) {
            Change change = route.changes().get(i);
            changes.add(change.unwatched() == null && connections.tooSoon(route.rides().get(i).to())
                    ? new Change(change.walkSeconds(), Unwatched.TOO_SOON) : change);
        }
        return new Route(route.walkBefore(), route.rides(), changes, route.walkAfter());
    }

    private Place place(String station) {
        return Optional.ofNullable(station).flatMap(current::station)
                .flatMap(s -> current.timetable().middle(s.stopIds()))
                .orElseThrow(() -> new Refused(HttpStatus.NOT_FOUND, "unknown station"));
    }

    private static int minutes(Integer walkSeconds) {
        return Math.ceilDiv(walkSeconds == null ? USUAL_WALK : walkSeconds, 60);
    }

    private List<Row> rows(byte[] device) {
        return jdbc.sql("SELECT * FROM rider.journey WHERE device_id = ? AND arrives > ? ORDER BY arrives, journey_id")
                .params(device, OffsetDateTime.ofInstant(clock.instant().minus(Connections.KEPT), ZoneOffset.UTC))
                .query((rs, i) -> new Row(rs.getLong("journey_id"), rs.getString("from_station"), rs.getString("to_station"),
                        rs.getObject("walk_seconds", Integer.class), json.readValue(rs.getString("route"), Route.class)))
                .list();
    }
}
