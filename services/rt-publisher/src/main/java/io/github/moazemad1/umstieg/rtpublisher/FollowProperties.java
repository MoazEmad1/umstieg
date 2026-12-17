package io.github.moazemad1.umstieg.rtpublisher;

import java.nio.file.Path;
import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties("rt-publisher.follow")
public record FollowProperties(Path sourceDir, Path stateFile, @DefaultValue("5s") Duration interval) {
}
