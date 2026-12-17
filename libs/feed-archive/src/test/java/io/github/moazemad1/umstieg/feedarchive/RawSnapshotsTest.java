package io.github.moazemad1.umstieg.feedarchive;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.BufferedOutputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Stream;
import java.util.zip.GZIPInputStream;
import java.util.zip.GZIPOutputStream;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.github.luben.zstd.ZstdOutputStream;
import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.FeedHeader;
import com.google.transit.realtime.GtfsRealtime.FeedMessage;
import com.google.transit.realtime.GtfsRealtime.TripDescriptor;
import com.google.transit.realtime.GtfsRealtime.TripUpdate;

import tools.jackson.databind.json.JsonMapper;

class RawSnapshotsTest {

    @TempDir
    Path root;

    JsonMapper json = JsonMapper.builder().build();
    Path dayDir;

    @BeforeEach
    void writeDay() throws IOException {
        dayDir = Files.createDirectories(root.resolve("production/2026/11/06"));
        writeSnapshot("080010", 304, null);
        writeSnapshot("080000", 200, feed(2));
        Files.writeString(dayDir.resolve("080020.json.tmp"), "{");
    }

    @Test
    void readsSidecarsInNameOrderAndSkipsUnfinishedFiles() throws IOException {
        List<ArchivedSnapshot> snapshots = new ArrayList<>();
        RawSnapshots.read(dayDir, json, snapshots::add);

        assertThat(snapshots).extracting(ArchivedSnapshot::name)
                .containsExactly("production/2026/11/06/080000", "production/2026/11/06/080010");
        assertThat(snapshots.get(0).feed()).contains(feed(2));
        assertThat(snapshots.get(1).feed()).isEmpty();
        assertThat(snapshots.get(1).metadata().status()).isEqualTo(304);
    }

    @Test
    void readsOnlySnapshotsAfterAGivenName() throws IOException {
        List<ArchivedSnapshot> snapshots = new ArrayList<>();
        RawSnapshots.readAfter(dayDir, json, "production/2026/11/06/080000", snapshots::add);

        assertThat(snapshots).extracting(ArchivedSnapshot::name).containsExactly("production/2026/11/06/080010");
    }

    @Test
    void givesTheSameSnapshotsAsTheDayArchive() throws IOException {
        Files.delete(dayDir.resolve("080020.json.tmp"));
        Path archive = root.resolve("production-2026-11-06.tar.zst");
        pack(archive);

        List<ArchivedSnapshot> raw = new ArrayList<>();
        List<ArchivedSnapshot> archived = new ArrayList<>();
        RawSnapshots.read(dayDir, json, raw::add);
        ArchivedSnapshot.read(archive, json, archived::add);

        assertThat(raw).isEqualTo(archived);
    }

    private void writeSnapshot(String name, int status, FeedMessage feed) throws IOException {
        String snapshotFile = null;
        if (feed != null) {
            snapshotFile = name + ".pb.gz";
            var out = new ByteArrayOutputStream();
            try (var gz = new GZIPOutputStream(out)) {
                gz.write(feed.toByteArray());
            }
            Files.write(dayDir.resolve(snapshotFile), out.toByteArray());
        }
        String fetchedAt = "2026-11-06T" + name.substring(0, 2) + ":" + name.substring(2, 4) + ":" + name.substring(4) + "Z";
        var metadata = new SnapshotMetadata("production", fetchedAt, status, 100L, null, null, 0L, null,
                feed == null ? null : feed.getEntityCount(), snapshotFile, null);
        Files.write(dayDir.resolve(name + ".json"), json.writeValueAsBytes(metadata));
    }

    private void pack(Path archive) throws IOException {
        List<Path> files;
        try (Stream<Path> list = Files.list(dayDir)) {
            files = list.sorted().toList();
        }
        try (var tar = new TarArchiveOutputStream(new ZstdOutputStream(new BufferedOutputStream(Files.newOutputStream(archive))))) {
            for (Path file : files) {
                String name = file.getFileName().toString();
                byte[] content = Files.readAllBytes(file);
                if (name.endsWith(".gz")) {
                    try (var in = new GZIPInputStream(new ByteArrayInputStream(content))) {
                        content = in.readAllBytes();
                    }
                    name = name.substring(0, name.length() - ".gz".length());
                }
                var entry = new TarArchiveEntry("production/2026/11/06/" + name);
                entry.setSize(content.length);
                tar.putArchiveEntry(entry);
                tar.write(content);
                tar.closeArchiveEntry();
            }
        }
    }

    private static FeedMessage feed(int trips) {
        var feed = FeedMessage.newBuilder()
                .setHeader(FeedHeader.newBuilder().setGtfsRealtimeVersion("2.0").setTimestamp(1_793_520_000L));
        for (int i = 0; i < trips; i++) {
            feed.addEntity(FeedEntity.newBuilder()
                    .setId("e" + i)
                    .setTripUpdate(TripUpdate.newBuilder().setTrip(TripDescriptor.newBuilder().setTripId("trip-" + i))));
        }
        return feed.build();
    }
}
