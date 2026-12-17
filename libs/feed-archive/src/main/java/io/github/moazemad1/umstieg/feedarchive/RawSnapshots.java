package io.github.moazemad1.umstieg.feedarchive;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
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
        readAfter(dayDir, json, null, consumer);
    }

    public static void readAfter(Path dayDir, JsonMapper json, String after, Consumer<ArchivedSnapshot> consumer)
            throws IOException {
        int depth = dayDir.getNameCount();
        if (depth < 4) {
            throw new IllegalArgumentException("Expected <source>/yyyy/MM/dd, got " + dayDir);
        }
        String prefix = StreamSupport.stream(dayDir.subpath(depth - 4, depth).spliterator(), false)
                .map(Path::toString)
                .collect(Collectors.joining("/", "", "/"));
        List<Path> sidecars;
        try (Stream<Path> list = Files.list(dayDir)) {
            sidecars = list.filter(p -> p.getFileName().toString().endsWith(".json"))
                    .sorted(Comparator.comparing(RawSnapshots::baseName))
                    .toList();
        }
        for (Path sidecar : sidecars) {
            String name = prefix + baseName(sidecar);
            if (after != null && name.compareTo(after) <= 0) {
                continue;
            }
            var metadata = json.readValue(Files.readAllBytes(sidecar), SnapshotMetadata.class);
            FeedMessage feed = null;
            if (metadata.snapshotFile() != null) {
                try (InputStream in = new GZIPInputStream(Files.newInputStream(sidecar.resolveSibling(metadata.snapshotFile())))) {
                    feed = FeedMessage.parseFrom(in);
                }
            }
            consumer.accept(new ArchivedSnapshot(name, metadata, Optional.ofNullable(feed)));
        }
    }

    private static String baseName(Path sidecar) {
        String file = sidecar.getFileName().toString();
        return file.substring(0, file.length() - ".json".length());
    }
}
