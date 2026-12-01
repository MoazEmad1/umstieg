package io.github.moazemad1.umstieg.collector;

import java.time.Duration;
import java.time.Instant;
import java.time.LocalTime;
import java.util.Optional;

public class FreshnessTracker {

    public enum Transition { NONE, WENT_STALE, RECOVERED }

    private final FreshnessProperties properties;
    private Instant lastFreshAt;
    private boolean stale;

    public FreshnessTracker(FreshnessProperties properties, Instant startedAt) {
        this.properties = properties;
        this.lastFreshAt = startedAt;
    }

    public synchronized Transition record(Instant now, Optional<Instant> feedTimestamp, int entityCount) {
        boolean fresh = entityCount > 0
                && feedTimestamp.map(ts -> Duration.between(ts, now).compareTo(properties.maxFeedAge()) < 0).orElse(false);
        if (fresh) {
            lastFreshAt = now;
            if (stale) {
                stale = false;
                return Transition.RECOVERED;
            }
            return Transition.NONE;
        }
        if (!stale && Duration.between(lastFreshAt, now).compareTo(staleAfter(now)) >= 0) {
            stale = true;
            return Transition.WENT_STALE;
        }
        return Transition.NONE;
    }

    private Duration staleAfter(Instant now) {
        LocalTime time = now.atZone(properties.zone()).toLocalTime();
        boolean night = !time.isBefore(properties.nightStarts()) || time.isBefore(properties.nightEnds());
        return night ? properties.staleAfterAtNight() : properties.staleAfter();
    }

    public synchronized boolean stale() {
        return stale;
    }

    public synchronized Instant lastFreshAt() {
        return lastFreshAt;
    }
}
