package io.github.moazemad1.umstieg.rtpublisher;

import java.nio.file.Path;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("rt-publisher.replay")
public record ReplayProperties(Path path) {
}
