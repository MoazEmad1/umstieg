package io.github.moazemad1.umstieg.collector;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

import io.github.moazemad1.umstieg.collector.FetchFailures.Transition;

class FetchFailuresTest {

    private final FetchFailures failures = new FetchFailures(5);

    @Test
    void alertsOnceOnTheFifthFailureInARow() {
        for (int poll = 1; poll <= 4; poll++) {
            assertThat(failures.record(true)).isEqualTo(Transition.NONE);
        }
        assertThat(failures.record(true)).isEqualTo(Transition.FAILING);
        assertThat(failures.record(true)).isEqualTo(Transition.NONE);
    }

    @Test
    void aSuccessStartsTheCountAgain() {
        for (int poll = 1; poll <= 4; poll++) {
            failures.record(true);
        }
        assertThat(failures.record(false)).isEqualTo(Transition.NONE);

        assertThat(failures.record(true)).isEqualTo(Transition.NONE);
        assertThat(failures.inARow()).isEqualTo(1);
    }

    @Test
    void recoversOnTheFirstSuccessAfterAnAlert() {
        for (int poll = 1; poll <= 5; poll++) {
            failures.record(true);
        }

        assertThat(failures.record(false)).isEqualTo(Transition.RECOVERED);
        assertThat(failures.record(false)).isEqualTo(Transition.NONE);
    }
}
