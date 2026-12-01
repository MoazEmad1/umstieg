package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;

import com.google.protobuf.InvalidProtocolBufferException;
import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.TripDescriptor;
import com.google.transit.realtime.GtfsRealtime.TripUpdate;
import com.google.transit.realtime.GtfsRealtime.TripUpdate.StopTimeEvent;
import com.google.transit.realtime.GtfsRealtime.TripUpdate.StopTimeUpdate;

public final class TripUpdateDecoder {

    private static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");

    private TripUpdateDecoder() { }

    public static TripUpdateRows decode(byte[] value, Origin origin) throws InvalidProtocolBufferException {
        return decode(FeedEntity.parseFrom(value).getTripUpdate(), origin);
    }

    public static TripUpdateRows decode(TripUpdate update, Origin origin) {
        TripDescriptor trip = update.getTrip();
        if (trip.getTripId().isEmpty()) {
            throw new IllegalArgumentException("trip update without trip_id");
        }
        boolean inferred = !trip.hasStartDate();
        LocalDate serviceDate = inferred
                ? firstTime(update).orElse(origin.fetchedAt()).atZone(BERLIN).toLocalDate()
                : LocalDate.parse(trip.getStartDate(), DateTimeFormatter.BASIC_ISO_DATE);

        var tripRow = new TripRow(
                origin.source(),
                trip.getTripId(),
                serviceDate,
                inferred,
                trip.hasRouteId() ? trip.getRouteId() : null,
                trip.hasDirectionId() ? trip.getDirectionId() : null,
                trip.hasStartTime() ? trip.getStartTime() : null,
                trip.hasScheduleRelationship() ? trip.getScheduleRelationship().name() : null,
                update.hasDelay() ? update.getDelay() : null,
                origin.fetchedAt(),
                origin.snapshotId());

        List<StopRow> stops = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        int duplicates = 0;
        int unkeyed = 0;
        for (StopTimeUpdate stop : update.getStopTimeUpdateList()) {
            boolean fromId = !stop.hasStopSequence();
            String key = fromId ? stop.getStopId() : Integer.toString(stop.getStopSequence());
            if (key.isEmpty()) {
                unkeyed++;
                continue;
            }
            if (!seen.add(fromId + key)) {
                duplicates++;
                continue;
            }
            stops.add(new StopRow(
                    origin.source(),
                    trip.getTripId(),
                    serviceDate,
                    inferred,
                    fromId,
                    key,
                    stop.hasStopSequence() ? stop.getStopSequence() : null,
                    stop.hasStopId() ? stop.getStopId() : null,
                    stop.hasArrival() && stop.getArrival().hasDelay() ? stop.getArrival().getDelay() : null,
                    stop.hasArrival() ? time(stop.getArrival()) : null,
                    stop.hasDeparture() && stop.getDeparture().hasDelay() ? stop.getDeparture().getDelay() : null,
                    stop.hasDeparture() ? time(stop.getDeparture()) : null,
                    stop.hasScheduleRelationship() ? stop.getScheduleRelationship().name() : null,
                    origin.fetchedAt(),
                    origin.snapshotId()));
        }
        return new TripUpdateRows(tripRow, stops, duplicates, unkeyed);
    }

    private static Optional<Instant> firstTime(TripUpdate update) {
        return update.getStopTimeUpdateList().stream()
                .map(stop -> stop.hasArrival() && stop.getArrival().hasTime() ? time(stop.getArrival())
                        : stop.hasDeparture() ? time(stop.getDeparture()) : null)
                .filter(Objects::nonNull)
                .findFirst();
    }

    private static Instant time(StopTimeEvent event) {
        return event.hasTime() ? Instant.ofEpochSecond(event.getTime()) : null;
    }
}
