package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;

import io.github.moazemad1.umstieg.feedarchive.SnapshotMetadata;

public record SnapshotRow(
        String snapshotId,
        String source,
        Instant fetchedAt,
        Integer status,
        Long latencyMs,
        Long bytes,
        Instant feedTs,
        Integer entityCount,
        int tripUpdates,
        int deadLetters,
        String error) {

    public record Message(String snapshotId, SnapshotMetadata metadata, int tripUpdates, int deadLetters) { }

    public static SnapshotRow from(Message message) {
        if (message.snapshotId() == null || message.metadata() == null) {
            throw new IllegalArgumentException("snapshot without id or metadata");
        }
        SnapshotMetadata metadata = message.metadata();
        return new SnapshotRow(
                message.snapshotId(),
                metadata.source(),
                Instant.parse(metadata.fetchedAt()),
                metadata.status(),
                metadata.latencyMs(),
                metadata.bytes(),
                metadata.feedTimestamp() == null ? null : Instant.parse(metadata.feedTimestamp()),
                metadata.entityCount(),
                message.tripUpdates(),
                message.deadLetters(),
                metadata.error());
    }
}
