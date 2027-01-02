package io.github.moazemad1.umstieg.gtfsloader;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@SpringBootTest
@Testcontainers
class SchemaMigrationTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6").withInitScript("existing-schema.sql");

    @Autowired
    JdbcTemplate jdbc;

    @Test
    void createsTimetableTables() {
        var tables = jdbc.queryForList(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name LIKE 'gtfs_%'",
                String.class);

        assertThat(tables).containsExactlyInAnyOrder(
                "gtfs_feed", "gtfs_agency", "gtfs_route", "gtfs_stop", "gtfs_trip",
                "gtfs_calendar", "gtfs_calendar_date", "gtfs_transfer", "gtfs_stop_time");
    }

    @Test
    void partitionsStopTimesByFeed() {
        var strategy = jdbc.queryForObject(
                "SELECT partstrat FROM pg_partitioned_table WHERE partrelid = 'gtfs_stop_time'::regclass",
                String.class);

        assertThat(strategy).isEqualTo("l");
    }

    @Test
    void everyFeedGetsTheIndexByStop() {
        jdbc.execute("CREATE TABLE gtfs_stop_time_indexed PARTITION OF gtfs_stop_time FOR VALUES IN (99)");

        var indexes = jdbc.queryForList(
                "SELECT indexdef FROM pg_indexes WHERE tablename = 'gtfs_stop_time_indexed'", String.class);

        assertThat(indexes).anyMatch(definition -> definition.endsWith("(stop_id, departure_time)"));
        jdbc.execute("DROP TABLE gtfs_stop_time_indexed");
    }

    @Test
    void deletingFeedRemovesItsStopTimes() {
        long feedId = jdbc.queryForObject(
                "INSERT INTO gtfs_feed (sha256, archive_path, size_bytes) VALUES ('abc', 'x.zip', 1) RETURNING feed_id",
                Long.class);
        jdbc.execute("CREATE TABLE gtfs_stop_time_test PARTITION OF gtfs_stop_time FOR VALUES IN (" + feedId + ")");
        jdbc.update("INSERT INTO gtfs_stop_time (feed_id, trip_id, stop_sequence, stop_id, arrival_time) VALUES (?, 't1', 1, 's1', 90000)", feedId);

        jdbc.update("DELETE FROM gtfs_feed WHERE feed_id = ?", feedId);

        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_stop_time", Long.class)).isZero();
        jdbc.execute("DROP TABLE gtfs_stop_time_test");
    }
}
