package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;
import java.time.LocalDate;

public record TripRow(
        String source,
        String tripId,
        LocalDate serviceDate,
        boolean serviceDateInferred,
        String routeId,
        Integer directionId,
        String startTime,
        String scheduleRelationship,
        Integer delay,
        Instant fetchedAt,
        String snapshotId) { }
