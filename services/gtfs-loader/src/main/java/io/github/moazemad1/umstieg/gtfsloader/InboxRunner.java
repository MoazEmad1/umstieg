package io.github.moazemad1.umstieg.gtfsloader;

import java.io.IOException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

@Component
@ConditionalOnProperty("gtfs-loader.inbox-dir")
public class InboxRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(InboxRunner.class);
    private static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");

    private final GtfsLoader loader;
    private final InboxProperties properties;

    public InboxRunner(GtfsLoader loader, InboxProperties properties) {
        this.loader = loader;
        this.properties = properties;
    }

    @Override
    public void run(ApplicationArguments args) throws IOException {
        List<Path> zips = new ArrayList<>();
        try (DirectoryStream<Path> files = Files.newDirectoryStream(properties.inboxDir(), "*.zip")) {
            files.forEach(zips::add);
        }
        zips.sort(null);
        if (zips.isEmpty()) {
            log.info("no zips in {}", properties.inboxDir());
        }
        for (Path zip : zips) {
            loadOne(zip);
        }
    }

    private void loadOne(Path zip) throws IOException {
        long started = System.nanoTime();
        Path archived = archive(zip);
        boolean copied = !Files.exists(archived);
        if (copied) {
            Files.createDirectories(archived.getParent());
            Path partial = archived.resolveSibling(archived.getFileName() + ".part");
            Files.copy(zip, partial, StandardCopyOption.REPLACE_EXISTING);
            Files.move(partial, archived, StandardCopyOption.ATOMIC_MOVE);
        }
        LoadResult result;
        try {
            result = loader.load(archived);
        } catch (RuntimeException | IOException e) {
            if (copied) {
                Files.delete(archived);
            }
            throw e;
        }
        if (result.alreadyLoaded() && copied) {
            Files.delete(archived);
        }
        Files.delete(zip);
        Duration took = Duration.ofNanos(System.nanoTime() - started);
        if (result.alreadyLoaded()) {
            log.info("{} already loaded as feed {}", zip.getFileName(), result.feedId());
        } else {
            log.info("{} loaded as feed {} from {} in {} s, rows {}",
                    zip.getFileName(), result.feedId(), archived, took.toSeconds(), result.rows());
        }
    }

    Path archive(Path zip) throws IOException {
        LocalDate date = LocalDate.ofInstant(Files.getLastModifiedTime(zip).toInstant(), BERLIN);
        String hash = GtfsLoader.sha256(zip).substring(0, 12);
        return properties.archiveDir().resolve(date + "_" + hash + ".zip");
    }
}
