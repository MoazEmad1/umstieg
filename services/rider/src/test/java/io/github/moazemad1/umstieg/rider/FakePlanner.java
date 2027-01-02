package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.time.Duration;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executors;
import java.util.concurrent.locks.LockSupport;
import java.util.stream.Collectors;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

class FakePlanner {

    record Asked(Map<String, String> query, String agent) {
    }

    final List<Asked> asked = new CopyOnWriteArrayList<>();
    volatile int status;
    volatile Duration delay;
    volatile List<String> options;

    private final HttpServer server;

    FakePlanner() throws IOException {
        server = HttpServer.create(new InetSocketAddress("localhost", 0), 0);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.createContext("/api/v6/plan", this::answer);
        server.start();
        reset();
    }

    void reset() {
        asked.clear();
        status = 200;
        delay = Duration.ZERO;
        options = List.of();
    }

    String url() {
        return "http://localhost:" + server.getAddress().getPort();
    }

    static String option(String leaves, String arrives, String... legs) {
        return """
                {"startTime": "%s", "endTime": "%s", "transfers": 0, "legs": [%s]}"""
                .formatted(utc(leaves), utc(arrives), String.join(",", legs));
    }

    static String walk(int seconds) {
        return """
                {"mode": "WALK", "from": {"name": "START", "vertexType": "NORMAL"}, "to": {"name": "END"},
                 "duration": %d, "startTime": "2026-12-17T07:05:00Z", "endTime": "2026-12-17T07:06:00Z",
                 "scheduledStartTime": "2026-12-17T07:05:00Z", "scheduledEndTime": "2026-12-17T07:06:00Z",
                 "realTime": false, "scheduled": false, "legGeometry": {"points": ""}}""".formatted(seconds);
    }

    static String trip(String mode, String line, String fromStop, String leaves, String toStop, String arrives) {
        return """
                {"mode": "%s", "routeShortName": "%s", "tripId": "20261217_%s_de-VBB_%s", "headsign": "x",
                 "from": {"name": "from", "stopId": "de-VBB_%s", "scheduledTrack": "1"},
                 "to": {"name": "to", "stopId": "de-VBB_%s"},
                 "tripTo": {"name": "last", "stopId": "de-VBB_%s"},
                 "duration": 60, "startTime": "%s", "endTime": "%s", "scheduledStartTime": "%s", "scheduledEndTime": "%s",
                 "realTime": false, "cancelled": false, "interlineWithPreviousLeg": false}"""
                .formatted(mode, line, leaves, line, fromStop, toStop, toStop, utc(leaves), utc(arrives), utc(leaves), utc(arrives));
    }

    private static String utc(String berlin) {
        return RiderTest.at(berlin).toString();
    }

    private void answer(HttpExchange exchange) throws IOException {
        try (exchange) {
            asked.add(new Asked(Arrays.stream(exchange.getRequestURI().getRawQuery().split("&"))
                    .map(p -> p.split("=", 2))
                    .collect(Collectors.toMap(p -> p[0], p -> URLDecoder.decode(p[1], UTF_8))),
                    exchange.getRequestHeaders().getFirst("User-Agent")));
            LockSupport.parkNanos(delay.toNanos());
            byte[] body = ("{\"itineraries\": [" + String.join(",", options) + "], \"direct\": []}").getBytes(UTF_8);
            exchange.sendResponseHeaders(status, body.length);
            exchange.getResponseBody().write(body);
        }
    }
}
