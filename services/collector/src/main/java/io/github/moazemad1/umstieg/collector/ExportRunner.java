package io.github.moazemad1.umstieg.collector;

import java.nio.file.Files;
import java.nio.file.Path;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;

public class ExportRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(ExportRunner.class);

    private final Path archive;
    private final Path outputDir;

    public ExportRunner(Path archive, Path outputDir) {
        this.archive = archive;
        this.outputDir = outputDir;
    }

    @Override
    public void run(ApplicationArguments args) throws Exception {
        String name = archive.getFileName().toString();
        String base = name.substring(0, name.length() - ".tar.zst".length());
        var export = new TripStopExport();
        ArchivedSnapshot.read(archive, JsonMapper.builder().build(), export::accept);
        Files.createDirectories(outputDir);
        Path trips = outputDir.resolve(base + "-trips.csv");
        Path stops = outputDir.resolve(base + "-stops.csv");
        export.writeTrips(trips);
        export.writeStops(stops);
        log.info("{} exported trips={} to {}, stops={} to {}", name, export.trips(), trips, export.stops(), stops);
    }
}
