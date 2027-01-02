package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.US_ASCII;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Optional;
import java.util.regex.Pattern;

import org.springframework.jdbc.core.simple.JdbcClient;

public class Devices {

    private static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{43}");

    private final JdbcClient jdbc;

    public Devices(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    static Optional<byte[]> idOf(String token) {
        if (token == null || !TOKEN.matcher(token).matches()) {
            return Optional.empty();
        }
        try {
            return Optional.of(MessageDigest.getInstance("SHA-256").digest(token.getBytes(US_ASCII)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    void add(byte[] id) {
        jdbc.sql("INSERT INTO rider.device (device_id) VALUES (?) ON CONFLICT DO NOTHING").param(id).update();
    }

    boolean exists(byte[] id) {
        return jdbc.sql("SELECT EXISTS (SELECT 1 FROM rider.device WHERE device_id = ?)")
                .param(id).query(Boolean.class).single();
    }

    void delete(byte[] id) {
        jdbc.sql("DELETE FROM rider.device WHERE device_id = ?").param(id).update();
    }

    void subscribe(byte[] id, Subscription subscription) {
        jdbc.sql("""
                UPDATE rider.device SET endpoint = :endpoint, p256dh = :key, auth = :auth
                WHERE device_id = :id""")
                .param("endpoint", subscription.endpoint())
                .param("key", subscription.p256dh())
                .param("auth", subscription.auth())
                .param("id", id)
                .update();
    }

    void unsubscribe(byte[] id, String endpoint) {
        jdbc.sql("""
                UPDATE rider.device SET endpoint = NULL, p256dh = NULL, auth = NULL
                WHERE device_id = ? AND endpoint = ?""").params(id, endpoint).update();
    }

    int deleteOld(Instant before) {
        int connections = jdbc.sql("""
                DELETE FROM rider.connection c USING engine.watch w
                WHERE w.watch_id = c.watch_id AND c.journey_id IS NULL AND w.b_dep_plan < ?""")
                .param(before.atOffset(ZoneOffset.UTC)).update();
        return connections + jdbc.sql("""
                DELETE FROM rider.device d
                WHERE d.created_at < ? AND NOT EXISTS (SELECT 1 FROM rider.connection c WHERE c.device_id = d.device_id)
                  AND NOT EXISTS (SELECT 1 FROM rider.journey j WHERE j.device_id = d.device_id)""")
                .param(before.atOffset(ZoneOffset.UTC)).update();
    }
}
