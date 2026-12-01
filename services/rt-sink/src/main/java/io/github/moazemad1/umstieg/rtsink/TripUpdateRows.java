package io.github.moazemad1.umstieg.rtsink;

import java.util.List;

public record TripUpdateRows(TripRow trip, List<StopRow> stops, int duplicateStops, int unkeyedStops) { }
