package io.github.moazemad1.umstieg.timetable;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

public class StationSearch {

    private static final Pattern SEPARATORS = Pattern.compile("[^a-z0-9]+");
    private static final Pattern MARKS = Pattern.compile("\\p{M}+");
    private static final Map<String, String> SAME = Map.of(
            "hbf", "hauptbahnhof",
            "hauptbahnhof", "hbf",
            "bhf", "bahnhof",
            "bahnhof", "bhf");

    private record Entry(Station station, List<Set<String>> words, boolean sideStop) {
    }

    private record Match(Station station, long exact, boolean sideStop) {
    }

    private final List<Entry> entries;

    public StationSearch(Collection<Station> stations) {
        Set<String> names = stations.stream().map(s -> withoutCity(s.name())).collect(Collectors.toSet());
        this.entries = stations.stream().map(s -> new Entry(s, words(s.name()), isSideStop(s.name(), names))).toList();
    }

    public List<Station> search(String text, int limit) {
        List<String> typed = split(plain(text));
        if (typed.isEmpty()) {
            return List.of();
        }
        List<Match> matches = new ArrayList<>();
        for (Entry entry : entries) {
            if (typed.stream().allMatch(t -> entry.words().stream().anyMatch(w -> startsWith(w, t)))) {
                long exact = typed.stream().filter(t -> entry.words().stream().anyMatch(w -> w.contains(t))).count();
                matches.add(new Match(entry.station(), exact, entry.sideStop()));
            }
        }
        return matches.stream()
                .sorted(Comparator.comparingLong(Match::exact).reversed()
                        .thenComparing(Match::sideStop)
                        .thenComparing(m -> -m.station().stopIds().size())
                        .thenComparing(m -> m.station().name().length())
                        .thenComparing(m -> m.station().name()))
                .limit(limit)
                .map(Match::station)
                .toList();
    }

    private static boolean isSideStop(String name, Set<String> names) {
        int slash = name.indexOf('/');
        return slash > 0 && names.contains(name.substring(0, slash));
    }

    private static String withoutCity(String name) {
        return name.replace(" (Berlin)", "");
    }

    private static boolean startsWith(Set<String> spellings, String typed) {
        return spellings.stream().anyMatch(s -> s.startsWith(typed));
    }

    private static List<Set<String>> words(String name) {
        List<String> plain = split(plain(name));
        List<String> spelledOut = split(plain(name.toLowerCase(Locale.GERMAN)
                .replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")));
        List<Set<String>> words = new ArrayList<>();
        for (int i = 0; i < plain.size(); i++) {
            Set<String> spellings = new LinkedHashSet<>();
            for (String word : List.of(plain.get(i), spelledOut.get(i))) {
                spellings.add(word);
                if (word.endsWith("str")) {
                    spellings.add(word + "asse");
                }
                if (SAME.containsKey(word)) {
                    spellings.add(SAME.get(word));
                }
            }
            words.add(spellings);
        }
        return words;
    }

    private static String plain(String text) {
        String decomposed = Normalizer.normalize(text.toLowerCase(Locale.GERMAN).replace("ß", "ss"), Normalizer.Form.NFD);
        return MARKS.matcher(decomposed).replaceAll("");
    }

    private static List<String> split(String text) {
        return SEPARATORS.splitAsStream(text).filter(w -> !w.isEmpty()).toList();
    }
}
