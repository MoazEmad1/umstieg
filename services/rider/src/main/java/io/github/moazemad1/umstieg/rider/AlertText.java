package io.github.moazemad1.umstieg.rider;

import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;

final class AlertText {

    private static final DateTimeFormatter CLOCK = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.of("Europe/Berlin"));

    private AlertText() {
    }

    static Notification of(Connection c) {
        Leg a = c.arrival();
        Leg b = c.departure();
        StringBuilder body = new StringBuilder();
        String title;
        if (c.state() == Connection.State.CANCELLED) {
            Leg off = a.cancelled() ? a : b;
            title = off.line() + " at " + CLOCK.format(off.planned()) + " is cancelled";
            body.append("It doesn't stop at ").append(place(off.station())).append(". ");
        } else {
            title = b.line() + " at " + CLOCK.format(b.time()) + " is at risk";
            body.append(chance(c.chance())).append(" to catch it. ").append(arrives(a)).append(' ');
        }
        if (c.wayOn() != null) {
            body.append(c.state() == Connection.State.CANCELLED ? "Take " : "If you miss it, take ").append(way(c.wayOn(), c));
        } else if (!a.cancelled()) {
            body.append(c.next() == null
                    ? "No later " + b.line() + " found in the next 90 minutes."
                    : "Next " + c.next().line() + ": " + CLOCK.format(c.next().time()) + ".");
        }
        return new Notification(title, body.toString().strip(), "connection-" + c.id());
    }

    private static String way(Way way, Connection c) {
        String from = way.station().equals((c.arrival().cancelled() ? c.departure() : c.arrival()).station())
                ? "" : " from " + place(way.station());
        boolean later = minute(way.arrives()).isAfter(minute(way.insteadOf()));
        return "the " + way.line() + " at " + CLOCK.format(way.leaves()) + from + ". You'd "
                + (later ? "arrive at " : "still arrive at ") + CLOCK.format(way.arrives())
                + (later ? " instead of " + CLOCK.format(way.insteadOf()) : "") + ".";
    }

    private static String place(String station) {
        return station.replace(" (Berlin)", "");
    }

    private static String chance(int percent) {
        return percent == 0 ? "Less than 10% chance" : "About " + percent + "% chance";
    }

    private static String arrives(Leg leg) {
        String start = leg.line() + " arrives at " + CLOCK.format(leg.time());
        if (leg.expected() == null) {
            return start + " (planned, no live time).";
        }
        long late = Duration.between(minute(leg.planned()), minute(leg.expected())).toMinutes();
        return start + (late > 0 ? ", " + late + " min late." : ".");
    }

    private static Instant minute(Instant time) {
        return time.truncatedTo(ChronoUnit.MINUTES);
    }
}
