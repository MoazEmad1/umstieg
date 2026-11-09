package io.github.moazemad1.umstieg.rtpublisher;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.kafka.core.KafkaAdmin;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

@SpringBootTest
@Testcontainers
class TopicCreationTest {

    @Container
    @ServiceConnection
    static KafkaContainer kafka = new KafkaContainer("apache/kafka:4.3.2");

    @Autowired
    KafkaAdmin admin;

    @Test
    void createsTheThreeTopicsOnStartup() {
        var topics = admin.describeTopics(
                "vbb.gtfsrt.trip-updates.v1", "vbb.gtfsrt.snapshots.v1", "vbb.gtfsrt.trip-updates.v1.dlq");

        assertThat(topics.get("vbb.gtfsrt.trip-updates.v1").partitions()).hasSize(6);
        assertThat(topics.get("vbb.gtfsrt.snapshots.v1").partitions()).hasSize(1);
        assertThat(topics.get("vbb.gtfsrt.trip-updates.v1.dlq").partitions()).hasSize(6);
    }
}
