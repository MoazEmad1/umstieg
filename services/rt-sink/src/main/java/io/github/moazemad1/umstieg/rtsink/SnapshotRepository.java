package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;

import org.springframework.jdbc.core.JdbcTemplate;

public class SnapshotRepository {

    private final JdbcTemplate jdbc;

    public SnapshotRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public boolean save(SnapshotRow row) {
        return jdbc.update("""
                INSERT INTO rt_snapshot (snapshot_id, source, fetched_at, status, latency_ms, bytes, feed_ts,
                        entity_count, trip_updates, dead_letters, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (snapshot_id) DO NOTHING
                """,
                row.snapshotId(), row.source(), timestamp(row.fetchedAt()), row.status(), row.latencyMs(), row.bytes(),
                timestamp(row.feedTs()), row.entityCount(), row.tripUpdates(), row.deadLetters(), row.error()) == 1;
    }

    private static OffsetDateTime timestamp(Instant instant) {
        return instant == null ? null : instant.atOffset(ZoneOffset.UTC);
    }
}
