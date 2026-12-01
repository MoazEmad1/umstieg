package io.github.moazemad1.umstieg.rtsink;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.CompletableFuture;

import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.springframework.kafka.core.KafkaTemplate;

public class DeadLetters {

    private final KafkaTemplate<String, byte[]> kafka;
    private final String topic;

    public DeadLetters(KafkaTemplate<String, byte[]> kafka, String topic) {
        this.kafka = kafka;
        this.topic = topic;
    }

    public CompletableFuture<?> send(ConsumerRecord<String, byte[]> record, Exception error) {
        var dead = new ProducerRecord<>(topic, null, record.key(), record.value(), new RecordHeaders(record.headers().toArray()));
        dead.headers().remove("error");
        dead.headers().add("error", bytes(String.valueOf(error.getMessage())));
        dead.headers().add("original_topic", bytes(record.topic()));
        dead.headers().add("original_partition", bytes(Integer.toString(record.partition())));
        dead.headers().add("original_offset", bytes(Long.toString(record.offset())));
        return kafka.send(dead);
    }

    private static byte[] bytes(String value) {
        return value.getBytes(StandardCharsets.UTF_8);
    }
}
