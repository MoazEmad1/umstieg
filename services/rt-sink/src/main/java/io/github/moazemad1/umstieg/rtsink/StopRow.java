package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;
import java.time.LocalDate;

public record StopRow(
        String source,
        String tripId,
        LocalDate serviceDate,
        boolean serviceDateInferred,
        boolean stopKeyFromId,
        String stopKey,
        Integer stopSequence,
        String stopId,
        Integer arrivalDelay,
        Instant arrivalTime,
        Integer departureDelay,
        Instant departureTime,
        String scheduleRelationship,
        Instant fetchedAt,
        String snapshotId) { }
