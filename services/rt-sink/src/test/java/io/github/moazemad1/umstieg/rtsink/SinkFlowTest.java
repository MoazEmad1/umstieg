package io.github.moazemad1.umstieg.rtsink;

import static io.github.moazemad1.umstieg.rtsink.TripUpdates.stop;
import static io.github.moazemad1.umstieg.rtsink.TripUpdates.trip;
import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.IntStream;

import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.AdminClientConfig;
import org.apache.kafka.clients.admin.ListOffsetsResult.ListOffsetsResultInfo;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.admin.OffsetSpec;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.consumer.OffsetAndMetadata;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.header.internals.RecordHeader;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Bean;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.config.TopicBuilder;
import org.springframework.kafka.core.KafkaTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;
import org.testcontainers.postgresql.PostgreSQLContainer;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
@SpringBootTest
@Testcontainers
class SinkFlowTest {

    static final String TRIPS = "vbb.gtfsrt.trip-updates.v1";
    static final String SNAPSHOTS = "vbb.gtfsrt.snapshots.v1";
    static final String DLQ = "vbb.gtfsrt.trip-updates.v1.dlq";

    @Container
    @ServiceConnection
    static KafkaContainer kafka = new KafkaContainer("apache/kafka:4.3.2");

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.6");

    @TestConfiguration
    static class Topics {

        @Bean
        NewTopic tripsTopic() {
            return TopicBuilder.name(TRIPS).partitions(6).replicas(1).build();
        }

        @Bean
        NewTopic snapshotsTopic() {
            return TopicBuilder.name(SNAPSHOTS).partitions(1).replicas(1).build();
        }

        @Bean
        NewTopic deadLettersTopic() {
            return TopicBuilder.name(DLQ).partitions(6).replicas(1).build();
        }
    }

    @Autowired
    KafkaTemplate<String, byte[]> template;

    @Autowired
    JdbcTemplate jdbc;

    @Test
    void writesADayOnceEvenWhenItArrivesTwice() throws Exception {
        sendDay();
        awaitConsumed();

        assertThat(count("rt_snapshot")).isEqualTo(2);
        assertThat(count("rt_trip_change")).isEqualTo(2);
        assertThat(jdbc.queryForList(
                "SELECT trip_id || ':' || arrival_delay FROM rt_stop_time_change ORDER BY trip_id, fetched_at", String.class))
                .containsExactly("t1:60", "t1:120", "t2:0");
        assertThat(jdbc.queryForList(
                "SELECT right(snapshot_id, 6) || ':' || trip_updates FROM rt_snapshot_written ORDER BY snapshot_id", String.class))
                .containsExactly("080000:2", "080010:1", "080020:2");
        assertThat(readAll(DLQ, 3)).extracting(record -> header(record, "error"))
                .hasSize(3)
                .contains("trip update without trip_id", "missing header source")
                .anyMatch(error -> error.startsWith("Cannot map `null` into type `int`"));

        sendDay();
        awaitConsumed();

        assertThat(count("rt_snapshot")).isEqualTo(2);
        assertThat(count("rt_trip_change")).isEqualTo(2);
        assertThat(count("rt_stop_time_change")).isEqualTo(3);
        assertThat(count("rt_stop_time_latest")).isEqualTo(2);
    }

    private void sendDay() {
        send(TRIPS, "t1", entity("t1", 60), "080000");
        send(TRIPS, "t2", entity("t2", 0), "080000");
        send(TRIPS, "t1", entity("t1", 120), "080010");
        send(TRIPS, "t1", entity("t1", 120), "080020");
        send(TRIPS, "", FeedEntity.newBuilder().setId("alert-1").build().toByteArray(), "080020");
        template.send(new ProducerRecord<>(TRIPS, "t3", entity("t3", 0))).join();
        send(SNAPSHOTS, "production", snapshot("080000", 2), "080000");
        send(SNAPSHOTS, "production", snapshot("080010", 1), "080010");
        send(SNAPSHOTS, "production", "{}".getBytes(StandardCharsets.UTF_8), "080020");
    }

    private void send(String topic, String key, byte[] value, String hms) {
        var record = new ProducerRecord<>(topic, key, value);
        record.headers().add(new RecordHeader("snapshot_id", bytes("production/2026/11/06/" + hms)));
        record.headers().add(new RecordHeader("source", bytes("production")));
        record.headers().add(new RecordHeader("fetched_at", bytes(fetchedAt(hms))));
        template.send(record).join();
    }

    private static byte[] entity(String tripId, int delay) {
        var update = trip(tripId, "20261106").addStopTimeUpdate(stop(1, "s1", delay, "2026-11-06T08:10:00Z"));
        return FeedEntity.newBuilder().setId(tripId).setTripUpdate(update).build().toByteArray();
    }

    private static byte[] snapshot(String hms, int tripUpdates) {
        return bytes("""
                {"snapshotId":"production/2026/11/06/%s","metadata":{"source":"production","fetchedAt":"%s",
                "status":200,"latencyMs":500,"bytes":1000,"feedTimestamp":"2026-11-06T07:59:50Z","entityCount":%d},
                "tripUpdates":%d,"deadLetters":0}""".formatted(hms, fetchedAt(hms), tripUpdates, tripUpdates));
    }

    private static String fetchedAt(String hms) {
        return "2026-11-06T%s:%s:%sZ".formatted(hms.substring(0, 2), hms.substring(2, 4), hms.substring(4, 6));
    }

    private void awaitConsumed() {
        try (var admin = Admin.create(Map.of(AdminClientConfig.BOOTSTRAP_SERVERS_CONFIG, kafka.getBootstrapServers()))) {
            await().atMost(Duration.ofSeconds(60)).pollInterval(Duration.ofMillis(500))
                    .until(() -> consumed(admin, "rt-sink-trip-updates", TRIPS, 6) && consumed(admin, "rt-sink-snapshots", SNAPSHOTS, 1));
        }
    }

    private static boolean consumed(Admin admin, String group, String topic, int partitions) throws Exception {
        Map<TopicPartition, OffsetAndMetadata> committed = admin.listConsumerGroupOffsets(group).partitionsToOffsetAndMetadata().get();
        Map<TopicPartition, OffsetSpec> latest = IntStream.range(0, partitions).boxed()
                .collect(Collectors.toMap(partition -> new TopicPartition(topic, partition), partition -> OffsetSpec.latest()));
        Map<TopicPartition, ListOffsetsResultInfo> ends = admin.listOffsets(latest).all().get();
        return ends.entrySet().stream().allMatch(end -> end.getValue().offset() == 0
                || committed.containsKey(end.getKey()) && committed.get(end.getKey()).offset() == end.getValue().offset());
    }

    private List<ConsumerRecord<String, byte[]>> readAll(String topic, int expected) {
        Map<String, Object> config = Map.of(
                ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, kafka.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "sink-flow-test",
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

    private int count(String table) {
        return jdbc.queryForObject("SELECT count(*) FROM " + table, Integer.class);
    }

    private static String header(ConsumerRecord<String, byte[]> record, String name) {
        return new String(record.headers().lastHeader(name).value(), StandardCharsets.UTF_8);
    }

    private static byte[] bytes(String value) {
        return value.getBytes(StandardCharsets.UTF_8);
    }
}
