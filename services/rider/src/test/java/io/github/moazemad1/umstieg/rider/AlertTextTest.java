package io.github.moazemad1.umstieg.rider;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;

import org.junit.jupiter.api.Test;

import io.github.moazemad1.umstieg.rider.Connection.State;
import io.github.moazemad1.umstieg.timetable.Mode;

class AlertTextTest {

    private static final Leg M41 = leg("M41", "2027-01-09T07:05:00Z", "2027-01-09T07:09:20Z", false);
    private static final Leg U8 = leg("U8", "2027-01-09T07:12:00Z", null, false);
    private static final Leg LATER = leg("U8", "2027-01-09T07:22:00Z", null, false);

    @Test
    void saysHowLikelyAndWhatComesNext() {
        assertThat(text(State.AT_RISK, M41, U8, 0.42, LATER)).isEqualTo(new Notification("U8 at 08:12 is at risk",
                "About 40% chance to catch it. M41 arrives at 08:09, 4 min late. Next U8: 08:22.", "connection-7"));
    }

    @Test
    void saysWhenThereIsNoLiveTime() {
        assertThat(text(State.AT_RISK, leg("M41", "2027-01-09T07:05:00Z", null, false), U8, 0.02, null).body())
                .isEqualTo("Less than 10% chance to catch it. M41 arrives at 08:05 (planned, no live time). "
                        + "No later U8 found in the next 90 minutes.");
    }

    @Test
    void doesNotCallAnEarlyTrainLate() {
        assertThat(text(State.AT_RISK, leg("M41", "2027-01-09T07:05:00Z", "2027-01-09T07:04:10Z", false), U8, 0.6, LATER).body())
                .isEqualTo("About 60% chance to catch it. M41 arrives at 08:04. Next U8: 08:22.");
    }

    @Test
    void namesTheCancelledTrip() {
        Leg off = leg("U8", "2027-01-09T07:12:00Z", null, true);
        assertThat(text(State.CANCELLED, M41, off, null, LATER)).isEqualTo(new Notification("U8 at 08:12 is cancelled",
                "It doesn't stop at U Hermannplatz. Next U8: 08:22.", "connection-7"));

        Leg first = leg("M41", "2027-01-09T07:05:00Z", null, true);
        assertThat(text(State.CANCELLED, first, U8, 0.9, null)).isEqualTo(new Notification("M41 at 08:05 is cancelled",
                "It doesn't stop at U Hermannplatz.", "connection-7"));
    }

    private static Notification text(State state, Leg a, Leg b, Double p, Leg next) {
        return AlertText.of(new Connection(7, state, a, b, 180, Connection.rounded(p), 10, Instant.EPOCH, next, null, null, null));
    }

    private static Leg leg(String line, String planned, String expected, boolean cancelled) {
        return new Leg(line, "stop", "last", "U Hermannplatz", line, Mode.BUS, "x", null, Instant.parse(planned),
                expected == null ? null : Instant.parse(expected), cancelled);
    }
}
