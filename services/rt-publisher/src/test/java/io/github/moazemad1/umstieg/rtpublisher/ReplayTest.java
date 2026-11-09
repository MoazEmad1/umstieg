package io.github.moazemad1.umstieg.rtpublisher;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;

import tools.jackson.databind.json.JsonMapper;

@SpringBootTest
@Testcontainers
class ReplayTest {

    @Container
    @ServiceConnection
    static KafkaContainer kafka = new KafkaContainer("apache/kafka:4.3.2");

    @Autowired
    SnapshotPublisher publisher;

    @Autowired
    TopicProperties topics;

    @TempDir
    Path root;

    JsonMapper json = JsonMapper.builder().build();

    @Test
    void replaysARawDayIntoKafka() throws Exception {
        Path dayDir = root.resolve("production/2026/11/06");
        Snapshots.writeRaw(dayDir, "080000", "2026-11-06T08:00:00Z", 200, Snapshots.feed("t1", "t2"), json);
        Snapshots.writeRaw(dayDir, "080010", "2026-11-06T08:00:10Z", 304, null, json);
        Snapshots.writeRaw(dayDir, "080020", "2026-11-06T08:00:20Z", 200, Snapshots.feed("t1"), json);

        var totals = new ReplayRunner(publisher, dayDir, json).replay();

        assertThat(totals).isEqualTo(new ReplayRunner.Totals(3, 3, 0));
        var trips = readAll(topics.tripUpdates(), 3);
        assertThat(trips).extracting(ConsumerRecord::key).containsExactlyInAnyOrder("t1", "t2", "t1");
        assertThat(trips).filteredOn(record -> record.key().equals("t1"))
                .extracting(record -> header(record, "snapshot_id"))
                .containsExactly("production/2026/11/06/080000", "production/2026/11/06/080020");
        assertThat(FeedEntity.parseFrom(trips.get(0).value()).getTripUpdate().getTrip().getTripId())
                .isEqualTo(trips.get(0).key());

        var snapshots = readAll(topics.snapshots(), 3);
        assertThat(snapshots)
                .extracting(record -> json.readValue(record.value(), SnapshotPublisher.SnapshotRecord.class))
                .extracting(SnapshotPublisher.SnapshotRecord::snapshotId, SnapshotPublisher.SnapshotRecord::tripUpdates)
                .containsExactly(
                        tuple("production/2026/11/06/080000", 2),
                        tuple("production/2026/11/06/080010", 0),
                        tuple("production/2026/11/06/080020", 1));
    }

    private List<ConsumerRecord<String, byte[]>> readAll(String topic, int expected) {
        Map<String, Object> config = Map.of(
                ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, kafka.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "replay-test-" + topic,
                ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest");
        List<ConsumerRecord<String, byte[]>> records = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            consumer.subscribe(List.of(topic));
            long deadline = System.currentTimeMillis() + 15_000;
            while (records.size() < expected && System.currentTimeMillis() < deadline) {
                consumer.poll(Duration.ofMillis(500)).forEach(records::add);
            }
        }
        return records;
    }

    private static String header(ConsumerRecord<String, byte[]> record, String name) {
        return new String(record.headers().lastHeader(name).value(), StandardCharsets.UTF_8);
    }
}
