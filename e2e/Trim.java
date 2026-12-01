import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.FeedMessage;
import java.io.ByteArrayOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.stream.Collectors;
import java.util.zip.GZIPOutputStream;

public class Trim {
    public static void main(String[] args) throws Exception {
        Path in = Path.of(args[0]), out = Path.of(args[1]);
        String a = args[2], b = args[3];
        FeedMessage fa = FeedMessage.parseFrom(Files.readAllBytes(in.resolve(a + ".pb")));
        FeedMessage fb = FeedMessage.parseFrom(Files.readAllBytes(in.resolve(b + ".pb")));
        Map<String, FeedEntity> ma = byTrip(fa), mb = byTrip(fb);
        List<String> both = ma.keySet().stream().filter(mb::containsKey).sorted().toList();
        Set<String> keep = new LinkedHashSet<>();
        both.stream().filter(t -> ma.get(t).getTripUpdate().getStopTimeUpdateList().stream().anyMatch(s -> !s.hasStopSequence()))
                .limit(60).forEach(keep::add);
        both.stream().filter(t -> !ma.get(t).getTripUpdate().equals(mb.get(t).getTripUpdate()))
                .filter(t -> !keep.contains(t)).limit(120).forEach(keep::add);
        both.stream().filter(t -> !keep.contains(t)).limit(300 - keep.size()).forEach(keep::add);
        System.out.println("kept " + keep.size() + " of " + both.size() + " trips in both");
        write(fa, keep, in, out, a);
        write(fb, keep, in, out, b);
    }

    static Map<String, FeedEntity> byTrip(FeedMessage feed) {
        return feed.getEntityList().stream().filter(e -> !e.getTripUpdate().getTrip().getTripId().isEmpty())
                .collect(Collectors.toMap(e -> e.getTripUpdate().getTrip().getTripId(), e -> e, (x, y) -> x));
    }

    static void write(FeedMessage feed, Set<String> keep, Path in, Path out, String name) throws Exception {
        var trimmed = feed.toBuilder().clearEntity();
        feed.getEntityList().stream().filter(e -> keep.contains(e.getTripUpdate().getTrip().getTripId())).forEach(trimmed::addEntity);
        var bytes = new ByteArrayOutputStream();
        try (var gz = new GZIPOutputStream(bytes)) {
            gz.write(trimmed.build().toByteArray());
        }
        Files.createDirectories(out);
        Files.write(out.resolve(name + ".pb.gz"), bytes.toByteArray());
        String json = Files.readString(in.resolve(name + ".json"))
                .replaceAll("\"entityCount\":\\d+", "\"entityCount\":" + trimmed.getEntityCount())
                .replaceAll("\"bytes\":\\d+", "\"bytes\":" + bytes.size());
        Files.writeString(out.resolve(name + ".json"), json);
        System.out.println(name + " entities=" + trimmed.getEntityCount() + " gz=" + bytes.size());
    }
}
