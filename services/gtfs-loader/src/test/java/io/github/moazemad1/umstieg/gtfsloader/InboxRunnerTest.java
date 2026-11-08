package io.github.moazemad1.umstieg.gtfsloader;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@SpringBootTest
@Testcontainers
class InboxRunnerTest {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6");

    @Autowired
    GtfsLoader loader;

    @Autowired
    JdbcTemplate jdbc;

    @TempDir
    Path dir;

    Path inbox;
    Path archive;
    InboxRunner runner;

    @BeforeEach
    void setUp() throws IOException {
        inbox = Files.createDirectories(dir.resolve("inbox"));
        archive = dir.resolve("gtfs");
        runner = new InboxRunner(loader, new InboxProperties(inbox, archive));
    }

    @AfterEach
    void removeFeeds() {
        for (long feedId : jdbc.queryForList("SELECT feed_id FROM gtfs_feed", Long.class)) {
            jdbc.execute("DROP TABLE IF EXISTS gtfs_stop_time_" + feedId);
        }
        jdbc.update("DELETE FROM gtfs_feed");
    }

    @Test
    void archivesLoadsAndEmptiesInbox() throws IOException {
        Path zip = download("vbb.zip", TestFeeds.feed(), "2026-11-06T22:30:00Z");
        String hash = GtfsLoader.sha256(zip).substring(0, 12);

        run();

        Path archived = archive.resolve("2026-11-06_" + hash + ".zip");
        assertThat(archived).exists();
        assertThat(files(inbox)).isEmpty();
        assertThat(files(archive)).containsExactly(archived);
        assertThat(jdbc.queryForObject("SELECT archive_path FROM gtfs_feed", String.class))
                .isEqualTo(archived.toString());
    }

    @Test
    void namesArchiveByBerlinDate() throws IOException {
        Path zip = download("vbb.zip", TestFeeds.feed(), "2026-11-06T23:30:00Z");

        assertThat(runner.archive(zip).getFileName().toString()).startsWith("2026-11-07_");
    }

    @Test
    void sameZipAgainIsOnlyRemovedFromInbox() throws IOException {
        download("vbb.zip", TestFeeds.feed(), "2026-11-06T10:00:00Z");
        run();
        List<Path> archived = files(archive);
        download("vbb.zip", TestFeeds.feed(), "2026-11-08T10:00:00Z");

        run();

        assertThat(files(inbox)).isEmpty();
        assertThat(files(archive)).isEqualTo(archived);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_feed", Long.class)).isEqualTo(1);
    }

    @Test
    void failedLoadKeepsZipInInboxAndArchivesNothing() throws IOException {
        Map<String, String> broken = TestFeeds.feed();
        broken.remove("stops.txt");
        Path zip = download("vbb.zip", broken, "2026-11-06T10:00:00Z");

        assertThatThrownBy(this::run).isInstanceOf(GtfsFormatException.class);

        assertThat(files(inbox)).containsExactly(zip);
        assertThat(files(archive)).isEmpty();
    }

    @Test
    void emptyInboxDoesNothing() throws IOException {
        run();

        assertThat(jdbc.queryForObject("SELECT count(*) FROM gtfs_feed", Long.class)).isZero();
    }

    private void run() throws IOException {
        runner.run(new DefaultApplicationArguments());
    }

    private Path download(String name, Map<String, String> files, String modified) throws IOException {
        Path zip = TestFeeds.zip(inbox.resolve(name), files);
        Files.setLastModifiedTime(zip, FileTime.from(Instant.parse(modified)));
        return zip;
    }

    private static List<Path> files(Path dir) throws IOException {
        if (!Files.exists(dir)) {
            return List.of();
        }
        try (Stream<Path> files = Files.list(dir)) {
            return files.toList();
        }
    }
}
