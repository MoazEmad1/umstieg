package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.US_ASCII;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.security.GeneralSecurityException;
import java.security.Signature;
import java.time.Clock;
import java.time.Duration;
import java.util.Map;

import tools.jackson.databind.json.JsonMapper;

public class PushSender {

    enum Result {
        SENT, GONE, FAILED
    }

    record Answer(Result result, String detail) {
    }

    private static final Duration TIMEOUT = Duration.ofSeconds(10);
    private static final Duration SIGNED_FOR = Duration.ofHours(1);

    private final HttpClient client;
    private final RiderProperties.Push properties;
    private final PushKeys keys;
    private final JsonMapper json;
    private final Clock clock;

    public PushSender(HttpClient client, RiderProperties.Push properties, JsonMapper json, Clock clock) {
        this.client = client;
        this.properties = properties;
        this.keys = PushKeys.of(properties.publicKey(), properties.privateKey());
        this.json = json;
        this.clock = clock;
        requireSamePair();
    }

    Answer send(Subscription to, Notification notification, Duration keepFor) {
        URI endpoint = URI.create(to.endpoint());
        if (!properties.allows(endpoint)) {
            return new Answer(Result.GONE, "push service not allowed");
        }
        try {
            byte[] body = PushMessage.encrypt(json.writeValueAsBytes(notification), to.p256dh(), to.auth());
            HttpRequest request = HttpRequest.newBuilder(endpoint)
                    .timeout(TIMEOUT)
                    .header("Authorization", "vapid t=" + token(endpoint) + ", k=" + keys.publicText())
                    .header("Content-Encoding", "aes128gcm")
                    .header("Content-Type", "application/octet-stream")
                    .header("TTL", Long.toString(Math.max(0, keepFor.toSeconds())))
                    .header("Urgency", "high")
                    .POST(HttpRequest.BodyPublishers.ofByteArray(body))
                    .build();
            int status = client.send(request, HttpResponse.BodyHandlers.discarding()).statusCode();
            if (status / 100 == 2) {
                return new Answer(Result.SENT, null);
            }
            return new Answer(status == 404 || status == 410 ? Result.GONE : Result.FAILED, "status " + status);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return new Answer(Result.FAILED, "interrupted");
        } catch (IOException | GeneralSecurityException e) {
            return new Answer(Result.FAILED, e.getClass().getSimpleName());
        }
    }

    private String token(URI endpoint) throws GeneralSecurityException {
        String port = endpoint.getPort() < 0 ? "" : ":" + endpoint.getPort();
        String head = PushKeys.encode(json.writeValueAsBytes(Map.of("typ", "JWT", "alg", "ES256")));
        String claims = PushKeys.encode(json.writeValueAsBytes(Map.of(
                "aud", endpoint.getScheme() + "://" + endpoint.getHost() + port,
                "exp", clock.instant().plus(SIGNED_FOR).getEpochSecond(),
                "sub", properties.contact())));
        String signed = head + "." + claims;
        return signed + "." + PushKeys.encode(sign(signed.getBytes(US_ASCII)));
    }

    private byte[] sign(byte[] text) throws GeneralSecurityException {
        Signature signature = Signature.getInstance("SHA256withECDSAinP1363Format");
        signature.initSign(keys.privateKey());
        signature.update(text);
        return signature.sign();
    }

    private void requireSamePair() {
        try {
            byte[] text = "umstieg".getBytes(US_ASCII);
            Signature check = Signature.getInstance("SHA256withECDSAinP1363Format");
            check.initVerify(keys.publicKey());
            check.update(text);
            if (!check.verify(sign(text))) {
                throw new IllegalArgumentException("the public and private push keys don't belong together");
            }
        } catch (GeneralSecurityException e) {
            throw new IllegalArgumentException("the push keys don't work", e);
        }
    }
}
