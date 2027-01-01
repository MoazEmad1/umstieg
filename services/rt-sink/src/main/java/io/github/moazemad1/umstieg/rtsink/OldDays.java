package io.github.moazemad1.umstieg.rtsink;

import java.time.Clock;
import java.time.LocalDate;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.scheduling.annotation.Scheduled;

public class OldDays {

    private static final Logger log = LoggerFactory.getLogger(OldDays.class);

    private final ChangeRepository changes;
    private final int keepDays;
    private final Clock clock;

    public OldDays(ChangeRepository changes, int keepDays, Clock clock) {
        if (keepDays < 1) {
            throw new IllegalArgumentException("rt-sink.keep-days must be at least 1, not " + keepDays);
        }
        this.changes = changes;
        this.keepDays = keepDays;
        this.clock = clock;
    }

    @Scheduled(cron = "0 20 * * * *")
    public void drop() {
        LocalDate cutoff = LocalDate.now(clock).minusDays(keepDays);
        try {
            List<LocalDate> days = changes.dropDaysBefore(cutoff);
            if (!days.isEmpty()) {
                log.info("dropped days={}", days);
            }
        } catch (DataAccessException e) {
            log.warn("could not drop days before {}, next try in an hour", cutoff, e);
        }
    }
}
