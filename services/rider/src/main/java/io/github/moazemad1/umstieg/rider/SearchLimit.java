package io.github.moazemad1.umstieg.rider;

import java.time.Clock;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.support.TransactionTemplate;

public class SearchLimit {

    private static final Duration DAY = Duration.ofDays(1);

    private record Used(int all, int own) {
    }

    private final JdbcClient jdbc;
    private final TransactionTemplate transactions;
    private final RiderProperties.Routes properties;
    private final Clock clock;

    public SearchLimit(JdbcClient jdbc, TransactionTemplate transactions, RiderProperties.Routes properties, Clock clock) {
        this.jdbc = jdbc;
        this.transactions = transactions;
        this.properties = properties;
        this.clock = clock;
    }

    void takeForRider(byte[] device) {
        transactions.executeWithoutResult(status -> {
            Used used = used(device);
            if (used.own() >= properties.perPhone()) {
                throw new Refused(HttpStatus.TOO_MANY_REQUESTS, "too many searches today");
            }
            if (used.all() >= properties.perDay() - properties.keptForAlerts()) {
                throw new Refused(HttpStatus.TOO_MANY_REQUESTS, "no searches left today");
            }
            add(device);
        });
    }

    boolean takeForAlert() {
        return transactions.execute(status -> {
            if (used(null).all() >= properties.perDay()) {
                return false;
            }
            add(null);
            return true;
        });
    }

    int deleteOld() {
        return jdbc.sql("DELETE FROM rider.route_search WHERE searched_at <= ?").param(dayAgo()).update();
    }

    private Used used(byte[] device) {
        jdbc.sql("SELECT pg_advisory_xact_lock(hashtext('rider.route_search'))").query().singleRow();
        return jdbc.sql("""
                SELECT count(*) AS all, count(*) FILTER (WHERE device_id = ?) AS own
                FROM rider.route_search WHERE searched_at > ?""")
                .params(device, dayAgo())
                .query((rs, i) -> new Used(rs.getInt("all"), rs.getInt("own"))).single();
    }

    private void add(byte[] device) {
        jdbc.sql("INSERT INTO rider.route_search (searched_at, device_id) VALUES (?, ?)")
                .params(clock.instant().atOffset(ZoneOffset.UTC), device).update();
    }

    private OffsetDateTime dayAgo() {
        return clock.instant().minus(DAY).atOffset(ZoneOffset.UTC);
    }
}
