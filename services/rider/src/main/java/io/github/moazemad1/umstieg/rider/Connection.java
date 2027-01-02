package io.github.moazemad1.umstieg.rider;

import java.time.Instant;

record Connection(
        long id,
        State state,
        Leg arrival,
        Leg departure,
        int walkSeconds,
        Integer chance,
        Integer scoredMinutesBefore,
        Instant alertedAt,
        Leg next,
        Way wayOn,
        Long journeyId,
        Integer change) {

    enum State {
        WAITING, WATCHED, AT_RISK, CANCELLED, TAKEN_BACK, OVER
    }

    static Integer rounded(Double p) {
        return p == null ? null : (int) Math.round(p * 10) * 10;
    }
}
