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
            body.append("It doesn't stop at ").append(off.station().replaceFirst(" \\(Berlin\\)$", "")).append(". ");
        } else {
            title = b.line() + " at " + CLOCK.format(b.time()) + " is at risk";
            body.append(chance(c.chance())).append(" to catch it. ").append(arrives(a)).append(' ');
        }
        if (!a.cancelled()) {
            body.append(c.next() == null
                    ? "No later " + b.line() + " found in the next 90 minutes."
                    : "Next " + c.next().line() + ": " + CLOCK.format(c.next().time()) + ".");
        }
        return new Notification(title, body.toString().strip(), "connection-" + c.id());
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
