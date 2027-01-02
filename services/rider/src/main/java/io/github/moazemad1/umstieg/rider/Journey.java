package io.github.moazemad1.umstieg.rider;

import java.util.List;

record Journey(long id, String from, String to, boolean over, int walkBefore, List<Ride> rides, List<Part> changes,
        int walkAfter) {

    record Part(int walkSeconds, Route.Unwatched unwatched, Connection connection) {
    }
}
