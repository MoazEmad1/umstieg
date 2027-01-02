package io.github.moazemad1.umstieg.rtsink;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@SpringBootTest(properties = "spring.kafka.listener.auto-startup=false")
@Testcontainers
class SchemaMigrationTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6").withInitScript("existing-schema.sql");

    @Autowired
    JdbcTemplate jdbc;

    @Test
    void migratesNextToTheTimetableTables() {
        var tables = jdbc.queryForList(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename NOT LIKE '%\\_2%'",
                String.class);

        assertThat(tables).containsExactlyInAnyOrder(
                "gtfs_feed", "flyway_rt_sink_history", "rt_snapshot", "rt_snapshot_written", "rt_trip_latest", "rt_trip_change",
                "rt_stop_time_latest", "rt_stop_time_change");
    }

    @Test
    void partitionsStopTimesByServiceDate() {
        var strategies = jdbc.queryForList(
                "SELECT partstrat FROM pg_partitioned_table WHERE partrelid IN ('rt_stop_time_latest'::regclass, 'rt_stop_time_change'::regclass)",
                String.class);

        assertThat(strategies).containsExactly("r", "r");
    }

    @Test
    void createsADaysPartitionsOnce() {
        jdbc.execute("SELECT rt_ensure_partitions('2026-11-06')");
        jdbc.execute("SELECT rt_ensure_partitions('2026-11-06')");
        jdbc.update("""
                INSERT INTO rt_stop_time_change (source, trip_id, service_date, stop_key_from_id, stop_key, fetched_at, snapshot_id)
                VALUES ('production', 't1', '2026-11-06', false, '1', '2026-11-06T23:59:00Z', 's1')""");

        var partition = jdbc.queryForObject(
                "SELECT tableoid::regclass::text FROM rt_stop_time_change WHERE trip_id = 't1'", String.class);
        assertThat(partition).isEqualTo("rt_stop_time_change_20261106");
        assertThat(jdbc.queryForList(
                "SELECT inhrelid::regclass::text FROM pg_inherits WHERE inhparent = 'rt_stop_time_latest'::regclass",
                String.class)).containsExactly("rt_stop_time_latest_20261106");
    }

    @Test
    void createsTheEngineTablesInTheirOwnSchema() {
        var tables = jdbc.queryForList(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'engine'", String.class);

        assertThat(tables).containsExactlyInAnyOrder("watch", "score", "alert", "outbox", "outcome", "progress",
                "processed");
    }

    @Test
    void createsTheRiderTablesInTheirOwnSchema() {
        var tables = jdbc.queryForList(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'rider'", String.class);

        assertThat(tables).containsExactlyInAnyOrder("device", "connection", "journey", "route_search");
    }

    @Test
    void allowsOneAlertPerWatchAndOnlyAtAScoredMoment() {
        long watch = jdbc.queryForObject("""
                INSERT INTO engine.watch (a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id, b_dep_plan, b_last_stop_id)
                VALUES ('r1', 's1', '2026-11-18T08:10:00Z', 'r2', 's2', '2026-11-18T08:15:00Z', 's9')
                RETURNING watch_id""", Long.class);
        jdbc.update("""
                INSERT INTO engine.score (watch_id, minutes, snapshot_id, fetched_at, p, inputs, model_commit)
                VALUES (?, 10, 'x', '2026-11-18T08:00:00Z', 0.4, '{}', 'c')""", watch);
        String alert = """
                INSERT INTO engine.alert (watch_id, minutes, rule, p, snapshot_id, fetched_at)
                VALUES (?, ?, 'two in a row', 0.4, 'x', '2026-11-18T08:00:00Z')""";

        assertThatThrownBy(() -> jdbc.update(alert, watch, 20)).isInstanceOf(DataIntegrityViolationException.class);
        jdbc.update(alert, watch, 10);
        assertThatThrownBy(() -> jdbc.update(alert, watch, 10)).isInstanceOf(DataIntegrityViolationException.class);
        jdbc.update("INSERT INTO engine.outbox (watch_id, payload) VALUES (?, '{}')", watch);
        assertThatThrownBy(() -> jdbc.update("INSERT INTO engine.outbox (watch_id, payload) VALUES (?, '{}')", watch))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void allowsACancellationAlertWithoutAScore() {
        long watch = jdbc.queryForObject("""
                INSERT INTO engine.watch (a_route_id, a_stop_id, a_arr_plan, b_route_id, b_stop_id, b_dep_plan, b_last_stop_id)
                VALUES ('r1', 's1', '2026-11-18T08:10:00Z', 'r2', 's2', '2026-11-18T08:15:00Z', 's9')
                RETURNING watch_id""", Long.class);
        String alert = """
                INSERT INTO engine.alert (watch_id, minutes, rule, p, snapshot_id, fetched_at)
                VALUES (?, NULL, 'B cancelled', ?, 'x', '2026-11-18T08:00:00Z')""";

        assertThatThrownBy(() -> jdbc.update(alert, watch, 0.4)).isInstanceOf(DataIntegrityViolationException.class);
        jdbc.update(alert, watch, null);
    }
}
