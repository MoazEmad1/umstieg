package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.US_ASCII;

import java.nio.ByteBuffer;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.KeyAgreement;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

final class PushMessage {

    private static final int RECORD_SIZE = 4096;
    private static final int LONGEST_TEXT = 3993;
    private static final SecureRandom RANDOM = new SecureRandom();

    private PushMessage() {
    }

    static byte[] encrypt(byte[] text, byte[] phoneKey, byte[] phoneSecret) throws GeneralSecurityException {
        byte[] salt = new byte[16];
        RANDOM.nextBytes(salt);
        return encrypt(text, phoneKey, phoneSecret, PushKeys.generate(), salt);
    }

    static byte[] encrypt(byte[] text, byte[] phoneKey, byte[] phoneSecret, PushKeys once, byte[] salt)
            throws GeneralSecurityException {
        if (text.length > LONGEST_TEXT) {
            throw new IllegalArgumentException("message has " + text.length + " bytes, the limit is " + LONGEST_TEXT);
        }
        KeyAgreement agreement = KeyAgreement.getInstance("ECDH");
        agreement.init(once.privateKey());
        agreement.doPhase(PushKeys.publicKey(phoneKey), true);
        byte[] onceKey = once.publicBytes();

        byte[] info = join("WebPush: info\0".getBytes(US_ASCII), phoneKey, onceKey);
        byte[] shared = hkdf(phoneSecret, agreement.generateSecret(), info, 32);
        byte[] key = hkdf(salt, shared, "Content-Encoding: aes128gcm\0".getBytes(US_ASCII), 16);
        byte[] nonce = hkdf(salt, shared, "Content-Encoding: nonce\0".getBytes(US_ASCII), 12);

        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, nonce));
        byte[] sealed = cipher.doFinal(join(text, new byte[] {2}));
        return ByteBuffer.allocate(salt.length + 5 + onceKey.length + sealed.length)
                .put(salt).putInt(RECORD_SIZE).put((byte) onceKey.length).put(onceKey).put(sealed)
                .array();
    }

    private static byte[] hkdf(byte[] salt, byte[] secret, byte[] info, int length) throws GeneralSecurityException {
        byte[] extracted = hmac(salt, secret);
        return Arrays.copyOf(hmac(extracted, join(info, new byte[] {1})), length);
    }

    private static byte[] hmac(byte[] key, byte[] data) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac.doFinal(data);
    }

    private static byte[] join(byte[]... parts) {
        ByteBuffer out = ByteBuffer.allocate(Arrays.stream(parts).mapToInt(p -> p.length).sum());
        Arrays.stream(parts).forEach(out::put);
        return out.array();
    }
}
