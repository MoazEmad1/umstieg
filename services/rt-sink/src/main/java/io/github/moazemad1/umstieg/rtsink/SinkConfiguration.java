package io.github.moazemad1.umstieg.rtsink;

import java.time.Clock;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.util.backoff.FixedBackOff;

import tools.jackson.databind.json.JsonMapper;

@Configuration(proxyBeanMethods = false)
@EnableScheduling
class SinkConfiguration {

    @Bean
    ChangeRepository changeRepository(JdbcTemplate jdbc, TransactionTemplate transactions) {
        return new ChangeRepository(jdbc, transactions);
    }

    @Bean
    SnapshotRepository snapshotRepository(JdbcTemplate jdbc) {
        return new SnapshotRepository(jdbc);
    }

    @Bean
    DeadLetters deadLetters(KafkaTemplate<String, byte[]> kafka, @Value("${rt-sink.topics.dead-letters}") String topic) {
        return new DeadLetters(kafka, topic);
    }

    @Bean
    SinkStats sinkStats() {
        return new SinkStats();
    }

    @Bean
    TripUpdateListener tripUpdateListener(ChangeRepository changes, DeadLetters deadLetters, SinkStats stats) {
        return new TripUpdateListener(changes, deadLetters, stats);
    }

    @Bean
    SnapshotListener snapshotListener(SnapshotRepository snapshots, DeadLetters deadLetters, SinkStats stats) {
        return new SnapshotListener(snapshots, deadLetters, stats, JsonMapper.builder().build());
    }

    @Bean
    @ConditionalOnProperty("rt-sink.keep-days")
    OldDays oldDays(ChangeRepository changes, @Value("${rt-sink.keep-days}") int keepDays) {
        return new OldDays(changes, keepDays, Clock.systemUTC());
    }

    @Bean
    DefaultErrorHandler errorHandler() {
        return new DefaultErrorHandler(new FixedBackOff(5_000, FixedBackOff.UNLIMITED_ATTEMPTS));
    }
}
