package io.github.moazemad1.umstieg.rider;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.scheduling.annotation.Scheduled;

import io.github.moazemad1.umstieg.timetable.Station;
import io.github.moazemad1.umstieg.timetable.StationSearch;
import io.github.moazemad1.umstieg.timetable.Timetable;

public class CurrentTimetable {

    private static final Logger log = LoggerFactory.getLogger(CurrentTimetable.class);

    private record Loaded(Timetable timetable, StationSearch search, Map<String, Station> byName, Map<String, String> names) {
    }

    private final JdbcClient jdbc;
    private volatile Loaded loaded;

    public CurrentTimetable(JdbcClient jdbc) {
        this.jdbc = jdbc;
        this.loaded = load(Timetable.latest(jdbc));
    }

    @Scheduled(fixedDelayString = "PT10M", initialDelayString = "PT10M")
    void refresh() {
        Timetable latest = Timetable.latest(jdbc);
        if (latest.feedId() != loaded.timetable().feedId()) {
            loaded = load(latest);
        }
    }

    Timetable timetable() {
        return loaded.timetable();
    }

    List<Station> search(String text, int limit) {
        return loaded.search().search(text, limit);
    }

    Optional<Station> station(String name) {
        return Optional.ofNullable(loaded.byName().get(name));
    }

    String stationName(String stopId) {
        return loaded.names().get(stopId);
    }

    private static Loaded load(Timetable timetable) {
        List<Station> stations = timetable.stations();
        Map<String, Station> byName = new HashMap<>();
        Map<String, String> names = new HashMap<>();
        for (Station station : stations) {
            byName.put(station.name(), station);
            station.stopIds().forEach(stop -> names.put(stop, station.name()));
        }
        log.info("timetable feed={} stations={}", timetable.feedId(), stations.size());
        return new Loaded(timetable, new StationSearch(stations), byName, names);
    }
}
