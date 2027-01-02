package io.github.moazemad1.umstieg.timetable;

import java.util.List;

public record Station(String name, List<String> stopIds) {

    public Station {
        stopIds = List.copyOf(stopIds);
    }
}
