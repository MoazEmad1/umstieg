package io.github.moazemad1.umstieg.collector;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Stream;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.sun.net.httpserver.HttpServer;

import io.github.moazemad1.umstieg.collector.CollectorProperties.Source;
import tools.jackson.databind.json.JsonMapper;

class SourcePollerTest {

    private static final String ETAG = "\"v1\"";

    @TempDir
    Path dataDir;

    private HttpServer server;
    private final AtomicInteger requests = new AtomicInteger();
    private final JsonMapper json = JsonMapper.builder().build();

    @BeforeEach
    void startServer() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/data", exchange -> {
            requests.incrementAndGet();
            if (ETAG.equals(exchange.getRequestHeaders().getFirst("If-None-Match"))) {
                exchange.sendResponseHeaders(304, -1);
            } else {
                byte[] body = Feeds.gzip(Feeds.feedWithTrips(Instant.now(), 3));
                exchange.getResponseHeaders().add("ETag", ETAG);
                exchange.getResponseHeaders().add("Content-Encoding", "gzip");
                exchange.sendResponseHeaders(200, body.length);
                exchange.getResponseBody().write(body);
            }
            exchange.close();
        });
        server.start();
    }

    @AfterEach
    void stopServer() {
        server.stop(0);
    }

    @Test
    void secondPollUsesEtagAndBothAreRecorded() throws IOException {
        SourcePoller poller = pollerFor(URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/data"));

        poller.run();
        poller.run();

        List<Path> sidecars = files(".json");
        assertThat(sidecars).hasSize(2);
        assertThat(files(".pb.gz")).hasSize(1);
        assertThat(sidecars.stream().map(this::status)).containsExactlyInAnyOrder(200, 304);
        assertThat(poller.freshness().stale()).isFalse();
    }

    @Test
    void unreachableSourceWritesFailureRecord() throws IOException {
        SourcePoller poller = pollerFor(URI.create("http://127.0.0.1:1/data"));

        poller.run();

        List<Path> sidecars = files(".json");
        assertThat(sidecars).hasSize(1);
        assertThat(json.readTree(sidecars.get(0).toFile()).get("error").asString()).isNotBlank();
    }

    @Test
    void staleIsSentOnce() {
        List<String> messages = new ArrayList<>();
        SourcePoller down = pollerFor(URI.create("http://127.0.0.1:1/data"), Duration.ZERO, messages::add);

        down.run();
        down.run();

        assertThat(messages).hasSize(1);
        assertThat(messages.get(0)).contains("test is stale");
    }

    @Test
    void recoveryIsSent() {
        List<String> messages = new ArrayList<>();
        Clock clock = Clock.systemUTC();
        var tracker = new FreshnessTracker(freshness(Duration.ofMinutes(15)), clock.instant().minus(Duration.ofMinutes(20)));
        tracker.record(clock.instant(), Optional.empty(), 0);
        var source = new Source("test", URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/data"), Duration.ofSeconds(60));
        var poller = new SourcePoller(source, fetcher(), new SnapshotWriter(dataDir, json), tracker, new FetchFailures(5),
                messages::add, clock);

        poller.run();

        assertThat(messages).singleElement().asString().contains("test recovered");
    }

    @Test
    void serverErrorsAlertAfterFivePollsAndRecover() throws IOException {
        server.createContext("/broken", exchange -> {
            exchange.sendResponseHeaders(requests.incrementAndGet() <= 6 ? 503 : 200, -1);
            exchange.close();
        });
        List<String> messages = new ArrayList<>();
        SourcePoller poller = pollerFor(URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/broken"),
                Duration.ofHours(1), messages::add);

        for (int poll = 1; poll <= 4; poll++) {
            poller.run();
        }
        assertThat(messages).isEmpty();
        poller.run();
        poller.run();
        poller.run();

        assertThat(messages).hasSize(2);
        assertThat(messages.get(0)).isEqualTo("umstieg: test fetch failing, 5 polls in a row, last error: HTTP 503");
        assertThat(messages.get(1)).startsWith("umstieg: test fetching works again at ");
    }

    private SourcePoller pollerFor(URI url) {
        return pollerFor(url, Duration.ofMinutes(15), Notifier.NONE);
    }

    private SourcePoller pollerFor(URI url, Duration staleAfter, Notifier notifier) {
        Clock clock = Clock.systemUTC();
        var source = new Source("test", url, Duration.ofSeconds(60));
        var freshness = new FreshnessTracker(freshness(staleAfter), clock.instant());
        return new SourcePoller(source, fetcher(), new SnapshotWriter(dataDir, json), freshness, new FetchFailures(5),
                notifier, clock);
    }

    private static FreshnessProperties freshness(Duration staleAfter) {
        return new FreshnessProperties(Duration.ofMinutes(5), staleAfter, staleAfter, LocalTime.of(22, 0), LocalTime.of(6, 0),
                ZoneId.of("Europe/Berlin"), 5);
    }

    private FeedFetcher fetcher() {
        return new FeedFetcher(HttpClient.newHttpClient(), "umstieg-test", Clock.systemUTC());
    }

    private List<Path> files(String suffix) throws IOException {
        try (Stream<Path> walk = Files.walk(dataDir)) {
            return walk.filter(p -> p.getFileName().toString().endsWith(suffix)).sorted().toList();
        }
    }

    private int status(Path sidecar) {
        return json.readTree(sidecar.toFile()).get("status").asInt();
    }
}
