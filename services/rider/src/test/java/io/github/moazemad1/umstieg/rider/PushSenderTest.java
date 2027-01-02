package io.github.moazemad1.umstieg.rider;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import io.github.moazemad1.umstieg.rider.PushSender.Result;
import tools.jackson.databind.json.JsonMapper;

class PushSenderTest {

    private static final Instant NOW = Instant.parse("2026-12-17T07:00:00Z");
    private static final Notification HELLO = new Notification("U8 at 08:09 is at risk", "Schönleinstr.", "connection-7");

    private final PushKeys keys = PushKeys.generate();
    private FakePushService service;

    @BeforeEach
    void start() throws IOException {
        service = new FakePushService();
    }

    @AfterEach
    void stop() {
        service.close();
    }

    @Test
    void sendsASignedMessageOnlyThePhoneCanRead() {
        var answer = sender(service.origin()).send(service.subscription("phone"), HELLO, Duration.ofSeconds(540));

        assertThat(answer.result()).isEqualTo(Result.SENT);
        var received = service.received.getFirst();
        assertThat(received.path()).isEqualTo("/phone");
        assertThat(received.message().get("title").asString()).isEqualTo("U8 at 08:09 is at risk");
        assertThat(received.message().get("body").asString()).isEqualTo("Schönleinstr.");
        assertThat(received.message().get("tag").asString()).isEqualTo("connection-7");
        assertThat(received.headers().getFirst("TTL")).isEqualTo("540");
        assertThat(received.headers().getFirst("Urgency")).isEqualTo("high");
        assertThat(received.headers().getFirst("Content-Encoding")).isEqualTo("aes128gcm");
        assertThat(received.headers().getFirst("Authorization")).endsWith(", k=" + keys.publicText());
        assertThat(received.claims().get("aud").asString()).isEqualTo(service.origin());
        assertThat(received.claims().get("sub").asString()).isEqualTo("https://example.org");
        assertThat(received.claims().get("exp").asLong()).isEqualTo(NOW.plusSeconds(3600).getEpochSecond());
    }

    @Test
    void tellsAGonePhoneFromAFailure() {
        assertThat(answering(410).result()).isEqualTo(Result.GONE);
        assertThat(answering(404).result()).isEqualTo(Result.GONE);
        assertThat(answering(429)).isEqualTo(new PushSender.Answer(Result.FAILED, "status 429"));
        assertThat(answering(500).result()).isEqualTo(Result.FAILED);
        service.close();
        assertThat(answering(201).result()).isEqualTo(Result.FAILED);
    }

    @Test
    void onlyCallsKnownPushServices() {
        assertThat(sender("https://fcm.googleapis.com").send(service.subscription("x"), HELLO, Duration.ZERO).result())
                .isEqualTo(Result.GONE);
        assertThat(service.received).isEmpty();

        var push = push("https://fcm.googleapis.com", "https://.push.apple.com");
        assertThat(push.allows(URI.create("https://fcm.googleapis.com/fcm/send/abc"))).isTrue();
        assertThat(push.allows(URI.create("https://web.push.apple.com/abc"))).isTrue();
        assertThat(push.allows(URI.create("https://push.apple.com.example.org/abc"))).isFalse();
        assertThat(push.allows(URI.create("https://evilpush.apple.com/abc"))).isFalse();
        assertThat(push.allows(URI.create("http://web.push.apple.com/abc"))).isFalse();
        assertThat(push.allows(URI.create("https://fcm.googleapis.com@example.org/abc"))).isFalse();
        assertThat(push.allows(URI.create("https://user@fcm.googleapis.com/abc"))).isFalse();
        assertThat(push.allows(URI.create("https://fcm.googleapis.com:8443/abc"))).isFalse();
        assertThat(push.allows(URI.create("/abc"))).isFalse();
    }

    @Test
    void refusesKeysThatDontBelongTogether() {
        var push = new RiderProperties.Push(PushKeys.generate().publicText(), keys.privateText(), "x", List.of());

        assertThatThrownBy(() -> new PushSender(HttpClient.newHttpClient(), push, JsonMapper.builder().build(), Clock.systemUTC()))
                .isInstanceOf(IllegalArgumentException.class);
    }

    private PushSender.Answer answering(int status) {
        service.answer = status;
        return sender(service.origin()).send(service.subscription("phone"), HELLO, Duration.ofMinutes(5));
    }

    private PushSender sender(String... services) {
        return new PushSender(HttpClient.newHttpClient(), push(services), JsonMapper.builder().build(),
                Clock.fixed(NOW, ZoneOffset.UTC));
    }

    private RiderProperties.Push push(String... services) {
        return new RiderProperties.Push(keys.publicText(), keys.privateText(), "https://example.org", List.of(services));
    }
}
