package io.github.moazemad1.umstieg.timetable;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.stream.IntStream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class StationSearchTest {

    private final StationSearch search = new StationSearch(List.of(
            station("S Schöneweide Bhf (Berlin)", 12),
            station("S+U Friedrichstr. Bhf (Berlin)", 20),
            station("S+U Warschauer Str. (Berlin)", 14),
            station("S+U Berlin Hauptbahnhof", 30),
            station("Cottbus, Hauptbahnhof", 9),
            station("Brandenburg, Hbf", 4),
            station("U Hermannplatz (Berlin)", 10),
            station("U Hermannplatz/Sonnenallee (Berlin)", 3),
            station("Sonnenallee/Hermannplatz (Berlin)", 3),
            station("Großziethen, Kreisverkehr", 2)));

    @ParameterizedTest
    @CsvSource({
            "schöneweide, S Schöneweide Bhf (Berlin)",
            "Schoeneweide, S Schöneweide Bhf (Berlin)",
            "schoneweide, S Schöneweide Bhf (Berlin)",
            "schönew, S Schöneweide Bhf (Berlin)",
            "schöneweide bahnhof, S Schöneweide Bhf (Berlin)",
            "friedrichstraße, S+U Friedrichstr. Bhf (Berlin)",
            "Friedrichstrasse, S+U Friedrichstr. Bhf (Berlin)",
            "friedrichstr., S+U Friedrichstr. Bhf (Berlin)",
            "friedrichstra, S+U Friedrichstr. Bhf (Berlin)",
            "warschauer straße, S+U Warschauer Str. (Berlin)",
            "straße warschauer, S+U Warschauer Str. (Berlin)",
            "grossziethen, 'Großziethen, Kreisverkehr'",
            "GROẞZIETHEN, 'Großziethen, Kreisverkehr'",
    })
    void findsAStationHoweverItIsSpelled(String typed, String name) {
        assertThat(search.search(typed, 5)).extracting(Station::name).containsExactly(name);
    }

    @Test
    void putsStationsWithMorePlatformsFirst() {
        assertThat(search.search("hermannplatz", 5)).extracting(Station::name).containsExactly(
                "U Hermannplatz (Berlin)", "Sonnenallee/Hermannplatz (Berlin)", "U Hermannplatz/Sonnenallee (Berlin)");
        assertThat(search.search("hbf", 5)).extracting(Station::name).containsExactly(
                "S+U Berlin Hauptbahnhof", "Cottbus, Hauptbahnhof", "Brandenburg, Hbf");
    }

    @Test
    void putsWholeWordsBeforeBeginnings() {
        var stations = new StationSearch(List.of(station("Rathausplatz (Berlin)", 8), station("Rathaus (Berlin)", 2)));

        assertThat(stations.search("rathaus", 5)).extracting(Station::name)
                .containsExactly("Rathaus (Berlin)", "Rathausplatz (Berlin)");
    }

    @Test
    void putsAStationBeforeItsSideStops() {
        var stations = new StationSearch(List.of(station("S+U Alexanderplatz Bhf/Memhardstr. (Berlin)", 9),
                station("S+U Alexanderplatz Bhf (Berlin)", 6), station("Kino/Alexanderplatz (Berlin)", 1)));

        assertThat(stations.search("alexanderpl", 5)).extracting(Station::name).containsExactly(
                "S+U Alexanderplatz Bhf (Berlin)", "Kino/Alexanderplatz (Berlin)", "S+U Alexanderplatz Bhf/Memhardstr. (Berlin)");
    }

    @Test
    void needsEveryWord() {
        assertThat(search.search("hermannplatz cottbus", 5)).isEmpty();
        assertThat(search.search("  ,. ", 5)).isEmpty();
        assertThat(search.search("berlin", 2)).hasSize(2);
    }

    private static Station station(String name, int platforms) {
        return new Station(name, IntStream.range(0, platforms).mapToObj(i -> name + i).toList());
    }
}
