package io.github.moazemad1.umstieg.collector;

import java.time.Duration;
import java.time.LocalTime;
import java.time.ZoneId;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

@ConfigurationProperties("collector.freshness")
public record FreshnessProperties(
        @DefaultValue("5m") Duration maxFeedAge,
        @DefaultValue("15m") Duration staleAfter,
        @DefaultValue("2h") Duration staleAfterAtNight,
        @DefaultValue("22:00") LocalTime nightStarts,
        @DefaultValue("06:00") LocalTime nightEnds,
        @DefaultValue("Europe/Berlin") ZoneId zone,
        @DefaultValue("5") int failedPollsBeforeAlert) {
}
