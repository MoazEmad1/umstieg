package io.github.moazemad1.umstieg.collector;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.FeedHeader;
import com.google.transit.realtime.GtfsRealtime.FeedMessage;
import com.google.transit.realtime.GtfsRealtime.TripDescriptor;
import com.google.transit.realtime.GtfsRealtime.TripUpdate;
import com.google.transit.realtime.GtfsRealtime.TripUpdate.StopTimeUpdate;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;

class TripStopExportTest {

    @TempDir
    Path dir;

    @Test
    void sameStopInLaterSnapshotsCountsOnceWithItsLastStopId() throws Exception {
        var export = new TripStopExport();
        export.accept(snapshot(trip("t1", "20261106", "r1", stop(1, "de:1::1"), stop(2, "de:2::1"))));
        export.accept(snapshot(trip("t1", "20261106", null, stop(1, "de:1::1"), stop(2, "de:2::3"))));

        assertThat(export.trips()).isEqualTo(1);
        assertThat(export.stops()).isEqualTo(2);
        assertThat(write(export)).containsExactly(
                "trip_id,start_date,route_id", "t1,20261106,r1",
                "trip_id,start_date,stop_sequence,stop_id", "t1,20261106,1,de:1::1", "t1,20261106,2,de:2::3");
    }

    @Test
    void sameTripOnAnotherDayIsAnotherTrip() throws Exception {
        var export = new TripStopExport();
        export.accept(snapshot(trip("t1", "20261105", "r1", stop(1, "de:1::1"))));
        export.accept(snapshot(trip("t1", "20261106", "r1", stop(1, "de:1::1"))));

        assertThat(export.trips()).isEqualTo(2);
        assertThat(export.stops()).isEqualTo(2);
    }

    @Test
    void stopWithoutSequenceIsKeptByStopId() throws Exception {
        var export = new TripStopExport();
        export.accept(snapshot(trip("t1", null, null,
                StopTimeUpdate.newBuilder().setStopId("de:1::1").build(),
                StopTimeUpdate.newBuilder().build())));

        assertThat(write(export)).containsExactly(
                "trip_id,start_date,route_id", "t1,,",
                "trip_id,start_date,stop_sequence,stop_id", "t1,,,de:1::1");
    }

    @Test
    void skipsEmptySnapshotsAndTripsWithoutId() {
        var export = new TripStopExport();
        export.accept(new ArchivedSnapshot("a", null, Optional.empty()));
        export.accept(snapshot(trip(null, "20261106", "r1", stop(1, "de:1::1"))));

        assertThat(export.trips()).isZero();
        assertThat(export.stops()).isZero();
    }

    @Test
    void quotesFieldsOnlyWhenNeeded() {
        assertThat(TripStopExport.field("de:1::1")).isEqualTo("de:1::1");
        assertThat(TripStopExport.field("a,b")).isEqualTo("\"a,b\"");
        assertThat(TripStopExport.field("say \"hi\"")).isEqualTo("\"say \"\"hi\"\"\"");
        assertThat(TripStopExport.field(null)).isEmpty();
    }

    private List<String> write(TripStopExport export) throws Exception {
        Path trips = dir.resolve("trips.csv");
        Path stops = dir.resolve("stops.csv");
        export.writeTrips(trips);
        export.writeStops(stops);
        var lines = new ArrayList<>(Files.readAllLines(trips, StandardCharsets.UTF_8));
        lines.addAll(Files.readAllLines(stops, StandardCharsets.UTF_8));
        return lines;
    }

    private static ArchivedSnapshot snapshot(TripUpdate... trips) {
        var feed = FeedMessage.newBuilder().setHeader(FeedHeader.newBuilder().setGtfsRealtimeVersion("2.0"));
        for (int i = 0; i < trips.length; i++) {
            feed.addEntity(FeedEntity.newBuilder().setId("e" + i).setTripUpdate(trips[i]));
        }
        return new ArchivedSnapshot("s", null, Optional.of(feed.build()));
    }

    private static TripUpdate trip(String tripId, String startDate, String routeId, StopTimeUpdate... stops) {
        var trip = TripDescriptor.newBuilder();
        if (tripId != null) {
            trip.setTripId(tripId);
        }
        if (startDate != null) {
            trip.setStartDate(startDate);
        }
        if (routeId != null) {
            trip.setRouteId(routeId);
        }
        var update = TripUpdate.newBuilder().setTrip(trip);
        for (StopTimeUpdate stop : stops) {
            update.addStopTimeUpdate(stop);
        }
        return update.build();
    }

    private static StopTimeUpdate stop(int sequence, String stopId) {
        return StopTimeUpdate.newBuilder().setStopSequence(sequence).setStopId(stopId).build();
    }
}
