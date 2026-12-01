package io.github.moazemad1.umstieg.rtsink;

import java.time.Instant;

public record Origin(String source, String snapshotId, Instant fetchedAt) { }
