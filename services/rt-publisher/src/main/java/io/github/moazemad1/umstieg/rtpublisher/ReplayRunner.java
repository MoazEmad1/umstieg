package io.github.moazemad1.umstieg.rtpublisher;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.function.Consumer;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;
import io.github.moazemad1.umstieg.feedarchive.RawSnapshots;

public class ReplayRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(ReplayRunner.class);

    public record Totals(long snapshots, long tripUpdates, long deadLetters) { }

    private final SnapshotPublisher publisher;
    private final Path path;
    private final JsonMapper json;

    public ReplayRunner(SnapshotPublisher publisher, Path path, JsonMapper json) {
        this.publisher = publisher;
        this.path = path;
        this.json = json;
    }

    @Override
    public void run(ApplicationArguments args) throws Exception {
        Instant start = Instant.now();
        Totals totals = replay();
        log.info("{} replayed snapshots={} tripUpdates={} deadLetters={} in {}s", path, totals.snapshots(),
                totals.tripUpdates(), totals.deadLetters(), Duration.between(start, Instant.now()).toSeconds());
    }

    public Totals replay() throws Exception {
        long[] counts = new long[3];
        Consumer<ArchivedSnapshot> publish = snapshot -> {
            var result = publisher.publish(snapshot);
            counts[0]++;
            counts[1] += result.tripUpdates();
            counts[2] += result.deadLetters();
        };
        if (Files.isDirectory(path)) {
            RawSnapshots.read(path, json, publish);
        } else {
            ArchivedSnapshot.read(path, json, publish);
        }
        return new Totals(counts[0], counts[1], counts[2]);
    }
}
