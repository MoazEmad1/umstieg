package io.github.moazemad1.umstieg.collector;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.time.Instant;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.Optional;

import org.junit.jupiter.api.Test;

import io.github.moazemad1.umstieg.collector.FreshnessTracker.Transition;

class FreshnessTrackerTest {

    private static final Instant T0 = Instant.parse("2026-10-31T10:00:00Z");
    private static final FreshnessProperties PROPS = new FreshnessProperties(Duration.ofMinutes(5), Duration.ofMinutes(15),
            Duration.ofHours(2), LocalTime.of(22, 0), LocalTime.of(6, 0), ZoneId.of("Europe/Berlin"), 5);

    private final FreshnessTracker tracker = new FreshnessTracker(PROPS, T0);

    @Test
    void freshFeedNeverGoesStale() {
        for (int minute = 1; minute <= 30; minute++) {
            Instant now = T0.plusSeconds(60L * minute);
            assertThat(tracker.record(now, Optional.of(now.minusSeconds(20)), 2700)).isEqualTo(Transition.NONE);
        }
        assertThat(tracker.stale()).isFalse();
    }

    @Test
    void emptyFeedGoesStaleAfterFifteenMinutesOnce() {
        Optional<Instant> oldHeader = Optional.of(T0.minusSeconds(3600));

        assertThat(tracker.record(T0.plusSeconds(14 * 60), oldHeader, 0)).isEqualTo(Transition.NONE);
        assertThat(tracker.record(T0.plusSeconds(15 * 60), oldHeader, 0)).isEqualTo(Transition.WENT_STALE);
        assertThat(tracker.record(T0.plusSeconds(16 * 60), oldHeader, 0)).isEqualTo(Transition.NONE);
        assertThat(tracker.stale()).isTrue();
    }

    @Test
    void oldHeaderTimestampCountsAsNotFresh() {
        Instant now = T0.plusSeconds(15 * 60);

        assertThat(tracker.record(now, Optional.of(now.minus(Duration.ofMinutes(5))), 2700)).isEqualTo(Transition.WENT_STALE);
    }

    @Test
    void recoversWhenFreshSnapshotReturns() {
        Instant stale = T0.plusSeconds(20 * 60);
        tracker.record(stale, Optional.empty(), 0);

        Instant later = stale.plusSeconds(60);
        assertThat(tracker.record(later, Optional.of(later.minusSeconds(10)), 2700)).isEqualTo(Transition.RECOVERED);
        assertThat(tracker.stale()).isFalse();
    }

    @Test
    void nightGapUnderTwoHoursStaysQuiet() {
        Instant start = Instant.parse("2026-11-27T22:39:00Z");
        var night = new FreshnessTracker(PROPS, start);

        assertThat(night.record(start.plus(Duration.ofMinutes(81)), Optional.empty(), 0)).isEqualTo(Transition.NONE);
        assertThat(night.record(start.plus(Duration.ofMinutes(119)), Optional.empty(), 0)).isEqualTo(Transition.NONE);
        assertThat(night.record(start.plus(Duration.ofMinutes(120)), Optional.empty(), 0)).isEqualTo(Transition.WENT_STALE);
    }

    @Test
    void nightStartsAtTenBerlinTime() {
        Instant start = Instant.parse("2026-11-30T20:40:00Z");
        var evening = new FreshnessTracker(PROPS, start);

        assertThat(evening.record(Instant.parse("2026-11-30T20:59:00Z"), Optional.empty(), 0)).isEqualTo(Transition.WENT_STALE);

        var later = new FreshnessTracker(PROPS, Instant.parse("2026-11-30T20:50:00Z"));
        assertThat(later.record(Instant.parse("2026-11-30T21:05:00Z"), Optional.empty(), 0)).isEqualTo(Transition.NONE);
    }

    @Test
    void staysStaleWhenTheNightBegins() {
        var evening = new FreshnessTracker(PROPS, Instant.parse("2026-11-30T20:30:00Z"));
        assertThat(evening.record(Instant.parse("2026-11-30T20:45:00Z"), Optional.empty(), 0)).isEqualTo(Transition.WENT_STALE);

        assertThat(evening.record(Instant.parse("2026-11-30T21:01:00Z"), Optional.empty(), 0)).isEqualTo(Transition.NONE);
        assertThat(evening.stale()).isTrue();
    }

    @Test
    void gapStillGoingAtSixAlertsThen() {
        var morning = new FreshnessTracker(PROPS, Instant.parse("2026-11-25T04:00:00Z"));

        assertThat(morning.record(Instant.parse("2026-11-25T04:59:00Z"), Optional.empty(), 0)).isEqualTo(Transition.NONE);
        assertThat(morning.record(Instant.parse("2026-11-25T05:00:00Z"), Optional.empty(), 0)).isEqualTo(Transition.WENT_STALE);
    }
}
