package io.github.moazemad1.umstieg.rider;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Predicate;
import java.util.stream.Collectors;

import io.github.moazemad1.umstieg.rider.Route.Change;
import io.github.moazemad1.umstieg.rider.Route.Unwatched;
import io.github.moazemad1.umstieg.rider.Transitous.Call;
import io.github.moazemad1.umstieg.rider.Transitous.Option;
import io.github.moazemad1.umstieg.rider.Transitous.Trip;
import io.github.moazemad1.umstieg.timetable.Arrival;
import io.github.moazemad1.umstieg.timetable.Departure;
import io.github.moazemad1.umstieg.timetable.Station;
import io.github.moazemad1.umstieg.timetable.Timetable;

class RouteMatcher {

    private static final int USUAL_WALK = 180;

    private record Key(String stopId, String line, Instant minute) {
    }

    private record Pair(Arrival arrival, String stopId, String line, Instant minute, String lastStopId) {
    }

    private record Found(Departure departure, Unwatched unwatched) {
    }

    private final CurrentTimetable current;
    private final Timetable timetable;
    private final Integer walkSeconds;
    private final Map<Pair, Found> pairs = new HashMap<>();
    private Map<Key, List<Arrival>> arrivals = Map.of();

    RouteMatcher(CurrentTimetable current, Integer walkSeconds) {
        this.current = current;
        this.timetable = current.timetable();
        this.walkSeconds = walkSeconds;
    }

    List<Route> match(List<Option> options) {
        List<Call> ends = options.stream().flatMap(o -> o.trips().stream()).map(Trip::to).toList();
        if (ends.isEmpty()) {
            return List.of();
        }
        Instant first = ends.stream().map(Call::planned).min(Comparator.naturalOrder()).orElseThrow();
        Instant last = ends.stream().map(Call::planned).max(Comparator.naturalOrder()).orElseThrow();
        Station stops = new Station("", ends.stream().map(Call::stopId).distinct().toList());
        arrivals = timetable.arrivals(stops, minute(first), endOfMinute(last)).stream()
                .collect(Collectors.groupingBy(a -> new Key(a.stopId(), a.line(), minute(a.planned()))));
        return options.stream().map(this::route).toList();
    }

    private Route route(Option option) {
        List<Ride> rides = new ArrayList<>();
        List<Change> changes = new ArrayList<>();
        Arrival before = null;
        for (Trip trip : option.trips()) {
            Arrival arrival = arrival(trip);
            String routeId = arrival == null ? null : arrival.routeId();
            Leg from = leg(trip, trip.from(), routeId, trip.from().planned());
            if (!rides.isEmpty()) {
                Found found = before == null ? new Found(null, Unwatched.NOT_FOUND) : departure(before, trip, routeId);
                if (found.departure() != null) {
                    from = Leg.of(found.departure(), new LiveTimes.Live(trip.from().expected(), false));
                }
                changes.add(new Change(walk(found.departure()), found.unwatched()));
            }
            rides.add(new Ride(trip.tripId(), from,
                    leg(trip, trip.to(), routeId, arrival == null ? trip.to().planned() : arrival.planned())));
            before = arrival;
        }
        return new Route(option.walkBefore(), rides, changes, option.walkAfter());
    }

    private int walk(Departure departure) {
        if (departure == null || !departure.walkListed()) {
            return walkSeconds == null ? USUAL_WALK : walkSeconds;
        }
        return walkSeconds == null ? departure.walkSeconds() : Math.max(departure.walkSeconds(), walkSeconds);
    }

    private Arrival arrival(Trip trip) {
        List<Arrival> found = arrivals.getOrDefault(
                new Key(trip.to().stopId(), trip.line(), minute(trip.to().planned())), List.of());
        List<Arrival> sameDirection = preferred(found, a -> Objects.equals(a.towards(), trip.towards()));
        return sameDirection.stream().map(Arrival::routeId).distinct().count() == 1 ? sameDirection.getFirst() : null;
    }

    private Found departure(Arrival arrival, Trip trip, String routeId) {
        Instant minute = minute(trip.from().planned());
        return pairs.computeIfAbsent(new Pair(arrival, trip.from().stopId(), trip.line(), minute, trip.lastStopId()), p -> {
            if (!timetable.isChange(arrival.stopId(), p.stopId())) {
                return new Found(null, Unwatched.TWO_STOPS);
            }
            List<Departure> found = timetable.departures(arrival, endOfMinute(minute)).stream()
                    .filter(d -> d.stopId().equals(p.stopId()) && d.line().equals(p.line()) && minute(d.planned()).equals(minute))
                    .toList();
            found = preferred(found, d -> d.routeId().equals(routeId));
            found = preferred(found, d -> d.lastStopId().equals(p.lastStopId()));
            return found.size() == 1 ? new Found(found.getFirst(), null) : new Found(null, Unwatched.NOT_FOUND);
        });
    }

    private Leg leg(Trip trip, Call call, String routeId, Instant planned) {
        String station = current.stationName(call.stopId());
        return new Leg(routeId, call.stopId(), trip.lastStopId(), station == null ? call.station() : station, trip.line(),
                trip.mode(), trip.towards(), call.platform(), planned, call.expected(), false);
    }

    private static <T> List<T> preferred(List<T> all, Predicate<T> wanted) {
        List<T> some = all.stream().filter(wanted).toList();
        return some.isEmpty() ? all : some;
    }

    private static Instant minute(Instant time) {
        return time.truncatedTo(ChronoUnit.MINUTES);
    }

    private static Instant endOfMinute(Instant time) {
        return minute(time).plusSeconds(59);
    }
}
