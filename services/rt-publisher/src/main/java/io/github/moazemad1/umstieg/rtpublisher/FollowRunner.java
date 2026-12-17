package io.github.moazemad1.umstieg.rtpublisher;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.util.List;
import java.util.Objects;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import java.util.stream.StreamSupport;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.RawSnapshots;

public class FollowRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(FollowRunner.class);

    private final SnapshotPublisher publisher;
    private final Path sourceDir;
    private final Path stateFile;
    private final Duration interval;
    private final JsonMapper json;

    public FollowRunner(SnapshotPublisher publisher, FollowProperties follow, JsonMapper json) {
        this.publisher = publisher;
        this.sourceDir = Objects.requireNonNull(follow.sourceDir(), "rt-publisher.follow.source-dir");
        this.stateFile = Objects.requireNonNull(follow.stateFile(), "rt-publisher.follow.state-file");
        this.interval = follow.interval();
        this.json = json;
    }

    @Override
    public void run(ApplicationArguments args) throws InterruptedException {
        log.info("Following {} from {}", sourceDir, lastPublished());
        while (!Thread.currentThread().isInterrupted()) {
            try {
                int published = pollOnce();
                if (published > 0) {
                    log.info("Published {} snapshots, last {}", published, lastPublished());
                }
            } catch (IOException | RuntimeException e) {
                log.warn("Poll of {} failed, retrying in {}", sourceDir, interval, e);
            }
            Thread.sleep(interval.toMillis());
        }
    }

    public int pollOnce() throws IOException {
        String last = lastPublished();
        int[] published = {0};
        for (Path day : dayDirs()) {
            String prefix = name(day) + "/";
            if (last != null && prefix.compareTo(last) < 0 && !last.startsWith(prefix)) {
                continue;
            }
            RawSnapshots.readAfter(day, json, last, snapshot -> {
                publisher.publish(snapshot);
                remember(snapshot.name());
                published[0]++;
            });
            last = lastPublished();
        }
        return published[0];
    }

    public String lastPublished() {
        try {
            return Files.exists(stateFile) ? Files.readString(stateFile).strip() : null;
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private void remember(String name) {
        try {
            Files.createDirectories(stateFile.toAbsolutePath().getParent());
            Path tmp = stateFile.resolveSibling(stateFile.getFileName() + ".tmp");
            Files.writeString(tmp, name, StandardCharsets.UTF_8);
            Files.move(tmp, stateFile, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private List<Path> dayDirs() throws IOException {
        if (!Files.isDirectory(sourceDir)) {
            return List.of();
        }
        try (Stream<Path> walk = Files.walk(sourceDir, 3)) {
            return walk.filter(p -> sourceDir.relativize(p).getNameCount() == 3 && Files.isDirectory(p))
                    .sorted()
                    .toList();
        }
    }

    private static String name(Path day) {
        int depth = day.getNameCount();
        return StreamSupport.stream(day.subpath(depth - 4, depth).spliterator(), false)
                .map(Path::toString)
                .collect(Collectors.joining("/"));
    }
}
