package io.github.moazemad1.umstieg.rtpublisher;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties("rt-publisher.topics")
public record TopicProperties(
        @DefaultValue("vbb.gtfsrt.trip-updates.v1") String tripUpdates,
        @DefaultValue("vbb.gtfsrt.snapshots.v1") String snapshots,
        @DefaultValue("vbb.gtfsrt.trip-updates.v1.dlq") String deadLetters,
        @DefaultValue("6") int tripUpdatePartitions,
        @DefaultValue("1") short replicas) {
}
