package io.github.moazemad1.umstieg.feedarchive;

public record SnapshotMetadata(
        String source,
        String fetchedAt,
        Integer status,
        Long latencyMs,
        String etag,
        String contentEncoding,
        Long bytes,
        String feedTimestamp,
        Integer entityCount,
        String snapshotFile,
        String error) {
}
