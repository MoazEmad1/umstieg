package io.github.moazemad1.umstieg.rtsink;

import static io.github.moazemad1.umstieg.rtsink.TripUpdates.at;
import static io.github.moazemad1.umstieg.rtsink.TripUpdates.stop;
import static io.github.moazemad1.umstieg.rtsink.TripUpdates.stopWithoutSequence;
import static io.github.moazemad1.umstieg.rtsink.TripUpdates.trip;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.time.LocalDate;

import org.junit.jupiter.api.Test;

import com.google.transit.realtime.GtfsRealtime.FeedEntity;
import com.google.transit.realtime.GtfsRealtime.TripDescriptor.ScheduleRelationship;

class TripUpdateDecoderTest {

    @Test
    void keysTripsByStartDateAndStopsBySequence() throws Exception {
        var entity = FeedEntity.newBuilder().setId("e1")
                .setTripUpdate(trip("t1", "20261106").addStopTimeUpdate(stop(3, "de:11000:900100001", 60, "2026-11-06T08:05:00Z")))
                .build();

        var rows = TripUpdateDecoder.decode(entity.toByteArray(), at("2026-11-06T08:00:00Z"));

        assertThat(rows.trip().serviceDate()).isEqualTo(LocalDate.of(2026, 11, 6));
        assertThat(rows.trip().serviceDateInferred()).isFalse();
        assertThat(rows.trip().routeId()).isEqualTo("r1");
        assertThat(rows.trip().delay()).isNull();
        assertThat(rows.trip().snapshotId()).isEqualTo("production/2026/11/06/080000");
        var stop = rows.stops().getFirst();
        assertThat(stop.stopKeyFromId()).isFalse();
        assertThat(stop.stopKey()).isEqualTo("3");
        assertThat(stop.stopId()).isEqualTo("de:11000:900100001");
        assertThat(stop.arrivalDelay()).isEqualTo(60);
        assertThat(stop.departureTime()).isEqualTo(Instant.parse("2026-11-06T08:05:00Z"));
        assertThat(stop.scheduleRelationship()).isNull();
    }

    @Test
    void infersTheServiceDateFromTheFirstTimeInBerlin() {
        var update = trip("t1", null)
                .addStopTimeUpdate(stop(1, "s1", 0, "2026-11-06T23:30:00Z"))
                .addStopTimeUpdate(stop(2, "s2", 0, "2026-11-06T22:00:00Z"))
                .build();

        var rows = TripUpdateDecoder.decode(update, at("2026-11-06T22:50:00Z"));

        assertThat(rows.trip().serviceDate()).isEqualTo(LocalDate.of(2026, 11, 7));
        assertThat(rows.trip().serviceDateInferred()).isTrue();
        assertThat(rows.stops()).allMatch(StopRow::serviceDateInferred);
    }

    @Test
    void infersTheServiceDateFromTheFetchTimeWithoutStopTimes() {
        var rows = TripUpdateDecoder.decode(trip("t1", null).build(), at("2026-11-06T23:10:00Z"));

        assertThat(rows.trip().serviceDate()).isEqualTo(LocalDate.of(2026, 11, 7));
    }

    @Test
    void keysStopsWithoutSequenceByStopId() {
        var update = trip("t1", "20261106").addStopTimeUpdate(stopWithoutSequence("900162001", 120, "2026-11-06T08:05:00Z")).build();

        var stop = TripUpdateDecoder.decode(update, at("2026-11-06T08:00:00Z")).stops().getFirst();

        assertThat(stop.stopKeyFromId()).isTrue();
        assertThat(stop.stopKey()).isEqualTo("900162001");
        assertThat(stop.stopSequence()).isNull();
        assertThat(stop.arrivalDelay()).isNull();
        assertThat(stop.departureDelay()).isEqualTo(120);
    }

    @Test
    void keepsTheFirstOfRepeatedStopsAndCountsTheRest() {
        var update = trip("t1", "20261106")
                .addStopTimeUpdate(stopWithoutSequence("900162001", 0, "2026-11-06T08:05:00Z"))
                .addStopTimeUpdate(stopWithoutSequence("900162001", 0, "2026-11-06T08:45:00Z"))
                .addStopTimeUpdate(stop(1, "900162001", 0, "2026-11-06T08:00:00Z"))
                .addStopTimeUpdate(stopWithoutSequence("", 0, "2026-11-06T08:50:00Z"))
                .build();

        var rows = TripUpdateDecoder.decode(update, at("2026-11-06T08:00:00Z"));

        assertThat(rows.stops()).extracting(StopRow::stopKey).containsExactly("900162001", "1");
        assertThat(rows.stops().getFirst().departureTime()).isEqualTo(Instant.parse("2026-11-06T08:05:00Z"));
        assertThat(rows.duplicateStops()).isEqualTo(1);
        assertThat(rows.unkeyedStops()).isEqualTo(1);
    }

    @Test
    void readsACancelledTripWithoutStops() {
        var update = trip("t1", "20261106").build().toBuilder();
        update.getTripBuilder().setScheduleRelationship(ScheduleRelationship.CANCELED);

        var rows = TripUpdateDecoder.decode(update.build(), at("2026-11-06T08:00:00Z"));

        assertThat(rows.trip().scheduleRelationship()).isEqualTo("CANCELED");
        assertThat(rows.stops()).isEmpty();
    }

    @Test
    void rejectsAnEntityWithoutATripId() {
        var entity = FeedEntity.newBuilder().setId("alert-1").build();

        assertThatThrownBy(() -> TripUpdateDecoder.decode(entity.toByteArray(), at("2026-11-06T08:00:00Z")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("trip update without trip_id");
    }
}
