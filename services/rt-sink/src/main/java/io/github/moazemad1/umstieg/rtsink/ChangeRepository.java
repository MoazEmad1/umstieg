package io.github.moazemad1.umstieg.rtsink;

import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.sql.Types;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

public class ChangeRepository {

    public record Written(int tripChanges, int stopChanges) { }

    private static final String TRIP_SQL = """
            WITH changed AS (
                INSERT INTO rt_trip_latest AS latest (source, trip_id, service_date, service_date_inferred, route_id,
                        direction_id, start_time, schedule_relationship, delay, fetched_at, snapshot_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (source, trip_id, service_date) DO UPDATE SET
                    route_id = EXCLUDED.route_id,
                    direction_id = EXCLUDED.direction_id,
                    start_time = EXCLUDED.start_time,
                    schedule_relationship = EXCLUDED.schedule_relationship,
                    delay = EXCLUDED.delay,
                    fetched_at = EXCLUDED.fetched_at,
                    snapshot_id = EXCLUDED.snapshot_id
                WHERE latest.fetched_at < EXCLUDED.fetched_at
                  AND (latest.route_id, latest.direction_id, latest.start_time, latest.schedule_relationship, latest.delay)
                      IS DISTINCT FROM
                      (EXCLUDED.route_id, EXCLUDED.direction_id, EXCLUDED.start_time, EXCLUDED.schedule_relationship, EXCLUDED.delay)
                RETURNING *
            )
            INSERT INTO rt_trip_change (source, trip_id, service_date, fetched_at, snapshot_id, route_id, direction_id,
                    start_time, schedule_relationship, delay)
            SELECT source, trip_id, service_date, fetched_at, snapshot_id, route_id, direction_id,
                   start_time, schedule_relationship, delay
            FROM changed
            """;

    private static final String STOP_SQL = """
            WITH changed AS (
                INSERT INTO rt_stop_time_latest AS latest (source, trip_id, service_date, stop_key_from_id, stop_key,
                        service_date_inferred, stop_sequence, stop_id, arrival_delay, arrival_time, departure_delay,
                        departure_time, schedule_relationship, fetched_at, snapshot_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (source, trip_id, service_date, stop_key_from_id, stop_key) DO UPDATE SET
                    stop_sequence = EXCLUDED.stop_sequence,
                    stop_id = EXCLUDED.stop_id,
                    arrival_delay = EXCLUDED.arrival_delay,
                    arrival_time = EXCLUDED.arrival_time,
                    departure_delay = EXCLUDED.departure_delay,
                    departure_time = EXCLUDED.departure_time,
                    schedule_relationship = EXCLUDED.schedule_relationship,
                    fetched_at = EXCLUDED.fetched_at,
                    snapshot_id = EXCLUDED.snapshot_id
                WHERE latest.fetched_at < EXCLUDED.fetched_at
                  AND (latest.stop_sequence, latest.stop_id, latest.arrival_delay, latest.arrival_time,
                       latest.departure_delay, latest.departure_time, latest.schedule_relationship)
                      IS DISTINCT FROM
                      (EXCLUDED.stop_sequence, EXCLUDED.stop_id, EXCLUDED.arrival_delay, EXCLUDED.arrival_time,
                       EXCLUDED.departure_delay, EXCLUDED.departure_time, EXCLUDED.schedule_relationship)
                RETURNING *
            )
            INSERT INTO rt_stop_time_change (source, trip_id, service_date, stop_key_from_id, stop_key, fetched_at,
                    snapshot_id, stop_sequence, stop_id, arrival_delay, arrival_time, departure_delay, departure_time,
                    schedule_relationship)
            SELECT source, trip_id, service_date, stop_key_from_id, stop_key, fetched_at,
                   snapshot_id, stop_sequence, stop_id, arrival_delay, arrival_time, departure_delay, departure_time,
                   schedule_relationship
            FROM changed
            """;

    private static final String WRITTEN_SQL = """
            INSERT INTO rt_snapshot_written AS written (snapshot_id, trip_updates)
            VALUES (?, ?)
            ON CONFLICT (snapshot_id) DO UPDATE SET trip_updates = written.trip_updates + EXCLUDED.trip_updates
            """;

    private final JdbcTemplate jdbc;
    private final TransactionTemplate transactions;
    private final Set<LocalDate> partitions = ConcurrentHashMap.newKeySet();

    public ChangeRepository(JdbcTemplate jdbc, TransactionTemplate transactions) {
        this.jdbc = jdbc;
        this.transactions = transactions;
    }

    public Written write(List<TripUpdateRows> updates) {
        return write(updates, List.of());
    }

    public Written write(List<TripUpdateRows> updates, List<String> deadSnapshotIds) {
        ensurePartitions(updates);
        List<TripRow> trips = updates.stream().map(TripUpdateRows::trip).toList();
        List<StopRow> stops = updates.stream().flatMap(update -> update.stops().stream()).toList();
        Map<String, Integer> perSnapshot = new TreeMap<>();
        trips.forEach(trip -> perSnapshot.merge(trip.snapshotId(), 1, Integer::sum));
        deadSnapshotIds.forEach(id -> perSnapshot.merge(id, 1, Integer::sum));
        try {
            return transactions.execute(status -> {
                var written = new Written(
                        sum(jdbc.batchUpdate(TRIP_SQL, trips, 1000, ChangeRepository::setTrip)),
                        sum(jdbc.batchUpdate(STOP_SQL, stops, 1000, ChangeRepository::setStop)));
                perSnapshot.forEach((id, count) -> jdbc.update(WRITTEN_SQL, id, count));
                return written;
            });
        } catch (RuntimeException e) {
            partitions.clear();
            throw e;
        }
    }

    public List<LocalDate> dropDaysBefore(LocalDate cutoff) {
        return jdbc.queryForList("SELECT rt_drop_days_before(?) ORDER BY 1", LocalDate.class, cutoff);
    }

    private void ensurePartitions(Collection<TripUpdateRows> updates) {
        var days = new TreeSet<LocalDate>();
        updates.forEach(update -> update.stops().forEach(stop -> days.add(stop.serviceDate())));
        days.removeAll(partitions);
        for (LocalDate day : days) {
            jdbc.queryForList("SELECT rt_ensure_partitions(?)", day);
            partitions.add(day);
        }
    }

    private static void setTrip(PreparedStatement statement, TripRow trip) throws SQLException {
        statement.setString(1, trip.source());
        statement.setString(2, trip.tripId());
        statement.setObject(3, trip.serviceDate());
        statement.setBoolean(4, trip.serviceDateInferred());
        statement.setString(5, trip.routeId());
        statement.setObject(6, trip.directionId(), Types.INTEGER);
        statement.setString(7, trip.startTime());
        statement.setString(8, trip.scheduleRelationship());
        statement.setObject(9, trip.delay(), Types.INTEGER);
        statement.setObject(10, timestamp(trip.fetchedAt()));
        statement.setString(11, trip.snapshotId());
    }

    private static void setStop(PreparedStatement statement, StopRow stop) throws SQLException {
        statement.setString(1, stop.source());
        statement.setString(2, stop.tripId());
        statement.setObject(3, stop.serviceDate());
        statement.setBoolean(4, stop.stopKeyFromId());
        statement.setString(5, stop.stopKey());
        statement.setBoolean(6, stop.serviceDateInferred());
        statement.setObject(7, stop.stopSequence(), Types.INTEGER);
        statement.setString(8, stop.stopId());
        statement.setObject(9, stop.arrivalDelay(), Types.INTEGER);
        statement.setObject(10, timestamp(stop.arrivalTime()), Types.TIMESTAMP_WITH_TIMEZONE);
        statement.setObject(11, stop.departureDelay(), Types.INTEGER);
        statement.setObject(12, timestamp(stop.departureTime()), Types.TIMESTAMP_WITH_TIMEZONE);
        statement.setString(13, stop.scheduleRelationship());
        statement.setObject(14, timestamp(stop.fetchedAt()));
        statement.setString(15, stop.snapshotId());
    }

    private static OffsetDateTime timestamp(Instant instant) {
        return instant == null ? null : instant.atOffset(ZoneOffset.UTC);
    }

    private static int sum(int[][] counts) {
        return Arrays.stream(counts).flatMapToInt(Arrays::stream).sum();
    }
}
