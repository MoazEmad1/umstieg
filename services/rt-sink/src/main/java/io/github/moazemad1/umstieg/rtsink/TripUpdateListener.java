package io.github.moazemad1.umstieg.rtsink;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;

import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.common.header.Header;
import org.springframework.kafka.annotation.KafkaListener;

import com.google.protobuf.InvalidProtocolBufferException;

public class TripUpdateListener {

    private final ChangeRepository changes;
    private final DeadLetters deadLetters;
    private final SinkStats stats;

    public TripUpdateListener(ChangeRepository changes, DeadLetters deadLetters, SinkStats stats) {
        this.changes = changes;
        this.deadLetters = deadLetters;
        this.stats = stats;
    }

    @KafkaListener(id = "rt-sink-trip-updates", topics = "${rt-sink.topics.trip-updates}", batch = "true")
    public void onBatch(List<ConsumerRecord<String, byte[]>> records) {
        List<TripUpdateRows> rows = new ArrayList<>(records.size());
        List<CompletableFuture<?>> dead = new ArrayList<>();
        List<String> deadSnapshotIds = new ArrayList<>();
        for (var record : records) {
            try {
                rows.add(TripUpdateDecoder.decode(record.value(), origin(record)));
            } catch (InvalidProtocolBufferException | RuntimeException e) {
                dead.add(deadLetters.send(record, e));
                Header snapshotId = record.headers().lastHeader("snapshot_id");
                if (snapshotId != null) {
                    deadSnapshotIds.add(new String(snapshotId.value(), StandardCharsets.UTF_8));
                }
            }
        }
        CompletableFuture.allOf(dead.toArray(CompletableFuture[]::new)).join();
        stats.batch(rows, dead.size(), changes.write(rows, deadSnapshotIds));
    }

    static Origin origin(ConsumerRecord<String, byte[]> record) {
        return new Origin(header(record, "source"), header(record, "snapshot_id"), Instant.parse(header(record, "fetched_at")));
    }

    private static String header(ConsumerRecord<String, byte[]> record, String name) {
        Header header = record.headers().lastHeader(name);
        if (header == null) {
            throw new IllegalArgumentException("missing header " + name);
        }
        return new String(header.value(), StandardCharsets.UTF_8);
    }
}
