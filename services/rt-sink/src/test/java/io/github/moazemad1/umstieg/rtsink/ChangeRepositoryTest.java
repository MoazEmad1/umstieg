package io.github.moazemad1.umstieg.rtsink;

import static io.github.moazemad1.umstieg.rtsink.TripUpdates.at;
import static io.github.moazemad1.umstieg.rtsink.TripUpdates.stop;
import static io.github.moazemad1.umstieg.rtsink.TripUpdates.trip;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.List;
import java.util.concurrent.CompletableFuture;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

import com.google.transit.realtime.GtfsRealtime.TripDescriptor.ScheduleRelationship;

@SpringBootTest(properties = "spring.kafka.listener.auto-startup=false")
@Testcontainers
class ChangeRepositoryTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6");

    @Autowired
    ChangeRepository repository;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    TransactionTemplate transactions;

    @BeforeEach
    void emptyTables() {
        jdbc.execute("TRUNCATE rt_snapshot_written, rt_trip_latest, rt_trip_change, rt_stop_time_latest, rt_stop_time_change");
    }

    @Test
    void writesAChangeForTheFirstValue() {
        var written = repository.write(List.of(delayed(60, "2026-11-06T08:00:00Z")));

        assertThat(written).isEqualTo(new ChangeRepository.Written(1, 1));
        assertThat(count("rt_stop_time_latest")).isEqualTo(1);
        assertThat(count("rt_trip_change")).isEqualTo(1);
    }

    @Test
    void ignoresTheSameValueFetchedLater() {
        repository.write(List.of(delayed(60, "2026-11-06T08:00:00Z")));

        var written = repository.write(List.of(delayed(60, "2026-11-06T08:01:00Z")));

        assertThat(written).isEqualTo(new ChangeRepository.Written(0, 0));
        assertThat(jdbc.queryForObject("SELECT snapshot_id FROM rt_stop_time_latest", String.class))
                .isEqualTo("production/2026/11/06/080000");
    }

    @Test
    void writesAChangeForANewerDifferentValue() {
        repository.write(List.of(delayed(60, "2026-11-06T08:00:00Z")));

        var written = repository.write(List.of(delayed(120, "2026-11-06T08:01:00Z")));

        assertThat(written).isEqualTo(new ChangeRepository.Written(0, 1));
        assertThat(jdbc.queryForObject("SELECT arrival_delay FROM rt_stop_time_latest", Integer.class)).isEqualTo(120);
        assertThat(jdbc.queryForList("SELECT arrival_delay FROM rt_stop_time_change ORDER BY fetched_at", Integer.class))
                .containsExactly(60, 120);
    }

    @Test
    void ignoresAnOlderDifferentValue() {
        repository.write(List.of(delayed(120, "2026-11-06T08:01:00Z")));

        var written = repository.write(List.of(delayed(60, "2026-11-06T08:00:00Z")));

        assertThat(written).isEqualTo(new ChangeRepository.Written(0, 0));
        assertThat(jdbc.queryForObject("SELECT arrival_delay FROM rt_stop_time_latest", Integer.class)).isEqualTo(120);
    }

    @Test
    void writesNothingWhenTheSameRecordsArriveTwice() {
        var day = List.of(delayed(60, "2026-11-06T08:00:00Z"), delayed(120, "2026-11-06T08:01:00Z"), delayed(120, "2026-11-06T08:02:00Z"));

        var first = repository.write(day);
        var second = repository.write(day);

        assertThat(first).isEqualTo(new ChangeRepository.Written(1, 2));
        assertThat(second).isEqualTo(new ChangeRepository.Written(0, 0));
        assertThat(count("rt_stop_time_change")).isEqualTo(2);
    }

    @Test
    void addsUpTheTripUpdatesOfASnapshotAcrossBatches() {
        repository.write(List.of(delayed(60, "2026-11-06T08:00:00Z"), delayed(60, "2026-11-06T08:01:00Z")));
        repository.write(List.of(delayed(60, "2026-11-06T08:01:00Z")), List.of("production/2026/11/06/080100"));

        assertThat(jdbc.queryForList("SELECT trip_updates FROM rt_snapshot_written ORDER BY snapshot_id", Integer.class))
                .containsExactly(1, 3);
    }

    @Test
    void writesATripChangeWhenATripIsCancelled() {
        repository.write(List.of(delayed(60, "2026-11-06T08:00:00Z")));
        var cancelled = trip("t1", "20261106").build().toBuilder();
        cancelled.getTripBuilder().setScheduleRelationship(ScheduleRelationship.CANCELED);

        var written = repository.write(List.of(TripUpdateDecoder.decode(cancelled.build(), at("2026-11-06T08:01:00Z"))));

        assertThat(written).isEqualTo(new ChangeRepository.Written(1, 0));
        assertThat(jdbc.queryForList("SELECT schedule_relationship FROM rt_trip_change ORDER BY fetched_at", String.class))
                .containsExactly(null, "CANCELED");
    }

    @Test
    void keepsANightTripInItsServiceDatePartition() {
        var update = trip("t1", "20261106").addStopTimeUpdate(stop(9, "s9", 0, "2026-11-07T00:30:00Z")).build();

        repository.write(List.of(TripUpdateDecoder.decode(update, at("2026-11-07T00:20:00Z"))));

        assertThat(jdbc.queryForObject("SELECT tableoid::regclass::text FROM rt_stop_time_change", String.class))
                .isEqualTo("rt_stop_time_change_20261106");
    }

    @Test
    void dropsOldDaysWithTheirTrips() {
        repository.write(List.of(onDay("20260105"), onDay("20260106")));

        assertThat(repository.dropDaysBefore(LocalDate.parse("2026-01-06"))).containsExactly(LocalDate.parse("2026-01-05"));

        assertThat(partitionsOf("rt_stop_time_latest")).doesNotContain("rt_stop_time_latest_20260105")
                .contains("rt_stop_time_latest_20260106");
        assertThat(partitionsOf("rt_stop_time_change")).doesNotContain("rt_stop_time_change_20260105")
                .contains("rt_stop_time_change_20260106");
        for (String table : List.of("rt_trip_latest", "rt_trip_change", "rt_stop_time_latest", "rt_stop_time_change")) {
            assertThat(jdbc.queryForList("SELECT DISTINCT service_date::text FROM " + table, String.class))
                    .containsExactly("2026-01-06");
        }
        assertThat(repository.dropDaysBefore(LocalDate.parse("2026-01-06"))).isEmpty();
    }

    @Test
    void writesADroppedDayAgainOnTheNextTry() {
        repository.write(List.of(onDay("20260103")));
        repository.dropDaysBefore(LocalDate.parse("2026-01-04"));

        assertThatThrownBy(() -> repository.write(List.of(onDay("20260103")))).isInstanceOf(DataAccessException.class);

        assertThat(repository.write(List.of(onDay("20260103")))).isEqualTo(new ChangeRepository.Written(1, 1));
    }

    @Test
    void dropsNothingWhileADayIsBeingRead() {
        repository.write(List.of(onDay("20260101")));

        transactions.executeWithoutResult(status -> {
            jdbc.queryForList("SELECT 1 FROM rt_stop_time_change");
            var other = CompletableFuture.supplyAsync(() -> repository.dropDaysBefore(LocalDate.parse("2026-01-02")));
            assertThatThrownBy(other::join).hasCauseInstanceOf(DataAccessException.class);
        });

        assertThat(count("rt_trip_latest")).isEqualTo(1);
        assertThat(count("rt_stop_time_latest")).isEqualTo(1);
        assertThat(repository.dropDaysBefore(LocalDate.parse("2026-01-02"))).containsExactly(LocalDate.parse("2026-01-01"));
    }

    @Test
    void keepsTheLastDaysAndToday() {
        repository.write(List.of(onDay("20260107"), onDay("20260108"), onDay("20260122")));

        new OldDays(repository, 14, Clock.fixed(Instant.parse("2026-01-22T00:20:00Z"), ZoneOffset.UTC)).drop();

        assertThat(jdbc.queryForList("SELECT service_date::text FROM rt_trip_latest ORDER BY 1", String.class))
                .containsExactly("2026-01-08", "2026-01-22");
    }

    private List<String> partitionsOf(String table) {
        return jdbc.queryForList(
                "SELECT inhrelid::regclass::text FROM pg_inherits WHERE inhparent = ?::regclass", String.class, table);
    }

    private static TripUpdateRows onDay(String day) {
        var update = trip("t1", day).addStopTimeUpdate(stop(1, "s1", 60, "2026-01-05T08:10:00Z")).build();
        return TripUpdateDecoder.decode(update, at("2026-11-06T08:00:00Z"));
    }

    private static TripUpdateRows delayed(int delay, String fetchedAt) {
        var update = trip("t1", "20261106").addStopTimeUpdate(stop(1, "s1", delay, "2026-11-06T08:10:00Z")).build();
        return TripUpdateDecoder.decode(update, at(fetchedAt));
    }

    private int count(String table) {
        return jdbc.queryForObject("SELECT count(*) FROM " + table, Integer.class);
    }
}
