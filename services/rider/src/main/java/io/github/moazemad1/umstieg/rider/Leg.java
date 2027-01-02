package io.github.moazemad1.umstieg.rider;

import java.time.Instant;

import io.github.moazemad1.umstieg.rider.LiveTimes.Board;
import io.github.moazemad1.umstieg.rider.LiveTimes.Live;
import io.github.moazemad1.umstieg.timetable.Arrival;
import io.github.moazemad1.umstieg.timetable.Departure;
import io.github.moazemad1.umstieg.timetable.Mode;

record Leg(
        String routeId,
        String stopId,
        String lastStopId,
        String station,
        String line,
        Mode mode,
        String towards,
        String platform,
        Instant planned,
        Instant expected,
        boolean cancelled) {

    static Leg of(Arrival a, String station, Live live) {
        return new Leg(a.routeId(), a.stopId(), null, station, a.line(), a.mode(), a.towards(), a.platform(),
                a.planned(), live.expected(), live.cancelled());
    }

    static Leg of(Departure b, Live live) {
        return new Leg(b.routeId(), b.stopId(), b.lastStopId(), b.stopName(), b.line(), b.mode(), b.towards(),
                b.platform(), b.planned(), live.expected(), live.cancelled());
    }

    Leg with(Board board) {
        Live live = board.get(routeId, stopId, planned);
        return new Leg(routeId, stopId, lastStopId, station, line, mode, towards, platform, planned, live.expected(),
                live.cancelled());
    }

    Instant time() {
        return expected == null ? planned : expected;
    }
}
