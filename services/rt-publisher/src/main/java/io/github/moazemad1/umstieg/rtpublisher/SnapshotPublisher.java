package io.github.moazemad1.umstieg.rtpublisher;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;

import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.header.Header;
import org.apache.kafka.common.header.internals.RecordHeader;
import org.springframework.kafka.core.KafkaTemplate;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.FeedMessage;

import tools.jackson.databind.json.JsonMapper;

import io.github.moazemad1.umstieg.feedarchive.ArchivedSnapshot;
import io.github.moazemad1.umstieg.feedarchive.SnapshotMetadata;

public class SnapshotPublisher {

    public record Result(int tripUpdates, int deadLetters) { }

    public record SnapshotRecord(String snapshotId, SnapshotMetadata metadata, int tripUpdates, int deadLetters) { }

    private final KafkaTemplate<String, byte[]> kafka;
    private final TopicProperties topics;
    private final JsonMapper json;

    public SnapshotPublisher(KafkaTemplate<String, byte[]> kafka, TopicProperties topics, JsonMapper json) {
        this.kafka = kafka;
        this.topics = topics;
        this.json = json;
    }

    public Result publish(ArchivedSnapshot snapshot) {
        List<CompletableFuture<?>> sent = new ArrayList<>();
        int tripUpdates = 0;
        int deadLetters = 0;
        List<Header> headers = headers(snapshot);
        for (FeedEntity entity : snapshot.feed().map(FeedMessage::getEntityList).orElse(List.of())) {
            String tripId = entity.getTripUpdate().getTrip().getTripId();
            if (!tripId.isEmpty()) {
                sent.add(kafka.send(record(topics.tripUpdates(), tripId, entity.toByteArray(), headers)));
                tripUpdates++;
            } else {
                var withError = new ArrayList<>(headers);
                withError.add(header("error", entity.hasTripUpdate() ? "trip update without trip_id" : "not a trip update"));
                sent.add(kafka.send(record(topics.deadLetters(), entity.getId(), entity.toByteArray(), withError)));
                deadLetters++;
            }
        }
        CompletableFuture.allOf(sent.toArray(CompletableFuture[]::new)).join();

        byte[] value = json.writeValueAsBytes(new SnapshotRecord(snapshot.name(), snapshot.metadata(), tripUpdates, deadLetters));
        kafka.send(record(topics.snapshots(), snapshot.metadata().source(), value, headers)).join();
        return new Result(tripUpdates, deadLetters);
    }

    private static List<Header> headers(ArchivedSnapshot snapshot) {
        List<Header> headers = new ArrayList<>();
        headers.add(header("snapshot_id", snapshot.name()));
        headers.add(header("source", snapshot.metadata().source()));
        headers.add(header("fetched_at", snapshot.metadata().fetchedAt()));
        snapshot.feed()
                .filter(feed -> feed.getHeader().hasTimestamp())
                .ifPresent(feed -> headers.add(header("feed_ts", Instant.ofEpochSecond(feed.getHeader().getTimestamp()).toString())));
        return headers;
    }

    private static Header header(String name, String value) {
        return new RecordHeader(name, value.getBytes(StandardCharsets.UTF_8));
    }

    private static ProducerRecord<String, byte[]> record(String topic, String key, byte[] value, List<Header> headers) {
        return new ProducerRecord<>(topic, null, key, value, headers);
    }
}
