package io.github.moazemad1.umstieg.rtpublisher;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Optional;
import java.util.zip.GZIPOutputStream;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.FeedHeader;
import com.google.transit.realtime.GtfsRealtime.FeedMessage;
import com.google.transit.realtime.GtfsRealtime.TripDescriptor;
import com.google.transit.realtime.GtfsRealtime.TripUpdate;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;
import io.github.moazemad1.umstieg.feedarchive.SnapshotMetadata;

final class Snapshots {

    static final Instant FEED_TS = Instant.parse("2026-11-06T07:59:58Z");

    private Snapshots() {
    }

    static FeedMessage feed(String... tripIds) {
        var feed = FeedMessage.newBuilder()
                .setHeader(FeedHeader.newBuilder().setGtfsRealtimeVersion("2.0").setTimestamp(FEED_TS.getEpochSecond()));
        for (int i = 0; i < tripIds.length; i++) {
            feed.addEntity(FeedEntity.newBuilder()
                    .setId("e" + i)
                    .setTripUpdate(TripUpdate.newBuilder().setTrip(TripDescriptor.newBuilder().setTripId(tripIds[i]))));
        }
        return feed.build();
    }

    static SnapshotMetadata metadata(String fetchedAt, int status, FeedMessage feed, String snapshotFile) {
        return new SnapshotMetadata("production", fetchedAt, status, 100L, null, null, 0L, null,
                feed == null ? null : feed.getEntityCount(), snapshotFile, null);
    }

    static ArchivedSnapshot snapshot(String name, FeedMessage feed) {
        return new ArchivedSnapshot("production/2026/11/06/" + name,
                metadata("2026-11-06T08:00:00Z", feed == null ? 304 : 200, feed, feed == null ? null : name + ".pb"),
                Optional.ofNullable(feed));
    }

    static void writeRaw(Path dayDir, String name, String fetchedAt, int status, FeedMessage feed, JsonMapper json)
            throws IOException {
        Files.createDirectories(dayDir);
        String snapshotFile = null;
        if (feed != null) {
            snapshotFile = name + ".pb.gz";
            var out = new ByteArrayOutputStream();
            try (var gz = new GZIPOutputStream(out)) {
                gz.write(feed.toByteArray());
            }
            Files.write(dayDir.resolve(snapshotFile), out.toByteArray());
        }
        Files.write(dayDir.resolve(name + ".json"), json.writeValueAsBytes(metadata(fetchedAt, status, feed, snapshotFile)));
    }
}
