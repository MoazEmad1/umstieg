package io.github.moazemad1.umstieg.feedarchive;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import java.util.stream.StreamSupport;
import java.util.zip.GZIPInputStream;

import com.google.transit.realtime.GtfsRealtime.FeedMessage;

import tools.jackson.databind.json.JsonMapper;

public final class RawSnapshots {

    private RawSnapshots() {
    }

    public static void read(Path dayDir, JsonMapper json, Consumer<ArchivedSnapshot> consumer) throws IOException {
        int depth = dayDir.getNameCount();
        if (depth < 4) {
            throw new IllegalArgumentException("Expected <source>/yyyy/MM/dd, got " + dayDir);
        }
        String prefix = StreamSupport.stream(dayDir.subpath(depth - 4, depth).spliterator(), false)
                .map(Path::toString)
                .collect(Collectors.joining("/", "", "/"));
        List<Path> sidecars;
        try (Stream<Path> list = Files.list(dayDir)) {
            sidecars = list.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList();
        }
        for (Path sidecar : sidecars) {
            String file = sidecar.getFileName().toString();
            var metadata = json.readValue(Files.readAllBytes(sidecar), SnapshotMetadata.class);
            FeedMessage feed = null;
            if (metadata.snapshotFile() != null) {
                try (InputStream in = new GZIPInputStream(Files.newInputStream(sidecar.resolveSibling(metadata.snapshotFile())))) {
                    feed = FeedMessage.parseFrom(in);
                }
            }
            String name = prefix + file.substring(0, file.length() - ".json".length());
            consumer.accept(new ArchivedSnapshot(name, metadata, Optional.ofNullable(feed)));
        }
    }
}
