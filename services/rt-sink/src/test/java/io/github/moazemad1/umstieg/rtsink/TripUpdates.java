package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;

import com.google.transit.realtime.GtfsRealtime.TripDescriptor;
import com.google.transit.realtime.GtfsRealtime.TripUpdate;
import com.google.transit.realtime.GtfsRealtime.TripUpdate.StopTimeEvent;
import com.google.transit.realtime.GtfsRealtime.TripUpdate.StopTimeUpdate;

final class TripUpdates {

    private TripUpdates() { }

    static TripUpdate.Builder trip(String tripId, String startDate) {
        var descriptor = TripDescriptor.newBuilder().setTripId(tripId).setRouteId("r1");
        if (startDate != null) {
            descriptor.setStartDate(startDate);
        }
        return TripUpdate.newBuilder().setTrip(descriptor);
    }

    static StopTimeUpdate stop(int sequence, String stopId, int delay, String time) {
        return StopTimeUpdate.newBuilder()
                .setStopSequence(sequence)
                .setStopId(stopId)
                .setArrival(event(delay, time))
                .setDeparture(event(delay, time))
                .build();
    }

    static StopTimeUpdate stopWithoutSequence(String stopId, int delay, String time) {
        return StopTimeUpdate.newBuilder()
                .setStopId(stopId)
                .setDeparture(event(delay, time))
                .build();
    }

    static Origin at(String time) {
        String hms = time.substring(11, 19).replace(":", "");
        return new Origin("production", "production/2026/11/06/" + hms, Instant.parse(time));
    }

    private static StopTimeEvent event(int delay, String time) {
        return StopTimeEvent.newBuilder().setDelay(delay).setTime(Instant.parse(time).getEpochSecond()).build();
    }
}
