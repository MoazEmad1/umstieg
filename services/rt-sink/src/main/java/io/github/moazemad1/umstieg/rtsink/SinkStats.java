package io.github.moazemad1.umstieg.rtsink;

import java.util.List;
import java.util.concurrent.atomic.AtomicLong;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;

public class SinkStats {

    private static final Logger log = LoggerFactory.getLogger(SinkStats.class);

    private final AtomicLong tripUpdates = new AtomicLong();
    private final AtomicLong stopUpdates = new AtomicLong();
    private final AtomicLong deadLetters = new AtomicLong();
    private final AtomicLong tripChanges = new AtomicLong();
    private final AtomicLong stopChanges = new AtomicLong();
    private final AtomicLong duplicateStops = new AtomicLong();
    private final AtomicLong unkeyedStops = new AtomicLong();
    private final AtomicLong snapshots = new AtomicLong();
    private long lastTripUpdates = -1;
    private long lastSnapshots = -1;

    public void batch(List<TripUpdateRows> rows, int dead, ChangeRepository.Written written) {
        tripUpdates.addAndGet(rows.size());
        deadLetters.addAndGet(dead);
        tripChanges.addAndGet(written.tripChanges());
        stopChanges.addAndGet(written.stopChanges());
        rows.forEach(row -> {
            stopUpdates.addAndGet(row.stops().size() + row.duplicateStops() + row.unkeyedStops());
            duplicateStops.addAndGet(row.duplicateStops());
            unkeyedStops.addAndGet(row.unkeyedStops());
        });
    }

    public void snapshot(boolean saved) {
        if (saved) {
            snapshots.incrementAndGet();
        }
    }

    @Scheduled(fixedRate = 60_000, initialDelay = 60_000)
    public synchronized void log() {
        if (tripUpdates.get() == lastTripUpdates && snapshots.get() == lastSnapshots) {
            return;
        }
        lastTripUpdates = tripUpdates.get();
        lastSnapshots = snapshots.get();
        log.info("written trip_updates={} stop_updates={} dead_letters={} trip_changes={} stop_changes={} duplicate_stops={} unkeyed_stops={} new_snapshots={}",
                tripUpdates, stopUpdates, deadLetters, tripChanges, stopChanges, duplicateStops, unkeyedStops, snapshots);
    }
}
