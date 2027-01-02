package io.github.moazemad1.umstieg.rider;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.StreamSupport;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.convention.TestBean;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.MountableFile;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class RiderTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final String CODE = "only-for-tests";
    private static final String ONE = "a".repeat(43);
    private static final String TWO = "b".repeat(43);
    private static final String U8_PLATFORM = "de:11000:900078101::3";
    private static final String BUS_STOP = "de:11000:900078170::1";
    private static final String BUS_END = "de:11000:900012103::1";
    private static final PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6");
    private static final PushKeys keys = PushKeys.generate();
    private static final FakePushService phone;
    private static final JdbcClient owner;
    private static final TestClock time = new TestClock();

    static {
        try {
            postgres.start();
            migrate("../gtfs-loader");
            migrate("../rt-sink");
            postgres.copyFileToContainer(MountableFile.forHostPath("../../deploy/rider-role.sql"), "/rider-role.sql");
            var role = postgres.execInContainer("env", "RIDER_DB_PASSWORD=it's", "psql", "-U", postgres.getUsername(),
                    "-d", postgres.getDatabaseName(), "-v", "ON_ERROR_STOP=1", "-f", "/rider-role.sql");
            assertThat(role.getExitCode()).as(role.getStderr()).isZero();
            owner = JdbcClient.create(new DriverManagerDataSource(
                    postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword()));
            loadTimetable();
            phone = new FakePushService();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    static class TestClock extends Clock {

        private Instant now;

        void set(String berlin) {
            now = at(berlin);
        }

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return now;
        }
    }

    record Reply(int status, JsonNode body) {
    }

    @TestBean
    Clock clock;

    static Clock clock() {
        time.set("08:00");
        return time;
    }

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.password", () -> "it's");
        registry.add("rider.code", () -> CODE);
        registry.add("rider.send-every", () -> "PT10H");
        registry.add("rider.push.public-key", keys::publicText);
        registry.add("rider.push.private-key", keys::privateText);
        registry.add("rider.push.services", phone::origin);
    }

    @LocalServerPort
    int port;

    @Autowired
    AlertSender sender;

    @Autowired
    Devices devices;

    @Autowired
    JdbcClient jdbc;

    @BeforeEach
    void start() throws Exception {
        owner.sql("TRUNCATE rider.device, engine.watch, rt_trip_latest, rt_stop_time_latest CASCADE").update();
        phone.received.clear();
        phone.answer = 201;
        phone.goneAtFirst = 0;
        time.set("08:00");
        register(ONE);
    }

    @Test
    void opensOnlyWithTheCode() throws Exception {
        assertThat(call("PUT", "/device", TWO, Map.of("code", "something-else")).status()).isEqualTo(403);
        assertThat(call("GET", "/stations?q=hermann", TWO, null).status()).isEqualTo(401);
        assertThat(call("GET", "/stations?q=hermann", null, null).status()).isEqualTo(401);
        assertThat(call("PUT", "/device", "short", Map.of("code", CODE)).status()).isEqualTo(401);
        assertThat(call("GET", "/nothing", TWO, null).status()).isEqualTo(401);
        assertThat(call("GET", "/nothing", ONE, null).status()).isEqualTo(404);

        var reply = call("PUT", "/device", TWO, Map.of("code", CODE));

        assertThat(reply.status()).isEqualTo(200);
        assertThat(reply.body().get("publicKey").asString()).isEqualTo(keys.publicText());
        assertThat(call("GET", "/device", TWO, null).body()).isEqualTo(reply.body());
    }

    @Test
    void stopsListeningAfterTooManyWrongCodes() throws Exception {
        for (int i = 0; i < 20; i++) {
            call("PUT", "/device", TWO, Map.of("code", "guess-" + i));
        }

        assertThat(call("PUT", "/device", TWO, Map.of("code", CODE)).status()).isEqualTo(429);
        time.set("08:01");
        assertThat(call("PUT", "/device", TWO, Map.of("code", CODE)).status()).isEqualTo(200);
    }

    @Test
    void keepsNoUsableTokenInTheDatabase() {
        assertThat(owner.sql("SELECT encode(device_id, 'escape') FROM rider.device").query(String.class).single())
                .doesNotContain(ONE);
    }

    @Test
    void findsStationsAndArrivals() throws Exception {
        delay("m41-0803", "m41", BUS_STOP, "08:03", 300, "arrival");
        delay("u8-0810", "u8", U8_PLATFORM, "08:10", null, "arrival");

        assertThat(texts(call("GET", "/stations?q=hermannpl", ONE, null).body())).containsExactly("U Hermannplatz (Berlin)");
        var arrivals = call("GET", "/arrivals?station=" + encode("U Hermannplatz (Berlin)"), ONE, null).body();

        assertThat(list(arrivals)).extracting(a -> a.get("line").asString(), a -> a.get("planned").asString(),
                a -> a.get("expected").asString(null)).containsExactly(
                        tuple("M41", "2026-12-17T07:03:00Z", "2026-12-17T07:08:00Z"),
                        tuple("U8", "2026-12-17T07:10:00Z", null),
                        tuple("U8", "2026-12-17T07:30:00Z", null));
        assertThat(call("GET", "/arrivals?station=Nowhere", ONE, null).status()).isEqualTo(404);
        assertThat(call("GET", "/arrivals", ONE, null).status()).isEqualTo(400);
    }

    @Test
    void leavesOutArrivalsThatComeTooSoon() throws Exception {
        time.set("08:06");

        var arrivals = call("GET", "/arrivals?station=" + encode("U Hermannplatz (Berlin)"), ONE, null).body();

        assertThat(list(arrivals)).extracting(a -> a.get("planned").asString()).doesNotContain("2026-12-17T07:10:00Z");
        assertThat(add(ONE, "08:10", "08:15").status()).isEqualTo(422);
    }

    @Test
    void listsDeparturesWithinTenMinutesOfTheWalk() throws Exception {
        cancel("m41-0815", "m41", BUS_STOP, "08:15", "departure");

        var choices = list(call("GET", "/departures?routeId=u8&stopId=" + U8_PLATFORM + "&planned=" + at("08:10"), ONE, null).body());

        assertThat(choices).extracting(c -> c.get("departure").get("planned").asString(),
                c -> c.get("departure").get("cancelled").asBoolean(), c -> c.get("walkSeconds").asInt()).containsExactly(
                        tuple("2026-12-17T07:15:00Z", true, 180),
                        tuple("2026-12-17T07:20:00Z", false, 180));
        assertThat(call("GET", "/departures?routeId=u8&stopId=" + U8_PLATFORM + "&planned=" + at("08:11"), ONE, null).status())
                .isEqualTo(422);
        assertThat(call("GET", "/departures?routeId=u8&stopId=nowhere&planned=" + at("08:10"), ONE, null).status()).isEqualTo(422);
        assertThat(call("GET", "/departures?routeId=u8&stopId=" + U8_PLATFORM + "&planned=ten", ONE, null).status()).isEqualTo(400);
    }

    @Test
    void storesWhatTheEngineNeeds() throws Exception {
        var added = add(ONE, "08:10", "08:15", 240);

        assertThat(added.status()).isEqualTo(201);
        assertThat(added.body().get("state").asString()).isEqualTo("WAITING");
        assertThat(added.body().get("departure").get("station").asString()).isEqualTo("U Hermannplatz (Berlin)");
        assertThat(owner.sql("""
                SELECT concat_ws(' ', a_route_id, a_stop_id, a_arr_plan AT TIME ZONE 'UTC', b_route_id, b_stop_id,
                                 b_dep_plan AT TIME ZONE 'UTC', b_last_stop_id, walk_seconds,
                                 num_nulls(a_trip_id, b_trip_id, drawn_for, scored_from, done_at))
                FROM engine.watch""").query(String.class).single())
                .isEqualTo("u8 " + U8_PLATFORM + " 2026-12-17 07:10:00 m41 " + BUS_STOP + " 2026-12-17 07:15:00 " + BUS_END + " 240 5");
    }

    @Test
    void addsTheSameConnectionOnce() throws Exception {
        long first = add(ONE, "08:10", "08:15").body().get("id").asLong();

        assertThat(add(ONE, "08:10", "08:15").body().get("id").asLong()).isEqualTo(first);
        assertThat(shown(ONE)).hasSize(1);
    }

    @Test
    void refusesWhatTheTimetableDoesNotKnow() throws Exception {
        assertThat(add(ONE, "08:10", "08:16").status()).isEqualTo(422);
        assertThat(add(ONE, "08:10", "08:30").status()).isEqualTo(422);
        assertThat(add(ONE, "08:10", "08:15", 30).status()).isEqualTo(422);
        assertThat(add(ONE, "08:10", "08:15", 600).status()).isEqualTo(422);
        assertThat(call("POST", "/connections", ONE, Map.of("arrival", Map.of("routeId", "u8"))).status()).isEqualTo(400);
        assertThat(call("POST", "/connections", ONE, "text").status()).isEqualTo(400);
        assertThat(owner.sql("SELECT count(*) FROM engine.watch").query(Long.class).single()).isZero();
    }

    @Test
    void allowsFiveOpenConnections() throws Exception {
        for (int walk : List.of(60, 120, 180, 240, 300)) {
            assertThat(add(ONE, "08:10", "08:20", walk).status()).isEqualTo(201);
        }

        assertThat(add(ONE, "08:10", "08:20", 360).status()).isEqualTo(409);
        register(TWO);
        assertThat(add(TWO, "08:10", "08:20", 360).status()).isEqualTo(201);
        time.set("08:21");
        assertThat(add(ONE, "08:30", "08:40").status()).isEqualTo(201);
    }

    @Test
    void keepsPhonesApart() throws Exception {
        long id = add(ONE, "08:10", "08:15").body().get("id").asLong();
        register(TWO);

        assertThat(shown(TWO)).isEmpty();
        assertThat(call("DELETE", "/connections/" + id, TWO, null).status()).isEqualTo(404);
        assertThat(call("DELETE", "/connections/" + id, ONE, null).status()).isEqualTo(204);
        assertThat(shown(ONE)).isEmpty();
    }

    @Test
    void saysWhenTheEngineLastChecked() throws Exception {
        owner.sql("DELETE FROM engine.progress").update();
        assertThat(call("GET", "/connections", ONE, null).body().get("checkedAt").isNull()).isTrue();

        owner.sql("INSERT INTO engine.progress VALUES ('production', 's', ?)").param(at("07:59").atOffset(ZoneOffset.UTC)).update();

        assertThat(call("GET", "/connections", ONE, null).body().get("checkedAt").asString()).isEqualTo("2026-12-17T06:59:00Z");
    }

    @Test
    void forgetsAPhone() throws Exception {
        add(ONE, "08:10", "08:15");
        subscribe(ONE, "one");

        assertThat(call("DELETE", "/device", ONE, null).status()).isEqualTo(204);

        assertThat(call("GET", "/connections", ONE, null).status()).isEqualTo(401);
        assertThat(rows("rider.device")).isZero();
        assertThat(rows("rider.connection")).isZero();
        assertThat(rows("engine.watch")).isOne();
    }

    @Test
    void deletesADayAfterTheLastConnection() throws Exception {
        add(ONE, "08:10", "08:15");
        owner.sql("UPDATE rider.device SET created_at = ?").param(at("08:00").atOffset(ZoneOffset.UTC)).update();

        assertThat(devices.deleteOld(at("08:14"))).isZero();
        assertThat(devices.deleteOld(at("08:16"))).isEqualTo(2);
        assertThat(rows("rider.device")).isZero();
    }

    @Test
    void sendsATestMessageUntilOneArrived() throws Exception {
        phone.answer = 500;
        assertThat(subscribe(ONE, "one").body().get("test").asString()).isEqualTo("FAILED");
        phone.answer = 201;
        assertThat(subscribe(ONE, "one").body().get("test").asString()).isEqualTo("SENT");
        assertThat(subscribe(ONE, "one", false).body().get("test").asString()).isEqualTo("NOT_NEEDED");

        assertThat(phone.received).extracting(FakePushService.Received::path).containsExactly("/one", "/one");
        assertThat(phone.received.getFirst().message().get("title").asString()).isEqualTo("Alerts work");
    }

    @Test
    void repeatsTheTestMessageForANewAddress() throws Exception {
        phone.goneAtFirst = 2;

        assertThat(subscribe(ONE, "one").body().get("test").asString()).isEqualTo("SENT");
        assertThat(phone.received).hasSize(3);
    }

    @Test
    void refusesUnusableAddresses() throws Exception {
        String key = PushKeys.encode(phone.phone.publicBytes());
        String auth = PushKeys.encode(phone.secret);

        assertThat(subscribe(ONE, "https://example.org/x", key, auth)).isEqualTo(422);
        assertThat(subscribe(ONE, "not a url", key, auth)).isEqualTo(422);
        assertThat(subscribe(ONE, phone.origin() + "/x", key.substring(4), auth)).isEqualTo(422);
        assertThat(subscribe(ONE, phone.origin() + "/x", key, "AAAA")).isEqualTo(422);
        assertThat(call("PUT", "/subscription", ONE, Map.of("endpoint", phone.origin())).status()).isEqualTo(422);
        assertThat(phone.received).isEmpty();
    }

    @Test
    void sendsAnAlertOnce() throws Exception {
        long id = add(ONE, "08:10", "08:15").body().get("id").asLong();
        subscribe(ONE, "one");
        phone.received.clear();
        delay("u8-0810", "u8", U8_PLATFORM, "08:10", 180, "arrival");
        score(id, 10, 0.31);
        alert(id, 10, 0.31, "two in a row");

        sender.sendAll();
        sender.sendAll();

        assertThat(phone.received).hasSize(1);
        var message = phone.received.getFirst();
        assertThat(message.message().get("title").asString()).isEqualTo("M41 at 08:15 is at risk");
        assertThat(message.message().get("body").asString())
                .isEqualTo("About 30% chance to catch it. U8 arrives at 08:13, 3 min late. Next M41: 08:20.");
        assertThat(message.headers().getFirst("TTL")).isEqualTo("900");
        assertThat(outbox()).isEqualTo("1 sent");
        var shown = shown(ONE).get(0);
        assertThat(shown.get("state").asString()).isEqualTo("AT_RISK");
        assertThat(shown.get("chance").asInt()).isEqualTo(30);
        assertThat(shown.get("next").get("planned").asString()).isEqualTo("2026-12-17T07:20:00Z");
    }

    @Test
    void triesAgainWhenThePushServiceFails() throws Exception {
        long id = riskyConnection();
        phone.answer = 503;

        sender.sendAll();
        sender.sendAll();

        assertThat(phone.received).hasSize(1);
        assertThat(outbox()).isEqualTo("1 status 503");
        phone.answer = 201;
        time.set("08:01");
        sender.sendAll();
        assertThat(outbox()).isEqualTo("2 sent");
        assertThat(id).isPositive();
    }

    @Test
    void waitsForANewAddressWhenTheOldOneIsGone() throws Exception {
        riskyConnection();
        phone.answer = 410;

        sender.sendAll();

        assertThat(owner.sql("SELECT endpoint IS NULL FROM rider.device").query(Boolean.class).single()).isTrue();
        phone.answer = 201;
        subscribe(ONE, "new");
        time.set("08:01");
        sender.sendAll();
        assertThat(phone.received.getLast().path()).isEqualTo("/new");
        assertThat(outbox()).isEqualTo("2 sent");
    }

    @Test
    void sendsNothingAfterTheSecondTripHasLeft() throws Exception {
        riskyConnection();
        time.set("08:15");

        sender.sendAll();
        sender.sendAll();

        assertThat(phone.received).isEmpty();
        assertThat(outbox()).isEqualTo("1 too late");
        assertThat(shown(ONE).get(0).get("state").asString()).isEqualTo("OVER");
    }

    @Test
    void neverSendsARandomConnection() throws Exception {
        subscribe(ONE, "one");
        phone.received.clear();
        long id = owner.sql("""
                INSERT INTO engine.watch (a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id, b_dep_plan,
                                          b_last_stop_id, walk_seconds, drawn_for)
                VALUES ('u8', 'x', ?, 'm41', 'y', ?, 'z', 180, '2026-12-17') RETURNING watch_id""")
                .params(at("08:10").atOffset(ZoneOffset.UTC), at("08:15").atOffset(ZoneOffset.UTC)).query(Long.class).single();
        score(id, 10, 0.1);
        alert(id, 10, 0.1, "two in a row");

        sender.sendAll();

        assertThat(phone.received).isEmpty();
        assertThat(outbox()).isEqualTo("0");
    }

    @Test
    void holdsBackACancellationThatWasTakenBack() throws Exception {
        long id = add(ONE, "08:10", "08:15").body().get("id").asLong();
        subscribe(ONE, "one");
        phone.received.clear();
        owner.sql("UPDATE engine.watch SET cancelled_at = now()").update();
        alert(id, null, null, "B cancelled");

        sender.sendAll();
        assertThat(phone.received).isEmpty();
        assertThat(shown(ONE).get(0).get("state").asString()).isEqualTo("TAKEN_BACK");

        cancel("m41-0815", "m41", BUS_STOP, "08:15", "departure");
        time.set("08:01");
        sender.sendAll();
        assertThat(phone.received.getFirst().message().get("title").asString()).isEqualTo("M41 at 08:15 is cancelled");
        assertThat(phone.received.getFirst().message().get("body").asString())
                .isEqualTo("It doesn't stop at U Hermannplatz. Next M41: 08:20.");
    }

    @Test
    void prefersTheCopyOfATripThatRuns() throws Exception {
        cancel("m41-0815", "m41", BUS_STOP, "08:15", "departure");
        delay("m41-0815-extra", "m41", BUS_STOP, "08:15", 60, "departure");

        var departure = add(ONE, "08:10", "08:15").body().get("departure");

        assertThat(departure.get("cancelled").asBoolean()).isFalse();
        assertThat(departure.get("expected").asString()).isEqualTo("2026-12-17T07:16:00Z");
    }

    @Test
    void servesThePageToAnyone() throws Exception {
        try (var client = HttpClient.newHttpClient()) {
            for (var file : Map.of("", "text/html", "app.js", "text/javascript", "text.js", "text/javascript",
                    "sw.js", "text/javascript", "style.css", "text/css", "icon-180.png", "image/png",
                    "manifest.json", "application/json",
                    ".well-known/assetlinks.json", "application/json").entrySet()) {
                var response = client.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/" + file.getKey())).build(),
                        HttpResponse.BodyHandlers.ofString());

                assertThat(response.statusCode()).as(file.getKey()).isEqualTo(200);
                assertThat(response.headers().firstValue("Content-Type")).as(file.getKey()).get().asString().startsWith(file.getValue());
                assertThat(response.headers().firstValue("Cache-Control")).hasValue("no-cache");
                assertThat(response.headers().firstValue("Content-Security-Policy")).get().asString().startsWith("default-src 'self'");
            }
        }
    }

    @Test
    void canOnlyTouchItsOwnTables() {
        for (String sql : List.of(
                "DELETE FROM engine.watch",
                "UPDATE engine.watch SET walk_seconds = 1",
                "INSERT INTO engine.score (watch_id) VALUES (1)",
                "UPDATE engine.outbox SET payload = '{}'",
                "SELECT * FROM engine.outcome",
                "DELETE FROM gtfs_feed",
                "UPDATE rt_trip_latest SET delay = 0",
                "CREATE TABLE mine (x int)",
                "CREATE TABLE rider.mine (x int)")) {
            assertThatThrownBy(() -> jdbc.sql(sql).update()).as(sql).isInstanceOf(DataAccessException.class)
                    .rootCause().hasMessageContaining("denied");
        }
    }

    private List<JsonNode> shown(String token) throws Exception {
        return list(call("GET", "/connections", token, null).body().get("connections"));
    }

    private long riskyConnection() throws Exception {
        long id = add(ONE, "08:10", "08:15").body().get("id").asLong();
        subscribe(ONE, "one");
        phone.received.clear();
        score(id, 10, 0.31);
        alert(id, 10, 0.31, "two in a row");
        return id;
    }

    private void register(String token) throws Exception {
        assertThat(call("PUT", "/device", token, Map.of("code", CODE)).status()).isEqualTo(200);
    }

    private Reply add(String token, String arrival, String departure) throws Exception {
        return add(token, arrival, departure, null);
    }

    private Reply add(String token, String arrival, String departure, Integer walk) throws Exception {
        var body = new HashMap<String, Object>();
        body.put("arrival", Map.of("routeId", "u8", "stopId", U8_PLATFORM, "planned", at(arrival).toString()));
        body.put("departure", Map.of("routeId", "m41", "stopId", BUS_STOP, "planned", at(departure).toString(),
                "lastStopId", BUS_END));
        body.put("walkSeconds", walk);
        return call("POST", "/connections", token, body);
    }

    private Reply subscribe(String token, String name) throws Exception {
        return subscribe(token, name, true);
    }

    private Reply subscribe(String token, String name, boolean test) throws Exception {
        return call("PUT", "/subscription", token, Map.of("endpoint", phone.origin() + "/" + name, "test", test,
                "keys", Map.of("p256dh", PushKeys.encode(phone.phone.publicBytes()), "auth", PushKeys.encode(phone.secret))));
    }

    private int subscribe(String token, String endpoint, String key, String auth) throws Exception {
        return call("PUT", "/subscription", token,
                Map.of("endpoint", endpoint, "keys", Map.of("p256dh", key, "auth", auth))).status();
    }

    private Reply call(String method, String path, String token, Object body) throws Exception {
        var request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/api" + path))
                .timeout(Duration.ofSeconds(20))
                .header("Content-Type", "application/json")
                .method(method, body == null ? HttpRequest.BodyPublishers.noBody()
                        : HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(body)));
        if (token != null) {
            request.header("Authorization", "Bearer " + token);
        }
        try (var client = HttpClient.newHttpClient()) {
            var response = client.send(request.build(), HttpResponse.BodyHandlers.ofString());
            return new Reply(response.statusCode(), response.body().isEmpty() ? null : JSON.readTree(response.body()));
        }
    }

    private static void score(long id, int minutes, double p) {
        owner.sql("""
                INSERT INTO engine.score (watch_id, minutes, snapshot_id, fetched_at, p, inputs, model_commit)
                VALUES (?, ?, 's', now(), ?, '{}', 'c')""").params(id, minutes, p).update();
    }

    private static void alert(long id, Integer minutes, Double p, String rule) {
        owner.sql("INSERT INTO engine.alert (watch_id, minutes, rule, p, snapshot_id, fetched_at) VALUES (?, ?, ?, ?, 's', now())")
                .param(id).param(minutes).param(rule).param(p).update();
        owner.sql("INSERT INTO engine.outbox (watch_id, payload) VALUES (?, '{}')").param(id).update();
    }

    private static void delay(String trip, String route, String stop, String planned, Integer seconds, String event) {
        live(trip, route, stop, planned, seconds, event, "SCHEDULED");
    }

    private static void cancel(String trip, String route, String stop, String planned, String event) {
        live(trip, route, stop, planned, null, event, "CANCELED");
    }

    private static void live(String trip, String route, String stop, String planned, Integer delay, String event, String state) {
        owner.sql("""
                INSERT INTO rt_trip_latest (source, trip_id, service_date, service_date_inferred, route_id,
                                            schedule_relationship, fetched_at, snapshot_id)
                VALUES ('production', ?, '2026-12-17', false, ?, ?, now(), 's')""").params(trip, route, state).update();
        owner.sql("""
                INSERT INTO rt_stop_time_latest (source, trip_id, service_date, stop_key_from_id, stop_key,
                                                 service_date_inferred, stop_id, EVENT_delay, EVENT_time, fetched_at, snapshot_id)
                VALUES ('production', ?, '2026-12-17', false, '1', false, ?, ?, ?, now(), 's')""".replace("EVENT", event))
                .param(trip).param(stop).param(delay)
                .param(at(planned).plusSeconds(delay == null ? 0 : delay).atOffset(ZoneOffset.UTC)).update();
    }

    private static String outbox() {
        return owner.sql("""
                SELECT concat_ws(' ', attempts, CASE WHEN sent_at IS NOT NULL THEN 'sent' END, last_error)
                FROM engine.outbox""").query(String.class).single();
    }

    private static long rows(String table) {
        return owner.sql("SELECT count(*) FROM " + table).query(Long.class).single();
    }

    private static List<JsonNode> list(JsonNode array) {
        return StreamSupport.stream(array.spliterator(), false).toList();
    }

    private static List<String> texts(JsonNode array) {
        return list(array).stream().map(JsonNode::asString).toList();
    }

    private static String encode(String text) {
        return URLEncoder.encode(text, StandardCharsets.UTF_8);
    }

    private static Instant at(String clock) {
        return LocalDateTime.parse("2026-12-17T" + clock).atZone(ZoneId.of("Europe/Berlin")).toInstant();
    }

    private static void migrate(String service) throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
                var statement = connection.createStatement();
                var files = Files.list(Path.of(service, "src/main/resources/db/migration"))) {
            for (Path file : files.sorted().toList()) {
                statement.execute(Files.readString(file));
            }
        }
    }

    private static void loadTimetable() throws IOException {
        owner.sql("SELECT rt_ensure_partitions('2026-12-17')").query().listOfRows();
        owner.sql("""
                INSERT INTO gtfs_feed (sha256, archive_path, size_bytes) VALUES ('x', 'x.zip', 1)""").update();
        owner.sql("CREATE TABLE gtfs_stop_time_1 PARTITION OF gtfs_stop_time FOR VALUES IN (1)").update();
        owner.sql("""
                INSERT INTO gtfs_route (feed_id, route_id, route_short_name, route_type)
                VALUES (1, 'u8', 'U8', 400), (1, 'm41', 'M41', 700)""").update();
        owner.sql("""
                INSERT INTO gtfs_stop (feed_id, stop_id, stop_name, parent_station, platform_code) VALUES
                  (1, 'de:11000:900078101', 'U Hermannplatz (Berlin)', NULL, NULL),
                  (1, 'de:11000:900078101::3', 'U Hermannplatz (Berlin)', 'de:11000:900078101', '1 (U8)'),
                  (1, 'de:11000:900078170::1', 'U Hermannplatz (Berlin)', NULL, 'Pos. 7'),
                  (1, 'de:11000:900012103::1', 'U Schönleinstr. (Berlin)', NULL, NULL)""").update();
        owner.sql("""
                INSERT INTO gtfs_transfer (feed_id, from_stop_id, to_stop_id, transfer_type, min_transfer_time)
                VALUES (1, 'de:11000:900078101::3', 'de:11000:900078170::1', 2, 180)""").update();
        owner.sql("""
                INSERT INTO gtfs_calendar
                VALUES (1, 'daily', true, true, true, true, true, true, true, '2026-12-10', '2027-12-11')""").update();
        trip("m41-0803", "m41", BUS_END, "07:58", BUS_STOP, "08:03");
        trip("u8-0810", "u8", BUS_END, "08:08", U8_PLATFORM, "08:10");
        trip("u8-0830", "u8", BUS_END, "08:28", U8_PLATFORM, "08:30");
        for (String departure : List.of("08:12", "08:15", "08:20", "08:25", "08:40")) {
            trip("m41-" + departure.replace(":", ""), "m41", BUS_STOP, departure, BUS_END, "08:50");
        }
    }

    private static void trip(String id, String route, String from, String departure, String to, String arrival) {
        owner.sql("INSERT INTO gtfs_trip (feed_id, trip_id, route_id, service_id, trip_headsign) VALUES (1, ?, ?, 'daily', 'x')")
                .params(id, route).update();
        call(id, 1, from, departure);
        call(id, 2, to, arrival);
    }

    private static void call(String trip, int sequence, String stop, String clock) {
        int seconds = Integer.parseInt(clock.substring(0, 2)) * 3600 + Integer.parseInt(clock.substring(3)) * 60;
        owner.sql("""
                INSERT INTO gtfs_stop_time (feed_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time)
                VALUES (1, ?, ?, ?, ?, ?)""").params(trip, sequence, stop, seconds, seconds).update();
    }
}
