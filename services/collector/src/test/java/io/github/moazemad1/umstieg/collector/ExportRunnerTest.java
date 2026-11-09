package io.github.moazemad1.umstieg.collector;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.LocalDate;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.SnapshotMetadata;

class ExportRunnerTest {

    @TempDir
    Path root;

    @Test
    void writesTripAndStopFilesNextToEachOther() throws Exception {
        var json = JsonMapper.builder().build();
        Instant fetched = Instant.parse("2026-11-06T08:00:00Z");
        Path dayDir = Files.createDirectories(root.resolve("raw/production/2026/11/06"));
        Files.write(dayDir.resolve("080000.pb.gz"), Feeds.gzip(Feeds.feedWithTrips(fetched, 2)));
        Files.write(dayDir.resolve("080000.json"), json.writeValueAsBytes(new SnapshotMetadata(
                "production", fetched.toString(), 200, 100L, null, "gzip", 50L, fetched.toString(), 2, "080000.pb.gz", null)));
        new DayPacker(root.resolve("raw"), new PackProperties(null, root.resolve("archive"), 3, 27), json)
                .pack("production", LocalDate.of(2026, 11, 6));

        new ExportRunner(root.resolve("archive/production/2026/production-2026-11-06.tar.zst"), root.resolve("export"))
                .run(null);

        assertThat(Files.readAllLines(root.resolve("export/production-2026-11-06-trips.csv")))
                .containsExactly("trip_id,start_date,route_id", "trip-0,,", "trip-1,,");
        assertThat(Files.readAllLines(root.resolve("export/production-2026-11-06-stops.csv")))
                .containsExactly("trip_id,start_date,stop_sequence,stop_id");
    }
}
