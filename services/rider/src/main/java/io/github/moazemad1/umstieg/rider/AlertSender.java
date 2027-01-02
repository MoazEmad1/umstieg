package io.github.moazemad1.umstieg.rider;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.concurrent.Executors;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.scheduling.annotation.Scheduled;

import io.github.moazemad1.umstieg.rider.PushSender.Answer;

public class AlertSender {

    private static final Logger log = LoggerFactory.getLogger(AlertSender.class);
    private static final Duration AGAIN = Duration.ofSeconds(10);

    private record Waiting(long outboxId, long watchId, byte[] device, Subscription to) {
    }

    private final JdbcClient jdbc;
    private final Connections connections;
    private final Journeys journeys;
    private final Devices devices;
    private final PushSender push;
    private final Clock clock;

    public AlertSender(JdbcClient jdbc, Connections connections, Journeys journeys, Devices devices, PushSender push,
            Clock clock) {
        this.jdbc = jdbc;
        this.connections = connections;
        this.journeys = journeys;
        this.devices = devices;
        this.push = push;
        this.clock = clock;
    }

    @Scheduled(fixedDelayString = "${rider.send-every:PT2S}")
    void sendAll() {
        List<Waiting> waiting = waiting();
        if (waiting.isEmpty()) {
            return;
        }
        try (var threads = Executors.newVirtualThreadPerTaskExecutor()) {
            waiting.forEach(alert -> threads.submit(() -> trySending(alert)));
        }
    }

    private void trySending(Waiting alert) {
        try {
            send(alert);
        } catch (RuntimeException e) {
            log.warn("alert watch={} not sent", alert.watchId(), e);
            failed(alert, e.getClass().getSimpleName());
        }
    }

    private void send(Waiting alert) {
        Connection connection = connections.find(alert.device(), alert.watchId()).orElse(null);
        if (connection == null) {
            return;
        }
        Instant leaves = connection.departure().time();
        if (connection.state() == Connection.State.OVER) {
            log.warn("alert watch={} dropped, the second trip has left", alert.watchId());
            close(alert, "too late");
            return;
        }
        if (connection.state() == Connection.State.TAKEN_BACK) {
            failed(alert, "cancellation taken back");
            return;
        }
        if (connection.journeyId() != null && connection.wayOn() == null) {
            Way wayOn = journeys.wayOn(alert.device(), connection).orElse(null);
            if (wayOn != null) {
                connections.keepWayOn(connection.id(), wayOn);
                connection = connections.find(alert.device(), alert.watchId()).orElse(connection);
            }
        }
        Answer answer = push.send(alert.to(), AlertText.of(connection), Duration.between(clock.instant(), leaves));
        switch (answer.result()) {
            case SENT -> {
                jdbc.sql("""
                        UPDATE engine.outbox SET sent_at = now(), attempts = attempts + 1, last_error = NULL
                        WHERE outbox_id = ?""").param(alert.outboxId()).update();
                log.info("alert watch={} sent", alert.watchId());
            }
            case GONE -> {
                devices.unsubscribe(alert.device(), alert.to().endpoint());
                failed(alert, answer.detail());
            }
            case FAILED -> {
                log.warn("alert watch={} not sent, {}", alert.watchId(), answer.detail());
                failed(alert, answer.detail());
            }
        }
    }

    private void failed(Waiting alert, String reason) {
        note(alert, reason);
        jdbc.sql("UPDATE rider.connection SET try_after = ? WHERE watch_id = ?")
                .params(clock.instant().plus(AGAIN).atOffset(ZoneOffset.UTC), alert.watchId()).update();
    }

    private void close(Waiting alert, String reason) {
        note(alert, reason);
        jdbc.sql("UPDATE rider.connection SET try_after = 'infinity' WHERE watch_id = ?").param(alert.watchId()).update();
    }

    private void note(Waiting alert, String reason) {
        jdbc.sql("UPDATE engine.outbox SET attempts = attempts + 1, last_error = ? WHERE outbox_id = ?")
                .params(reason, alert.outboxId()).update();
    }

    private List<Waiting> waiting() {
        return jdbc.sql("""
                SELECT o.outbox_id, o.watch_id, d.device_id, d.endpoint, d.p256dh, d.auth
                FROM rider.connection c
                JOIN engine.outbox o ON o.watch_id = c.watch_id
                JOIN rider.device d ON d.device_id = c.device_id
                WHERE o.sent_at IS NULL AND d.endpoint IS NOT NULL
                  AND (c.try_after IS NULL OR c.try_after <= ?)
                ORDER BY o.outbox_id""")
                .param(clock.instant().atOffset(ZoneOffset.UTC))
                .query((rs, i) -> new Waiting(rs.getLong("outbox_id"), rs.getLong("watch_id"), rs.getBytes("device_id"),
                        new Subscription(rs.getString("endpoint"), rs.getBytes("p256dh"), rs.getBytes("auth"))))
                .list();
    }
}
