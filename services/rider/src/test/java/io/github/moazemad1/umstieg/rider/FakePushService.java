package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.US_ASCII;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.ByteBuffer;
import java.security.GeneralSecurityException;
import java.security.Signature;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import javax.crypto.Cipher;
import javax.crypto.KeyAgreement;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

import com.sun.net.httpserver.Headers;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class FakePushService implements AutoCloseable {

    record Received(String path, Headers headers, JsonNode message, JsonNode claims) {
    }

    private static final JsonMapper JSON = JsonMapper.builder().build();

    final PushKeys phone = PushKeys.generate();
    final byte[] secret = new byte[16];
    final List<Received> received = new ArrayList<>();
    volatile int answer = 201;
    volatile int goneAtFirst;

    private final HttpServer server;

    FakePushService() throws IOException {
        server = HttpServer.create(new InetSocketAddress("localhost", 0), 0);
        server.createContext("/", this::receive);
        server.start();
    }

    String origin() {
        return "http://localhost:" + server.getAddress().getPort();
    }

    Subscription subscription(String name) {
        return new Subscription(origin() + "/" + name, phone.publicBytes(), secret);
    }

    private void receive(HttpExchange exchange) throws IOException {
        try (exchange) {
            byte[] body = exchange.getRequestBody().readAllBytes();
            Headers headers = exchange.getRequestHeaders();
            received.add(new Received(exchange.getRequestURI().getPath(), headers, JSON.readTree(decrypt(body)),
                    claims(headers.getFirst("Authorization"))));
            exchange.sendResponseHeaders(received.size() <= goneAtFirst ? 410 : answer, -1);
        } catch (GeneralSecurityException e) {
            throw new IOException(e);
        }
    }

    private static JsonNode claims(String authorization) throws GeneralSecurityException {
        String[] parts = authorization.substring("vapid t=".length()).split(", k=");
        String[] token = parts[0].split("\\.");
        Signature check = Signature.getInstance("SHA256withECDSAinP1363Format");
        check.initVerify(PushKeys.publicKey(PushKeys.decode(parts[1])));
        check.update((token[0] + "." + token[1]).getBytes(US_ASCII));
        if (!check.verify(PushKeys.decode(token[2]))) {
            throw new GeneralSecurityException("wrong signature");
        }
        return JSON.readTree(PushKeys.decode(token[1]));
    }

    private byte[] decrypt(byte[] body) throws GeneralSecurityException {
        ByteBuffer in = ByteBuffer.wrap(body);
        byte[] salt = take(in, 16);
        in.getInt();
        byte[] sender = take(in, in.get());
        byte[] sealed = take(in, in.remaining());
        KeyAgreement agreement = KeyAgreement.getInstance("ECDH");
        agreement.init(phone.privateKey());
        agreement.doPhase(PushKeys.publicKey(sender), true);
        byte[] shared = derive(secret, agreement.generateSecret(), "WebPush: info\0", phone.publicBytes(), sender);
        byte[] key = derive(salt, shared, "Content-Encoding: aes128gcm\0");
        byte[] nonce = derive(salt, shared, "Content-Encoding: nonce\0");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, 0, 16, "AES"), new GCMParameterSpec(128, nonce, 0, 12));
        byte[] padded = cipher.doFinal(sealed);
        return Arrays.copyOf(padded, padded.length - 1);
    }

    private static byte[] derive(byte[] salt, byte[] secret, String label, byte[]... context)
            throws GeneralSecurityException {
        var info = new ByteArrayOutputStream();
        info.writeBytes(label.getBytes(US_ASCII));
        for (byte[] part : context) {
            info.writeBytes(part);
        }
        info.write(1);
        return hmac(hmac(salt, secret), info.toByteArray());
    }

    private static byte[] hmac(byte[] key, byte[] data) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac.doFinal(data);
    }

    private static byte[] take(ByteBuffer in, int length) {
        byte[] out = new byte[length];
        in.get(out);
        return out;
    }

    @Override
    public void close() {
        server.stop(0);
    }
}
