package io.github.moazemad1.umstieg.timetable;

import java.time.Instant;

public record Arrival(
        String routeId,
        String line,
        Mode mode,
        String towards,
        String stopId,
        String platform,
        Instant planned) {
}
