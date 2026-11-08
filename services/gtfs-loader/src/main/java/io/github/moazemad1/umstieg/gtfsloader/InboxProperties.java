package io.github.moazemad1.umstieg.gtfsloader;

import java.nio.file.Path;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties("gtfs-loader")
public record InboxProperties(
        Path inboxDir,
        @DefaultValue("data/gtfs") Path archiveDir) {
}
