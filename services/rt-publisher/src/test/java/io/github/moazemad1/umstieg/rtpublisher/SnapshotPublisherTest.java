package io.github.moazemad1.umstieg.rtpublisher;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.TimeUnit;

import org.apache.kafka.clients.producer.ProducerRecord;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.support.SendResult;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.FeedMessage;

import tools.jackson.databind.json.JsonMapper;

class SnapshotPublisherTest {

    static final TopicProperties TOPICS = new TopicProperties("trips", "snapshots", "dlq", 6, (short) 1);

    JsonMapper json = JsonMapper.builder().build();
    List<ProducerRecord<String, byte[]>> sent = new CopyOnWriteArrayList<>();
    List<CompletableFuture<SendResult<String, byte[]>>> pending = new CopyOnWriteArrayList<>();
    boolean holdTripUpdates;
    SnapshotPublisher publisher;

    @BeforeEach
    @SuppressWarnings("unchecked")
    void setUp() {
        KafkaTemplate<String, byte[]> kafka = mock(KafkaTemplate.class);
        when(kafka.send(any(ProducerRecord.class))).thenAnswer(call -> {
            ProducerRecord<String, byte[]> record = call.getArgument(0);
            sent.add(record);
            var future = new CompletableFuture<SendResult<String, byte[]>>();
            if (holdTripUpdates && !record.topic().equals("snapshots")) {
                pending.add(future);
            } else {
                future.complete(null);
            }
            return future;
        });
        publisher = new SnapshotPublisher(kafka, TOPICS, json);
    }

    @Test
    void sendsOneRecordPerTripUpdateKeyedByTripId() {
        var result = publisher.publish(Snapshots.snapshot("080000", Snapshots.feed("t1", "t2")));

        assertThat(result).isEqualTo(new SnapshotPublisher.Result(2, 0));
        assertThat(sent).extracting(ProducerRecord::topic).containsExactly("trips", "trips", "snapshots");
        assertThat(sent).extracting(ProducerRecord::key).containsExactly("t1", "t2", "production");
        assertThat(header(sent.get(0), "snapshot_id")).isEqualTo("production/2026/11/06/080000");
        assertThat(header(sent.get(0), "source")).isEqualTo("production");
        assertThat(header(sent.get(0), "fetched_at")).isEqualTo("2026-11-06T08:00:00Z");
        assertThat(header(sent.get(0), "feed_ts")).isEqualTo("2026-11-06T07:59:58Z");
    }

    @Test
    void sendsTheSnapshotRecordOnlyAfterAllTripUpdatesAreAcknowledged() throws Exception {
        holdTripUpdates = true;
        var done = CompletableFuture.supplyAsync(() -> publisher.publish(Snapshots.snapshot("080000", Snapshots.feed("t1", "t2"))));

        Thread.sleep(200);
        assertThat(sent).extracting(ProducerRecord::topic).containsExactly("trips", "trips");

        pending.forEach(future -> future.complete(null));
        done.get(5, TimeUnit.SECONDS);
        assertThat(sent).extracting(ProducerRecord::topic).containsExactly("trips", "trips", "snapshots");
    }

    @Test
    void sendsOnlyTheSnapshotRecordWhenThereIsNoFeed() {
        var result = publisher.publish(Snapshots.snapshot("080000", null));

        assertThat(result).isEqualTo(new SnapshotPublisher.Result(0, 0));
        assertThat(sent).extracting(ProducerRecord::topic).containsExactly("snapshots");
        assertThat(header(sent.get(0), "feed_ts")).isNull();
        var value = json.readValue(sent.get(0).value(), SnapshotPublisher.SnapshotRecord.class);
        assertThat(value.snapshotId()).isEqualTo("production/2026/11/06/080000");
        assertThat(value.metadata().status()).isEqualTo(304);
        assertThat(value.tripUpdates()).isZero();
    }

    @Test
    void sendsEntitiesWithoutTripIdToTheDeadLetterTopic() throws Exception {
        FeedMessage feed = Snapshots.feed("t1").toBuilder()
                .addEntity(FeedEntity.newBuilder().setId("alert-1").setIsDeleted(false))
                .build();

        var result = publisher.publish(Snapshots.snapshot("080000", feed));

        assertThat(result).isEqualTo(new SnapshotPublisher.Result(1, 1));
        assertThat(sent).extracting(ProducerRecord::topic).containsExactly("trips", "dlq", "snapshots");
        var dead = sent.get(1);
        assertThat(dead.key()).isEqualTo("alert-1");
        assertThat(header(dead, "error")).isEqualTo("not a trip update");
        assertThat(FeedEntity.parseFrom(dead.value()).getId()).isEqualTo("alert-1");
        var value = json.readValue(sent.get(2).value(), SnapshotPublisher.SnapshotRecord.class);
        assertThat(value.deadLetters()).isEqualTo(1);
    }

    private static String header(ProducerRecord<String, byte[]> record, String name) {
        var header = record.headers().lastHeader(name);
        return header == null ? null : new String(header.value(), StandardCharsets.UTF_8);
    }
}
