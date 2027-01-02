package io.github.moazemad1.umstieg.timetable;

import java.time.Instant;

public record Departure(
        String routeId,
        String line,
        Mode mode,
        String towards,
        String stopId,
        String stopName,
        String platform,
        Instant planned,
        String lastStopId,
        int walkSeconds,
        boolean walkListed) {
}
