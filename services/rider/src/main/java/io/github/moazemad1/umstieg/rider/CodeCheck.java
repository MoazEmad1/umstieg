package io.github.moazemad1.umstieg.rider;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.security.MessageDigest;
import java.time.Clock;

import org.springframework.http.HttpStatus;

public class CodeCheck {

    private static final int WRONG_PER_MINUTE = 20;

    private final byte[] code;
    private final Clock clock;
    private long minute;
    private int wrong;

    public CodeCheck(String code, Clock clock) {
        this.code = code.getBytes(UTF_8);
        this.clock = clock;
    }

    synchronized void require(String typed) {
        long now = clock.instant().getEpochSecond() / 60;
        if (now != minute) {
            minute = now;
            wrong = 0;
        }
        if (wrong >= WRONG_PER_MINUTE) {
            throw new Refused(HttpStatus.TOO_MANY_REQUESTS, "too many wrong codes, try again in a minute");
        }
        if (typed == null || !MessageDigest.isEqual(code, typed.strip().getBytes(UTF_8))) {
            wrong++;
            throw new Refused(HttpStatus.FORBIDDEN, "wrong code");
        }
    }
}
