package io.github.moazemad1.umstieg.rtpublisher;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.core.KafkaTemplate;

import tools.jackson.databind.json.JsonMapper;

@Configuration(proxyBeanMethods = false)
class ReplayConfiguration {

    private final JsonMapper json = JsonMapper.builder().build();

    @Bean
    SnapshotPublisher snapshotPublisher(KafkaTemplate<String, byte[]> kafka, TopicProperties topics) {
        return new SnapshotPublisher(kafka, topics, json);
    }

    @Bean
    @ConditionalOnProperty("rt-publisher.replay.path")
    ReplayRunner replayRunner(SnapshotPublisher publisher, ReplayProperties replay) {
        return new ReplayRunner(publisher, replay.path(), json);
    }

    @Bean
    @ConditionalOnProperty("rt-publisher.follow.source-dir")
    FollowRunner followRunner(SnapshotPublisher publisher, FollowProperties follow) {
        return new FollowRunner(publisher, follow, json);
    }
}
