package io.github.moazemad1.umstieg.rider;

import java.time.Instant;

import io.github.moazemad1.umstieg.timetable.Mode;

record Way(String line, Mode mode, String towards, String station, String platform, Instant leaves, int changes,
        Instant arrives, Instant insteadOf) {
}
