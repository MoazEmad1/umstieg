package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.stream.Collectors;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import io.github.moazemad1.umstieg.timetable.Mode;
import io.github.moazemad1.umstieg.timetable.Place;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.json.JsonMapper;

public class Transitous {

    record Option(Instant leaves, Instant arrives, int walkBefore, List<Trip> trips, int walkAfter) {
    }

    record Trip(String tripId, String line, Mode mode, String towards, String lastStopId, Call from, Call to) {
    }

    record Call(String stopId, String station, String platform, Instant planned, Instant expected) {
    }

    private record Answer(List<Itinerary> itineraries) {
    }

    private record Itinerary(Instant startTime, Instant endTime, List<Part> legs) {
    }

    private record Part(String mode, Stop from, Stop to, int duration, Instant startTime, Instant endTime,
            Instant scheduledStartTime, Instant scheduledEndTime, Boolean realTime, Boolean cancelled, String headsign,
            Stop tripTo, String tripId, String routeShortName) {
    }

    private record Stop(String name, String stopId, String scheduledTrack) {
    }

    private static final Logger log = LoggerFactory.getLogger(Transitous.class);
    private static final String WALK = "WALK";
    private static final Map<String, Mode> MODES = Map.of(
            "SUBURBAN", Mode.S_BAHN,
            "SUBWAY", Mode.U_BAHN,
            "TRAM", Mode.TRAM,
            "BUS", Mode.BUS,
            "FERRY", Mode.FERRY,
            "REGIONAL_RAIL", Mode.REGIONAL);

    private final HttpClient client;
    private final RiderProperties.Routes properties;
    private final JsonMapper json;

    public Transitous(HttpClient client, RiderProperties.Routes properties, JsonMapper json) {
        this.client = client;
        this.properties = properties;
        this.json = json;
    }

    Optional<List<Option>> search(Place from, Place to, Instant at, int minutesPerChange, Duration patience) {
        Instant earliest = at.plusSeconds(59).truncatedTo(ChronoUnit.MINUTES);
        HttpRequest request = HttpRequest.newBuilder(URI.create(properties.url() + "/api/v6/plan?" + query(Map.of(
                        "fromPlace", from.lat() + "," + from.lon(),
                        "toPlace", to.lat() + "," + to.lon(),
                        "time", earliest.toString(),
                        "minTransferTime", Integer.toString(minutesPerChange),
                        "transitModes", String.join(",", MODES.keySet()),
                        "detailedLegs", "false",
                        "timeout", Long.toString(patience.toSeconds())))))
                .header("User-Agent", properties.agent())
                .build();
        CompletableFuture<HttpResponse<String>> sent = client.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        try {
            HttpResponse<String> response = sent.get(patience.toMillis(), TimeUnit.MILLISECONDS);
            if (response.statusCode() == 200) {
                return Optional.of(options(json.readValue(response.body(), Answer.class)).stream()
                        .filter(o -> !o.leaves().isBefore(earliest)).toList());
            }
            log.warn("no routes, status {}", response.statusCode());
        } catch (InterruptedException e) {
            sent.cancel(true);
            Thread.currentThread().interrupt();
        } catch (TimeoutException e) {
            sent.cancel(true);
            log.warn("no routes within {}", patience);
        } catch (ExecutionException e) {
            log.warn("no routes, {}", e.getCause().toString());
        } catch (JacksonException e) {
            log.warn("unreadable routes, {}", e.getOriginalMessage());
        }
        return Optional.empty();
    }

    private static String query(Map<String, String> parameters) {
        return parameters.entrySet().stream()
                .map(p -> p.getKey() + "=" + URLEncoder.encode(p.getValue(), UTF_8))
                .collect(Collectors.joining("&"));
    }

    private static List<Option> options(Answer answer) {
        return answer.itineraries().stream().map(Transitous::option).flatMap(Optional::stream).toList();
    }

    private static Optional<Option> option(Itinerary itinerary) {
        List<Trip> trips = new ArrayList<>();
        int before = 0;
        int after = 0;
        for (Part part : itinerary.legs()) {
            if (part.mode().equals(WALK)) {
                if (trips.isEmpty()) {
                    before += part.duration();
                } else {
                    after += part.duration();
                }
                continue;
            }
            Mode mode = MODES.get(part.mode());
            if (mode == null || Boolean.TRUE.equals(part.cancelled())) {
                return Optional.empty();
            }
            boolean live = Boolean.TRUE.equals(part.realTime());
            after = 0;
            trips.add(new Trip(part.tripId(), part.routeShortName(), mode, part.headsign(),
                    part.tripTo() == null ? null : ours(part.tripTo().stopId()),
                    call(part.from(), part.scheduledStartTime(), live ? part.startTime() : null),
                    call(part.to(), part.scheduledEndTime(), live ? part.endTime() : null)));
        }
        return trips.isEmpty() ? Optional.empty()
                : Optional.of(new Option(itinerary.startTime(), itinerary.endTime(), before, trips, after));
    }

    private static Call call(Stop stop, Instant planned, Instant expected) {
        return new Call(ours(stop.stopId()), stop.name(), stop.scheduledTrack(), planned, expected);
    }

    private static String ours(String stopId) {
        return stopId.substring(stopId.indexOf('_') + 1);
    }
}
