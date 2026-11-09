package io.github.moazemad1.umstieg.rtpublisher;

import org.apache.kafka.clients.admin.NewTopic;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.config.TopicBuilder;

@Configuration(proxyBeanMethods = false)
class TopicConfiguration {

    @Bean
    NewTopic tripUpdatesTopic(TopicProperties topics) {
        return TopicBuilder.name(topics.tripUpdates())
                .partitions(topics.tripUpdatePartitions())
                .replicas(topics.replicas())
                .build();
    }

    @Bean
    NewTopic snapshotsTopic(TopicProperties topics) {
        return TopicBuilder.name(topics.snapshots())
                .partitions(1)
                .replicas(topics.replicas())
                .build();
    }

    @Bean
    NewTopic deadLettersTopic(TopicProperties topics) {
        return TopicBuilder.name(topics.deadLetters())
                .partitions(topics.tripUpdatePartitions())
                .replicas(topics.replicas())
                .build();
    }
}
