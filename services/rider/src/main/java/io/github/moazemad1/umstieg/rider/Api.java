package io.github.moazemad1.umstieg.rider;

import java.net.URI;
import java.security.GeneralSecurityException;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.locks.LockSupport;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import io.github.moazemad1.umstieg.timetable.Station;

@RestController
@RequestMapping("/api")
class Api {

    private static final Logger log = LoggerFactory.getLogger(Api.class);
    private static final int MOST_STATIONS = 8;
    private static final Notification WORKS = new Notification("Alerts work", "You'll hear from me if a connection is at risk.", "test");

    record Code(String code) {
    }

    record PushKey(String publicKey) {
    }

    record Keys(String p256dh, String auth) {
    }

    record Subscribe(String endpoint, Keys keys, Boolean test) {
    }

    enum Test {
        SENT, FAILED, NOT_NEEDED
    }

    record Subscribed(Test test) {
    }

    record Overview(Instant checkedAt, List<Journey> journeys, List<Connection> connections) {
    }

    record Search(String from, String to, Instant at, Integer walkSeconds) {
    }

    record Pick(UUID search, int route) {
    }

    record Trip(String routeId, String stopId, Instant planned, String lastStopId) {
    }

    record Add(Trip arrival, Trip departure, Integer walkSeconds) {
    }

    private final RiderProperties properties;
    private final CodeCheck code;
    private final Devices devices;
    private final CurrentTimetable timetable;
    private final Connections connections;
    private final Journeys journeys;
    private final PushSender push;

    Api(RiderProperties properties, CodeCheck code, Devices devices, CurrentTimetable timetable,
            Connections connections, Journeys journeys, PushSender push) {
        this.properties = properties;
        this.code = code;
        this.devices = devices;
        this.timetable = timetable;
        this.connections = connections;
        this.journeys = journeys;
        this.push = push;
    }

    @PutMapping("/device")
    PushKey register(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @RequestBody Code typed) {
        code.require(typed.code());
        devices.add(device);
        return new PushKey(properties.push().publicKey());
    }

    @GetMapping("/device")
    PushKey pushKey() {
        return new PushKey(properties.push().publicKey());
    }

    @DeleteMapping("/device")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void forget(@RequestAttribute(DeviceCheck.DEVICE) byte[] device) {
        devices.delete(device);
        journeys.forget(device);
    }

    @PutMapping("/subscription")
    Subscribed subscribe(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @RequestBody Subscribe request) {
        Subscription subscription = subscription(request);
        devices.subscribe(device, subscription);
        if (Boolean.FALSE.equals(request.test())) {
            return new Subscribed(Test.NOT_NEEDED);
        }
        PushSender.Answer answer = sendTest(subscription);
        if (answer.result() == PushSender.Result.SENT) {
            return new Subscribed(Test.SENT);
        }
        log.warn("test alert not sent host={} {}", URI.create(subscription.endpoint()).getHost(), answer.detail());
        return new Subscribed(Test.FAILED);
    }

    @GetMapping("/stations")
    List<String> stations(@RequestParam String q) {
        return timetable.search(q.substring(0, Math.min(q.length(), 80)), MOST_STATIONS).stream().map(Station::name).toList();
    }

    @GetMapping("/arrivals")
    List<Leg> arrivals(@RequestParam String station) {
        return connections.arrivals(timetable.station(station)
                .orElseThrow(() -> new Refused(HttpStatus.NOT_FOUND, "unknown station")));
    }

    @GetMapping("/departures")
    List<Choice> departures(@RequestParam String routeId, @RequestParam String stopId, @RequestParam Instant planned) {
        return connections.departures(routeId, stopId, planned);
    }

    @GetMapping("/connections")
    Overview connections(@RequestAttribute(DeviceCheck.DEVICE) byte[] device) {
        return new Overview(connections.checkedAt(), journeys.list(device),
                connections.list(device).stream().filter(c -> c.journeyId() == null).toList());
    }

    @PostMapping("/routes")
    Journeys.Found routes(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @RequestBody Search search) {
        return journeys.search(device, search.from(), search.to(), search.at(), search.walkSeconds());
    }

    @PostMapping("/journeys")
    @ResponseStatus(HttpStatus.CREATED)
    Journey add(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @RequestBody Pick pick) {
        return journeys.add(device, pick.search(), pick.route());
    }

    @DeleteMapping("/journeys/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void removeJourney(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @PathVariable long id) {
        if (!journeys.remove(device, id)) {
            throw new Refused(HttpStatus.NOT_FOUND, "unknown journey");
        }
    }

    @PostMapping("/connections")
    @ResponseStatus(HttpStatus.CREATED)
    Connection add(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @RequestBody Add add) {
        Trip a = complete(add.arrival());
        Trip b = complete(add.departure());
        return connections.add(device, a.routeId(), a.stopId(), a.planned(), b.routeId(), b.stopId(), b.planned(),
                b.lastStopId(), add.walkSeconds());
    }

    @DeleteMapping("/connections/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void remove(@RequestAttribute(DeviceCheck.DEVICE) byte[] device, @PathVariable long id) {
        if (!connections.remove(device, id)) {
            throw new Refused(HttpStatus.NOT_FOUND, "unknown connection");
        }
    }

    private PushSender.Answer sendTest(Subscription to) {
        PushSender.Answer answer = push.send(to, WORKS, Duration.ofMinutes(1));
        for (int again = 0; again < 5 && answer.result() == PushSender.Result.GONE; again++) {
            LockSupport.parkNanos(Duration.ofSeconds(1).toNanos());
            answer = push.send(to, WORKS, Duration.ofMinutes(1));
        }
        return answer;
    }

    private Subscription subscription(Subscribe request) {
        try {
            byte[] key = PushKeys.decode(request.keys().p256dh());
            byte[] secret = PushKeys.decode(request.keys().auth());
            PushKeys.publicKey(key);
            if (secret.length == 16 && request.endpoint().length() <= 1000
                    && properties.push().allows(URI.create(request.endpoint()))) {
                return new Subscription(request.endpoint(), key, secret);
            }
        } catch (GeneralSecurityException | IllegalArgumentException | NullPointerException e) {
            throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "unusable subscription");
        }
        throw new Refused(HttpStatus.UNPROCESSABLE_CONTENT, "unusable subscription");
    }

    private static Trip complete(Trip trip) {
        if (trip == null || trip.routeId() == null || trip.stopId() == null || trip.planned() == null) {
            throw new Refused(HttpStatus.BAD_REQUEST, "incomplete trip");
        }
        return trip;
    }
}
