package io.github.moazemad1.umstieg.gtfsloader;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.entry;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@SpringBootTest
@Testcontainers
class GtfsLoaderTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6");

    @Autowired
    GtfsLoader loader;

    @Autowired
    JdbcTemplate jdbc;

    @TempDir
    Path dir;

    @AfterEach
    void removeFeeds() {
        for (long feedId : jdbc.queryForList("SELECT feed_id FROM gtfs_feed", Long.class)) {
            jdbc.execute("DROP TABLE IF EXISTS gtfs_stop_time_" + feedId);
        }
        jdbc.update("DELETE FROM gtfs_feed");
    }

    @Test
    void loadsEveryTable() throws IOException {
        LoadResult result = loader.load(zip("a.zip", feed()));

        assertThat(result.alreadyLoaded()).isFalse();
        assertThat(result.rows()).containsExactly(
                entry("gtfs_agency", 1L), entry("gtfs_route", 1L), entry("gtfs_stop", 2L), entry("gtfs_trip", 1L),
                entry("gtfs_calendar", 1L), entry("gtfs_calendar_date", 1L), entry("gtfs_transfer", 1L),
                entry("gtfs_stop_time", 2L));

        assertThat(jdbc.queryForObject("SELECT agency_phone FROM gtfs_agency", String.class)).isNull();
        assertThat(jdbc.queryForList("SELECT stop_name FROM gtfs_stop ORDER BY stop_id", String.class))
                .containsExactly("S Alexanderplatz, Berlin", "S Ostkreuz");
        assertThat(jdbc.queryForObject("SELECT zone_id FROM gtfs_stop WHERE stop_id = 's1'", String.class)).isNull();
        assertThat(jdbc.queryForMap("SELECT monday, saturday, end_date FROM gtfs_calendar"))
                .containsEntry("monday", true)
                .containsEntry("saturday", false)
                .containsEntry("end_date", java.sql.Date.valueOf(LocalDate.of(2027, 12, 11)));
        assertThat(jdbc.queryForObject("SELECT min_transfer_time FROM gtfs_transfer", Integer.class)).isEqualTo(180);
    }

    @Test
    void storesTimesPastMidnightAsSeconds() throws IOException {
        long feedId = loader.load(zip("a.zip", feed())).feedId();

        assertThat(jdbc.queryForMap(
                "SELECT arrival_time, departure_time FROM gtfs_stop_time WHERE feed_id = ? AND stop_sequence = 1", feedId))
                .containsEntry("arrival_time", 90600)
                .containsEntry("departure_time", 90630);
    }

    @Test
    void sameZipIsLoadedOnce() throws IOException {
        Path zip = zip("a.zip", feed());
        LoadResult first = loader.load(zip);

        LoadResult second = loader.load(zip);

        assertThat(second.alreadyLoaded()).isTrue();
        assertThat(second.feedId()).isEqualTo(first.feedId());
        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_feed", Long.class)).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_stop_time", Long.class)).isEqualTo(2);
    }

    @Test
    void keepsTwoVersionsSideBySide() throws IOException {
        Map<String, String> later = feed();
        later.put("stop_times.txt", later.get("stop_times.txt").replace("25:10:00", "25:12:00"));

        long first = loader.load(zip("a.zip", feed())).feedId();
        long second = loader.load(zip("b.zip", later)).feedId();

        assertThat(second).isNotEqualTo(first);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM pg_inherits WHERE inhparent = 'gtfs_stop_time'::regclass",
                Long.class)).isEqualTo(2);
        assertThat(jdbc.queryForList(
                "SELECT arrival_time FROM gtfs_stop_time WHERE stop_sequence = 1 ORDER BY feed_id", Integer.class))
                .containsExactly(90600, 90720);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_stop", Long.class)).isEqualTo(4);
    }

    @Test
    void badValueLeavesNothingBehind() throws IOException {
        Map<String, String> broken = feed();
        broken.put("stop_times.txt", broken.get("stop_times.txt").replace("25:10:00", "25:61:00"));
        Path zip = zip("a.zip", broken);

        assertThatThrownBy(() -> loader.load(zip))
                .isInstanceOf(GtfsFormatException.class)
                .hasMessageContaining("stop_times.txt line 3")
                .hasMessageContaining("arrival_time");

        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_feed", Long.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_agency", Long.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM pg_inherits WHERE inhparent = 'gtfs_stop_time'::regclass",
                Long.class)).isZero();
    }

    @Test
    void missingRequiredFileOrColumnFails() throws IOException {
        Map<String, String> noStops = feed();
        noStops.remove("stops.txt");
        Map<String, String> noStopId = feed();
        noStopId.put("stop_times.txt", noStopId.get("stop_times.txt").replaceFirst("stop_id", "stop"));

        Path first = zip("a.zip", noStops);
        Path second = zip("b.zip", noStopId);

        assertThatThrownBy(() -> loader.load(first)).hasMessage("stops.txt is missing");
        assertThatThrownBy(() -> loader.load(second)).hasMessage("stop_times.txt has no column stop_id");
    }

    private Path zip(String name, Map<String, String> files) throws IOException {
        Path zip = dir.resolve(name);
        try (OutputStream out = Files.newOutputStream(zip); ZipOutputStream zipOut = new ZipOutputStream(out)) {
            for (Map.Entry<String, String> file : files.entrySet()) {
                zipOut.putNextEntry(new ZipEntry(file.getKey()));
                zipOut.write(file.getValue().getBytes(UTF_8));
                zipOut.closeEntry();
            }
        }
        return zip;
    }

    private static Map<String, String> feed() {
        Map<String, String> files = new LinkedHashMap<>();
        files.put("agency.txt", """
                agency_id,agency_name,agency_url,agency_timezone,agency_lang,agency_phone\r
                "1","S-Bahn Berlin GmbH","https://sbahn.berlin","Europe/Berlin","de",""\r
                """);
        files.put("routes.txt", """
                route_id,agency_id,route_short_name,route_long_name,route_type,route_color,route_text_color,route_desc\r
                "r1","1","S7","",109,"","",""\r
                """);
        files.put("stops.txt", """
                stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,unknown_column\r
                "s1","S Alexanderplatz, Berlin",52.521,13.411,0,"",x\r
                "s2","S Ostkreuz",52.503,13.469,0,"",y\r
                """);
        files.put("trips.txt", """
                route_id,service_id,trip_id,trip_headsign,direction_id\r
                r1,svc1,t1,Ahrensfelde,0\r
                """);
        files.put("calendar.txt", """
                service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\r
                svc1,1,1,1,1,1,0,0,20261103,20271211\r
                """);
        files.put("calendar_dates.txt", """
                service_id,date,exception_type\r
                svc1,20261225,2\r
                """);
        files.put("transfers.txt", """
                from_stop_id,to_stop_id,transfer_type,min_transfer_time
                s1,s2,2,180
                """);
        files.put("stop_times.txt", """
                trip_id,stop_id,stop_sequence,pickup_type,drop_off_type,stop_headsign,arrival_time,departure_time\r
                t1,s1,0,0,0,,23:58:00,23:59:00\r
                t1,s2,1,0,0,,25:10:00,25:10:30\r
                """);
        return files;
    }
}
