package io.github.moazemad1.umstieg.timetable;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.List;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@Testcontainers
class TimetableTest {

    private static final Path MIGRATIONS = Path.of("../../services/gtfs-loader/src/main/resources/db/migration");
    private static final Station HERMANNPLATZ = new Station("U Hermannplatz (Berlin)",
            List.of("de:11000:900078101::1", "de:11000:900078101::3", "de:11000:900078170::1"));

    @Container
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6");

    static JdbcClient jdbc;

    @BeforeAll
    static void migrate() throws IOException {
        jdbc = JdbcClient.create(new DriverManagerDataSource(
                postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword()));
        try (var files = Files.list(MIGRATIONS)) {
            for (Path file : files.sorted().toList()) {
                jdbc.sql(Files.readString(file)).update();
            }
        }
    }

    @BeforeEach
    void loadTimetable() {
        jdbc.sql("DELETE FROM gtfs_feed").update();
        jdbc.sql("DROP TABLE IF EXISTS gtfs_stop_time_old, gtfs_stop_time_new").update();
        feed("old");
        trip("old", "gone", "u8", "daily", "Wittenau", "08:00 de:11000:900078101::3");
        feed("new");
    }

    @Test
    void needsATimetable() {
        jdbc.sql("DELETE FROM gtfs_feed").update();

        assertThatThrownBy(() -> Timetable.latest(jdbc)).hasMessage("no timetable loaded");
    }

    @Test
    void listsStationsThatTripsStopAt() {
        trip("new", "t1", "u8", "daily", "Wittenau",
                "08:00 de:11000:900078101::3", "08:02 de:11000:900078170::1", "08:04 de:11000:900012103::1");

        assertThat(Timetable.latest(jdbc).stations()).containsExactly(
                new Station("U Hermannplatz (Berlin)", List.of("de:11000:900078101::3", "de:11000:900078170::1")),
                new Station("U Schönleinstr. (Berlin)", List.of("de:11000:900012103::1")));
    }

    @Test
    void listsArrivalsInOrder() {
        trip("new", "t1", "u8", "daily", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");
        trip("new", "t2", "m41", "daily", "Hauptbahnhof", "07:58 de:11000:900012103::1", "08:03 de:11000:900078170::1");
        trip("new", "late", "u8", "daily", "Wittenau", "08:58 de:11000:900012103::1", "09:05 de:11000:900078101::3");
        trip("new", "starts-here", "u7", "daily", "Rudow", "08:04 de:11000:900078101::1", "08:06 de:11000:900012103::1");

        var arrivals = Timetable.latest(jdbc).arrivals(HERMANNPLATZ, at("2026-12-17T08:00"), at("2026-12-17T09:00"));

        assertThat(arrivals).containsExactly(
                new Arrival("m41", "M41", Mode.BUS, "Hauptbahnhof", "de:11000:900078170::1", "Pos. 7", at("2026-12-17T08:03")),
                new Arrival("u8", "U8", Mode.U_BAHN, "Wittenau", "de:11000:900078101::3", "1 (U8)", at("2026-12-17T08:05")));
    }

    @Test
    void dropsSecondsForTrainsOnly() {
        trip("new", "t1", "u8", "daily", "Wittenau", "07:58 de:11000:900012103::1", "08:05:30 de:11000:900078101::3");
        trip("new", "t2", "m41", "daily", "Hauptbahnhof", "07:58 de:11000:900012103::1", "08:05:30 de:11000:900078170::1");

        var arrivals = Timetable.latest(jdbc).arrivals(HERMANNPLATZ, at("2026-12-17T08:05"), at("2026-12-17T08:06"));

        assertThat(arrivals).extracting(Arrival::line, Arrival::planned).containsExactly(
                tuple("U8", at("2026-12-17T08:05")),
                tuple("M41", at("2026-12-17T08:05:30")));
    }

    @Test
    void followsTheCalendarAndItsExceptions() {
        trip("new", "t1", "u8", "weekdays", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");

        assertThat(arrivalsAtEight("2026-12-17")).hasSize(1);
        assertThat(arrivalsAtEight("2026-12-19")).isEmpty();
        assertThat(arrivalsAtEight("2026-12-25")).isEmpty();
        assertThat(arrivalsAtEight("2026-12-27")).hasSize(1);
        assertThat(arrivalsAtEight("2027-12-16")).isEmpty();
    }

    @Test
    void findsTripsOfYesterdayAfterMidnight() {
        trip("new", "t1", "u8", "weekdays", "Wittenau", "24:20 de:11000:900012103::1", "24:30 de:11000:900078101::3");

        var friday = Timetable.latest(jdbc).arrivals(HERMANNPLATZ, at("2026-12-18T23:50"), at("2026-12-19T00:50"));

        assertThat(friday).extracting(Arrival::planned).containsExactly(at("2026-12-19T00:30"));
        assertThat(Timetable.latest(jdbc).arrivals(HERMANNPLATZ, at("2026-12-19T23:50"), at("2026-12-20T00:50"))).isEmpty();
    }

    @Test
    void keepsTheClockOnTheDayItChanges() {
        trip("new", "t1", "u8", "daily", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");

        assertThat(arrivalsAtEight("2027-03-28")).extracting(Arrival::planned).containsExactly(at("2027-03-28T08:05"));
    }

    @Test
    void offersDeparturesTheEngineCanScore() {
        trip("new", "a", "u8", "daily", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");
        trip("new", "same-station", "u7", "daily", "Rudow", "08:09 de:11000:900078101::1", "08:12 de:11000:900012103::1");
        trip("new", "listed", "m41", "daily", "Hauptbahnhof", "08:10 de:11000:900078170::1", "08:20 de:11000:900012103::1");
        trip("new", "no-walk-known", "m41", "daily", "Hauptbahnhof", "08:11 de:11000:900012103::1", "08:20 de:11000:900078170::1");
        trip("new", "same-line", "u8", "daily", "Hermannstr.", "08:08 de:11000:900078101::1", "08:12 de:11000:900012103::1");
        trip("new", "ends-here", "u7", "daily", "Hermannplatz", "08:00 de:11000:900012103::1", "08:09 de:11000:900078101::1");
        trip("new", "before", "u7", "daily", "Rudow", "08:04 de:11000:900078101::1", "08:12 de:11000:900012103::1");
        transfer("de:11000:900078101::3", "de:11000:900078170::1", 240);
        var timetable = Timetable.latest(jdbc);
        var arrival = timetable.arrivals(HERMANNPLATZ, at("2026-12-17T08:05"), at("2026-12-17T08:05")).getFirst();

        assertThat(timetable.departures(arrival, at("2026-12-17T08:35"))).containsExactly(
                new Departure("u7", "U7", Mode.U_BAHN, "Rudow", "de:11000:900078101::1", "U Hermannplatz (Berlin)",
                        "1 (U7)", at("2026-12-17T08:09"), "de:11000:900012103::1", 180, false),
                new Departure("m41", "M41", Mode.BUS, "Hauptbahnhof", "de:11000:900078170::1", "U Hermannplatz (Berlin)",
                        "Pos. 7", at("2026-12-17T08:10"), "de:11000:900012103::1", 240, true));
    }

    @Test
    void showsATripOnceWhenTheTimetableHasItTwice() {
        trip("new", "a1", "u8", "daily", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");
        trip("new", "a2", "u8", "weekdays", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");

        assertThat(arrivalsAtEight("2026-12-17")).hasSize(1);
    }

    @Test
    void leavesOutStopsWhereNobodyGetsOnOrOff() {
        trip("new", "a", "u8", "daily", "Wittenau", "07:58 de:11000:900012103::1", "08:05 de:11000:900078101::3");
        trip("new", "b", "u7", "daily", "Rudow", "08:00 de:11000:900012103::1", "08:09 de:11000:900078101::1",
                "08:12 de:11000:900012103::1");
        jdbc.sql("UPDATE gtfs_stop_time SET pickup_type = 1, drop_off_type = 1 WHERE trip_id = 'b'").update();
        var timetable = Timetable.latest(jdbc);

        var arrivals = timetable.arrivals(HERMANNPLATZ, at("2026-12-17T08:00"), at("2026-12-17T09:00"));

        assertThat(arrivals).extracting(Arrival::line).containsExactly("U8");
        assertThat(timetable.departures(arrivals.getFirst(), at("2026-12-17T08:35"))).isEmpty();
    }

    private static List<Arrival> arrivalsAtEight(String day) {
        return Timetable.latest(jdbc).arrivals(HERMANNPLATZ, at(day + "T08:00"), at(day + "T09:00"));
    }

    private static Instant at(String berlin) {
        return LocalDateTime.parse(berlin).atZone(ZoneId.of("Europe/Berlin")).toInstant();
    }

    @Test
    void picksTheStopInTheMiddle() {
        jdbc.sql("""
                UPDATE gtfs_stop s SET stop_lat = p.lat, stop_lon = p.lon
                FROM (VALUES ('de:11000:900078101::1', 52.480, 13.420), ('de:11000:900078101::3', 52.486, 13.424),
                             ('de:11000:900078170::1', 52.490, 13.428)) p (stop_id, lat, lon)
                WHERE s.stop_id = p.stop_id""").update();
        var timetable = Timetable.latest(jdbc);

        assertThat(timetable.middle(HERMANNPLATZ.stopIds())).contains(new Place(52.486, 13.424));
        assertThat(timetable.middle(List.of("de:11000:900078170::1", "nowhere"))).contains(new Place(52.490, 13.428));
        assertThat(timetable.middle(List.of("de:11000:900012103::1"))).isEmpty();
    }

    @Test
    void knowsWhereYouCanChange() {
        transfer("de:11000:900078101::3", "de:11000:900012103::1", 300);
        var timetable = Timetable.latest(jdbc);

        assertThat(timetable.isChange("de:11000:900078101::3", "de:11000:900078101::1")).isTrue();
        assertThat(timetable.isChange("de:11000:900078101::3", "de:11000:900012103::1")).isTrue();
        assertThat(timetable.isChange("de:11000:900012103::1", "de:11000:900078101::3")).isFalse();
    }

    private static void feed(String name) {
        long id = jdbc.sql("INSERT INTO gtfs_feed (sha256, archive_path, size_bytes) VALUES (?, ?, 1) RETURNING feed_id")
                .params(name, name + ".zip").query(Long.class).single();
        jdbc.sql("CREATE TABLE gtfs_stop_time_" + name + " PARTITION OF gtfs_stop_time FOR VALUES IN (" + id + ")").update();
        jdbc.sql("""
                INSERT INTO gtfs_route (feed_id, route_id, route_short_name, route_type)
                SELECT :feed, x.* FROM (VALUES ('u7', 'U7', 400), ('u8', 'U8', 400), ('m41', 'M41', 700)) x""")
                .param("feed", id).update();
        jdbc.sql("""
                INSERT INTO gtfs_stop (feed_id, stop_id, stop_name, parent_station, platform_code)
                SELECT :feed, x.* FROM (VALUES
                  ('de:11000:900078101', 'U Hermannplatz (Berlin)', NULL, NULL),
                  ('de:11000:900078101::1', 'U Hermannplatz (Berlin)', 'de:11000:900078101', '1 (U7)'),
                  ('de:11000:900078101::3', 'U Hermannplatz (Berlin)', 'de:11000:900078101', '1 (U8)'),
                  ('de:11000:900078170::1', 'U Hermannplatz (Berlin)', NULL, 'Pos. 7'),
                  ('de:11000:900012103::1', 'U Schönleinstr. (Berlin)', NULL, NULL)) x""")
                .param("feed", id).update();
        jdbc.sql("""
                INSERT INTO gtfs_calendar
                VALUES (:feed, 'daily', true, true, true, true, true, true, true, '2026-12-10', '2027-12-11'),
                       (:feed, 'weekdays', true, true, true, true, true, false, false, '2026-12-10', '2027-12-11')""")
                .param("feed", id).update();
        jdbc.sql("""
                INSERT INTO gtfs_calendar_date
                VALUES (:feed, 'weekdays', '2026-12-25', 2), (:feed, 'weekdays', '2026-12-27', 1)""")
                .param("feed", id).update();
    }

    private static void trip(String feed, String tripId, String route, String service, String towards, String... calls) {
        long id = jdbc.sql("SELECT feed_id FROM gtfs_feed WHERE sha256 = ?").param(feed).query(Long.class).single();
        jdbc.sql("INSERT INTO gtfs_trip (feed_id, trip_id, route_id, service_id, trip_headsign) VALUES (?, ?, ?, ?, ?)")
                .params(id, tripId, route, service, towards).update();
        for (int i = 0; i < calls.length; i++) {
            String[] call = calls[i].split(" ");
            String[] clock = call[0].split(":");
            int seconds = Integer.parseInt(clock[0]) * 3600 + Integer.parseInt(clock[1]) * 60
                    + (clock.length > 2 ? Integer.parseInt(clock[2]) : 0);
            jdbc.sql("""
                    INSERT INTO gtfs_stop_time (feed_id, trip_id, stop_sequence, stop_id, arrival_time, departure_time)
                    VALUES (?, ?, ?, ?, ?, ?)""")
                    .params(id, tripId, i, call[1], seconds, seconds).update();
        }
    }

    private static void transfer(String from, String to, int seconds) {
        jdbc.sql("""
                INSERT INTO gtfs_transfer (feed_id, from_stop_id, to_stop_id, transfer_type, min_transfer_time)
                SELECT max(feed_id), ?, ?, 2, ? FROM gtfs_feed""").params(from, to, seconds).update();
    }
}
