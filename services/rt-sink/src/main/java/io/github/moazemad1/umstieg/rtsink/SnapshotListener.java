package io.github.moazemad1.umstieg.rtsink;

import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.springframework.kafka.annotation.KafkaListener;

import tools.jackson.databind.json.JsonMapper;

public class SnapshotListener {

    private final SnapshotRepository snapshots;
    private final DeadLetters deadLetters;
    private final SinkStats stats;
    private final JsonMapper json;

    public SnapshotListener(SnapshotRepository snapshots, DeadLetters deadLetters, SinkStats stats, JsonMapper json) {
        this.snapshots = snapshots;
        this.deadLetters = deadLetters;
        this.stats = stats;
        this.json = json;
    }

    @KafkaListener(id = "rt-sink-snapshots", topics = "${rt-sink.topics.snapshots}")
    public void onSnapshot(ConsumerRecord<String, byte[]> record) {
        SnapshotRow row;
        try {
            row = SnapshotRow.from(json.readValue(record.value(), SnapshotRow.Message.class));
        } catch (RuntimeException e) {
            deadLetters.send(record, e).join();
            return;
        }
        stats.snapshot(snapshots.save(row));
    }
}
