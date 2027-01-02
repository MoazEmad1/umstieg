package io.github.moazemad1.umstieg.rider;

import java.time.Instant;
import java.util.List;

record Route(int walkBefore, List<Ride> rides, List<Change> changes, int walkAfter) {

    enum Unwatched {
        TWO_STOPS, TOO_SOON, NOT_FOUND
    }

    record Change(int walkSeconds, Unwatched unwatched) {
    }

    Instant arrives() {
        return rides.getLast().to().time().plusSeconds(walkAfter);
    }

    List<String> tripIds() {
        return rides.stream().map(Ride::tripId).toList();
    }
}
