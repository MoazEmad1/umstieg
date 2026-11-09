package io.github.moazemad1.umstieg.collector;

import java.io.IOException;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.TripDescriptor;
import com.google.transit.realtime.GtfsRealtime.TripUpdate;
import com.google.transit.realtime.GtfsRealtime.TripUpdate.StopTimeUpdate;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;

public class TripStopExport {

    record TripKey(String tripId, String startDate) {
    }

    record StopKey(TripKey trip, String stop) {
    }

    record Stop(Integer stopSequence, String stopId) {
    }

    private final Map<TripKey, String> routes = new LinkedHashMap<>();
    private final Map<StopKey, Stop> stops = new LinkedHashMap<>();

    public void accept(ArchivedSnapshot snapshot) {
        if (snapshot.feed().isEmpty()) {
            return;
        }
        for (FeedEntity entity : snapshot.feed().get().getEntityList()) {
            if (!entity.hasTripUpdate()) {
                continue;
            }
            TripUpdate update = entity.getTripUpdate();
            TripDescriptor trip = update.getTrip();
            if (!trip.hasTripId()) {
                continue;
            }
            var key = new TripKey(trip.getTripId(), trip.hasStartDate() ? trip.getStartDate() : null);
            routes.merge(key, trip.hasRouteId() ? trip.getRouteId() : "", (old, now) -> now.isEmpty() ? old : now);
            for (StopTimeUpdate stop : update.getStopTimeUpdateList()) {
                Integer sequence = stop.hasStopSequence() ? stop.getStopSequence() : null;
                String stopId = stop.hasStopId() ? stop.getStopId() : null;
                if (sequence == null && stopId == null) {
                    continue;
                }
                String stopKey = sequence != null ? "#" + sequence : stopId;
                stops.put(new StopKey(key, stopKey), new Stop(sequence, stopId));
            }
        }
    }

    public int trips() {
        return routes.size();
    }

    public int stops() {
        return stops.size();
    }

    public void writeTrips(Path file) throws IOException {
        try (Writer out = writer(file)) {
            out.write("trip_id,start_date,route_id\n");
            for (var entry : routes.entrySet()) {
                line(out, entry.getKey().tripId(), entry.getKey().startDate(), entry.getValue());
            }
        }
    }

    public void writeStops(Path file) throws IOException {
        try (Writer out = writer(file)) {
            out.write("trip_id,start_date,stop_sequence,stop_id\n");
            for (var entry : stops.entrySet()) {
                Stop stop = entry.getValue();
                line(out, entry.getKey().trip().tripId(), entry.getKey().trip().startDate(),
                        stop.stopSequence() == null ? null : stop.stopSequence().toString(), stop.stopId());
            }
        }
    }

    private static Writer writer(Path file) throws IOException {
        return Files.newBufferedWriter(file, StandardCharsets.UTF_8);
    }

    private static void line(Writer out, String... values) throws IOException {
        for (int i = 0; i < values.length; i++) {
            if (i > 0) {
                out.write(',');
            }
            out.write(field(values[i]));
        }
        out.write('\n');
    }

    static String field(String value) {
        if (value == null || value.isEmpty()) {
            return "";
        }
        if (value.indexOf(',') < 0 && value.indexOf('"') < 0 && value.indexOf('\n') < 0 && value.indexOf('\r') < 0) {
            return value;
        }
        return '"' + value.replace("\"", "\"\"") + '"';
    }
}
